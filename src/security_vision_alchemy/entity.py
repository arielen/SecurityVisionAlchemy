from __future__ import annotations

from typing import Any, ClassVar

from .exceptions import QueryError
from .properties import Property


class EntityMeta(type):
    def __new__(mcls, name: str, bases: tuple[type, ...], namespace: dict[str, Any]):
        cls = super().__new__(mcls, name, bases, namespace)

        properties: dict[str, Property] = {}
        for base in bases:
            properties.update(getattr(base, "__properties__", {}))

        for attr_name, value in namespace.items():
            if isinstance(value, Property):
                properties[attr_name] = value

        cls.__properties__ = properties
        by_id: dict[int, Property] = {}
        for prop in properties.values():
            by_id.setdefault(prop.id, prop)
        cls.__properties_by_id__ = by_id
        return cls


class Entity(metaclass=EntityMeta):
    """Base class for declarative SecurityVision entity models."""

    __type_id__: ClassVar[int] = 0
    __properties__: ClassVar[dict[str, Property]]
    __properties_by_id__: ClassVar[dict[int, Property]]

    @classmethod
    def select(cls, *selections: Any):
        from .query import Query

        return Query(cls, selections)

    @classmethod
    def properties(cls) -> tuple[Property, ...]:
        return tuple(cls.__properties__.values())

    @classmethod
    def get_property(cls, name_or_id: str | int) -> Property:
        if isinstance(name_or_id, str):
            try:
                return cls.__properties__[name_or_id]
            except KeyError as exc:
                raise QueryError(f"Entity {cls.__name__} has no property {name_or_id!r}") from exc
        try:
            return cls.__properties_by_id__[name_or_id]
        except KeyError as exc:
            raise QueryError(f"Entity {cls.__name__} has no property with id={name_or_id}") from exc
