"""Mensajes de control que no son JSON-RPC (heartbeat, avisos de la Api al usuario)."""

from typing import Literal

from pydantic import Field
from pydantic.dataclasses import dataclass

from .export import export_ts


@export_ts
@dataclass(frozen=True)
class Ping:
    type: Literal["ping"] = "ping"


@export_ts
@dataclass(frozen=True)
class Pong:
    type: Literal["pong"] = "pong"


@export_ts
@dataclass(frozen=True)
class RobotAvailability:
    """Api → usuario. `message` se omite del wire cuando es None."""

    status: Literal["robot_disconnected", "robot_reconnected", "robot_unavailable"]
    message: str | None = Field(default=None, exclude_if=lambda v: v is None)


@export_ts
@dataclass(frozen=True)
class UserError:
    """Api → usuario: payload/JSON inválido (y errores de auth, de forma intacta)."""

    message: str
    status: Literal["error"] = "error"
