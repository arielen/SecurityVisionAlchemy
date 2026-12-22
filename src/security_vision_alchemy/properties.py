from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar

from sqlalchemy import func, literal, literal_column, select
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.sql.elements import ColumnElement

from .conditions import Operation, PropertyCondition, ReferenceColumnCondition
from .exceptions import QueryError
from .references import Reference
from .tables import property_table_spec
from .utils import normalize_datetime


@dataclass(frozen=True)
class Selected:
    """A property/column wrapped with an output label."""

    source: Any
    label: str | None = None
    decoder_override: Any = None

    def output_label(self, *, upper_names: bool = False) -> str:
        if self.label is not None:
            return self.label
        label = self.source.default_output_name
        return label.upper() if upper_names else label

    @property
    def final_label(self) -> str:
        return self.output_label()

    @property
    def decoder(self):
        if self.decoder_override is not None:
            return self.decoder_override
        return getattr(self.source, "decoder", None)

    def to_clause(self, ctx: Any, *, upper_names: bool = False) -> ColumnElement[Any]:
        return self.source.value_expression(ctx).label(self.output_label(upper_names=upper_names))

    def asc(self) -> OrderTerm:
        return OrderTerm(self.source, descending=False)

    def desc(self) -> OrderTerm:
        return OrderTerm(self.source, descending=True)

    def __repr__(self) -> str:
        return f"Selected({self.source!r}, label={self.final_label!r})"


@dataclass(frozen=True)
class OrderTerm:
    """Ordering term for a property or reference column."""

    source: Any
    descending: bool = False

    def to_clause(self, ctx: Any) -> ColumnElement[Any]:
        expression = self.source.value_expression(ctx)
        return expression.desc() if self.descending else expression.asc()


class _ConditionOperators:
    __hash__ = object.__hash__

    def _condition(self, operation: Operation, value: Any = None):
        raise NotImplementedError

    def label(self, name: str, *, decoder: Any = None) -> Selected:
        return Selected(self, name, decoder_override=decoder)

    def asc(self) -> OrderTerm:
        return OrderTerm(self, descending=False)

    def desc(self) -> OrderTerm:
        return OrderTerm(self, descending=True)

    def __eq__(self, other: object):
        return self._condition(Operation.EQUAL, other)

    def __ne__(self, other: object):
        return self._condition(Operation.NOT_EQUAL, other)

    def __gt__(self, other: object):
        return self._condition(Operation.GREATER, other)

    def __ge__(self, other: object):
        return self._condition(Operation.GREATER_OR_EQUAL, other)

    def __lt__(self, other: object):
        return self._condition(Operation.LESS, other)

    def __le__(self, other: object):
        return self._condition(Operation.LESS_OR_EQUAL, other)

    def in_(self, value: Any, *extra_values: Any):
        if extra_values:
            return self._condition(Operation.IN, (value, *extra_values))
        return self._condition(Operation.IN, value)

    def not_in(self, value: Any, *extra_values: Any):
        if extra_values:
            return self._condition(Operation.NOT_IN, (value, *extra_values))
        return self._condition(Operation.NOT_IN, value)

    def like(self, value: str):
        return self._condition(Operation.LIKE, value)

    def not_like(self, value: str):
        return self._condition(Operation.NOT_LIKE, value)

    def is_null(self):
        return self._condition(Operation.IS_NULL)

    def is_not_null(self):
        return self._condition(Operation.IS_NOT_NULL)

    def has_value(self):
        return self._condition(Operation.HAS_VALUE)

    def has_no_value(self):
        return self._condition(Operation.HAS_NO_VALUE)


