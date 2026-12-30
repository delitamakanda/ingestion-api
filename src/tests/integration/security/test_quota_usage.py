from uuid import uuid4

import pytest

from ingestion_api.core.security.quota import QuotaResource, RedisQuotaManager


@pytest.mark.integration
async def test_get_empty_quota_usage(redis_client):
    quota_manager = RedisQuotaManager(redis_client)
    user_id = uuid4()

    snapshot = await quota_manager.get_usage(
        user_id=user_id,
        limits={
            QuotaResource.DOCUMENT: 100,
            QuotaResource.SEARCH: 500,
        },
    )

    assert len(snapshot.resources) == 2

    for usage in snapshot.resources:
        assert usage.used == 0
        assert usage.remaining == usage.limit
        assert not usage.exhausted


@pytest.mark.integration
async def test_get_existing_quota_usage(redis_client):
    quota_manager = RedisQuotaManager(redis_client)
    user_id = uuid4()

    # Consume some quotas
    await quota_manager.consume_quota(user_id=user_id, resource=QuotaResource.SEARCH, limit=500, amount=125)

    snapshot = await quota_manager.get_usage(
        user_id=user_id,
        limits={
            QuotaResource.SEARCH: 500,
        },
    )

    usage = snapshot.resources[0]

    assert usage.resource == QuotaResource.SEARCH
    assert usage.used == 125
    assert usage.remaining == 375
    assert not usage.exhausted


@pytest.mark.integration
async def test_get_usage_does_not_consume_quota(redis_client):
    quota_manager = RedisQuotaManager(redis_client)
    user_id = uuid4()

    await quota_manager.consume_quota(user_id=user_id, resource=QuotaResource.SEARCH, limit=10, amount=5)

    for _ in range(10):
        snapshot = await quota_manager.get_usage(
            user_id=user_id,
            limits={
                QuotaResource.SEARCH: 10,
            },
        )

        assert snapshot.resources[0].used == 5

    result = await quota_manager.consume_quota(user_id=user_id, resource=QuotaResource.SEARCH, limit=10, amount=5)

    assert result.used == 10
    assert result.allowed


@pytest.mark.integration
async def test_get_exhausted_quota(redis_client):
    quota_manager = RedisQuotaManager(redis_client)
    user_id = uuid4()

    # Consume the entire quota
    await quota_manager.consume_quota(user_id=user_id, resource=QuotaResource.SEARCH, limit=10, amount=10)

    snapshot = await quota_manager.get_usage(
        user_id=user_id,
        limits={
            QuotaResource.SEARCH: 10,
        },
    )

    usage = snapshot.resources[0]

    assert usage.used == 10
    assert usage.remaining == 0
    assert usage.exhausted


@pytest.mark.integration
async def test_get_usage_user_isolation(redis_client):
    quota_manager = RedisQuotaManager(redis_client)
    user_id_1 = uuid4()
    user_id_2 = uuid4()

    # Consume some quotas for user 1
    await quota_manager.consume_quota(user_id=user_id_1, resource=QuotaResource.SEARCH, limit=500, amount=100)

    # User 2 should have no usage
    snapshot_user_2 = await quota_manager.get_usage(
        user_id=user_id_2,
        limits={
            QuotaResource.SEARCH: 500,
        },
    )

    assert snapshot_user_2.resources[0].used == 0
