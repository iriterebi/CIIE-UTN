"""Registro de tipos del contrato que se exportan a TypeScript (WebClient)."""

import importlib
import json
from typing import Any

from pydantic import TypeAdapter
from pydantic.json_schema import GenerateJsonSchema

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


# Módulos que registran tipos con export_ts (se importan antes de armar el schema).
_MODULES = (
    "contract.telemetry", "contract.commands", "contract.ros",
    "contract.jsonrpc", "contract.robot", "contract.control",
)


class _NoFieldTitles(GenerateJsonSchema):
    """Sin `title` por campo: evita alias TS ruidosos (`Kind1`, `TensionG`)."""

    def field_title_should_be_set(self, schema: Any) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        return False


def build_schema() -> dict[str, Any]:
    """Un único JSON Schema con un `$defs` por cada tipo registrado con export_ts."""
    for module in _MODULES:
        importlib.import_module(module)

    defs: dict[str, Any] = {}
    for name, obj in _REGISTRY.items():
        schema = TypeAdapter(obj).json_schema(
            mode="validation", schema_generator=_NoFieldTitles, ref_template="#/$defs/{model}",
        )
        defs.update(schema.pop("$defs", {}))
        defs.setdefault(name, schema)

    # En modo validation los discriminadores con default salen opcionales; para que TS
    # pueda hacer narrowing (`kind: "mruv"`), todo campo `const` es obligatorio.
    for definition in defs.values():
        consts = [k for k, v in definition.get("properties", {}).items() if "const" in v]
        if consts:
            definition["required"] = sorted(set(definition.get("required", [])) | set(consts))

    return {"title": "Contract", "type": "object", "additionalProperties": False, "$defs": defs}


def main() -> None:
    print(json.dumps(build_schema(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    # `python -m contract.export` corre este archivo como `__main__`, con un _REGISTRY
    # propio y vacío: hay que usar el del módulo `contract.export` real.
    from contract.export import main as _main

    _main()
