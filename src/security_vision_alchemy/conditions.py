from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum
from typing import Any

from sqlalchemy import and_, literal_column, not_, or_, select
from sqlalchemy.sql.elements import ColumnElement

from .exceptions import QueryError
from .tables import SYSTEM_COLUMNS, property_table_spec


class Operation(StrEnum):
    EQUAL = "Equal"
    NOT_EQUAL = "NotEqual"
    IN = "In"
    NOT_IN = "NotIn"
    GREATER = "Greater"
    GREATER_OR_EQUAL = "GreaterOrEqual"
    LESS = "Less"
    LESS_OR_EQUAL = "LessOrEqual"
    LIKE = "Like"
    NOT_LIKE = "NotLike"
    IS_NULL = "IsNull"
    IS_NOT_NULL = "IsNotNull"
    HAS_VALUE = "HasValue"
    HAS_NO_VALUE = "HasNoValue"


NEGATIVE_OPERATIONS = frozenset(
    {
        Operation.NOT_EQUAL,
        Operation.NOT_IN,
        Operation.NOT_LIKE,
        Operation.IS_NULL,
        Operation.HAS_NO_VALUE,
    }
)

POSITIVE_FOR_NEGATIVE: dict[Operation, Operation] = {
    Operation.NOT_EQUAL: Operation.EQUAL,
    Operation.NOT_IN: Operation.IN,
    Operation.NOT_LIKE: Operation.LIKE,
    Operation.IS_NULL: Operation.IS_NULL,
    Operation.HAS_NO_VALUE: Operation.HAS_VALUE,
}

_LIST_OPERATIONS = frozenset({Operation.IN, Operation.NOT_IN})
_IGNORED_VALUE_OPERATIONS = frozenset(
    {
        Operation.IS_NULL,
        Operation.IS_NOT_NULL,
        Operation.HAS_VALUE,
        Operation.HAS_NO_VALUE,
    }
)


def _prepare_value(prop: Any, operation: Operation, value: Any) -> Any:
    if operation in _IGNORED_VALUE_OPERATIONS:
        return None
    if operation in _LIST_OPERATIONS:
        if value is None or isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
            items = [value]
        else:
            items = list(value)
        return [prop.prepare_value(item) for item in items]
    return prop.prepare_value(value)


def _comparison(column: ColumnElement[Any], prop: Any, operation: Operation, value: Any) -> ColumnElement[bool]:
    prepared = _prepare_value(prop, operation, value)

    if operation is Operation.EQUAL:
        return column == prepared
    if operation is Operation.NOT_EQUAL:
        return column != prepared
    if operation is Operation.IN:
        return column.in_(prepared)
    if operation is Operation.NOT_IN:
        return column.not_in(prepared)
    if operation is Operation.GREATER:
        return column > prepared
    if operation is Operation.GREATER_OR_EQUAL:
        return column >= prepared
    if operation is Operation.LESS:
        return column < prepared
    if operation is Operation.LESS_OR_EQUAL:
        return column <= prepared
    if operation is Operation.LIKE:
        if not isinstance(prepared, str):
            raise QueryError("Operator Like expects a string value")
        return column.like(f"%{prepared}%")
    if operation is Operation.NOT_LIKE:
        if not isinstance(prepared, str):
            raise QueryError("Operator NotLike expects a string value")
        return column.not_like(f"%{prepared}%")
    if operation is Operation.IS_NULL:
        return column.is_(None)
    if operation is Operation.IS_NOT_NULL:
        return column.is_not(None)
    if operation is Operation.HAS_VALUE:
        return column.is_not(None)
    if operation is Operation.HAS_NO_VALUE:
        return column.is_(None)
    raise QueryError(f"Unsupported operation: {operation!r}")


def _system_column(ctx: Any, property_id: int) -> ColumnElement[Any]:
    if property_id == 1:
        return ctx.entity.c.Id
    if property_id == 2:
        return ctx.entity.c.TypeId
    if property_id == 4:
        return ctx.revision.c.CreateDate
    raise QueryError(f"Unsupported system property id: {property_id}")


class Condition:
    def __and__(self, other: object) -> Condition:
        if not isinstance(other, Condition):
            return NotImplemented
        return LogicalCondition("AND", (self, other))

    def __or__(self, other: object) -> Condition:
        if not isinstance(other, Condition):
            return NotImplemented
        return LogicalCondition("OR", (self, other))

    def __invert__(self) -> Condition:
        return NotCondition(self)

    def to_clause(self, ctx: Any) -> ColumnElement[bool]:
        raise NotImplementedError


