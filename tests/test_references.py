from __future__ import annotations

import re

import pytest

from examples.attack_model import Attack
from security_vision_alchemy import QueryError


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
