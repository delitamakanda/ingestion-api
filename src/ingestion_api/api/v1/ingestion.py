import asyncio
from functools import lru_cache
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, status
from fastapi import UploadFile as FastAPIUploadFile
from pydantic import WithJsonSchema
from sqlalchemy.ext.asyncio import AsyncSession

from ingestion_api.api.dependencies.auth import CurrentUser, require_role
from ingestion_api.api.dependencies.ingestion_quota import enforce_ingestion_quota
from ingestion_api.api.dependencies.rate_limit import (
    RedisClient,
    require_rate_limit,
)
from ingestion_api.api.dependencies.rate_limit_policies import INGESTION_RATE_LIMIT
from ingestion_api.core.config import settings
from ingestion_api.core.database import get_db
from ingestion_api.core.logging import get_logger
from ingestion_api.core.storage.upload import UploadLimitExceededError, inspect_upload_batch, save_upload
from ingestion_api.domain.jobs.repository import JobRepository
from ingestion_api.domain.users.enums import UserRole
from ingestion_api.llm.embeddings.sentence_transformer import (
    SentenceTransformerEmbeddingService,
)
from ingestion_api.workers.broker import ArqJobBroker

logger = get_logger(__name__)

broker = ArqJobBroker()

router = APIRouter(
    prefix="/ingestion",
    tags=["ingestion"],
    dependencies=[Depends(require_role(UserRole.ADMIN))],
    responses={404: {"description": "Not found"}},
)

SwaggerUploadFile = Annotated[
    FastAPIUploadFile,
    WithJsonSchema(
        {
            "type": "string",
            "format": "binary",
        }
    ),
]
UploadedFiles = Annotated[list[SwaggerUploadFile], File(...)]

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}


@lru_cache
def get_embedding_service():
    return SentenceTransformerEmbeddingService(model_name=settings.embedding_model)


@router.post("/documents", dependencies=[Depends(require_rate_limit(INGESTION_RATE_LIMIT))])
async def upload_documents(
    files: UploadedFiles,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: CurrentUser,
    redis: RedisClient,
):
    try:
        metadata = await asyncio.to_thread(
            inspect_upload_batch,
            [file.file for file in files],
            max_files=settings.upload_max_files,
            max_file_size=settings.upload_max_files_size_bytes,
            max_total_size=settings.upload_max_total_size_bytes,
            chunk_size=settings.upload_chunk_size_bytes,
        )
    except UploadLimitExceededError as e:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(e)) from e

    await enforce_ingestion_quota(
        redis=redis,
        user_id=current_user.id,
        document_count=len(metadata),
        total_bytes=sum(item.size for item in metadata),
    )

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)

    job_repository = JobRepository(session)

    jobs = []

    for file, file_metadata in zip(files, metadata, strict=True):
        original_filename = file.filename or ""
        extension = Path(original_filename).suffix.lower()
        if extension not in ALLOWED_EXTENSIONS:
            jobs.append(
                {
                    "original_filename": original_filename,
                    "stored_filename": None,
                    "content_hash": None,
                    "size": 0,
                    "status": "failed",
                    "error": f"File type {extension} is not allowed",
                }
            )
            continue

        content_hash = file_metadata.content_hash

        existing_job = await job_repository.find_by_content_hash(content_hash)
        if existing_job:
            jobs.append(
                {
                    "job_id": str(existing_job.id),
                    "original_filename": original_filename,
                    "status": existing_job.status,
                    "duplicate": True,
                }
            )
            continue

        stored_filename = f"{uuid4()}{extension}"

        path = upload_dir / stored_filename
        await asyncio.to_thread(save_upload, file.file, path, chunk_size=settings.upload_chunk_size_bytes)

        job = await job_repository.create_job(
            original_filename=original_filename,
            stored_filename=stored_filename,
            content_hash=content_hash,
        )

        logger.info(
            "ingestion.job.created",
            job_id=str(job.id),
            original_filename=original_filename,
            content_hash=content_hash,
        )

        jobs.append(
            {
                "job_id": str(job.id),
                "original_filename": original_filename,
                "status": job.status,
            }
        )

        await session.commit()

        await broker.enqueue_ingestion(job.id)

    return {"count": len(jobs), "jobs": jobs}
