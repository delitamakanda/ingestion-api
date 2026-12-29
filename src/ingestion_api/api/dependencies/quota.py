from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fastapi import HTTPException, status
from redis.exceptions import RedisError

from ingestion_api.api.dependencies.auth import CurrentUser
from ingestion_api.api.dependencies.rate_limit import RedisClient
from ingestion_api.core.logging import get_logger
from ingestion_api.core.security.quota import QuotaResource, RedisQuotaManager

logger = get_logger(__name__)


@dataclass(frozen=True)
class QuotaPolicy:
    resource: QuotaResource
    limit: int
    amount: int = 1

    def __post_init__(self) -> None:
        if self.limit < 1 or self.amount < 1:
            raise ValueError("Limit and amount must be positive integers.")


def require_quota(
    policy: QuotaPolicy,
) -> Callable[..., Awaitable[None]]:
    async def quota_checker(
        current_user: CurrentUser,
        redis: RedisClient,
    ) -> None:
        manager = RedisQuotaManager(redis)

        try:
            result = await manager.consume_quota(
                user_id=current_user.id,
                resource=policy.resource,
                limit=policy.limit,
                amount=policy.amount,
            )
        except (RedisError, RuntimeError) as exc:
            logger.error(
                "quota.service.unavailable",
                resource=policy.resource.value,
                error_type=type(exc).__name__,
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Service unavailable. Please try again later.",
            ) from exc

        if not result.allowed:
            logger.warning(
                "quota.exceeded",
                resource=policy.resource.value,
                used=result.used,
                limit=result.limit,
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={
                    "code": "DAILY_QUOTA_EXCEEDED",
                    "message": "Daily quota exceeded",
                    "resource": policy.resource.value,
                    "used": result.used,
                    "limit": result.limit,
                    "remaining": result.remaining,
                    "reset_at": result.reset_at.isoformat() if result.reset_at else None,
                },
                headers={"Retry-After": str(result.retry_after)},
            )

    return quota_checker
