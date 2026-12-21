from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    Interval,
    MetaData,
    String,
    Table,
    Text,
)
from sqlalchemy.types import TypeEngine

from .exceptions import QueryError

# System property ids are always mapped to columns of Entities/EntityRevisions.
SYSTEM_COLUMNS: dict[int, str] = {
    1: "id",
    2: "type_id",
    4: "create_date",
}

METADATA = MetaData()

ENTITIES = Table(
    "Entities",
    METADATA,
    Column("Id", BigInteger, primary_key=True),
    Column("TypeId", BigInteger, nullable=False),
    Column("RevisionOfCreationId", BigInteger, nullable=False),
    schema="dbo",
)

ENTITY_REVISIONS = Table(
    "EntityRevisions",
    METADATA,
    Column("Id", BigInteger, primary_key=True),
    Column("CreateDate", DateTime(timezone=True), nullable=False),
    schema="dbo",
)


@dataclass(frozen=True)
class PropertyTableSpec:
    jtype: str
    table: Table
    alias: str

    @property
    def value_column(self):
        return self.table.c.Value


def _link_table(name: str, value_type: TypeEngine[Any]) -> Table:
    return Table(
        name,
        METADATA,
        Column("Id", BigInteger, primary_key=True),
        Column("EntityId", BigInteger, nullable=False),
        Column("PropertyId", BigInteger, nullable=False),
        Column("Value", value_type, nullable=True),
        schema="dbo",
    )


PROPERTY_TABLES: dict[str, PropertyTableSpec] = {
    "DateTimeOffset": PropertyTableSpec(
        "DateTimeOffset",
        _link_table("EntityToDateTimeOffsetPropertyLinks", DateTime(timezone=True)),
        "etdtpl",
    ),
    "String": PropertyTableSpec(
        "String",
        _link_table("EntityToStringPropertyLinks", Text()),
        "etspl",
    ),
    "ReferenceRowLink": PropertyTableSpec(
        "ReferenceRowLink",
        _link_table("EntityToReferenceRowLinkPropertyLinks", BigInteger()),
        "etrrlp",
    ),
    "EntityLink": PropertyTableSpec(
        "EntityLink",
        _link_table("EntityToEntityLinkPropertyLinks", BigInteger()),
        "etelpl",
    ),
    "Int": PropertyTableSpec(
        "Int",
        _link_table("EntityToIntPropertyLinks", Integer()),
        "etipl",
    ),
    "Long": PropertyTableSpec(
        "Long",
        _link_table("EntityToLongPropertyLinks", BigInteger()),
        "etlpl",
    ),
    "Double": PropertyTableSpec(
        "Double",
        _link_table("EntityToDoublePropertyLinks", Float()),
        "etdpl",
    ),
    "Bool": PropertyTableSpec(
        "Bool",
        _link_table("EntityToBoolPropertyLinks", Boolean()),
        "etbpl",
    ),
    "File": PropertyTableSpec(
        "File",
        _link_table("EntityToFilePropertyLinks", Text()),
        "etfpl",
    ),
    "IPAddress": PropertyTableSpec(
        "IPAddress",
        _link_table("EntityToIPAddressPropertyLinks", String(64)),
        "etippl",
    ),
    "Password": PropertyTableSpec(
        "Password",
        _link_table("EntityToPasswordPropertyLinks", Text()),
        "etpwpl",
    ),
    "TimeSpan": PropertyTableSpec(
        "TimeSpan",
        _link_table("EntityToTimeSpanPropertyLinks", Interval()),
        "ettspl",
    ),
    "TableRow": PropertyTableSpec(
        "TableRow",
        _link_table("EntityToTableRowPropertyLinks", Text()),
        "ettrpl",
    ),
}


def property_table_spec(jtype: str) -> PropertyTableSpec:
    try:
        return PROPERTY_TABLES[jtype]
    except KeyError as exc:
        raise QueryError(f"Unsupported SecurityVision property type: {jtype!r}") from exc
