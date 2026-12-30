from fastapi import APIRouter

from ingestion_api.api.v1.auth import router as auth_router
from ingestion_api.api.v1.documents import router as documents_router
from ingestion_api.api.v1.ingestion import router as ingestion_router
from ingestion_api.api.v1.jobs import router as jobs_router
from ingestion_api.api.v1.quotas import router as quotas_router
from ingestion_api.api.v1.search import router as search_router

api_router = APIRouter(
    prefix="/api/v1",
)

api_router.include_router(ingestion_router)
api_router.include_router(quotas_router)
api_router.include_router(documents_router)
api_router.include_router(search_router)
api_router.include_router(jobs_router)
api_router.include_router(auth_router)
