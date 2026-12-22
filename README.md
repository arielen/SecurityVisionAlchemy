# security-vision-alchemy

Декларативный слой над SQLAlchemy Core для прямых запросов к PostgreSQL-базе Security Vision.

Пакет позволяет:

- описывать свойства сущностей Security Vision как типизированные Python-дескрипторы;
- строить SQL-запросы в Python-коде через SQLAlchemy Core;
- применять семантику фильтрации свойств (`EXISTS` / `NOT EXISTS`, отдельные подзапросы на условие, `Or`-группы и т.д.);
- фильтровать по полям справочников (`Attack.branch.name == ...`);
- получать raw ID, label или отдельные колонки справочников;
- выполнять запросы через `AsyncEngine` SQLAlchemy с драйвером `asyncpg`.

## Установка

```bash
pip install security-vision-alchemy
# или для локальной разработки:
uv sync --all-extras
```

Требования: Python >= 3.11, SQLAlchemy >= 2.0, asyncpg.

## Описание модели

```python
from security_vision_alchemy import (
    BoolProperty,
    Entity,
    EntityLinkProperty,
    Reference,
    ReferenceProperty,
    StringProperty,
    SystemProperty,
)

ORGANIZATIONS = Reference(
    schema="dbo",
    table="Organizations",
    columns={"name": "Name"},
    label="name",
)

STATUS_REFERENCE = Reference(
    schema="ref",
    table="R_431",
    columns={"phase": "C_2308"},
    label="phase",
)


class Attack(Entity):
    __type_id__ = 64

    id = SystemProperty(1)
    type_id = SystemProperty(2)
    registration_time = SystemProperty(4)

    title = StringProperty(3)
    branch = ReferenceProperty(1632, reference=ORGANIZATIONS)
    status = ReferenceProperty(1419, reference=STATUS_REFERENCE)

    parent_attack = EntityLinkProperty(1646)
    rule_name = StringProperty(1291)
    initiator_username = StringProperty(1329, many=True)
    sla_violated = BoolProperty(1832)
```

Системные свойства всегда отображаются напрямую:

- `1` -> `e."Id"`
- `2` -> `e."TypeId"`
- `4` -> `er."CreateDate"` (`RevisionOfCreationId`)

`EntityLinkProperty` используется для связей сущность -> сущность: значение свойства хранит ID связанной сущности в таблице `dbo."EntityToEntityLinkPropertyLinks"`. Фильтры (`has_no_value()`, `has_value()`, `==`, `in_` и т.д.) и выбор raw ID работают так же, как для остальных свойств.

`many=True` выбирает множество значений через `array_agg`. Для свойства можно указать `decoder` — функцию постобработки непустого значения при выполнении запроса.

## Запросы

```python
from datetime import datetime
from security_vision_alchemy import SecurityVisionDB

query = (
    Attack.select(
        Attack.id,
        Attack.title,
        Attack.registration_time,
        Attack.branch.as_label("branch_name"),
        Attack.status.phase.label("status_phase"),
    )
    .where(Attack.registration_time >= datetime.fromisoformat("2026-01-01T00:00:00+03:00"))
    .where(Attack.parent_attack.has_no_value())
    .where(Attack.branch != 1)
    .where(Attack.incident_data_source.not_in([79, 129]))
    .where(Attack.rule_name.not_like("WEBCARTA"))
    .order_by(Attack.registration_time.desc())
    .limit(100)
)

print(query.to_sql())
```

### Операторы свойств

