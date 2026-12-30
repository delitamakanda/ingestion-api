from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from ingestion_api.core.security.quota import QuotaResource


class QuotaUsageResponse(BaseModel):
    resource: QuotaResource
    limit: int
    used: int
    remaining: int
    exhausted: bool


class DailyQuotaResponse(BaseModel):
    user_id: UUID
    reset_at: datetime
    resources: list[QuotaUsageResponse]
