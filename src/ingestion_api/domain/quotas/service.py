from uuid import UUID

from ingestion_api.core.config import settings
from ingestion_api.core.security.quota import QuotaResource, RedisQuotaManager
from ingestion_api.domain.quotas.schemas import DailyQuotaResponse, QuotaUsageResponse


def get_daily_quota_limits() -> dict[QuotaResource, int]:
    return {
        QuotaResource.DOCUMENT: settings.daily_document_quota,
        QuotaResource.SEARCH: settings.daily_search_quota,
        QuotaResource.UPLOAD_BYTES: settings.daily_upload_bytes_quota,
        QuotaResource.REINDEX: settings.daily_reindex_quota,
        QuotaResource.RETRY: settings.daily_retry_quota,
    }


class QuotaService:
    def __init__(self, quota_manager: RedisQuotaManager):
        self.quota_manager = quota_manager

    async def get_user_quotas(self, user_id: UUID) -> DailyQuotaResponse:
        snapshot = await self.quota_manager.get_usage(user_id=user_id, limits=get_daily_quota_limits())

        return DailyQuotaResponse(
            user_id=user_id,
            reset_at=snapshot.reset_at,
            resources=[
                QuotaUsageResponse(
                    resource=usage.resource,
                    limit=usage.limit,
                    used=usage.used,
                    remaining=usage.remaining,
                    exhausted=bool(usage.exhausted),
                )
                for usage in snapshot.resources
            ],
        )