class LogicalCondition(Condition):
    def __init__(self, operator: str, conditions: tuple[Condition, ...]) -> None:
        if operator not in ("AND", "OR"):
            raise QueryError(f"Unsupported logical operator: {operator!r}")
        self.operator = operator
        self.conditions = conditions

    def to_clause(self, ctx: Any) -> ColumnElement[bool]:
        clauses = [condition.to_clause(ctx) for condition in self.conditions]
        if self.operator == "AND":
            return and_(*clauses)
        return or_(*clauses)

    def __repr__(self) -> str:
        return f"LogicalCondition({self.operator!r}, {self.conditions!r})"


class NotCondition(Condition):
    def __init__(self, condition: Condition) -> None:
        self.condition = condition

    def to_clause(self, ctx: Any) -> ColumnElement[bool]:
        return not_(self.condition.to_clause(ctx))

    def __repr__(self) -> str:
        return f"NotCondition({self.condition!r})"


class PropertyCondition(Condition):
    def __init__(self, prop: Any, operation: Operation, value: Any = None) -> None:
        self.property = prop
        self.operation = operation
        self.value = value

    def to_clause(self, ctx: Any) -> ColumnElement[bool]:
        prop = self.property
        if prop.id in SYSTEM_COLUMNS:
            column = _system_column(ctx, prop.id)
            return _comparison(column, prop, self.operation, self.value)

        spec = property_table_spec(prop.jtype)
        link = spec.table.alias(spec.alias)

        inside_operation = (
            POSITIVE_FOR_NEGATIVE[self.operation] if self.operation in NEGATIVE_OPERATIONS else self.operation
        )
        value_predicate = _comparison(link.c.Value, prop, inside_operation, self.value)

        subquery = (
            select(literal_column("1"))
            .select_from(link)
            .where(
                link.c.EntityId == ctx.entity.c.Id,
                link.c.PropertyId == literal_column(str(int(prop.id))),
                value_predicate,
            )
            .correlate(ctx.entity)
        )
        clause = subquery.exists()
        if self.operation in NEGATIVE_OPERATIONS:
            return not_(clause)
        return clause

    def __repr__(self) -> str:
        return f"PropertyCondition({self.property!r}, {self.operation.value!r}, {self.value!r})"


class ExpressionCondition(Condition):
    def __init__(self, expression: Any, operation: Operation, value: Any = None) -> None:
        self.expression = expression
        self.operation = operation
        self.value = value

    def to_clause(self, ctx: Any) -> ColumnElement[bool]:
        expression = self.expression
        if not hasattr(expression, "value_expression"):
            raise QueryError(f"Unsupported expression condition target: {expression!r}")
        column = expression.value_expression(ctx)
        return _comparison(column, expression, self.operation, self.value)

    def __repr__(self) -> str:
        return (
            f"ExpressionCondition({self.expression!r}, "
            f"{self.operation.value!r}, {self.value!r})"
        )


class ReferenceColumnCondition(Condition):
    def __init__(self, prop: Any, column_key: str, operation: Operation, value: Any = None) -> None:
        self.property = prop
        self.column_key = column_key
        self.operation = operation
        self.value = value

    def to_clause(self, ctx: Any) -> ColumnElement[bool]:
        prop = self.property
        reference = prop.reference
        if reference is None:
            raise QueryError(f"Property {prop.output_name!r} does not define a reference table")

        spec = property_table_spec(prop.jtype)
        link = spec.table.alias(spec.alias)
        ref_alias = reference.table_obj.alias("ref")
        join_clause = link.join(ref_alias, ref_alias.c["id"] == link.c.Value)
        target = ref_alias.c[self.column_key]

        inside_operation = (
            POSITIVE_FOR_NEGATIVE[self.operation] if self.operation in NEGATIVE_OPERATIONS else self.operation
        )
        value_predicate = _comparison(target, prop, inside_operation, self.value)

        subquery = (
            select(literal_column("1"))
            .select_from(join_clause)
            .where(
                link.c.EntityId == ctx.entity.c.Id,
                link.c.PropertyId == literal_column(str(int(prop.id))),
                value_predicate,
            )
            .correlate(ctx.entity)
        )
        clause = subquery.exists()
        if self.operation in NEGATIVE_OPERATIONS:
            return not_(clause)
        return clause

    def __repr__(self) -> str:
        return (
            f"ReferenceColumnCondition({self.property!r}, {self.column_key!r}, "
            f"{self.operation.value!r}, {self.value!r})"
        )
