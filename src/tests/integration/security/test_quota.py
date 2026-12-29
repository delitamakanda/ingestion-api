import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest

from ingestion_api.core.security.quota import QuotaResource, RedisQuotaManager


@pytest.mark.integration
async def test_consume_daily_quota(redis_client):
    quota_manager = RedisQuotaManager(redis_client)

    user_id = uuid4()

    first = await quota_manager.consume_quota(user_id=user_id, resource=QuotaResource.DOCUMENT, amount=7, limit=10)

    assert first.allowed
    assert first.used == 7
    assert first.remaining == 3

    second = await quota_manager.consume_quota(user_id=user_id, resource=QuotaResource.DOCUMENT, amount=4, limit=10)

    assert not second.allowed
    assert second.used == 7
    assert second.remaining == 3
    assert second.retry_after > 0

    third = await quota_manager.consume_quota(user_id=user_id, resource=QuotaResource.DOCUMENT, amount=3, limit=10)

    assert third.allowed
    assert third.used == 10
    assert third.remaining == 0


@pytest.mark.integration
async def test_concurrent_quota_consumption(redis_client):
    quota_manager = RedisQuotaManager(redis_client)
    user_id = uuid4()

    results = await asyncio.gather(
        *[
            quota_manager.consume_quota(
                user_id=user_id,
                resource=QuotaResource.DOCUMENT,
                amount=10,
                limit=100,
            )
            for _ in range(20)
        ]
    )

    allowed = [result for result in results if result.allowed]

    rejected = [result for result in results if not result.allowed]

    assert len(allowed) == 10
    assert len(rejected) == 10

    assert max(result.used for result in results) == 100


@pytest.mark.integration
async def test_quota_isolation(redis_client):
    quota_manager = RedisQuotaManager(redis_client)

    user1_id = uuid4()
    user2_id = uuid4()

    await quota_manager.consume_quota(user_id=user1_id, resource=QuotaResource.SEARCH, limit=1)

    first_user_search = await quota_manager.consume_quota(
        user_id=user1_id,
        resource=QuotaResource.SEARCH,
        limit=1,
    )

    second_user_search = await quota_manager.consume_quota(
        user_id=user2_id,
        resource=QuotaResource.SEARCH,
        limit=1,
    )

    first_user_documents = await quota_manager.consume_quota(
        user_id=user1_id,
        resource=QuotaResource.DOCUMENT,
        limit=1,
    )

    assert not first_user_search.allowed
    assert second_user_search.allowed
    assert first_user_documents.allowed


@pytest.mark.integration
async def test_quota_expiration(redis_client):
    quota_manager = RedisQuotaManager(redis_client)
    user_id = uuid4()

    result = await quota_manager.consume_quota(user_id=user_id, resource=QuotaResource.SEARCH, limit=10)

    day = (result.reset_at - timedelta(days=1)).date().isoformat()

    key = f"quota:daily:{user_id}:search:{day}"

    expires_at = await redis_client.expiretime(key)

    assert expires_at == int(result.reset_at.timestamp())