class Property(_ConditionOperators):
    """Base declarative SecurityVision property descriptor."""

    jtype: ClassVar[str] = ""

    def __init__(
        self,
        id: int,
        *,
        many: bool = False,
        aggregate: str | None = None,
        decoder: Any = None,
    ) -> None:
        if not isinstance(id, int) or id <= 0:
            raise ValueError(f"Property id must be a positive integer, got {id!r}")
        if aggregate is None:
            aggregate = "array" if many else "first"
        if aggregate not in ("first", "array"):
            raise ValueError("aggregate must be 'first' or 'array'")
        if aggregate == "array" and not many:
            raise ValueError("aggregate='array' requires many=True")

        self.id = id
        self.many = many
        self.aggregate = aggregate
        self.decoder = decoder
        self.owner: type | None = None
        self.attribute_name: str | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        self.owner = owner
        self.attribute_name = name

    @property
    def output_name(self) -> str:
        return self.attribute_name or f"property_{self.id}"

    @property
    def default_output_name(self) -> str:
        return self.output_name

    @property
    def table_spec(self):
        return property_table_spec(self.jtype)

    def prepare_value(self, value: Any) -> Any:
        # propertyId=4 is always the creation date of the revision.
        if self.id == 4:
            return normalize_datetime(value)
        return value

    def _condition(self, operation: Operation, value: Any = None) -> PropertyCondition:
        return PropertyCondition(self, operation, value)

    def value_expression(self, ctx: Any) -> ColumnElement[Any]:
        if self.id == 1:
            return ctx.entity.c.Id
        if self.id == 2:
            return ctx.entity.c.TypeId
        if self.id == 4:
            return ctx.revision.c.CreateDate

        spec = self.table_spec
        link = spec.table.alias(spec.alias)
        where_clauses = [
            link.c.EntityId == ctx.entity.c.Id,
            link.c.PropertyId == literal_column(str(int(self.id))),
        ]

        if self.many and self.aggregate == "array":
            aggregate_expression = func.array_agg(link.c.Value, type_=ARRAY(link.c.Value.type))
            subquery = (
                select(aggregate_expression)
                .select_from(link)
                .where(*where_clauses)
                .correlate(ctx.entity)
            )
        else:
            subquery = (
                select(link.c.Value)
                .select_from(link)
                .where(*where_clauses)
                .correlate(ctx.entity)
                .limit(1)
            )
        return subquery.scalar_subquery()

    def __repr__(self) -> str:
        return f"{type(self).__name__}(id={self.id}, name={self.output_name!r})"


class StringProperty(Property):
    jtype = "String"


class DateTimeProperty(Property):
    jtype = "DateTimeOffset"

    def prepare_value(self, value: Any) -> Any:
        return normalize_datetime(value)


DateTimeOffsetProperty = DateTimeProperty


class IntProperty(Property):
    jtype = "Int"


class LongProperty(Property):
    jtype = "Long"


class DoubleProperty(Property):
    jtype = "Double"


class BoolProperty(Property):
    jtype = "Bool"


class FileProperty(Property):
    jtype = "File"


class IPAddressProperty(Property):
    jtype = "IPAddress"


class PasswordProperty(Property):
    jtype = "Password"


class TimeSpanProperty(Property):
    jtype = "TimeSpan"


class TableRowProperty(Property):
    jtype = "TableRow"


class EntityLinkProperty(Property):
    """Property referencing another entity via EntityToEntityLinkPropertyLinks."""

    jtype = "EntityLink"


class SystemProperty(Property):
    """Property mapped directly to an Entities/EntityRevisions column.

    Supported ids:
        1 -> e."Id"
        2 -> e."TypeId"
        4 -> er."CreateDate" (RevisionOfCreationId)
    """

    jtype = "System"

    def __init__(self, id: int, **kwargs: Any) -> None:
        if id not in (1, 2, 4):
            raise ValueError("SystemProperty id must be one of: 1, 2, 4")
        super().__init__(id, **kwargs)


def _reference_column_expression(prop: ReferenceProperty, column_key: str, ctx: Any) -> ColumnElement[Any]:
    reference = prop.reference
    if reference is None:
        raise QueryError(f"Property {prop.output_name!r} does not define a reference table")

    spec = prop.table_spec
    link = spec.table.alias(spec.alias)
    ref_alias = reference.table_obj.alias("ref")
    join_clause = link.join(ref_alias, ref_alias.c["id"] == link.c.Value)
    target = ref_alias.c[column_key]

    subquery = (
        select(target)
        .select_from(join_clause)
        .where(
            link.c.EntityId == ctx.entity.c.Id,
            link.c.PropertyId == literal_column(str(int(prop.id))),
        )
        .correlate(ctx.entity)
        .limit(1)
    )
    return subquery.scalar_subquery()


