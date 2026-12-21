from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import BigInteger, Column, MetaData, Table, Text
from sqlalchemy.types import TypeEngine


@dataclass(frozen=True)
class ReferenceColumnSpec:
    """Description of a typed column in a reference table."""

    sql_name: str
    sql_type: TypeEngine[Any] | type[TypeEngine[Any]] | None = None


@dataclass
class Reference:
    """Description of a SecurityVision reference table.

    ``columns`` maps Python-friendly keys to SQL column names (plain ``str``,
    ``(sql_name, sql_type)`` tuples) or to :class:`ReferenceColumnSpec`
    instances. The reference id column is exposed with the key ``"id"`` and
    defaults to SQL column ``"Id"``.
    """

    schema: str
    table: str
    columns: dict[str, str | tuple[str, Any] | ReferenceColumnSpec] = field(default_factory=dict)
    id_column: str = "Id"
    label: str | None = None
    _table: Table = field(init=False, repr=False, compare=False)
    _label_key: str = field(init=False, repr=False, compare=False)
    _column_specs: dict[str, ReferenceColumnSpec] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if "id" in self.columns:
            raise ValueError("Reference.columns must not contain reserved key 'id'")

        normalized: dict[str, ReferenceColumnSpec] = {}
        for key, value in self.columns.items():
            normalized[key] = _normalize_column_spec(value)
        self._column_specs = normalized

        metadata = MetaData()
        table_columns: list[Column[Any]] = [
            Column(self.id_column, BigInteger, primary_key=True, key="id"),
        ]
        for key, spec in self._column_specs.items():
            sql_type = spec.sql_type if spec.sql_type is not None else Text()
            table_columns.append(Column(spec.sql_name, sql_type, key=key))
        self._table = Table(self.table, metadata, *table_columns, schema=self.schema)

        if self.label is None:
            self.label = next(iter(self.columns), "id")
        self._label_key = self.resolve_column_key(self.label)

    @property
    def table_obj(self) -> Table:
        return self._table

    @property
    def label_key(self) -> str:
        return self._label_key

    def column_keys(self) -> tuple[str, ...]:
        return ("id", *self.columns.keys())

    def has_column(self, name: str) -> bool:
        if name == "id" or name == self.id_column or name in self._column_specs:
            return True
        return any(spec.sql_name == name for spec in self._column_specs.values())

    def resolve_column_key(self, name: str) -> str:
        if name in ("id", self.id_column):
            return "id"
        if name in self._column_specs:
            return name
        for key, spec in self._column_specs.items():
            if spec.sql_name == name:
                return key
        raise KeyError(f"Reference {self.schema}.{self.table} has no column {name!r}")

    def column(self, name: str) -> Column[Any]:
        return self._table.c[self.resolve_column_key(name)]


def _normalize_column_spec(value: str | tuple[str, Any] | ReferenceColumnSpec) -> ReferenceColumnSpec:
    if isinstance(value, str):
        return ReferenceColumnSpec(value)
    if isinstance(value, ReferenceColumnSpec):
        return value
    if isinstance(value, tuple):
        if len(value) == 1:
            sql_name, sql_type = value[0], None
        elif len(value) == 2:
            sql_name, sql_type = value
        else:
            raise ValueError("Reference column tuple must be (sql_name,) or (sql_name, sql_type)")
        if not isinstance(sql_name, str):
            raise TypeError(f"Reference column SQL name must be a string, got {type(sql_name).__name__}")
        return ReferenceColumnSpec(sql_name, sql_type)
    raise TypeError(
        "Reference column must be a string, a (sql_name, sql_type) tuple, "
        f"or ReferenceColumnSpec, got {type(value).__name__}"
    )
