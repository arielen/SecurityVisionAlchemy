from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import BigInteger, Column, MetaData, Table, Text


@dataclass
class Reference:
    """Description of a SecurityVision reference table.

    ``columns`` maps Python-friendly keys to SQL column names. The reference id
    column is exposed with the key ``"id"`` and defaults to SQL column ``"Id"``.
    """

    schema: str
    table: str
    columns: dict[str, str] = field(default_factory=dict)
    id_column: str = "Id"
    label: str | None = None
    _table: Table = field(init=False, repr=False, compare=False)
    _label_key: str = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if "id" in self.columns:
            raise ValueError("Reference.columns must not contain reserved key 'id'")

        metadata = MetaData()
        table_columns: list[Column[Any]] = [
            Column(self.id_column, BigInteger, primary_key=True, key="id"),
        ]
        for key, sql_name in self.columns.items():
            table_columns.append(Column(sql_name, Text(), key=key))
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
        return name == "id" or name == self.id_column or name in self.columns or name in self.columns.values()

    def resolve_column_key(self, name: str) -> str:
        if name in ("id", self.id_column):
            return "id"
        if name in self.columns:
            return name
        for key, sql_name in self.columns.items():
            if sql_name == name:
                return key
        raise KeyError(f"Reference {self.schema}.{self.table} has no column {name!r}")

    def column(self, name: str) -> Column[Any]:
        return self._table.c[self.resolve_column_key(name)]
