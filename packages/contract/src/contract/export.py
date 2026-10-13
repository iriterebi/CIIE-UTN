"""Registro de tipos del contrato que se exportan a TypeScript (WebClient)."""

from typing import Any

_REGISTRY: dict[str, Any] = {}


def export_ts[T](obj: T) -> T:
    """Marca `obj` (dataclass o alias `type`) para exportarlo a TS y lo devuelve.

    Sirve como decorador (`@export_ts`) y como llamada (`export_ts(Alias)`).
    """
    name = getattr(obj, "__name__", None)
    if not isinstance(name, str) or not name:
        raise TypeError(f"export_ts necesita un objeto con __name__: {obj!r}")
    previous = _REGISTRY.get(name)
    if previous is not None and previous is not obj:
        raise ValueError(f"export_ts: nombre duplicado {name!r}")
    _REGISTRY[name] = obj
    return obj


def registered() -> dict[str, Any]:
    """Copia del registro (nombre → tipo)."""
    return dict(_REGISTRY)
