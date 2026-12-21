# Changelog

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
