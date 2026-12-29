from uuid import UUID

from fastapi import HTTPException, status
from redis.asyncio import Redis
from redis.exceptions import RedisError

from ingestion_api.core.config import settings
from ingestion_api.core.logging import get_logger
from ingestion_api.core.security.quota import (
    QuotaConsumption,
    QuotaResource,
    RedisQuotaManager,
)

logger = get_logger(__name__)


async def enforce_ingestion_quota(
    *,
    redis: Redis,
    user_id: UUID,
    document_count: int,
    total_bytes: int,
):
    manager = RedisQuotaManager(redis)

    try:
        result = await manager.consume_many_quotas(
            user_id=user_id,
            consumptions=[
                QuotaConsumption(
                    resource=QuotaResource.DOCUMENT,
                    limit=settings.daily_document_quota,
                    amount=document_count,
                ),
                QuotaConsumption(
                    resource=QuotaResource.UPLOAD_BYTES,
                    limit=settings.daily_upload_bytes_quota,
                    amount=total_bytes,
                ),
            ],
        )
    except (RedisError, RuntimeError) as exc:
        logger.error("quota.ingestion.unavailable", error_type=type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service unavailable. Please try again later.",
        ) from exc

    if result.allowed:
        return

    violations = []

    for resource in result.exceeded:
        quota = result.resources[resource]

        violations.append(
            {
                "resource": resource.value,
                "limit": quota.limit,
                "used": quota.used,
                "remaining": quota.remaining,
                "reset_at": quota.reset_at.isoformat(),
            }
        )

    retry_after = max(quota.retry_after for quota in result.resources.values())

    logger.warning("quota.ingestion.exceeded", resources=[resource.value for resource in result.exceeded])

    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail={
            "code": "DAILY_QUOTA_EXCEEDED",
            "message": "Ingestion quota exceeded.",
            "violations": violations,
        },
        headers={"Retry-After": str(retry_after)},
    )
