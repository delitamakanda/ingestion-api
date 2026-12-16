from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from redis.exceptions import ConnectionError

from ingestion_api.api.dependencies.auth import get_current_user
from ingestion_api.api.dependencies.rate_limit import get_rate_limit_redis
from ingestion_api.core.database import get_db
from ingestion_api.domain.users.enums import UserRole
from ingestion_api.main import app


@pytest.fixture
async def limited_client():
    user = SimpleNamespace(id=str(uuid4()), role=UserRole.ADMIN, is_active=True)

    redis = AsyncMock()

    redis.eval.return_value = [999, 42]

    previous_overrides = app.dependency_overrides.copy()

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_rate_limit_redis] = lambda: redis
    app.dependency_overrides[get_db] = lambda: AsyncMock()

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client, redis, user
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


@pytest.mark.integration
@pytest.mark.parametrize(
    ("path", "policy"),
    [
        ("/api/v1/search", "search"),
        ("/api/v1/ingestion/documents", "ingestion"),
        (f"/api/v1/documents/{uuid4()}/reindex", "reindex"),
        (f"/api/v1/jobs/{uuid4()}/retry", "retry"),
    ],
)
async def test_business_endpoint_returns_429(limited_client, path, policy):
    client, redis, user = limited_client

    response = await client.post(path)

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "42"

    redis.eval.assert_awaited_once()

    args = redis.eval.await_args.args

    assert args[2] == f"rate-limit:{policy}:{user.id}"


@pytest.mark.integration
async def test_rbac_runs_before_rate_limiting(limited_client):
    client, redis, user = limited_client

    user.role = UserRole.USER

    response = await client.post("/api/v1/ingestion/documents")

    assert response.status_code == 403
    redis.eval.assert_not_awaited()


@pytest.mark.integration
async def test_search_returns_503_when_redis_is_down(limited_client):
    client, redis, _ = limited_client

    redis.eval.side_effect = ConnectionError("Redis is down")

    response = await client.post("/api/v1/search")

    assert response.status_code == 503
