from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, literal_column, select
from sqlalchemy.dialects import postgresql

from .conditions import Condition
from .exceptions import QueryError
from .properties import OrderTerm, Property, ReferenceColumn, ReferenceLabel, Selected
from .tables import ENTITIES, ENTITY_REVISIONS

_PLAIN_IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]*$")


def _group_alias(label: str):
    if _PLAIN_IDENTIFIER.match(label):
        return literal_column(label)
    escaped = label.replace('"', '""')
    return literal_column(f'"{escaped}"')


@dataclass(frozen=True)
class QueryContext:
    entity: Any
    revision: Any


@dataclass(frozen=True)
class CompiledSQL:
    sql: str
    params: dict[str, Any]


class Query:
    """SQLAlchemy Core query builder bound to an Entity model."""

    def __init__(
        self,
        entity_cls: type,
        selections: tuple[Any, ...] = (),
        conditions: tuple[Condition, ...] = (),
        order_terms: tuple[OrderTerm, ...] = (),
        limit: int | None = None,
        offset: int | None = None,
        upper_names: bool = False,
        group_terms: tuple[Any, ...] = (),
        having_conditions: tuple[Condition, ...] = (),
    ) -> None:
        self.entity_cls = entity_cls
        if selections:
            normalized = tuple(self._normalize_selection(item) for item in selections)
        else:
            normalized = tuple(Selected(prop) for prop in entity_cls.properties())
        if not normalized:
            raise QueryError(f"Entity {entity_cls.__name__} has no properties to select")
        self.selections = normalized
        self.conditions = tuple(conditions)
        self.order_terms = tuple(order_terms)
        self.group_terms = tuple(group_terms)
        self.having_conditions = tuple(having_conditions)
        self._limit = limit
        self._offset = offset
        self._upper_names = upper_names

    @staticmethod
    def _normalize_selection(item: Any) -> Selected:
        if isinstance(item, Selected):
            return item
        if isinstance(item, (Property, ReferenceColumn, ReferenceLabel)):
            return Selected(item)
        if hasattr(item, "value_expression") and hasattr(item, "default_output_name"):
            return Selected(item)
        raise QueryError(f"Unsupported selection item: {item!r}")

    def _replace(self, **changes: Any) -> Query:
        new = object.__new__(Query)
        new.__dict__.update(self.__dict__)
        new.__dict__.update(changes)
        return new

    def _context(self) -> QueryContext:
        return QueryContext(
            entity=ENTITIES.alias("e"),
            revision=ENTITY_REVISIONS.alias("er"),
        )

    def _type_id(self) -> int:
        type_id = getattr(self.entity_cls, "__type_id__", 0)
        if not isinstance(type_id, int) or type_id <= 0:
            raise QueryError(f"Entity {self.entity_cls.__name__} must define a positive __type_id__")
        return type_id

    def _base_from(self, ctx: QueryContext):
        return ctx.entity.join(
            ctx.revision,
            ctx.entity.c.RevisionOfCreationId == ctx.revision.c.Id,
        )

    def _base_conditions(self, ctx: QueryContext) -> list[Any]:
        return [ctx.entity.c.TypeId == literal_column(str(self._type_id()))]

    def _condition_clauses(self, ctx: QueryContext) -> list[Any]:
        clauses: list[Any] = []
        for condition in self.conditions:
            if not isinstance(condition, Condition):
                raise QueryError(f"Unsupported condition: {condition!r}")
            clauses.append(condition.to_clause(ctx))
        return clauses

    def _having_clauses(self, ctx: QueryContext) -> list[Any]:
        clauses: list[Any] = []
        for condition in self.having_conditions:
            if not isinstance(condition, Condition):
                raise QueryError(f"Unsupported having condition: {condition!r}")
            clauses.append(condition.to_clause(ctx))
        return clauses

    def _selection_clauses(self, ctx: QueryContext) -> list[Any]:
        return [
            selection.to_clause(ctx, upper_names=self._upper_names)
            for selection in self.selections
        ]

    def _selection_alias_for_source(self, source: Any) -> str | None:
        for selection in self.selections:
            if selection.source is source:
                return selection.output_label(upper_names=self._upper_names)
        source_default = getattr(source, "default_output_name", None)
        if source_default is not None:
            for selection in self.selections:
                if getattr(selection.source, "default_output_name", None) == source_default:
                    return selection.output_label(upper_names=self._upper_names)
        return None

    def _group_by_clauses(self, ctx: QueryContext) -> list[Any]:
        clauses: list[Any] = []
        for term in self.group_terms:
            source = term.source if isinstance(term, Selected) else term
            if not hasattr(source, "value_expression"):
                raise QueryError(f"Unsupported group_by item: {term!r}")
            if isinstance(source, (Property, ReferenceColumn, ReferenceLabel)):
                alias = self._selection_alias_for_source(source)
                if alias is not None:
                    clauses.append(_group_alias(alias))
                    continue
            clauses.append(source.value_expression(ctx))
        return clauses

    def _output_labels(self) -> list[str]:
        return [selection.output_label(upper_names=self._upper_names) for selection in self.selections]

    def _selected_source_by_label(self, name: str) -> Any | None:
        for selection in self.selections:
            labels = {
                selection.output_label(upper_names=self._upper_names),
                selection.output_label(upper_names=False),
            }
            if name in labels:
                return selection.source
        return None

    def _resolve_named_source(self, name: str) -> Any:
        source = self._selected_source_by_label(name)
        if source is not None:
            return source
        return self.entity_cls.get_property(name)

    def _base_select(self, ctx: QueryContext):
        statement = (
            select(*self._selection_clauses(ctx))
            .select_from(self._base_from(ctx))
            .where(*self._base_conditions(ctx), *self._condition_clauses(ctx))
        )
        if self.group_terms:
            statement = statement.group_by(*self._group_by_clauses(ctx))
        if self.having_conditions:
            statement = statement.having(*self._having_clauses(ctx))
        return statement

    @property
    def decoders(self) -> dict[str, Any]:
        labels = self._output_labels()
        if len(labels) != len(set(labels)):
            duplicates = sorted({label for label in labels if labels.count(label) > 1})
            raise QueryError(f"Duplicate selection labels: {', '.join(duplicates)}")
        return {
            selection.output_label(upper_names=self._upper_names): selection.decoder
            for selection in self.selections
            if selection.decoder is not None
        }

    @property
    def statement(self):
        ctx = self._context()
        _ = self.decoders  # validate unique labels early
        statement = self._base_select(ctx)
        if self.order_terms:
            statement = statement.order_by(*(term.to_clause(ctx) for term in self.order_terms))
        if self._limit is not None:
            statement = statement.limit(self._limit)
        if self._offset is not None:
            statement = statement.offset(self._offset)
        return statement

    def count_statement(self):
        ctx = self._context()
        if self.group_terms or self.having_conditions:
            return select(func.count()).select_from(self._base_select(ctx).subquery())
        return (
            select(func.count())
            .select_from(self._base_from(ctx))
            .where(*self._base_conditions(ctx), *self._condition_clauses(ctx))
        )

    def upper_names(self) -> Query:
        """Return a query with uppercase auto-generated output labels.

        Explicit labels passed via ``.label(...)`` are left unchanged.
        """

        return self._replace(_upper_names=True)

    def preserve_names(self) -> Query:
        """Return a query with the default auto-generated output labels."""

        return self._replace(_upper_names=False)

    def where(self, *conditions: Condition) -> Query:
        return self._replace(conditions=(*self.conditions, *conditions))

    def group_by(self, *terms: Any) -> Query:
        normalized: list[Any] = []
        for term in terms:
            if isinstance(term, str):
                normalized.append(self._resolve_named_source(term))
            elif isinstance(term, Selected):
                normalized.append(term.source)
            elif isinstance(term, (Property, ReferenceColumn, ReferenceLabel)):
                normalized.append(term)
            elif hasattr(term, "value_expression"):
                normalized.append(term)
            else:
                raise QueryError(f"Unsupported group_by item: {term!r}")
        return self._replace(group_terms=(*self.group_terms, *normalized))

    def having(self, *conditions: Condition) -> Query:
        for condition in conditions:
            if not isinstance(condition, Condition):
                raise QueryError(f"Unsupported having condition: {condition!r}")
        return self._replace(having_conditions=(*self.having_conditions, *conditions))

    def order_by(self, *terms: Any) -> Query:
        normalized: list[OrderTerm] = []
        for term in terms:
            if isinstance(term, OrderTerm):
                normalized.append(term)
            elif isinstance(term, str):
                normalized.append(OrderTerm(self._resolve_named_source(term)))
            elif isinstance(term, Selected):
                normalized.append(OrderTerm(term.source))
            elif isinstance(term, (Property, ReferenceColumn, ReferenceLabel)):
                normalized.append(OrderTerm(term))
            elif hasattr(term, "value_expression"):
                normalized.append(OrderTerm(term))
            else:
                raise QueryError(f"Unsupported order_by item: {term!r}")
        return self._replace(order_terms=(*self.order_terms, *normalized))

    def limit(self, value: int) -> Query:
        if not isinstance(value, int) or value < 0:
            raise QueryError("limit must be a non-negative integer")
        return self._replace(_limit=value)

    def offset(self, value: int) -> Query:
        if not isinstance(value, int) or value < 0:
            raise QueryError("offset must be a non-negative integer")
        return self._replace(_offset=value)

    def compile(self, dialect: Any = None, *, literal_binds: bool = False) -> CompiledSQL:
        dialect = dialect or postgresql.dialect()
        compiled = self.statement.compile(
            dialect=dialect,
            compile_kwargs={"literal_binds": literal_binds},
        )
        return CompiledSQL(sql=str(compiled), params=dict(compiled.params))

    def to_sql(self, dialect: Any = None, *, literal_binds: bool = False) -> str:
        return self.compile(dialect=dialect, literal_binds=literal_binds).sql

    def __repr__(self) -> str:
        return f"Query(entity={self.entity_cls.__name__}, selections={self.selections!r})"
