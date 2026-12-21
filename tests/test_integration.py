from __future__ import annotations

import os

import pytest

from examples.attack_model import Attack
from security_vision_alchemy import SecurityVisionDB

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
        count = await db.count(Attack.select(Attack.id).where(Attack.parent_attack.has_no_value()))
        assert isinstance(count, int)
        assert count >= 0
