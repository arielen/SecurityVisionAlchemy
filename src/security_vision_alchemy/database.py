from __future__ import annotations

from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from .exceptions import ConfigurationError, QueryError
from .query import Query

KeyCase = Literal["preserve", "upper"]
_VALID_KEY_CASES = ("preserve", "upper")


class SecurityVisionDB:
    """Thin async execution wrapper around a SQLAlchemy AsyncEngine."""

    def __init__(
        self,
        engine: AsyncEngine | None = None,
        dsn: str | None = None,
        key_case: KeyCase = "preserve",
        **engine_kwargs: Any,
    ) -> None:
        if engine is not None and dsn is not None:
            raise ConfigurationError("Pass either engine or dsn, not both")
        if engine is None and dsn is None:
            raise ConfigurationError("Either engine or dsn must be provided")
        if key_case not in _VALID_KEY_CASES:
            raise ConfigurationError(f"key_case must be one of {_VALID_KEY_CASES}, got {key_case!r}")

        if engine is not None:
            self._engine = engine
            self._owns_engine = False
        else:
            engine_kwargs.setdefault("pool_pre_ping", True)
            self._engine = create_async_engine(dsn, **engine_kwargs)
            self._owns_engine = True
        self._key_case: KeyCase = key_case

    @classmethod
    def from_dsn(
        cls,
        dsn: str,
        *,
        key_case: KeyCase = "preserve",
        **engine_kwargs: Any,
    ) -> SecurityVisionDB:
        return cls(dsn=dsn, key_case=key_case, **engine_kwargs)

    @property
    def engine(self) -> AsyncEngine:
        return self._engine

    @staticmethod
    def _apply_decoders(row: dict[str, Any], decoders: dict[str, Any]) -> dict[str, Any]:
        for label, decoder in decoders.items():
            if label in row and row[label] is not None:
                row[label] = decoder(row[label])
        return row

    def _apply_key_case(self, row: dict[str, Any]) -> dict[str, Any]:
        if self._key_case == "preserve":
            return row
        normalized: dict[str, Any] = {}
        for key, value in row.items():
            new_key = key.upper() if isinstance(key, str) else key
            if new_key in normalized:
                raise QueryError(f"Duplicate result keys after uppercasing: {new_key!r}")
            normalized[new_key] = value
        return normalized

    async def fetch_all(self, query: Query | Any) -> list[dict[str, Any]]:
        if isinstance(query, Query):
            statement = query.statement
            decoders = query.decoders
        else:
            statement = query
            decoders = {}

        async with self._engine.connect() as connection:
            result = await connection.execute(statement)
            rows = [dict(row) for row in result.mappings().all()]

        rows = [self._apply_decoders(row, decoders) for row in rows]
        return [self._apply_key_case(row) for row in rows]

    async def fetch_one(self, query: Query | Any) -> dict[str, Any] | None:
        if isinstance(query, Query):
            statement = query.statement
            decoders = query.decoders
        else:
            statement = query
            decoders = {}

        async with self._engine.connect() as connection:
            result = await connection.execute(statement)
            row = result.mappings().first()

        if row is None:
            return None
        return self._apply_key_case(self._apply_decoders(dict(row), decoders))

    async def fetch_scalar(self, query: Query | Any) -> Any:
        if isinstance(query, Query):
            statement = query.statement
            decoder = query.selections[0].decoder if query.selections else None
        else:
            statement = query
            decoder = None

        async with self._engine.connect() as connection:
            result = await connection.execute(statement)
            value = result.scalar()

        if decoder is not None and value is not None:
            return decoder(value)
        return value

    async def count(self, query: Query | Any) -> int:
        if isinstance(query, Query):
            statement = query.count_statement()
        else:
            statement = select(func.count()).select_from(query.subquery())

        async with self._engine.connect() as connection:
            result = await connection.execute(statement)
            return int(result.scalar_one() or 0)

    async def execute(self, statement: Any, parameters: dict[str, Any] | None = None):
        async with self._engine.begin() as connection:
            return await connection.execute(statement, parameters or {})

    async def aclose(self) -> None:
        if self._owns_engine:
            await self._engine.dispose()

    async def __aenter__(self) -> SecurityVisionDB:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.aclose()
