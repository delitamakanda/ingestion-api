from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from redis.exceptions import ConnectionError

from ingestion_api.api.dependencies.auth import get_current_user
from ingestion_api.api.dependencies.quota_policies import SEARCH_QUOTA
from ingestion_api.api.dependencies.rate_limit import get_rate_limit_redis
from ingestion_api.api.dependencies.rate_limit_policies import SEARCH_RATE_LIMIT
from ingestion_api.api.v1.search import get_search_router
from ingestion_api.core.database import get_db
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
    search_router_factory = Mock()

    previous_overrides = app.dependency_overrides.copy()

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_rate_limit_redis] = lambda: redis
    app.dependency_overrides[get_db] = lambda: AsyncMock()
    app.dependency_overrides[get_search_router] = lambda: search_router_factory()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            yield client, redis, user, search_router_factory
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


@pytest.mark.integration
async def test_search_daily_quota_exceeded(quota_client):
    client, redis, user, search_router_factory = quota_client

    limit = SEARCH_QUOTA.limit

    redis.eval.side_effect = [
        [1, 60],  # First request allowed
        [0, limit],  # Second request exceeds quota
    ]

    response = await client.post("/api/v1/search", json={})

    assert response.status_code == 429

    detail = response.json()["detail"]
    assert detail["code"] == "DAILY_QUOTA_EXCEEDED"
    assert detail["resource"] == "search"
    assert detail["used"] == limit
    assert detail["limit"] == limit
    assert detail["remaining"] == 0

    assert int(response.headers["Retry-After"]) > 0
    assert redis.eval.await_count == 2

    quota_call = redis.eval.await_args_list[1]

    assert quota_call.args[2].startswith(f"quota:daily:{user.id}:search")

    search_router_factory.assert_not_called()


@pytest.mark.integration
async def test_rate_limit_runs_before_quota(quota_client):
    client, redis, _, search_router_factory = quota_client

    redis.eval.return_value = [
        SEARCH_RATE_LIMIT.limit + 1,  # Rate limit exceeded
        42,
    ]

    response = await client.post("/api/v1/search", json={})

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "42"
    assert response.json()["detail"] == "Rate limit exceeded"

    redis.eval.assert_awaited_once()

    search_router_factory.assert_not_called()


@pytest.mark.integration
async def test_rbac_runs_before_quota(quota_client):
    client, redis, user, search_router_factory = quota_client

    user.role = UserRole.GUEST

    response = await client.post("/api/v1/search", json={})

    assert response.status_code == 403

    redis.eval.assert_not_awaited()
    search_router_factory.assert_not_called()


@pytest.mark.integration
async def test_quota_service_unavailable(quota_client):
    client, redis, _, search_router_factory = quota_client

    redis.eval.side_effect = [
        [1, 60],
        ConnectionError("Redis service unavailable"),
    ]

    response = await client.post("/api/v1/search", json={})

    assert response.status_code == 503
    assert response.json()["detail"] == "Service unavailable. Please try again later."
    assert redis.eval.await_count == 2
    search_router_factory.assert_not_called()


@pytest.mark.integration
async def test_search_quota_allows_request(quota_client):
    client, redis, _, search_router_factory = quota_client

    redis.eval.side_effect = [
        [1, 60],  # First request allowed
        [1, 1],
    ]

    response = await client.post("/api/v1/search", json={})

    assert response.status_code == 422
    assert redis.eval.await_count == 2
    search_router_factory.assert_called_once()
