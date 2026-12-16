from ingestion_api.api.dependencies.rate_limit import RateLimitPolicy
from ingestion_api.core.config import settings

SEARCH_RATE_LIMIT = RateLimitPolicy(
    name="search", limit=settings.search_rate_limit, window_seconds=settings.search_rate_limit_window_seconds
)

INGESTION_RATE_LIMIT = RateLimitPolicy(
    name="ingestion", limit=settings.ingestion_rate_limit, window_seconds=settings.ingestion_rate_limit_window_seconds
)

REINDEX_RATE_LIMIT = RateLimitPolicy(
    name="reindex", limit=settings.reindex_rate_limit, window_seconds=settings.reindex_rate_limit_window_seconds
)

RETRY_RATE_LIMIT = RateLimitPolicy(
    name="retry", limit=settings.retry_rate_limit, window_seconds=settings.retry_rate_limit_window_seconds
)
