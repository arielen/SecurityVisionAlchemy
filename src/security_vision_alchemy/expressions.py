from __future__ import annotations

from typing import Any

from sqlalchemy import func, literal
from sqlalchemy.sql.elements import ColumnElement

from .conditions import Condition, ExpressionCondition, Operation
from .exceptions import QueryError


def _source_name(value: Any) -> str:
    for attribute in ("default_output_name", "output_name", "name"):
        name = getattr(value, attribute, None)
        if isinstance(name, str) and name:
            return name
    return "expr"


def _prepare_argument(argument: Any) -> Any:
    if hasattr(argument, "value_expression") or isinstance(argument, ColumnElement):
        return argument
    return literal(argument)


def _render_argument(argument: Any, ctx: Any) -> Any:
    if hasattr(argument, "value_expression"):
        return argument.value_expression(ctx)
    if isinstance(argument, ColumnElement):
        return argument
    return literal(argument)


class _Expression:
    __hash__ = object.__hash__

    def __init__(self, *, label: str | None = None, decoder: Any = None) -> None:
        self._label = label
        self.decoder = decoder

    @property
    def output_name(self) -> str:
        return self.default_output_name

    @property
    def default_output_name(self) -> str:
        raise NotImplementedError

    def label(self, name: str, *, decoder: Any = None):
        from .properties import Selected

        return Selected(self, name, decoder_override=decoder)

    def prepare_value(self, value: Any) -> Any:
        return value

    def _condition(self, operation: Operation, value: Any = None) -> ExpressionCondition:
        return ExpressionCondition(self, operation, value)

    def __eq__(self, other: object) -> ExpressionCondition:  # type: ignore[override]
        return self._condition(Operation.EQUAL, other)

    def __ne__(self, other: object) -> ExpressionCondition:  # type: ignore[override]
        return self._condition(Operation.NOT_EQUAL, other)

    def __gt__(self, other: object) -> ExpressionCondition:
        return self._condition(Operation.GREATER, other)

    def __ge__(self, other: object) -> ExpressionCondition:
        return self._condition(Operation.GREATER_OR_EQUAL, other)

    def __lt__(self, other: object) -> ExpressionCondition:
        return self._condition(Operation.LESS, other)

    def __le__(self, other: object) -> ExpressionCondition:
        return self._condition(Operation.LESS_OR_EQUAL, other)

    def in_(self, value: Any, *extra_values: Any) -> ExpressionCondition:
        if extra_values:
            return self._condition(Operation.IN, (value, *extra_values))
        return self._condition(Operation.IN, value)

    def not_in(self, value: Any, *extra_values: Any) -> ExpressionCondition:
        if extra_values:
            return self._condition(Operation.NOT_IN, (value, *extra_values))
        return self._condition(Operation.NOT_IN, value)

    def like(self, value: str) -> ExpressionCondition:
        return self._condition(Operation.LIKE, value)

    def not_like(self, value: str) -> ExpressionCondition:
        return self._condition(Operation.NOT_LIKE, value)

    def is_null(self) -> ExpressionCondition:
        return self._condition(Operation.IS_NULL)

    def is_not_null(self) -> ExpressionCondition:
        return self._condition(Operation.IS_NOT_NULL)

    def has_value(self) -> ExpressionCondition:
        return self._condition(Operation.HAS_VALUE)

    def has_no_value(self) -> ExpressionCondition:
        return self._condition(Operation.HAS_NO_VALUE)

    def asc(self):
        from .properties import OrderTerm

        return OrderTerm(self, descending=False)

    def desc(self):
        from .properties import OrderTerm

        return OrderTerm(self, descending=True)

    def value_expression(self, ctx: Any) -> ColumnElement[Any]:
        raise NotImplementedError


class FunctionExpression(_Expression):
    """Arbitrary SQL function call usable in SELECT, GROUP BY and ORDER BY."""

    def __init__(
        self,
        func_name: str,
        *args: Any,
        label: str | None = None,
        decoder: Any = None,
    ) -> None:
        if not isinstance(func_name, str) or not func_name:
            raise ValueError("SQL function name must be a non-empty string")
        super().__init__(label=label, decoder=decoder)
        self.func_name = func_name
        self.args = tuple(_prepare_argument(argument) for argument in args)

    @property
    def default_output_name(self) -> str:
        return self._label or self.func_name

    def value_expression(self, ctx: Any) -> ColumnElement[Any]:
        function = getattr(func, self.func_name)
        rendered_args = [_render_argument(argument, ctx) for argument in self.args]
        return function(*rendered_args)

    def __repr__(self) -> str:
        return f"FunctionExpression({self.func_name!r}, args={self.args!r}, label={self._label!r})"


