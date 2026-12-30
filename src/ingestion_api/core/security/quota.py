from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import cast
from uuid import UUID

from redis.asyncio import Redis


class QuotaResource(StrEnum):
    SEARCH = "search"
    DOCUMENT = "document"
    UPLOAD_BYTES = "upload_bytes"
    REINDEX = "reindex"
    RETRY = "retry"


@dataclass(frozen=True)
class QuotaResult:
    allowed: bool
    limit: int
    used: int
    remaining: int
    reset_at: datetime
    retry_after: int


@dataclass(frozen=True)
class QuotaConsumption:
    resource: QuotaResource
    limit: int
    amount: int

    def __post_init__(self):
        if self.amount < 0 or self.limit < 1:
            raise ValueError("Invalid quota policy: amount must be a non-negative integer.")


@dataclass(frozen=True)
class MultiQuotaResult:
    allowed: bool
    resources: dict[QuotaResource, QuotaResult]
    exceeded: tuple[QuotaResource, ...]


@dataclass(frozen=True)
class QuotaUsage:
    resource: QuotaResource
    limit: int
    used: int

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.used)

    @property
    def exhausted(self) -> int:
        return self.used >= self.limit


@dataclass(frozen=True)
class DailyQuotaSnapshot:
    reset_at: datetime
    resources: list[QuotaUsage]


def build_quota_key(user_id: UUID, resource: QuotaResource, day: str) -> str:
    return f"quota:daily:{user_id}:{resource.value}:{day}"


def get_daily_window(now: datetime | None = None) -> tuple[str, datetime]:
    current = now if now is not None else datetime.now(tz=UTC)
    if current.tzinfo is None:
        raise ValueError("The 'now' parameter must be timezone-aware.")

    current = current.astimezone(tz=UTC)

    day = current.date().isoformat()

    reset_at = current.replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    ) + timedelta(days=1)
    return day, reset_at


CONSUME_QUOTA_SCRIPT = """
local current = tonumber(redis.call('GET', KEYS[1]) or '0')
local amount = tonumber(ARGV[1])
local limit = tonumber(ARGV[2])
local reset_at = tonumber(ARGV[3])

local now = tonumber(redis.call('TIME')[1])

if now >= reset_at then
    return {-1, current}
end

if current + amount > limit then
    return {0, current}
end

local updated = redis.call('INCRBY', KEYS[1], amount)

redis.call('EXPIREAT', KEYS[1], reset_at)

return {1, updated}
"""

CONSUME_MANY_QUOTA_SCRIPT = """
local reset_at = tonumber(ARGV[1])
local now = tonumber(redis.call('TIME')[1])

if now >= reset_at then
    return {-1}
end

local current_values = {}
local amounts = {}
local exceeded = {}
local allowed = 1

-- Phase 1: validate every resource
for i = 1, #KEYS do
    local current = tonumber(redis.call('GET', KEYS[i]) or '0')
    local amount = tonumber(ARGV[i * 2])
    local limit = tonumber(ARGV[i * 2 + 1])
    
    current_values[i] = current
    amounts[i] = amount
    exceeded[i] = 0
    
    if current + amount > limit then
        exceeded[i] = 1
        allowed = 0
    end
end

-- Phase 2: if allowed, increment every resource
if allowed == 1 then
    for i = 1, #KEYS do
        if amounts[i] > 0 then
            current_values[i] = redis.call('INCRBY', KEYS[i], amounts[i])
            redis.call('EXPIREAT', KEYS[i], reset_at)
        end
    end
end

-- Phase 3: return results
local result = {allowed}
for i = 1, #KEYS do
    table.insert(result, current_values[i])
    table.insert(result, exceeded[i])
end
return result
"""


