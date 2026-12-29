from ingestion_api.api.dependencies.quota import QuotaPolicy
from ingestion_api.core.config import settings
from ingestion_api.core.security.quota import QuotaResource

SEARCH_QUOTA = QuotaPolicy(
    resource=QuotaResource.SEARCH,
    limit=settings.daily_search_quota,
)

REINDEX_QUOTA = QuotaPolicy(
    resource=QuotaResource.REINDEX,
    limit=settings.daily_reindex_quota,
)

RETRY_QUOTA = QuotaPolicy(
    resource=QuotaResource.RETRY,
    limit=settings.daily_retry_quota,
)
