from fastapi import APIRouter, HTTPException, Response, status
from redis.exceptions import RedisError

from ingestion_api.api.dependencies.auth import ReaderUser
from ingestion_api.api.dependencies.rate_limit import RedisClient
from ingestion_api.core.logging import get_logger
from ingestion_api.core.security.quota import RedisQuotaManager
from ingestion_api.domain.quotas.schemas import DailyQuotaResponse
from ingestion_api.domain.quotas.service import QuotaService

logger = get_logger(__name__)

router = APIRouter(
    prefix="/quotas",
    tags=["quotas"],
)


@router.get(
    "/me",
    response_model=DailyQuotaResponse,
)
async def get_my_quotas(
    current_user: ReaderUser,
    redis: RedisClient,
    response: Response,
) -> DailyQuotaResponse:
    service = QuotaService(
        quota_manager=RedisQuotaManager(redis),
    )

    try:
        result = await service.get_user_quotas(user_id=current_user.id)
    except (RedisError, RuntimeError) as exc:
        logger.error("quotas.read.unavailable", error_type=type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Error fetching user quotas",
        ) from exc
    response.headers["Cache-Control"] = "no-store"
    return result
