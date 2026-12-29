from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from ingestion_api.api.dependencies.auth import get_current_user
from ingestion_api.api.dependencies.rate_limit import (
    get_rate_limit_redis,
)
from ingestion_api.api.v1.ingestion import broker
from ingestion_api.core.config import settings
from ingestion_api.core.database import get_db
from ingestion_api.domain.users.enums import UserRole
from ingestion_api.main import app


@pytest.mark.integration
async def test_ingestion_quota_exceeded(
    monkeypatch,
    tmp_path,
):
    user = SimpleNamespace(
        id=uuid4(),
        role=UserRole.ADMIN,
        is_active=True,
    )

    redis = AsyncMock()
    session = AsyncMock()

    redis.eval.side_effect = [
        [1, 60],
        [
            0,
            settings.daily_document_quota,
            1,
            0,
            0,
        ],
    ]

    enqueue = AsyncMock()

    monkeypatch.setattr(
        broker,
        "enqueue_ingestion",
        enqueue,
    )

    monkeypatch.setattr(
        settings,
        "upload_dir",
        str(tmp_path),
    )

    previous = app.dependency_overrides.copy()

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_rate_limit_redis] = lambda: redis
    app.dependency_overrides[get_db] = lambda: session

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.post(
                "/api/v1/ingestion/documents",
                files=[
                    (
                        "files",
                        (
                            "document.txt",
                            b"Test document",
                            "text/plain",
                        ),
                    )
                ],
            )

        assert response.status_code == 429

        detail = response.json()["detail"]

        assert detail["code"] == "DAILY_QUOTA_EXCEEDED"

        assert detail["violations"][0]["resource"] == ("document")

        assert redis.eval.await_count == 2

        enqueue.assert_not_awaited()
        session.commit.assert_not_awaited()

        assert list(tmp_path.iterdir()) == []

    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
