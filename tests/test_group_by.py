from __future__ import annotations

import re

import pytest

from examples.attack_model import Attack
from security_vision_alchemy import (
    ExpressionCondition,
    FunctionExpression,
    QueryError,
    SqlExpr,
    avg,
    count,
    func_expr,
    max,
    min,
    sum,
)


def norm(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def compiled(query):
    result = query.compile()
    return norm(result.sql), result.params


def test_group_by_property_and_string_name() -> None:
    base = Attack.select(Attack.rule_name, Attack.sla_violated, count().label("count"))
    grouped = base.group_by(Attack.rule_name, "sla_violated")

    assert "GROUP BY" not in base.to_sql()
    sql, _ = compiled(grouped)
    assert "GROUP BY rule_name, sla_violated" in sql
    assert 'etspl."PropertyId" = 1291' in sql
    assert 'etbpl."PropertyId" = 1832' in sql


def test_group_by_selected_alias_and_reference_terms() -> None:
    label = Attack.branch.as_label()
    email = Attack.responsible.email
    query = Attack.select(label, email, count().label("count")).group_by(label, email)

    sql, _ = compiled(query)
    assert "GROUP BY branch_label, responsible_email" in sql
    assert 'ref."Name"' in sql
    assert 'ref."Email"' in sql

    label_sql, _ = compiled(
        Attack.select(Attack.branch, count().label("count")).group_by("branch")
    )
    assert "GROUP BY branch" in label_sql
    assert 'etrrlp."PropertyId" = 1632' in label_sql

    alias_sql, _ = compiled(
        Attack.select(Attack.rule_name.label("rule_alias"), count().label("count")).group_by("rule_alias")
    )
    assert "GROUP BY rule_alias" in alias_sql
    assert 'etspl."PropertyId" = 1291' in alias_sql


def test_aggregate_functions_and_distinct() -> None:
    query = Attack.select(
        count().label("total"),
        count(Attack.id, distinct=True).label("distinct_ids"),
        sum(Attack.id).label("sum_ids"),
        min(Attack.registration_time).label("min_time"),
        max(Attack.registration_time).label("max_time"),
        avg(Attack.id).label("avg_ids"),
    )
    sql, _ = compiled(query)
    assert "count(*) AS total" in sql
    assert 'count(DISTINCT e."Id") AS distinct_ids' in sql
    assert 'sum(e."Id") AS sum_ids' in sql
    assert 'min(er."CreateDate") AS min_time' in sql
    assert 'max(er."CreateDate") AS max_time' in sql
    assert 'avg(e."Id") AS avg_ids' in sql


def test_aggregate_filter_conditions() -> None:
    query = Attack.select(
        count().filter(Attack.parent_attack.has_value()).label("with_parent"),
        count().filter(Attack.parent_attack.has_no_value()).label("without_parent"),
        count()
        .filter(~Attack.parent_attack.has_value() & (Attack.spurious == 2))
        .label("negated"),
    )
    sql, _ = compiled(query)
    assert "count(*) FILTER (WHERE EXISTS (" in sql
    assert "count(*) FILTER (WHERE NOT (EXISTS (" in sql
    assert 'dbo."EntityToEntityLinkPropertyLinks" AS etelpl' in sql
    assert 'etelpl."PropertyId" = 1646' in sql
    assert 'etelpl."Value" IS NOT NULL' in sql
    assert 'etrrlp."PropertyId" = 1401' in sql


def test_aggregate_filter_kwarg_and_chaining() -> None:
    query = Attack.select(
        count(filter=Attack.parent_attack.has_value()).label("with_parent"),
        count().filter(Attack.parent_attack.has_value()).filter(Attack.rule_name.has_value()).label("both"),
    )
    sql, _ = compiled(query)
    assert "FILTER (WHERE EXISTS (" in sql
    assert sql.count("FILTER (WHERE") == 2
    assert " AND " in sql


def test_func_expr_in_select_group_by_and_order_by() -> None:
    day = func_expr(
        "date",
        func_expr("timezone", "Europe/Moscow", Attack.registration_time),
        label="day",
    )
    assert isinstance(day, FunctionExpression)
    assert isinstance(day, SqlExpr)
    assert day.default_output_name == "day"
    assert day.output_name == "day"

    query = Attack.select(day, count().label("count")).group_by(day).order_by(day)
    sql, params = compiled(query)
    assert "date(timezone(" in sql
    assert '"CreateDate"' in sql
    assert "Europe/Moscow" in params.values()
    assert "GROUP BY date(timezone(" in sql
    assert "ORDER BY date(timezone(" in sql


def test_func_expr_supports_coalesce_and_nullif() -> None:
    value = func_expr(
        "coalesce",
        func_expr("nullif", Attack.rule_name, ""),
        "unknown",
        label="rule",
    )
    sql, params = compiled(Attack.select(value, count().label("count")).group_by(value))
    assert "coalesce(nullif(" in sql
    assert "GROUP BY coalesce(nullif(" in sql
    assert "" in params.values()
    assert "unknown" in params.values()


def test_order_by_aggregate_alias() -> None:
    query = (
        Attack.select(Attack.rule_name, count().label("count"))
        .group_by(Attack.rule_name)
        .order_by("count")
    )
    sql, _ = compiled(query)
    assert "ORDER BY count(*) ASC" in sql

    desc_sql, _ = compiled(
        Attack.select(Attack.rule_name, count().label("count"))
        .group_by(Attack.rule_name)
        .order_by(count().desc())
    )
    assert "ORDER BY count(*) DESC" in desc_sql

    selected_desc_sql, _ = compiled(
        Attack.select(Attack.rule_name, count().label("count"))
        .group_by(Attack.rule_name)
        .order_by(count().label("count").desc())
    )
    assert "ORDER BY count(*) DESC" in selected_desc_sql

    with pytest.raises(QueryError):
        Attack.select(Attack.rule_name, count().label("count")).order_by("missing")


def test_default_aggregate_labels() -> None:
    query = Attack.select(count(), count(Attack.id), sum(Attack.id), min(Attack.registration_time))
    assert [selection.output_label() for selection in query.selections] == [
        "count",
        "count_id",
        "sum_id",
        "min_registration_time",
    ]


def test_upper_names_and_decoders_for_expressions() -> None:
    day_decoder = lambda value: f"day:{value}"  # noqa: E731
    count_decoder = lambda value: int(value) * 2  # noqa: E731
    query = Attack.select(
        func_expr("date", Attack.registration_time, label="day", decoder=day_decoder),
        count(Attack.id, label="row_count", decoder=count_decoder),
    ).upper_names()

    assert query.decoders == {"DAY": day_decoder, "ROW_COUNT": count_decoder}
    sql, _ = compiled(query)
    assert 'AS "DAY"' in sql
    assert 'AS "ROW_COUNT"' in sql

    explicit_label = func_expr("date", Attack.registration_time, decoder=day_decoder).label("day")
    explicit_query = Attack.select(explicit_label, count().label("rows", decoder=count_decoder))
    explicit_sql, _ = compiled(explicit_query)
    assert "AS day" in explicit_sql
    assert "AS rows" in explicit_sql
    assert explicit_query.decoders == {"day": day_decoder, "rows": count_decoder}
    assert explicit_label.decoder is day_decoder


def test_count_statement_with_group_by_uses_subquery() -> None:
    query = (
        Attack.select(Attack.rule_name, count().label("count"))
        .where(Attack.parent_attack.has_no_value())
        .group_by(Attack.rule_name)
    )
    sql = norm(str(query.count_statement().compile()))
    assert "SELECT count(*)" in sql
    assert "FROM (SELECT" in sql
    assert "GROUP BY" in sql
    assert 'etrrlp."PropertyId" = 1632' not in sql
    assert 'EntityToEntityLinkPropertyLinks' in sql
    assert "ORDER BY" not in sql


def test_group_by_rejects_unsupported_items() -> None:
    with pytest.raises(QueryError):
        Attack.select(count().label("count")).group_by(object(), "missing")


def test_aggregate_validation() -> None:
    with pytest.raises(ValueError):
        count(distinct=True)
    with pytest.raises(QueryError):
        count().filter(object())  # type: ignore[arg-type]
    with pytest.raises(QueryError):
        count(filter=object())  # type: ignore[arg-type]


def test_having_aggregate_conditions_and_clause_order() -> None:
    cnt = count()
    condition = cnt > 1
    assert isinstance(condition, ExpressionCondition)
    query = (
        Attack.select(Attack.rule_name, cnt.label("count"))
        .where(Attack.parent_attack.has_no_value())
        .group_by(Attack.rule_name)
        .having(condition)
        .order_by("count")
        .limit(5)
        .offset(1)
    )
    sql, params = compiled(query)
    assert " GROUP BY " in sql
    assert " HAVING count(*) > " in sql
    assert sql.index("WHERE") < sql.index("GROUP BY") < sql.index("HAVING") < sql.index("ORDER BY")
    assert sql.index("ORDER BY") < sql.rindex("LIMIT") < sql.rindex("OFFSET")
    assert 1 in params.values()

    multi = (
        Attack.select(Attack.rule_name, count(Attack.id, distinct=True).label("cnt"))
        .group_by(Attack.rule_name)
        .having(
            count(Attack.id, distinct=True) >= 2,
            sum(Attack.id) < 100,
            avg(Attack.id) != 0,
            min(Attack.registration_time).is_not_null(),
            max(Attack.registration_time).is_not_null(),
        )
    )
    multi_sql, _ = compiled(multi)
    assert 'HAVING count(DISTINCT e."Id") >= ' in multi_sql
    assert 'AND sum(e."Id") < ' in multi_sql
    assert 'AND avg(e."Id") != ' in multi_sql
    assert 'AND min(er."CreateDate") IS NOT NULL' in multi_sql
    assert 'AND max(er."CreateDate") IS NOT NULL' in multi_sql


def test_having_conditional_aggregate_filter() -> None:
    query = (
        Attack.select(
            Attack.rule_name,
            count().filter(Attack.parent_attack.has_value()).label("children"),
        )
        .group_by(Attack.rule_name)
        .having(count().filter(Attack.parent_attack.has_value()) > 0)
    )
    sql, _ = compiled(query)
    assert "HAVING count(*) FILTER (WHERE EXISTS (" in sql
    assert 'dbo."EntityToEntityLinkPropertyLinks" AS etelpl' in sql
    assert 'etelpl."PropertyId" = 1646' in sql
    assert 'etelpl."Value" IS NOT NULL' in sql


def test_having_combined_logical_and_in_conditions() -> None:
    combined = (
        Attack.select(Attack.rule_name, count().label("count"))
        .group_by(Attack.rule_name)
        .having((count() > 1) & (sum(Attack.id) >= 10))
        .having((count() > 5) | ~sum(Attack.id).is_null(), ~(count() == 0))
    )
    combined_sql, _ = compiled(combined)
    assert 'HAVING count(*) > ' in combined_sql
    assert 'AND sum(e."Id") >= ' in combined_sql
    assert " OR " in combined_sql
    assert 'sum(e."Id") IS NOT NULL' in combined_sql
    assert 'count(*) != ' in combined_sql

    in_query = (
        Attack.select(Attack.rule_name, count().label("count"))
        .group_by(Attack.rule_name)
        .having(count().in_([1, 2]), count().not_in([0]), sum(Attack.id) != 0)
    )
    in_sql, in_params = compiled(in_query)
    assert "HAVING count(*) > " not in in_sql
    assert "count(*) IN (" in in_sql
    assert "count(*) NOT IN (" in in_sql
    assert 'sum(e."Id") != ' in in_sql
    assert "NOT (EXISTS" not in in_sql
    assert [1, 2] in in_params.values()
    assert [0] in in_params.values()


def test_having_returns_new_query_and_validates() -> None:
    base = Attack.select(Attack.rule_name, count().label("count")).group_by(Attack.rule_name)
    with_having = base.having(count() > 1)
    assert "HAVING" not in base.to_sql()
    assert "HAVING count(*) > " in with_having.to_sql()

    with pytest.raises(QueryError):
        base.having(object())  # type: ignore[arg-type]
    with pytest.raises(QueryError):
        base._replace(having_conditions=(object(),)).to_sql()


def test_having_without_group_by_and_count_statement() -> None:
    query = Attack.select(count().label("count")).having(count() > 0)
    sql, _ = compiled(query)
    assert "HAVING count(*) > " in sql

    count_sql = norm(str(query.count_statement().compile()))
    assert "SELECT count(*)" in count_sql
    assert "FROM (SELECT" in count_sql
    assert "HAVING count(*) >" in count_sql


def test_count_statement_with_group_by_and_having_uses_subquery() -> None:
    query = (
        Attack.select(Attack.rule_name, count().label("count"))
        .group_by(Attack.rule_name)
        .having(count() > 1)
    )
    sql = norm(str(query.count_statement().compile()))
    assert "SELECT count(*)" in sql
    assert "FROM (SELECT" in sql
    assert "GROUP BY" in sql
    assert "HAVING count(*) >" in sql
    assert "ORDER BY" not in sql
