from __future__ import annotations

import re

import pytest
from sqlalchemy import BigInteger, Boolean, Text, select
from sqlalchemy.dialects import postgresql

from examples.attack_model import Attack
from security_vision_alchemy import (
    Entity,
    QueryError,
    Reference,
    ReferenceColumnSpec,
    ReferenceProperty,
    SystemProperty,
)

EMPLOYEE_GROUPS = Reference(
    schema="dbo",
    table="EmployeeGroups",
    columns={
        "name": "Name",
        "disabled": ReferenceColumnSpec("Disabled", Boolean),
    },
    label="name",
)

ROLE_MEMBERSHIPS = Reference(
    schema="dbo",
    table="RoleMemberships",
    columns={
        "account_id": ReferenceColumnSpec("AccountId", BigInteger),
        "role_id": ("RoleId", BigInteger),
    },
)

ACCOUNTS = Reference(
    schema="dbo",
    table="Accounts",
    columns={"employee_id": ReferenceColumnSpec("EmployeeId", BigInteger)},
)


class TypedReferenceEntity(Entity):
    __type_id__ = 100

    id = SystemProperty(1)
    employee_group = ReferenceProperty(200, reference=EMPLOYEE_GROUPS)
    role_membership = ReferenceProperty(201, reference=ROLE_MEMBERSHIPS)