SqlExpr = FunctionExpression


class AggregateExpression(_Expression):
    """SQL aggregate function with optional DISTINCT and FILTER (WHERE ...)."""

    def __init__(
        self,
        func_name: str,
        argument: Any = None,
        *,
        distinct: bool = False,
        condition: Condition | None = None,
        label: str | None = None,
        decoder: Any = None,
    ) -> None:
        if not isinstance(func_name, str) or not func_name:
            raise ValueError("SQL aggregate name must be a non-empty string")
        if distinct and argument is None:
            raise ValueError(f"{func_name}(distinct=True) requires an argument")
        if condition is not None and not isinstance(condition, Condition):
            raise QueryError(f"Aggregate filter expects a Condition, got {condition!r}")
        super().__init__(label=label, decoder=decoder)
        self.func_name = func_name
        self.argument = _prepare_argument(argument) if argument is not None else None
        self._distinct = distinct
        self.condition = condition

    @property
    def default_output_name(self) -> str:
        if self._label:
            return self._label
        if self.argument is None:
            return self.func_name
        return f"{self.func_name}_{_source_name(self.argument)}"

    def _replace(self, **changes: Any) -> AggregateExpression:
        new = object.__new__(type(self))
        new.__dict__.update(self.__dict__)
        new.__dict__.update(changes)
        return new

    def filter(self, condition: Condition) -> AggregateExpression:
        if not isinstance(condition, Condition):
            raise QueryError(f"Aggregate filter expects a Condition, got {condition!r}")
        combined = condition if self.condition is None else self.condition & condition
        return self._replace(condition=combined)

    def distinct(self, distinct: bool = True) -> AggregateExpression:
        if distinct and self.argument is None:
            raise ValueError(f"{self.func_name}(distinct=True) requires an argument")
        return self._replace(_distinct=distinct)

    def value_expression(self, ctx: Any) -> ColumnElement[Any]:
        rendered_args: list[Any] = []
        if self.argument is not None:
            rendered = _render_argument(self.argument, ctx)
            if self._distinct:
                rendered = rendered.distinct()
            rendered_args.append(rendered)
        elif self._distinct:
            raise QueryError(f"{self.func_name}(distinct=True) requires an argument")

        aggregate = getattr(func, self.func_name)(*rendered_args)
        if self.condition is not None:
            aggregate = aggregate.filter(self.condition.to_clause(ctx))
        return aggregate

    def __repr__(self) -> str:
        return (
            f"AggregateExpression({self.func_name!r}, argument={self.argument!r}, "
            f"distinct={self._distinct!r}, condition={self.condition!r}, label={self._label!r})"
        )


def func_expr(
    func_name: str,
    *args: Any,
    label: str | None = None,
    decoder: Any = None,
) -> FunctionExpression:
    """Build an arbitrary SQL function expression."""

    return FunctionExpression(func_name, *args, label=label, decoder=decoder)


def _make_aggregate(
    func_name: str,
    argument: Any = None,
    *,
    distinct: bool = False,
    filter: Condition | None = None,
    label: str | None = None,
    decoder: Any = None,
) -> AggregateExpression:
    return AggregateExpression(
        func_name,
        argument,
        distinct=distinct,
        condition=filter,
        label=label,
        decoder=decoder,
    )


def count(
    argument: Any = None,
    *,
    distinct: bool = False,
    filter: Condition | None = None,
    label: str | None = None,
    decoder: Any = None,
) -> AggregateExpression:
    return _make_aggregate("count", argument, distinct=distinct, filter=filter, label=label, decoder=decoder)


def sum(
    argument: Any,
    *,
    distinct: bool = False,
    filter: Condition | None = None,
    label: str | None = None,
    decoder: Any = None,
) -> AggregateExpression:
    return _make_aggregate("sum", argument, distinct=distinct, filter=filter, label=label, decoder=decoder)


def min(
    argument: Any,
    *,
    distinct: bool = False,
    filter: Condition | None = None,
    label: str | None = None,
    decoder: Any = None,
) -> AggregateExpression:
    return _make_aggregate("min", argument, distinct=distinct, filter=filter, label=label, decoder=decoder)


def max(
    argument: Any,
    *,
    distinct: bool = False,
    filter: Condition | None = None,
    label: str | None = None,
    decoder: Any = None,
) -> AggregateExpression:
    return _make_aggregate("max", argument, distinct=distinct, filter=filter, label=label, decoder=decoder)


def avg(
    argument: Any,
    *,
    distinct: bool = False,
    filter: Condition | None = None,
    label: str | None = None,
    decoder: Any = None,
) -> AggregateExpression:
    return _make_aggregate("avg", argument, distinct=distinct, filter=filter, label=label, decoder=decoder)
