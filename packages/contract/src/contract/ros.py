"""Wire Driver↔Agente: JSON del contrato dentro de `std_msgs/String`.

Topic de comandos (agente → driver): `AgentMessage`.
Topic de datos (driver → agente): `DriverMessage` (telemetría, capabilities o un comando
rechazado).
"""

from typing import Annotated, Literal

from pydantic import Field
from pydantic.dataclasses import dataclass

from .commands import CommandRejected, RobotCapabilities, RobotCommand
from .telemetry import Telemetry

__all__ = ["AgentMessage", "CapabilitiesRequest", "DriverMessage", "RobotCommand"]


@dataclass(frozen=True)
class CapabilitiesRequest:
    """El agente pide que el driver (re)publique sus capabilities."""

    message: Literal["capabilities_request"] = "capabilities_request"


type AgentMessage = Annotated[RobotCommand | CapabilitiesRequest, Field(discriminator="message")]

# Unión anidada: afuera por `message`, adentro por `kind` (telemetría) o `status` (capabilities).
type DriverMessage = Annotated[Telemetry | RobotCapabilities | CommandRejected, Field(discriminator="message")]