| Python DSL | Операция |
|---|---|
| `Attack.rule_name == "X"` | `Equal` -> `EXISTS` |
| `Attack.rule_name != "X"` | `NotEqual` -> `NOT EXISTS` с `Value = 'X'` |
| `Attack.rule_name.in_([...])` | `In` -> `EXISTS` |
| `Attack.rule_name.not_in([...])` | `NotIn` -> `NOT EXISTS` с `IN (...)` |
| `Attack.rule_name.in_("X")` / `not_in("X")` | скалярное значение трактуется как список из одного элемента |
| `Attack.rule_name.like("X")` | `Like` -> `Value LIKE '%X%'` внутри `EXISTS` |
| `Attack.rule_name.not_like("X")` | `NotLike` -> `Value LIKE '%X%'` внутри `NOT EXISTS` |
| `>` / `>=` / `<` / `<=` | сравнения |
| `Attack.rule_name.has_value()` | `EXISTS (... Value IS NOT NULL)` |
| `Attack.rule_name.has_no_value()` | `NOT EXISTS (... Value IS NOT NULL)` |
| `Attack.rule_name.is_null()` / `is_not_null()` | по семантике фильтрации свойств |

Условия можно объединять через `&`, `|`, `~`:

```python
condition = (Attack.branch != 1) | (Attack.rule_name.not_like("WEBCARTA"))
query = Attack.select(Attack.id).where(condition)
```

### Справочники

Таблицы справочников описываются через `Reference`. Строковые значения в `columns` по умолчанию создают колонки `Text()`. Для числовых, boolean, дат и других типов используйте `ReferenceColumnSpec` или краткую форму `(sql_name, sql_type)`:

```python
from sqlalchemy import BigInteger, Boolean

from security_vision_alchemy import Reference, ReferenceColumnSpec

EMPLOYEE_GROUPS = Reference(
    schema="dbo",
    table="EmployeeGroups",
    columns={
        "name": "Name",  # Text()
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
```

Типизированные колонки работают в фильтрах (`EMPLOYEE_GROUPS` / `ReferenceProperty`), JSON-выборке `as_json()`, выборе label и напрямую через `Reference.table_obj` для SQLAlchemy `select` / `join`. Колонка `Id` всегда имеет тип `BigInteger`.

Если у `ReferenceProperty` задан `Reference`, доступны колонки справочника:

```python
Attack.select(Attack.id).where(Attack.branch.name == "SOC Example")
Attack.select(Attack.id).where(Attack.status.phase != "Закрыт")
```

Для отрицательных операций используется `NOT EXISTS` с положительным условием внутри, как требует правило.

Варианты выборки reference-свойства:

```python
Attack.select(
    Attack.branch,                  # raw ID из EntityToReferenceRowLinkPropertyLinks
    Attack.branch.as_label("branch_name"),  # label-колонка справочника
    Attack.branch.name,             # конкретная колонка справочника
)
```

Если нужно получить несколько полей справочника одним JSON-объектом:

```python
query = Attack.select(
    Attack.id,
    Attack.priority.as_json("priority"),
)
# В строке результата: row["priority"] == {"id": 1, "name": "Высокий"}

# Можно ограничить набор колонок и выбрать другое имя поля:
query = Attack.select(
    Attack.priority.as_json("priority", columns=("name",)),
)
```

### GROUP BY, агрегаты и SQL-функции

Для отчётов доступны агрегаты `count()`, `sum()`, `min()`, `max()`, `avg()`, а также `func_expr()` для произвольных SQL-функций:

```python
from security_vision_alchemy import avg, count, func_expr, max, min, sum

day = func_expr(
    "date",
    func_expr("timezone", "Europe/Moscow", Attack.registration_time),
    label="day",
)

query = (
    Attack.select(
        day,
        count().label("count"),
        count().filter(Attack.parent_attack.has_value()).label("child_count"),
        count()
        .filter(~Attack.parent_attack.has_value() & (Attack.spurious == 2))
        .label("spurious_count"),
        min(Attack.registration_time).label("min_time"),
        max(Attack.registration_time).label("max_time"),
    )
    .where(Attack.rule_name.has_value())
    .group_by(day)
    .having(count() > 0)
    .order_by(day)
)

rows = await db.fetch_all(query)
```

Группировка по обычным свойствам и справочникам:

```python
query = (
    Attack.select(
        Attack.branch,
        Attack.rule_name,
        count().label("count"),
    )
    .where(Attack.parent_attack.has_no_value())
    .group_by(Attack.branch, Attack.rule_name)
    .order_by("count")
)
```

- `count(Attack.id, distinct=True)` — `COUNT(DISTINCT ...)`.
- `sum(Attack.metric).filter(...)`, `avg(...)`, `min(...)`, `max(...)` поддерживают `filter=` и `.filter(...)`, что генерирует `FILTER (WHERE ...)`.
- У агрегатов и `func_expr()` можно задать `label=...` и `decoder=...` (или использовать `.label("name", decoder=...)`).
- `group_by()` принимает свойства, `ReferenceColumn`, `ReferenceLabel`, выражения `func_expr`/`SqlExpr` и строковые имена свойств или алиасов выбранных колонок.
- `having()` задаёт условия на агрегаты и SQL-выражения: `count() > 1`, `sum(Attack.id) >= 100`, `count().filter(...) > 0`, `in_`, `not_in`, `is_null`, `is_not_null`; условия можно объединять через `&`, `|`, `~`:

```python
query = (
    Attack.select(Attack.rule_name, count().label("count"))
    .group_by(Attack.rule_name)
    .having((count() > 1) & (count(Attack.id, distinct=True) >= 2))
    .order_by("count")
)
```

- `order_by("alias")` может ссылаться на label выбранной колонки или агрегата.
- При наличии `group_by` или `having` метод `count_statement()` считает количество сгруппированных строк через подзапрос.

### Сортировка, лимиты, count

```python
query = (
    Attack.select(Attack.id)
    .where(Attack.rule_name == "X")
    .order_by(Attack.registration_time.desc(), "title")
    .limit(10)
    .offset(5)
)

count_statement = query.count_statement()
```

### Имена колонок в верхнем регистре

Автоматически сгенерированные имена колонок можно вернуть в верхнем регистре:

```python
query = Attack.select(
    Attack.id,
    Attack.title,
    Attack.priority.as_json("priority"),
    Attack.status.phase.label("custom_name"),
).upper_names()
```

В результате:

- `id`, `title`, `priority_json` станут `ID`, `TITLE`, `PRIORITY_JSON`;
- явный алиас `.label("custom_name")` останется `custom_name`;
- SQL-алиасы также будут в верхнем регистре для автоматических имён.

Также можно включить верхний регистр ключей на уровне выполнения:

```python
async with SecurityVisionDB.from_dsn(dsn, key_case="upper") as db:
    rows = await db.fetch_all(query)
```

При этом `decoder`-функции применяются до преобразования ключей.

### Отладка SQL

```python
compiled = query.compile()
print(compiled.sql)
print(compiled.params)

print(query.to_sql(literal_binds=True))
```

`query.statement` возвращает обычный SQLAlchemy Core `Select`.

## Выполнение запросов

```python
async with SecurityVisionDB.from_dsn(
    "postgresql+asyncpg://user:password@host:5432/database"
) as db:
    rows = await db.fetch_all(query)
    first = await db.fetch_one(query)
    total = await db.count(query)
    value = await db.fetch_scalar(Attack.select(Attack.id).limit(1))
```

Можно передать готовый `AsyncEngine`:

```python
from sqlalchemy.ext.asyncio import create_async_engine

engine = create_async_engine(dsn, pool_pre_ping=True)
db = SecurityVisionDB(engine=engine)
```

`fetch_all` возвращает список словарей с ключами по label-ам выбранных свойств и применяет `decoder`-функции.

## Тесты

```bash
uv run pytest -q
uv run ruff check .
```

Интеграционный smoke-тест включается переменной окружения:

```bash
SV_TEST_DSN="postgresql+asyncpg://..." uv run pytest -q
```

## Пример

Полный пример модели `Attack` и построения запроса:

```bash
uv run python examples/attack_model.py
```

## Лицензия

Apache License 2.0. См. [LICENSE](LICENSE).
