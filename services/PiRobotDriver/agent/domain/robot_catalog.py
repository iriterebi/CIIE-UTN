"""Catálogo de robots: código que anuncia el firmware (`robot=<código>`) → capabilities.

Se carga de `robots.toml`, que mantenemos nosotros. Cualquier error del archivo es fatal
(`RobotCatalogError`): mejor que el driver no arranque a que exponga una lista incompleta.
Puro: no importa rclpy ni serial, para poder testearlo en el host.
"""

import re
import tomllib
from pathlib import Path

from contract.commands import (
    CommandDescriptor, KnownCapabilities, LiteralCommandDescriptor, ToggleCommandDescriptor,
    TypedCommandDescriptor, UnknownCapabilities,
)

type RobotCatalog = dict[str, KnownCapabilities]

# Relativo al directorio del servicio, desde donde arranca start.sh. Se cambia con ROBOTS_FILE.
DEFAULT_ROBOTS_FILE = "robots.toml"

# Consulta interna del código (driver → firmware): no puede ser un comando del catálogo.
RESERVED_COMMAND = "robot"

_CODE_RE = re.compile(r"[A-Za-z0-9_-]+")
_ITEM_RE = re.compile(r"(?:<(?P<descriptor>[^>]+)>)?(?P<meta>[a-z_]+)")
_DESCRIPTOR_RE = re.compile(r"(?P<classifier>[a-z]+):(?P<arg>[a-z_|]+)")


class RobotCatalogError(ValueError):
    """`robots.toml` inválido. El mensaje nombra el código y el ítem con problemas."""


def parse_command_item(item: str) -> CommandDescriptor | None:
    """Un ítem del mini-lenguaje (`restart`, `<toggle:start|stop>play`,
    `<type:ufloat>motor_speed`), o None si no es válido."""
    match = _ITEM_RE.fullmatch(item)
    if match is None:
        return None
    meta, descriptor = match["meta"], match["descriptor"]
    if descriptor is None:
        return LiteralCommandDescriptor(command=meta)
    inner = _DESCRIPTOR_RE.fullmatch(descriptor)
    if inner is None:
        return None
    match inner["classifier"], inner["arg"].split("|"):
        case "toggle", [on, off] if on and off:
            return ToggleCommandDescriptor(
                meta_name=meta,
                true=LiteralCommandDescriptor(command=on),
                false=LiteralCommandDescriptor(command=off),
            )
        case "type", ["uint"]:
            return TypedCommandDescriptor(command=meta, type="uint")
        case "type", ["float"]:
            return TypedCommandDescriptor(command=meta, type="float")
        case "type", ["ufloat"]:
            return TypedCommandDescriptor(command=meta, type="ufloat")
        case _:
            return None


def _command_names(descriptor: CommandDescriptor) -> list[str]:
    match descriptor:
        case ToggleCommandDescriptor():
            return [descriptor.true.command, descriptor.false.command]
        case LiteralCommandDescriptor() | TypedCommandDescriptor():
            return [descriptor.command]


def parse_command_items(items: list[str], kind: str) -> KnownCapabilities:
    """Capabilities de una lista de ítems. Levanta `ValueError` ante un ítem inválido, el
    comando reservado `robot` o un comando repetido."""
    commands: list[CommandDescriptor] = []
    seen: set[str] = set()
    for item in items:
        descriptor = parse_command_item(item)
        if descriptor is None:
            raise ValueError(f"descriptor de comando inválido: {item!r}")
        for name in _command_names(descriptor):
            if name == RESERVED_COMMAND:
                raise ValueError(f"{item!r} usa el comando reservado {RESERVED_COMMAND!r}")
            if name in seen:
                raise ValueError(f"comando duplicado {name!r} en {item!r}")
            seen.add(name)
        commands.append(descriptor)
    return KnownCapabilities(kind=kind, commands=commands)


def load_robot_catalog(path: Path) -> RobotCatalog:
    """Carga y valida `robots.toml`. Levanta `RobotCatalogError` ante cualquier error."""
    try:
        with path.open("rb") as f:
            data = tomllib.load(f)
    except OSError as e:
        raise RobotCatalogError(f"no se pudo leer {path}: {e}") from e
    except tomllib.TOMLDecodeError as e:
        raise RobotCatalogError(f"{path} no es TOML válido: {e}") from e

    robots = data.get("robots")
    if not isinstance(robots, dict) or not robots:
        raise RobotCatalogError(f"{path} no define ningún robot (falta la tabla [robots.<código>])")

    catalog: RobotCatalog = {}
    for code, entry in robots.items():
        if not _CODE_RE.fullmatch(code):
            raise RobotCatalogError(f"código {code!r}: sólo se admiten letras, dígitos, '_' y '-'")
        if not isinstance(entry, dict):
            raise RobotCatalogError(f"código {code!r}: debe ser una tabla con kind y commands")
        kind = entry.get("kind")
        if not isinstance(kind, str) or not kind:
            raise RobotCatalogError(f"código {code!r}: falta 'kind' o está vacío")
        items = entry.get("commands")
        if not isinstance(items, list) or not items or not all(isinstance(i, str) for i in items):
            raise RobotCatalogError(f"código {code!r}: 'commands' debe ser una lista no vacía de textos")
        try:
            catalog[code] = parse_command_items(items, kind)
        except ValueError as e:
            raise RobotCatalogError(f"código {code!r}: {e}") from e
    return catalog


def load_robot_catalog_or_exit(path: str | Path) -> RobotCatalog:
    """`load_robot_catalog` para los entry points: un archivo inválido corta el arranque
    con `SystemExit` y un mensaje claro, antes de inicializar rclpy."""
    try:
        return load_robot_catalog(Path(path))
    except RobotCatalogError as e:
        raise SystemExit(f"robots.toml inválido: {e}") from e


def capabilities_for(catalog: RobotCatalog, code: str) -> KnownCapabilities | UnknownCapabilities:
    """Capabilities del código, o `UnknownCapabilities` si no está en el catálogo."""
    return catalog.get(code) or UnknownCapabilities()