class ReferenceLabel:
    """Selection source that resolves the display/label column of a reference."""

    __hash__ = object.__hash__

    def __init__(self, prop: ReferenceProperty) -> None:
        self.property = prop

    @property
    def default_output_name(self) -> str:
        return f"{self.property.output_name}_label"

    @property
    def decoder(self):
        return None

    def label(self, name: str, *, decoder: Any = None) -> Selected:
        return Selected(self, name, decoder_override=decoder)

    def value_expression(self, ctx: Any) -> ColumnElement[Any]:
        reference = self.property.reference
        if reference is None:
            raise QueryError(f"Property {self.property.output_name!r} does not define a reference table")
        return _reference_column_expression(self.property, reference.label_key, ctx)


class ReferenceJson:
    """Selection source that returns selected reference columns as JSONB."""

    __hash__ = object.__hash__

    def __init__(self, prop: ReferenceProperty, columns: tuple[str, ...]) -> None:
        self.property = prop
        self.columns = columns

    @property
    def default_output_name(self) -> str:
        return f"{self.property.output_name}_json"

    @property
    def decoder(self):
        return None

    def label(self, name: str, *, decoder: Any = None) -> Selected:
        return Selected(self, name, decoder_override=decoder)

    def value_expression(self, ctx: Any) -> ColumnElement[Any]:
        prop = self.property
        reference = prop.reference
        if reference is None:
            raise QueryError(f"Property {prop.output_name!r} does not define a reference table")

        spec = prop.table_spec
        link = spec.table.alias(spec.alias)
        ref_alias = reference.table_obj.alias("ref")
        join_clause = link.join(ref_alias, ref_alias.c["id"] == link.c.Value)

        args: list[Any] = []
        for key in self.columns:
            args.append(literal(key))
            args.append(ref_alias.c[key])

        json_expression = func.jsonb_build_object(*args, type_=JSONB)
        subquery = (
            select(json_expression)
            .select_from(join_clause)
            .where(
                link.c.EntityId == ctx.entity.c.Id,
                link.c.PropertyId == literal_column(str(int(prop.id))),
            )
            .correlate(ctx.entity)
            .limit(1)
        )
        return subquery.scalar_subquery()


class ReferenceColumn(_ConditionOperators):
    """A column of a reference table available from a ReferenceProperty."""

    def __init__(self, prop: ReferenceProperty, column_key: str) -> None:
        self.property = prop
        self.column_key = column_key

    @property
    def default_output_name(self) -> str:
        return f"{self.property.output_name}_{self.column_key}"

    @property
    def decoder(self):
        return None

    def _condition(self, operation: Operation, value: Any = None) -> ReferenceColumnCondition:
        return ReferenceColumnCondition(self.property, self.column_key, operation, value)

    def value_expression(self, ctx: Any) -> ColumnElement[Any]:
        return _reference_column_expression(self.property, self.column_key, ctx)

    def __repr__(self) -> str:
        return f"ReferenceColumn({self.property!r}, {self.column_key!r})"


class ReferenceProperty(Property):
    jtype = "ReferenceRowLink"

    def __init__(
        self,
        id: int,
        *,
        reference: Reference | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(id, **kwargs)
        self.reference = reference

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        reference: Reference | None = self.__dict__.get("reference")
        if reference is not None and reference.has_column(name):
            return self.column(name)
        raise AttributeError(f"{type(self).__name__!s} has no attribute {name!r}")

    def column(self, name: str) -> ReferenceColumn:
        reference = self.reference
        if reference is None:
            raise QueryError(f"Property {self.output_name!r} does not define a reference table")
        return ReferenceColumn(self, reference.resolve_column_key(name))

    def as_label(self, alias: str | None = None) -> Selected | ReferenceLabel:
        source = ReferenceLabel(self)
        if alias is None:
            return source
        return source.label(alias)

    def as_json(
        self,
        alias: str | None = None,
        *,
        columns: tuple[str, ...] | list[str] | None = None,
    ) -> Selected | ReferenceJson:
        reference = self.reference
        if reference is None:
            raise QueryError(f"Property {self.output_name!r} does not define a reference table")

        if columns is None:
            column_keys = reference.column_keys()
        else:
            resolved: list[str] = []
            for column in columns:
                key = reference.resolve_column_key(column)
                if key not in resolved:
                    resolved.append(key)
            if not resolved:
                raise QueryError("ReferenceProperty.as_json() requires at least one column")
            column_keys = tuple(resolved)

        source = ReferenceJson(self, tuple(column_keys))
        if alias is None:
            return source
        return source.label(alias)
