from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from redis.exceptions import ConnectionError

from ingestion_api.api.dependencies.auth import get_current_user
from ingestion_api.api.dependencies.rate_limit import (
    get_rate_limit_redis,
)
from ingestion_api.domain.users.enums import UserRole
from ingestion_api.main import app


@pytest.fixture
async def quota_client():
    user = SimpleNamespace(
        id=uuid4(),
        role=UserRole.USER,
        is_active=True,
    )

    redis = AsyncMock()

    redis.mget.return_value = [b"124", b"83", b"671088640", b"12", b"3"]

    previous = app.dependency_overrides.copy()

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_rate_limit_redis] = lambda: redis

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            yield client, redis, user
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)


@pytest.mark.integration
async def test_get_my_quotas(quota_client):
    client, redis, user = quota_client

    response = await client.get("/api/v1/quotas/me")

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"

    data = response.json()

    assert data["user_id"] == str(user.id)
    assert "reset_at" in data
    assert len(data["resources"]) == 5

    resources = {item["resource"]: item for item in data["resources"]}
    assert resources["search"]["used"] == 83
    assert resources["document"]["used"] == 124
    assert resources["upload_bytes"]["used"] == 671088640

    redis.mget.assert_awaited_once()
    redis.eval.assert_not_awaited()
    redis.incrby.assert_not_awaited()

    keys = redis.mget.await_args.args

    assert len(keys) == 5

    assert all(key.startswith(f"quota:daily:{user.id}:") for key in keys)


@pytest.mark.integration
async def test_guest_cannot_read_quotas(quota_client):
    client, redis, user = quota_client

    user.role = UserRole.GUEST

    response = await client.get("/api/v1/quotas/me")

    assert response.status_code == 403

    redis.mget.assert_not_awaited()


@pytest.mark.integration
async def test_quota_read_redis_unavailable(quota_client):
    client, redis, _ = quota_client

    redis.mget.side_effect = ConnectionError("Redis unavailable")

    response = await client.get("/api/v1/quotas/me")

    assert response.status_code == 503


@pytest.mark.integration
async def test_admin_can_read_quotas(quota_client):
    client, _, user = quota_client

    user.role = UserRole.ADMIN

    response = await client.get("/api/v1/quotas/me")

    assert response.status_code == 200
