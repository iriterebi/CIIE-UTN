"""Mensajes que viajan Pi → Api → Web: respuestas JSON-RPC y notificaciones del robot."""

from typing import Annotated, Any, Literal

from pydantic import Discriminator, Tag
from pydantic.dataclasses import dataclass

from .commands import CommandRejected, KnownCapabilities, RobotCapabilities
from .export import export_ts
from .jsonrpc import JsonRpcFailure
from .telemetry import Telemetry

CAPABILITIES_METHOD = "capabilities.get"
"""Método reservado: lo responde el agente, no el robot. No choca con los comandos
del robot (la gramática de comandos de `robots.toml` sólo admite `[a-z_]`)."""


@export_ts
@dataclass(frozen=True)
class RobotStatus:
    status: Literal["online", "disconnected"]
    mock: bool
    node: str | None
    telemetry: Telemetry | None  # None mientras no llegó ninguna lectura


@export_ts
@dataclass(frozen=True)
class DispatchResult:
    """El comando se validó y salió. NO afirma que el robot lo haya ejecutado."""

    method: str
    response: str
    commands_count: int | None
    status: Literal["ok"] = "ok"


def _field(value: Any, name: str) -> Any:
    return value.get(name) if isinstance(value, dict) else getattr(value, name, None)


def _result_tag(value: Any) -> str:
    return "capabilities" if _field(value, "message") == "capabilities" else "dispatch"


type CommandResult = Annotated[
    Annotated[DispatchResult, Tag("dispatch")] | Annotated[RobotCapabilities, Tag("capabilities")],
    Discriminator(_result_tag),
]
export_ts(CommandResult)


@export_ts
@dataclass(frozen=True)
class JsonRpcSuccess:
    result: CommandResult
    id: str | int
    jsonrpc: Literal["2.0"] = "2.0"


@export_ts
@dataclass(frozen=True)
class StatusUpdate:
    params: RobotStatus
    method: Literal["status.update"] = "status.update"
    jsonrpc: Literal["2.0"] = "2.0"


@export_ts
@dataclass(frozen=True)
class CommandUpdate:
    """El agente recibió un anuncio de capabilities nuevo."""

    params: KnownCapabilities
    method: Literal["command.update"] = "command.update"
    jsonrpc: Literal["2.0"] = "2.0"


@export_ts
@dataclass(frozen=True)
class CommandRejectedUpdate:
    """El robot rechazó un comando (firmware o driver). Sin `id`: el firmware no lo conoce."""

    params: CommandRejected
    method: Literal["command.rejected"] = "command.rejected"
    jsonrpc: Literal["2.0"] = "2.0"


@export_ts
@dataclass(frozen=True)
class RobotOutputParams:
    data: str


@export_ts
@dataclass(frozen=True)
class RobotOutput:
    params: RobotOutputParams
    method: Literal["robot.output"] = "robot.output"
    jsonrpc: Literal["2.0"] = "2.0"


def _robot_message_tag(value: Any) -> str | None:
    method = _field(value, "method")
    if method is not None:
        return method
    if _field(value, "error") is not None:
        return "failure"
    if _field(value, "result") is not None:
        return "success"
    return None


type RobotMessage = Annotated[
    Annotated[JsonRpcSuccess, Tag("success")]
    | Annotated[JsonRpcFailure, Tag("failure")]
    | Annotated[StatusUpdate, Tag("status.update")]
    | Annotated[CommandUpdate, Tag("command.update")]
    | Annotated[CommandRejectedUpdate, Tag("command.rejected")]
    | Annotated[RobotOutput, Tag("robot.output")],
    Discriminator(_robot_message_tag),
]
export_ts(RobotMessage)
