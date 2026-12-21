from __future__ import annotations

import re
from datetime import datetime, timedelta

import pytest

from examples.attack_model import Attack
from security_vision_alchemy import (
    BoolProperty,
    DateTimeProperty,
    Entity,
    IntProperty,
    QueryError,
    StringProperty,
    SystemProperty,
)


def norm(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def compiled(query):
    result = query.compile()
    return norm(result.sql), result.params


def test_system_properties_are_mapped_directly() -> None:
    sql, _ = compiled(
        Attack.select(Attack.id, Attack.type_id, Attack.registration_time).where(
            Attack.registration_time >= "2026-01-01T00:00:00+0300"
        )
    )
    assert 'e."Id" AS id' in sql
    assert 'e."TypeId" AS type_id' in sql
    assert 'er."CreateDate" AS registration_time' in sql
    assert 'er."CreateDate" >=' in sql
    assert "EntityToDateTimeOffsetPropertyLinks" not in sql
    assert 'e."TypeId" = 64' in sql


def test_system_properties_stay_system_for_typed_descriptors() -> None:
    class CustomAttack(Entity):
        __type_id__ = 99

        id = IntProperty(1)
        type_id = IntProperty(2)
        registration_time = DateTimeProperty(4)

    sql, params = compiled(CustomAttack.select(CustomAttack.registration_time).where(CustomAttack.registration_time >= "2026-01-01T00:00:00+0300"))
    assert 'e."Id" AS id' in compiled(CustomAttack.select(CustomAttack.id))[0]
    assert 'e."TypeId" AS type_id' in compiled(CustomAttack.select(CustomAttack.type_id))[0]
    assert 'er."CreateDate"' in sql
    assert "EntityToDateTimeOffsetPropertyLinks" not in sql
    assert 'e."TypeId" = 99' in sql
    datetime_value = next(value for value in params.values() if isinstance(value, datetime))
    assert datetime_value.utcoffset() == timedelta(hours=3)


def test_equal_like_in_and_comparisons_use_exists() -> None:
    queries = [
        Attack.select().where(Attack.branch == 1),
        Attack.select().where(Attack.branch.in_([1, 2])),
        Attack.select().where(Attack.rule_name.like("WEBCARTA")),
        Attack.select().where(Attack.title > "A"),
        Attack.select().where(Attack.sla_violated.is_not_null()),
    ]
    for query in queries:
        sql, _ = compiled(query)
        assert "NOT (EXISTS" not in sql
        assert "EXISTS (" in sql


def test_not_equal_uses_not_exists_with_positive_predicate() -> None:
    sql, params = compiled(Attack.select().where(Attack.branch != 1))
    assert 'NOT (EXISTS' in sql
    assert 'etrrlp."PropertyId" = 1632' in sql
    assert 'etrrlp."Value" = %(Value_1)s' in sql
    assert '!= ' not in sql
    assert 1 in params.values()


def test_not_in_uses_not_exists_with_in_predicate() -> None:
    sql, params = compiled(Attack.select().where(Attack.incident_data_source.not_in([79, 129])))
    assert 'NOT (EXISTS' in sql
    assert 'etrrlp."PropertyId" = 893' in sql
    assert 'etrrlp."Value" IN ' in sql
    assert 'NOT IN' not in sql
    assert [79, 129] in params.values()


def test_not_like_uses_not_exists_with_like_predicate() -> None:
    sql, params = compiled(Attack.select().where(Attack.rule_name.not_like("WEBCARTA")))
    assert 'NOT (EXISTS' in sql
    assert 'etspl."PropertyId" = 1291' in sql
    assert 'etspl."Value" LIKE %(Value_1)s' in sql
    assert 'NOT LIKE' not in sql
    assert "%WEBCARTA%" in params.values()


def test_has_value_and_has_no_value() -> None:
    sql_has, _ = compiled(Attack.select().where(Attack.rule_name.has_value()))
    assert "NOT (EXISTS" not in sql_has
    assert 'etspl."Value" IS NOT NULL' in sql_has

    sql_no, _ = compiled(Attack.select(Attack.id).where(Attack.parent_attack.has_no_value()))
    assert 'NOT (EXISTS' in sql_no
    assert 'dbo."EntityToEntityLinkPropertyLinks" AS etelpl' in sql_no
    assert 'etelpl."PropertyId" = 1646' in sql_no
    assert 'etelpl."Value" IS NOT NULL' in sql_no


def test_entity_link_property_filters_use_entity_link_table() -> None:
    queries = [
        Attack.select(Attack.id).where(Attack.parent_attack.has_value()),
        Attack.select(Attack.id).where(Attack.parent_attack == 123),
        Attack.select(Attack.id).where(Attack.parent_attack.in_([1, 2])),
    ]
    for query in queries:
        sql, _ = compiled(query)
        assert "EXISTS (" in sql
        assert 'dbo."EntityToEntityLinkPropertyLinks" AS etelpl' in sql
        assert 'etelpl."PropertyId" = 1646' in sql
        assert "etrrlp" not in sql

    sql_eq, params_eq = compiled(Attack.select().where(Attack.parent_attack == 123))
    assert 'etelpl."Value" = %(Value_1)s' in sql_eq
    assert params_eq["Value_1"] == 123

    sql_in, params_in = compiled(Attack.select().where(Attack.parent_attack.in_([1, 2])))
    assert 'etelpl."Value" IN ' in sql_in
    assert params_in["Value_1"] == [1, 2]


def test_entity_link_property_selection_uses_entity_link_table() -> None:
    sql, _ = compiled(Attack.select(Attack.parent_attack))
    assert 'AS parent_attack' in sql
    assert 'dbo."EntityToEntityLinkPropertyLinks" AS etelpl' in sql
    assert 'SELECT etelpl."Value"' in sql
    assert 'etelpl."PropertyId" = 1646' in sql
    assert "etrrlp" not in sql


def test_is_null_follows_rule_negative_exists_shape() -> None:
    sql, _ = compiled(Attack.select().where(Attack.rule_name.is_null()))
    assert 'NOT (EXISTS' in sql
    assert 'etspl."Value" IS NULL' in sql


def test_separate_conditions_for_same_property() -> None:
    sql, _ = compiled(
        Attack.select(Attack.id).where(Attack.rule_name.not_like("WEBCARTA")).where(Attack.rule_name.not_in(["A", "B"]))
    )
    assert sql.count("EXISTS") == 2
    assert sql.count("NOT (EXISTS") == 2
    assert sql.count('etspl."PropertyId" = 1291') == 2


def test_in_and_not_in_accept_scalar_values() -> None:
    sql, params = compiled(Attack.select(Attack.id).where(Attack.status.phase.not_in("В ожидании")))
    assert 'NOT (EXISTS' in sql
    assert 'ref."C_2308" IN (' in sql
    assert "В ожидании" in next(iter(params.values()))

    sql2, params2 = compiled(Attack.select(Attack.id).where(Attack.rule_name.in_("X")))
    assert 'etspl."Value" IN (' in sql2
    assert "X" in next(iter(params2.values()))

    sql3, params3 = compiled(Attack.select(Attack.id).where(Attack.rule_name.not_in("A", "B")))
    assert 'etspl."Value" IN (' in sql3
    assert next(iter(params3.values())) == ["A", "B"]


def test_example_query_compiles() -> None:
    from examples.attack_model import build_example_query

    sql = build_example_query().to_sql()
    assert 'ref."C_2308"' in sql
    assert 'PropertyId" = 1291' in sql


def test_or_group_keeps_parentheses_and_negative_semantics() -> None:
    condition = (Attack.branch != 1) | (Attack.rule_name.not_like("WEBCARTA"))
    sql, _ = compiled(Attack.select().where(condition))
    assert " OR " in sql
    assert sql.count("NOT (EXISTS") == 2
    assert re.search(r"OR\s+\(?NOT \(EXISTS", sql)


def test_example_filter_shape() -> None:
    query = (
        Attack.select(Attack.id, Attack.registration_time)
        .where(Attack.branch != 1)
        .where(Attack.rule_name.not_like("WEBCARTA"))
    )
    sql, _ = compiled(query)
    assert sql.count("EXISTS") == 2
    assert sql.count("NOT (EXISTS") == 2
    assert 'etrrlp."PropertyId" = 1632' in sql
    assert 'etspl."PropertyId" = 1291' in sql
    assert 'etspl."Value" LIKE %(' in sql
    assert "ORDER BY" not in sql


def test_reference_id_never_becomes_sql_column() -> None:
    sql, _ = compiled(Attack.select().where(Attack.status != 9))
    assert "ReferenceId" not in sql
    assert "referenceId" not in sql


def test_property_id_validation() -> None:
    with pytest.raises(ValueError):
        StringProperty(0)
    with pytest.raises(ValueError):
        StringProperty(1, aggregate="array")
    with pytest.raises(ValueError):
        SystemProperty(99)


def test_entity_type_id_is_required() -> None:
    class Broken(Entity):
        title = StringProperty(3)

    with pytest.raises(QueryError):
        _ = Broken.select().statement


def test_duplicate_labels_raise() -> None:
    query = Attack.select(Attack.title.label("same"), Attack.rule_name.label("same"))
    with pytest.raises(QueryError):
        _ = query.statement


def test_query_order_limit_offset_and_count() -> None:
    query = (
        Attack.select(Attack.id)
        .where(Attack.rule_name == "X")
        .order_by(Attack.registration_time.desc(), "title")
        .limit(10)
        .offset(5)
    )
    sql, _ = compiled(query)
    assert 'ORDER BY er."CreateDate" DESC' in sql
    assert 'ORDER BY' in sql
    assert "LIMIT" in sql and "OFFSET" in sql

    count_compiled = norm(str(query.count_statement().compile()))
    assert "count(*)" in count_compiled.lower()
    assert 'e."TypeId" = 64' in count_compiled
    assert "LIMIT" not in count_compiled
    assert "OFFSET" not in count_compiled


def test_literal_binds_rendering() -> None:
    sql = Attack.select(Attack.id).where(Attack.branch != 1).to_sql(literal_binds=True)
    assert "PropertyId" in sql
    assert "1632" in sql
    assert "= 1" in sql


def test_upper_names_affects_auto_labels_but_not_explicit_labels() -> None:
    query = (
        Attack.select(
            Attack.id,
            Attack.title,
            Attack.branch.as_label(),
            Attack.status.phase.label("status_phase"),
        )
        .upper_names()
    )
    sql, _ = compiled(query)
    assert 'AS "ID"' in sql
    assert 'AS "TITLE"' in sql
    assert 'AS "BRANCH_LABEL"' in sql
    assert 'AS status_phase' in sql
    assert 'AS "status_phase"' not in sql


def test_upper_names_checks_duplicate_labels_and_updates_decoders() -> None:
    class LabeledEntity(Entity):
        __type_id__ = 64

        title = StringProperty(3, decoder=str.upper)
        rule_name = StringProperty(1291)

    query = LabeledEntity.select(LabeledEntity.title).upper_names()
    assert query.decoders == {"TITLE": str.upper}

    duplicate = LabeledEntity.select(LabeledEntity.title, LabeledEntity.rule_name.label("TITLE")).upper_names()
    with pytest.raises(QueryError):
        _ = duplicate.statement


def test_preserve_names_restores_default_labels() -> None:
    query = Attack.select(Attack.id).upper_names().preserve_names()
    sql, _ = compiled(query)
    assert 'AS id' in sql
    assert 'AS "ID"' not in sql


def test_bool_null_value() -> None:
    class FlagEntity(Entity):
        __type_id__ = 7

        flag = BoolProperty(100)

    sql, _ = compiled(FlagEntity.select().where(FlagEntity.flag == True))  # noqa: E712
    assert 'etbpl."PropertyId" = 100' in sql