def norm(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def compiled(query):
    result = query.compile()
    return norm(result.sql), result.params


def test_nested_reference_positive_filter_joins_reference_table() -> None:
    sql, params = compiled(Attack.select(Attack.id).where(Attack.branch.name == "SOC Example"))
    normalized = norm(sql)
    assert "EXISTS (" in normalized
    assert 'JOIN dbo."Organizations" AS ref ON ref."Id" = etrrlp."Value"' in normalized
    assert 'etrrlp."PropertyId" = 1632' in normalized
    assert 'ref."Name" = %(' in normalized
    assert "SOC Example" in params.values()


def test_nested_reference_negative_filter_uses_not_exists_positive_predicate() -> None:
    sql, params = compiled(Attack.select(Attack.id).where(Attack.status.phase != "Закрыт"))
    normalized = norm(sql)
    assert "NOT (EXISTS" in normalized
    assert 'JOIN ref."R_431" AS ref ON ref."Id" = etrrlp."Value"' in normalized
    assert 'etrrlp."PropertyId" = 1419' in normalized
    assert 'ref."C_2308" = %(' in normalized
    assert "Закрыт" in params.values()
    assert "!=" not in normalized


def test_reference_selection_variants() -> None:
    query = Attack.select(
        Attack.branch,
        Attack.branch.as_label(),
        Attack.branch.name,
        Attack.responsible.email,
    )
    sql, _ = compiled(query)
    assert 'AS branch' in sql
    assert 'AS branch_label' in sql
    assert 'AS branch_name' in sql
    assert 'AS responsible_email' in sql
    assert 'dbo."Organizations" AS ref' in sql
    assert 'dbo."Employees" AS ref' in sql
    assert 'ref."Name"' in sql
    assert 'ref."Email"' in sql


def test_reference_property_as_json_selects_id_and_label_columns() -> None:
    sql, params = compiled(Attack.select(Attack.priority.as_json("priority")))
    assert 'AS priority' in sql
    assert "jsonb_build_object(" in sql
    assert 'ref."Id"' in sql
    assert 'ref."C_2222"' in sql
    assert 'etrrlp."PropertyId" = 1300' in sql
    assert "id" in params.values()
    assert "name" in params.values()


def test_reference_property_as_json_default_and_subset_columns() -> None:
    sql, _ = compiled(Attack.select(Attack.priority.as_json()))
    assert 'AS priority_json' in sql
    assert 'ref."Id"' in sql
    assert 'ref."C_2222"' in sql

    sql_subset, params_subset = compiled(Attack.select(Attack.priority.as_json("priority", columns=("name",))))
    assert 'ref."C_2222"' in sql_subset
    # ref."Id" остаётся только в JOIN, но не в jsonb_build_object
    assert sql_subset.count('ref."Id"') == 1
    assert "id" not in params_subset.values()
    assert "name" in params_subset.values()


def test_reference_property_as_json_requires_reference_table() -> None:
    with pytest.raises(QueryError):
        Attack.incident_data_source.as_json()


def test_reference_without_table_can_still_be_used_for_raw_filters() -> None:
    sql, _ = compiled(Attack.select(Attack.id).where(Attack.incident_data_source.has_no_value()))
    assert 'etrrlp."PropertyId" = 893' in sql
    assert 'etrrlp."Value" IS NOT NULL' in sql
    assert "AS ref" not in sql


def test_reference_column_has_value_filters() -> None:
    sql, _ = compiled(Attack.select(Attack.id).where(Attack.responsible.email.is_not_null()))
    assert "EXISTS" in sql
    assert 'ref."Email" IS NOT NULL' in sql


def test_unknown_reference_column_raises() -> None:
    with pytest.raises(AttributeError):
        _ = Attack.branch.unknown


def test_reference_string_columns_default_to_text() -> None:
    reference = Reference(
        schema="dbo",
        table="Organizations",
        columns={"name": "Name"},
        label="name",
    )
    column = reference.column("name")
    assert isinstance(column.type, Text)
    assert reference.column("Name") is column
    assert reference.has_column("Name")
    assert reference.resolve_column_key("Name") == "name"
    assert reference.label_key == "name"


def test_reference_column_spec_defines_sql_types() -> None:
    disabled = EMPLOYEE_GROUPS.column("disabled")
    assert isinstance(disabled.type, Boolean)
    assert disabled.name == "Disabled"

    account_id = ROLE_MEMBERSHIPS.column("account_id")
    assert isinstance(account_id.type, BigInteger)
    assert EMPLOYEE_GROUPS.has_column("Disabled")
    assert EMPLOYEE_GROUPS.resolve_column_key("Disabled") == "disabled"

    role_id = ROLE_MEMBERSHIPS.column("role_id")
    assert isinstance(role_id.type, BigInteger)
    assert role_id.name == "RoleId"

    default_type = Reference(
        schema="dbo",
        table="DefaultTypes",
        columns={"name": ReferenceColumnSpec("Name")},
    )
    assert isinstance(default_type.column("name").type, Text)

    with pytest.raises(ValueError):
        Reference(schema="dbo", table="Bad", columns={"name": ("Name", Text(), "extra")})
    with pytest.raises(TypeError):
        Reference(schema="dbo", table="Bad", columns={"name": 123})  # type: ignore[dict-item]


def test_typed_reference_filters_use_typed_comparisons() -> None:
    sql_bool, params_bool = compiled(
        TypedReferenceEntity.select(TypedReferenceEntity.id).where(
            TypedReferenceEntity.employee_group.disabled == True  # noqa: E712
        )
    )
    assert 'JOIN dbo."EmployeeGroups" AS ref ON ref."Id" = etrrlp."Value"' in sql_bool
    assert 'ref."Disabled" = true' in sql_bool
    assert "::TEXT" not in sql_bool
    assert "::VARCHAR" not in sql_bool
    assert params_bool == {}

    sql_int, params_int = compiled(
        TypedReferenceEntity.select(TypedReferenceEntity.id).where(
            TypedReferenceEntity.role_membership.account_id == 42
        )
    )
    assert 'JOIN dbo."RoleMemberships" AS ref ON ref."Id" = etrrlp."Value"' in sql_int
    assert 'ref."AccountId" = ' in sql_int
    assert "::TEXT" not in sql_int
    assert "::VARCHAR" not in sql_int
    assert 42 in params_int.values()

    sql_in, params_in = compiled(
        TypedReferenceEntity.select(TypedReferenceEntity.id).where(
            TypedReferenceEntity.role_membership.account_id.in_([1, 2])
        )
    )
    assert 'ref."AccountId" IN ' in sql_in
    assert [1, 2] in params_in.values()


def test_typed_reference_label_and_column_selection() -> None:
    sql, _ = compiled(
        TypedReferenceEntity.select(
            TypedReferenceEntity.employee_group.as_label(),
            TypedReferenceEntity.employee_group.disabled,
        )
    )
    assert 'AS employee_group_label' in sql
    assert 'AS employee_group_disabled' in sql
    assert 'ref."Name"' in sql
    assert 'ref."Disabled"' in sql


def test_typed_reference_table_obj_join_by_numeric_keys() -> None:
    statement = (
        select(
            ROLE_MEMBERSHIPS.table_obj.c.account_id,
            ACCOUNTS.table_obj.c.employee_id,
            EMPLOYEE_GROUPS.table_obj.c.disabled,
        )
        .select_from(
            ROLE_MEMBERSHIPS.table_obj.join(
                ACCOUNTS.table_obj,
                ROLE_MEMBERSHIPS.table_obj.c.account_id == ACCOUNTS.table_obj.c.employee_id,
            ).join(
                EMPLOYEE_GROUPS.table_obj,
                ACCOUNTS.table_obj.c.employee_id == EMPLOYEE_GROUPS.table_obj.c.id,
            )
        )
    )
    sql = str(statement.compile(dialect=postgresql.dialect()))
    assert 'JOIN dbo."Accounts" ON dbo."RoleMemberships"."AccountId" = dbo."Accounts"."EmployeeId"' in sql
    assert 'JOIN dbo."EmployeeGroups" ON dbo."Accounts"."EmployeeId" = dbo."EmployeeGroups"."Id"' in sql
    assert "CAST" not in sql.upper()
    assert "::TEXT" not in sql


def test_typed_reference_as_json_compiles() -> None:
    sql, params = compiled(
        TypedReferenceEntity.select(
            TypedReferenceEntity.employee_group.as_json("group", columns=("name", "disabled"))
        )
    )
    assert "jsonb_build_object(" in sql
    assert 'ref."Name"' in sql
    assert 'ref."Disabled"' in sql
    assert "name" in params.values()
    assert "disabled" in params.values()
    assert "::TEXT" not in sql
