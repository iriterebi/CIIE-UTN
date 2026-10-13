"""Serialización de los tipos del contrato (con TypeAdapter cacheado por tipo)."""

from functools import cache
from typing import Any

from pydantic import TypeAdapter


@cache
def adapter(tp: Any) -> TypeAdapter[Any]:
    """TypeAdapter cacheado para un tipo o alias `type` del contrato."""
    return TypeAdapter(tp)


def dump(obj: Any, tp: Any = None) -> Any:
    """`obj` como valor JSON-able. `tp`: tipo/alias a usar (default: `type(obj)`)."""
    return adapter(type(obj) if tp is None else tp).dump_python(obj, mode="json")


def dump_json(obj: Any, tp: Any = None) -> str:
    """`obj` como string JSON. `tp`: tipo/alias a usar (default: `type(obj)`)."""
    return adapter(type(obj) if tp is None else tp).dump_json(obj).decode()
