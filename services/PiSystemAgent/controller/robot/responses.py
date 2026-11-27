"""Vocabulario interno del agente: lo que sale del robot antes de traducirse a JSON-RPC.

Los descriptores de comandos y las capabilities viven en el contrato
(`contract.commands`); acá sólo quedan las respuestas y los errores de dominio.

Regla de correlación: el TIPO decide el sobre JSON-RPC. `DispatchOk`/`DispatchError`/
`Capabilities` son el resultado de un request del usuario y llevan `request_id`; todo
lo demás es output espontáneo del robot y sale como notification.
"""

import json
from typing import Final, override

from contract.commands import CommandRejected, KnownCapabilities, RobotCapabilities, RobotCommand
from contract.robot import RobotStatus

# Payload por defecto del ack de despacho: lo único afirmable es que el comando salió.
SENT_ACK = "mensaje enviado"


class InvalidCommandError(ValueError):
    """El comando no matchea ninguna capability anunciada por el robot (o no hay anuncio)."""


def invalid_command_error(capabilities: KnownCapabilities, cmd: RobotCommand) -> InvalidCommandError:
    """Error para un comando que `capabilities` no acepta: distingue un comando que el robot
    no declara de uno declarado con parámetros inválidos."""
    if capabilities.declares(cmd.name):
        return InvalidCommandError(f"parámetros inválidos para {cmd.name}: {json.dumps(cmd.params)}")
    return InvalidCommandError(f"comando desconocido: {cmd.name}")


class CapabilitiesUnavailableError(Exception):
    """El driver no respondió el pedido de capabilities a tiempo (o no hay driver)."""


class RobotResponse:
    """Algo que sale del robot hacia el usuario. `request_id` sólo lo setean las
    respuestas a un request."""

    request_id: Final[str | int | None]

    def __init__(self, request_id: str | int | None = None) -> None:
        self.request_id = request_id

    @override
    def __str__(self) -> str:
        return type(self).__name__


class StrRobotResponse(RobotResponse):
    """Output crudo del robot (ej. el "OK" del mock)."""

    text: Final[str]

    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text

    @override
    def __str__(self) -> str:
        return self.text


class CommandsDescriptionRobotResponse(RobotResponse):
    """El robot anunció capabilities nuevas → notification `command.update`."""

    capabilities: Final[KnownCapabilities]

    def __init__(self, capabilities: KnownCapabilities) -> None:
        super().__init__()
        self.capabilities = capabilities


class CommandRejectedRobotResponse(RobotResponse):
    """El robot rechazó un comando (firmware o driver) → notification `command.rejected`."""

    rejection: Final[CommandRejected]

    def __init__(self, rejection: CommandRejected) -> None:
        super().__init__()
        self.rejection = rejection


class StatusRobotResponse(RobotResponse):
    """Snapshot de estado. Lo produce el loop periódico de la strategy (latido) y,
    en `Ros2Controller`, también el controlador en cuanto llega telemetría nueva."""

    status: Final[RobotStatus]

    def __init__(self, status: RobotStatus) -> None:
        super().__init__()
        self.status = status


class CapabilitiesRobotResponse(RobotResponse):
    """Resultado de `capabilities.get` (known o unknown) → JsonRpcSuccess."""

    capabilities: Final[RobotCapabilities]

    def __init__(self, request_id: str | int, capabilities: RobotCapabilities) -> None:
        super().__init__(request_id)
        self.capabilities = capabilities


class DispatchOkRobotResponse(RobotResponse):
    """El comando se validó y salió. NO afirma que el robot lo haya ejecutado."""

    method: Final[str]
    detail: Final[str]
    commands_count: Final[int | None]

    def __init__(
        self,
        request_id: str | int,
        method: str,
        detail: str = SENT_ACK,
        commands_count: int | None = None,
    ) -> None:
        super().__init__(request_id)
        self.method = method
        self.detail = detail
        self.commands_count = commands_count

    @override
    def __str__(self) -> str:
        return self.detail


class DispatchErrorRobotResponse(RobotResponse):
    """El request no se pudo atender: inválido, sin capabilities o falló el transporte."""

    method: Final[str]
    error: Final[Exception]

    def __init__(self, request_id: str | int | None, method: str, error: Exception) -> None:
        super().__init__(request_id)
        self.method = method
        self.error = error

    @override
    def __str__(self) -> str:
        return str(self.error)
