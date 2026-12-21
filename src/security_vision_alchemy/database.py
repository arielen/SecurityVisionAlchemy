from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from .exceptions import ConfigurationError
from .query import Query


class SecurityVisionDB:
    """Thin async execution wrapper around a SQLAlchemy AsyncEngine."""

    def __init__(
        self,
        engine: AsyncEngine | None = None,
        dsn: str | None = None,
        **engine_kwargs: Any,
    ) -> None:
        if engine is not None and dsn is not None:
            raise ConfigurationError("Pass either engine or dsn, not both")
        if engine is None and dsn is None:
            raise ConfigurationError("Either engine or dsn must be provided")

        if engine is not None:
            self._engine = engine
            self._owns_engine = False
        else:
            engine_kwargs.setdefault("pool_pre_ping", True)
            self._engine = create_async_engine(dsn, **engine_kwargs)
            self._owns_engine = True

    @classmethod
    def from_dsn(cls, dsn: str, **engine_kwargs: Any) -> SecurityVisionDB:
        return cls(dsn=dsn, **engine_kwargs)

    @property
    def engine(self) -> AsyncEngine:
        return self._engine

    @staticmethod
    def _apply_decoders(row: dict[str, Any], decoders: dict[str, Any]) -> dict[str, Any]:
        for label, decoder in decoders.items():
            if label in row and row[label] is not None:
                row[label] = decoder(row[label])
        return row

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

        return [self._apply_decoders(row, decoders) for row in rows]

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
        return self._apply_decoders(dict(row), decoders)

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
