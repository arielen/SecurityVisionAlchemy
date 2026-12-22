from __future__ import annotations

import pytest

from examples.attack_model import Attack
from security_vision_alchemy import (
    ConfigurationError,
    Entity,
    Query,
    QueryError,
    SecurityVisionDB,
    StringProperty,
    count,
    func_expr,
)


class FakeMappings:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return list(self._rows)

    def first(self):
        return self._rows[0] if self._rows else None


class FakeResult:
    def __init__(self, rows=(), scalar=None):
        self._rows = list(rows)
        self._scalar = scalar

    def mappings(self):
        return FakeMappings(self._rows)

    def scalar(self):
        return self._scalar

    def scalar_one(self):
        return self._scalar


class FakeConnection:
    def __init__(self, engine):
        self.engine = engine

    async def execute(self, statement, parameters=None):
        self.engine.executed.append((statement, parameters))
        return self.engine.result

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakeEngine:
    def __init__(self, result):
        self.result = result
        self.executed = []
        self.disposed = False

    def connect(self):
        return FakeConnection(self)

    def begin(self):
        return FakeConnection(self)

    async def dispose(self):
        self.disposed = True


class UpperEntity(Entity):
    __type_id__ = 64

    title = StringProperty(3, decoder=str.upper)


@pytest.mark.asyncio
async def test_fetch_all_applies_decoders() -> None:
    engine = FakeEngine(FakeResult(rows=[{"title": "abc"}, {"title": "def"}]))
    db = SecurityVisionDB(engine=engine)

    rows = await db.fetch_all(UpperEntity.select(UpperEntity.title))

    assert rows == [{"title": "ABC"}, {"title": "DEF"}]
    assert len(engine.executed) == 1


@pytest.mark.asyncio
async def test_fetch_one_returns_none_for_empty_result() -> None:
    engine = FakeEngine(FakeResult(rows=[]))
    db = SecurityVisionDB(engine=engine)
    assert await db.fetch_one(Attack.select(Attack.id)) is None


@pytest.mark.asyncio
async def test_db_key_case_upper_applies_decoders_before_uppercasing() -> None:
    class MixedEntity(Entity):
        __type_id__ = 64

        title = StringProperty(3, decoder=str.upper)
        other = StringProperty(1291)

    engine = FakeEngine(FakeResult(rows=[{"title": "abc", "other": "x"}]))
    db = SecurityVisionDB(engine=engine, key_case="upper")
    rows = await db.fetch_all(MixedEntity.select(MixedEntity.title, MixedEntity.other))
    assert rows == [{"TITLE": "ABC", "OTHER": "x"}]


@pytest.mark.asyncio
async def test_db_key_case_upper_for_fetch_one() -> None:
    engine = FakeEngine(FakeResult(rows=[{"id": 42}]))
    db = SecurityVisionDB(engine=engine, key_case="upper")
    assert await db.fetch_one(Attack.select(Attack.id)) == {"ID": 42}


@pytest.mark.asyncio
async def test_db_key_case_upper_applies_aggregate_decoders() -> None:
    day_decoder = lambda value: f"day:{value}"  # noqa: E731
    count_decoder = lambda value: int(value) * 2  # noqa: E731
    engine = FakeEngine(FakeResult(rows=[{"day": "2026-01-01", "rows": 3}]))
    db = SecurityVisionDB(engine=engine, key_case="upper")
    query = Attack.select(
        func_expr("date", Attack.registration_time, decoder=day_decoder).label("day"),
        count().label("rows", decoder=count_decoder),
    ).group_by("day")
    rows = await db.fetch_all(query)
    assert rows == [{"DAY": "day:2026-01-01", "ROWS": 6}]


@pytest.mark.asyncio
async def test_db_key_case_upper_detects_duplicates() -> None:
    engine = FakeEngine(FakeResult(rows=[{"id": 1, "ID": 2}]))
    db = SecurityVisionDB(engine=engine, key_case="upper")
    with pytest.raises(QueryError):
        await db.fetch_all(Attack.select(Attack.id))


@pytest.mark.asyncio
async def test_fetch_scalar_and_count() -> None:
    scalar_engine = FakeEngine(FakeResult(scalar="abc"))
    scalar_db = SecurityVisionDB(engine=scalar_engine)
    assert await scalar_db.fetch_scalar(UpperEntity.select(UpperEntity.title)) == "ABC"

    count_engine = FakeEngine(FakeResult(scalar=42))
    count_db = SecurityVisionDB(engine=count_engine)
    assert await count_db.count(Attack.select(Attack.id)) == 42


@pytest.mark.asyncio
async def test_external_engine_is_not_disposed() -> None:
    engine = FakeEngine(FakeResult(rows=[]))
    db = SecurityVisionDB(engine=engine)
    await db.aclose()
    assert engine.disposed is False


def test_configuration_requires_exactly_one_source() -> None:
    with pytest.raises(ConfigurationError):
        SecurityVisionDB()
    with pytest.raises(ConfigurationError):
        SecurityVisionDB(engine=object(), dsn="postgresql+asyncpg://u:p@localhost/db")
    with pytest.raises(ConfigurationError):
        SecurityVisionDB(engine=object(), key_case="lower")  # type: ignore[arg-type]


def test_query_shapes_errors() -> None:
    with pytest.raises(QueryError):
        Query(UpperEntity, (object(),))
    with pytest.raises(QueryError):
        Attack.select(Attack.id).limit(-1)
    with pytest.raises(QueryError):
        Attack.select(Attack.id).offset(-1)
    with pytest.raises(QueryError):
        Attack.get_property("missing")
