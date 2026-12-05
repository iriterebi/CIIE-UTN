"""Comandos del robot: el comando que se envía y los descriptores con que el robot
anuncia qué acepta (capabilities). El driver es la fuente de verdad: traduce el código de
robot que anuncia el firmware (`robot=<código>`) con su `robots.toml` y lo publica como
`KnownCapabilities`.
"""

import math
from dataclasses import field
from typing import Annotated, Literal

from pydantic import Field
from pydantic.dataclasses import dataclass

from .export import export_ts


@dataclass(frozen=True)
class RobotCommand:
    """Comando hacia el robot (agente → driver). Tipados: `params == {"value": v}`."""

    name: str
    params: dict[str, int | float | str | bool] = field(default_factory=dict)
    message: Literal["command"] = "command"


@export_ts
@dataclass(frozen=True)
class LiteralCommandDescriptor:
    """Comando sin parámetros. `accepts` exige además `params` vacío: es más estricto que
    la spec, deliberadamente."""

    command: str
    _type: Literal["literal"] = "literal"

    def accepts(self, cmd: RobotCommand) -> bool:
        return cmd.name == self.command and not cmd.params

    def command_names(self) -> list[str]:
        return [self.command]


@export_ts
@dataclass(frozen=True)
class ToggleCommandDescriptor:
    """Par de comandos (ej. start/stop). `meta_name` (ej. "play") NO es un comando."""

    meta_name: str
    true: LiteralCommandDescriptor
    false: LiteralCommandDescriptor
    _type: Literal["toggle"] = "toggle"

    def accepts(self, cmd: RobotCommand) -> bool:
        return self.true.accepts(cmd) or self.false.accepts(cmd)

    def command_names(self) -> list[str]:
        return [self.true.command, self.false.command]


@export_ts
@dataclass(frozen=True)
class TypedCommandDescriptor:
    """Comando con un valor: `RobotCommand(name=command, params={"value": v})`."""

    command: str
    type: Literal["uint", "float", "ufloat"]
    _type: Literal["typed-literal"] = "typed-literal"

    def accepts(self, cmd: RobotCommand) -> bool:
        if cmd.name != self.command or set(cmd.params) != {"value"}:
            return False
        value = cmd.params["value"]
        if isinstance(value, bool):  # bool es subclase de int: no cuenta como número
            return False
        match self.type:
            case "uint":
                return isinstance(value, int) and value >= 0
            case "float":
                return isinstance(value, (int, float)) and math.isfinite(value)
            case "ufloat":
                return isinstance(value, (int, float)) and math.isfinite(value) and value >= 0

    def command_names(self) -> list[str]:
        return [self.command]


type CommandDescriptor = Annotated[
    LiteralCommandDescriptor | ToggleCommandDescriptor | TypedCommandDescriptor,
    Field(discriminator="_type"),
]
export_ts(CommandDescriptor)


@export_ts
@dataclass(frozen=True)
class KnownCapabilities:
    kind: str  # tipo de robot (mismo valor que Telemetry.kind)
    commands: list[CommandDescriptor]
    status: Literal["known"] = "known"
    message: Literal["capabilities"] = "capabilities"

    def accepts(self, cmd: RobotCommand) -> bool:
        return any(d.accepts(cmd) for d in self.commands)

    def declares(self, name: str) -> bool:
        """True si algún descriptor declara el comando `name`, aunque sus params no valgan
        (distingue "comando desconocido" de "parámetros inválidos")."""
        return any(name in d.command_names() for d in self.commands)


@export_ts
@dataclass(frozen=True)
class UnknownCapabilities:
    """El driver todavía no recibió el anuncio del firmware."""

    status: Literal["unknown"] = "unknown"
    message: Literal["capabilities"] = "capabilities"


type RobotCapabilities = Annotated[KnownCapabilities | UnknownCapabilities, Field(discriminator="status")]
export_ts(RobotCapabilities)


@export_ts
@dataclass(frozen=True)
class CommandRejected:
    """El robot rechazó un comando: lo respondió el firmware con `error=` o el driver no lo
    pudo traducir. `command` puede venir vacío (ej. `error=:linea vacia`)."""

    command: str
    reason: str
    message: Literal["command_rejected"] = "command_rejected"
