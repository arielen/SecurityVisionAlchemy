from __future__ import annotations

import os

import pytest

from examples.attack_model import Attack
from security_vision_alchemy import SecurityVisionDB, count, func_expr

SV_TEST_DSN = os.getenv("SV_TEST_DSN")


@pytest.mark.skipif(not SV_TEST_DSN, reason="SV_TEST_DSN is not configured")
@pytest.mark.asyncio
async def test_real_database_smoke_query() -> None:
    async with SecurityVisionDB.from_dsn(SV_TEST_DSN) as db:
        rows = await db.fetch_all(Attack.select(Attack.id, Attack.registration_time).limit(1))
        assert isinstance(rows, list)


@pytest.mark.skipif(not SV_TEST_DSN, reason="SV_TEST_DSN is not configured")
@pytest.mark.asyncio
async def test_real_database_entity_link_has_no_value_smoke() -> None:
    async with SecurityVisionDB.from_dsn(SV_TEST_DSN) as db:
        total = await db.count(Attack.select(Attack.id).where(Attack.parent_attack.has_no_value()))
        assert isinstance(total, int)
        assert total >= 0


@pytest.mark.skipif(not SV_TEST_DSN, reason="SV_TEST_DSN is not configured")
@pytest.mark.asyncio
async def test_real_database_group_by_smoke() -> None:
    day = func_expr(
        "date",
        func_expr("timezone", "Europe/Moscow", Attack.registration_time),
        label="day",
    )
    async with SecurityVisionDB.from_dsn(SV_TEST_DSN) as db:
        rows = await db.fetch_all(
            Attack.select(day, count().label("count"))
            .group_by(day)
            .having(count() > 0)
            .order_by(day)
            .limit(1)
        )
        assert isinstance(rows, list)
