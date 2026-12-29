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

            key = f"quota:daily:{user_id}:{resource.value}:{day}"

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