class RedisQuotaManager:
    def __init__(self, redis_client: Redis):
        self.redis_client = redis_client

    async def consume_quota(
        self,
        *,
        user_id: UUID,
        resource: QuotaResource,
        limit: int,
        amount: int = 1,
    ) -> QuotaResult:
        if amount < 1 or limit < 1:
            raise ValueError("Invalid quota policy: amount must be a positive integer.")

        for _ in range(2):
            day, reset_at = get_daily_window()

            key = build_quota_key(user_id=user_id, resource=resource, day=day)

            result = await cast(
                Awaitable[list[int]],
                self.redis_client.eval(
                    CONSUME_QUOTA_SCRIPT,
                    1,
                    key,
                    str(amount),
                    str(limit),
                    str(int(reset_at.timestamp())),
                ),
            )

            decision, used = result

            if decision == -1:
                continue  # Retry if the quota window has reset

            allowed = decision == 1

            retry_after = max(
                1,
                int((reset_at - datetime.now(tz=UTC)).total_seconds()) + 1,
            )

            return QuotaResult(
                allowed=allowed,
                limit=limit,
                used=used,
                remaining=max(0, limit - used),
                reset_at=reset_at,
                retry_after=0 if allowed else retry_after,
            )

        raise RuntimeError("Failed to consume quota after retrying due to quota window reset.")

    async def consume_many_quotas(self, *, user_id: UUID, consumptions: list[QuotaConsumption]) -> MultiQuotaResult:
        if not consumptions:
            raise ValueError("No quotas provided for consumption.")

        resources = [item.resource for item in consumptions]

        if len(set(resources)) != len(resources):
            raise ValueError("Duplicate resources found in consumptions.")

        for _ in range(2):
            day, reset_at = get_daily_window()

            keys = [build_quota_key(user_id=user_id, resource=item.resource, day=day) for item in consumptions]

            arguments = [str(int(reset_at.timestamp()))]

            for item in consumptions:
                arguments.extend(
                    [
                        str(item.amount),
                        str(item.limit),
                    ]
                )

            result = await cast(
                Awaitable[list[int]],
                self.redis_client.eval(
                    CONSUME_MANY_QUOTA_SCRIPT,
                    len(keys),
                    *keys,
                    *arguments,
                ),
            )

            decision = result[0]

            if decision == -1:
                continue  # Retry if the quota window has reset

            allowed = decision == 1

            retry_after = max(
                1,
                int((reset_at - datetime.now(tz=UTC)).total_seconds()) + 1,
            )

            quota_results = {}
            exceeded = []

            for index, item in enumerate(consumptions):
                used = result[1 + index * 2]
                is_exceeded = result[2 + index * 2] == 1

                if is_exceeded:
                    exceeded.append(item.resource)

                quota_results[item.resource] = QuotaResult(
                    allowed=allowed,
                    limit=item.limit,
                    used=used,
                    remaining=max(0, item.limit - used),
                    reset_at=reset_at,
                    retry_after=0 if allowed else retry_after,
                )

            return MultiQuotaResult(
                allowed=allowed,
                resources=quota_results,
                exceeded=tuple(exceeded),
            )

        raise RuntimeError("Failed to consume quotas after retrying due to quota window reset.")

    async def get_usage(self, *, user_id: UUID, limits: dict[QuotaResource, int]) -> DailyQuotaSnapshot:
        if not limits:
            raise ValueError("No limits provided for usage retrieval.")

        if any(limit < 1 for limit in limits.values()):
            raise ValueError("Invalid quota policy: limits must be positive integers.")

        resources = list(limits)

        for _ in range(2):
            day, reset_at = get_daily_window()

            keys = [build_quota_key(user_id=user_id, resource=resource, day=day) for resource in resources]

            values = await self.redis_client.mget(*keys)

            current_day, _ = get_daily_window()
            if current_day != day:
                continue  # Retry if the quota window has reset

            usages = [
                QuotaUsage(
                    resource=resource,
                    limit=limits[resource],
                    used=int(value) if value is not None else 0,
                )
                for resource, value in zip(resources, values, strict=True)
            ]

            return DailyQuotaSnapshot(
                reset_at=reset_at,
                resources=usages,
            )

        raise RuntimeError("Failed to retrieve quota usage after retrying due to quota window reset.")
