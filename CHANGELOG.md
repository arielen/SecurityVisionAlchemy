# Changelog

## [0.1.4] - 2026-12-22

### Added

- `Query.group_by()` for grouping by properties, reference columns/labels, expressions and selected aliases.
- SQL expression layer: `func_expr()`, `FunctionExpression` / `SqlExpr` with `label`, `decoder`, `order_by` support.
- Aggregate expressions: `count()`, `sum()`, `min()`, `max()`, `avg()` with `distinct=True` and `FILTER (WHERE ...)` via `.filter(...)`.
- `order_by()` now resolves selected aliases in addition to entity properties.
- `Query.having()` and `ExpressionCondition` for aggregate/expression conditions via the SQL `HAVING` clause.
- `count_statement()` counts grouped rows via a subquery when `group_by` or `having` is used.

## [0.1.3] - 2026-12-21

### Added

- `ReferenceColumnSpec` for defining typed columns in `Reference` tables.
- Tuple shorthand `(sql_name, sql_type)` for typed `Reference` columns.
- `Reference.columns` now supports SQLAlchemy types (such as `Boolean` and `BigInteger`), while plain string columns continue to default to `Text`.

## [0.1.2] - 2026-12-21

### Added

- `EntityLinkProperty` and `PROPERTY_TABLES["EntityLink"]` for entity-to-entity links via `dbo."EntityToEntityLinkPropertyLinks"`.
- `Attack.parent_attack` in the example model now uses `EntityLinkProperty`.

## [0.1.1] - 2026-12-21

### Added

- `Query.upper_names()` for uppercase auto-generated SQL aliases and result keys.
- `SecurityVisionDB(..., key_case="upper")` for uppercase result dictionary keys.
- Explicit `.label(...)` aliases are preserved as-is in uppercase mode.

### Changed

- Removed unused `ru_name` and `api_name` property metadata.

## [0.1.0] - 2026-12-21

### Added

- Declarative property descriptors for SecurityVision entity models.
- SQLAlchemy Core table definitions for `dbo."Entities"`, `dbo."EntityRevisions"` and property link tables.
- Python query DSL with `select`, `where`, `order_by`, `limit`, `offset` and `count`.
- SecurityVision filtering semantics: `EXISTS` / `NOT EXISTS`, logical groups and system properties.
- Reference table descriptions, nested reference filters, label selection and JSONB selection.
- Async execution wrapper based on SQLAlchemy `AsyncEngine` and `asyncpg`.
- Unit tests, example `Attack` model and documentation.
- Apache-2.0 license.
