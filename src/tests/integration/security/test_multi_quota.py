import asyncio
from uuid import uuid4

import pytest

from ingestion_api.core.security.quota import QuotaConsumption, QuotaResource, RedisQuotaManager


@pytest.mark.integration
async def test_consume_multiple_resources(redis_client):
    manager = RedisQuotaManager(redis_client)

    result = await manager.consume_many_quotas(
        user_id=uuid4(),
        consumptions=[
            QuotaConsumption(resource=QuotaResource.DOCUMENT, limit=1005, amount=5),
            QuotaConsumption(resource=QuotaResource.UPLOAD_BYTES, limit=1000, amount=400),
        ],
    )

    assert result.allowed
    assert result.exceeded == ()

    assert result.resources[QuotaResource.DOCUMENT].used == 5
    assert result.resources[QuotaResource.UPLOAD_BYTES].used == 400


@pytest.mark.integration
async def test_multi_quota_is_all_or_nothing(redis_client):
    manager = RedisQuotaManager(redis_client)

    user_id = uuid4()

    # First, consume some of the DOCUMENT quota
    await manager.consume_quota(user_id=user_id, resource=QuotaResource.DOCUMENT, limit=100, amount=90)

    await manager.consume_quota(user_id=user_id, resource=QuotaResource.UPLOAD_BYTES, limit=1000, amount=950)

    # Now, attempt to consume more than the remaining DOCUMENT quota and some UPLOAD_BYTES quota
    result = await manager.consume_many_quotas(
        user_id=user_id,
        consumptions=[
            QuotaConsumption(resource=QuotaResource.DOCUMENT, limit=100, amount=5),  # Exceeds remaining quota
            QuotaConsumption(resource=QuotaResource.UPLOAD_BYTES, limit=1000, amount=100),
        ],
    )

    assert not result.allowed

    assert result.exceeded == (QuotaResource.UPLOAD_BYTES,)

    assert result.resources[QuotaResource.UPLOAD_BYTES].used == 950
    assert result.resources[QuotaResource.DOCUMENT].used == 90

    next_result = await manager.consume_quota(user_id=user_id, resource=QuotaResource.DOCUMENT, limit=100, amount=10)

    assert next_result.allowed
    assert next_result.used == 100


@pytest.mark.integration
async def test_concurrent_multi_quota(redis_client):
    manager = RedisQuotaManager(redis_client)
    user_id = uuid4()

    consumptions = [
        QuotaConsumption(
            resource=QuotaResource.DOCUMENT,
            limit=100,
            amount=10,
        ),
        QuotaConsumption(
            resource=QuotaResource.UPLOAD_BYTES,
            limit=1000,
            amount=200,
        ),
    ]

    results = await asyncio.gather(
        *[
            manager.consume_many_quotas(
                user_id=user_id,
                consumptions=consumptions,
            )
            for _ in range(20)
        ]
    )

    accepted = [result for result in results if result.allowed]

    rejected = [result for result in results if not result.allowed]

    assert len(accepted) == 5
    assert len(rejected) == 15

    assert max(result.resources[QuotaResource.DOCUMENT].used for result in results) == 50

    assert max(result.resources[QuotaResource.UPLOAD_BYTES].used for result in results) == 1000


@pytest.mark.integration
async def test_duplicate_quota_resources(redis_client):
    manager = RedisQuotaManager(redis_client)

    with pytest.raises(
        ValueError,
        match="Duplicate resources found in consumptions.",
    ):
        await manager.consume_many_quotas(
            user_id=uuid4(),
            consumptions=[
                QuotaConsumption(
                    resource=QuotaResource.DOCUMENT,
                    limit=100,
                    amount=5,
                ),
                QuotaConsumption(
                    resource=QuotaResource.DOCUMENT,
                    limit=100,
                    amount=10,
                ),
            ],
        )
