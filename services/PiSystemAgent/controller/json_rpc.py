"""Adapter JSON-RPC 2.0 del agente: despacha requests y traduce RobotResponse al
`RobotMessage` del contrato (`contract.robot`)."""

import asyncio
import logging
from typing import Any

from contract.commands import RobotCommand
from contract.jsonrpc import ErrorCode, JsonRpcErrorBody, JsonRpcFailure, JsonRpcRequest
from contract.robot import (
    CAPABILITIES_METHOD, CommandRejectedUpdate, CommandUpdate, DispatchResult, JsonRpcSuccess,
    RobotMessage, RobotOutput, RobotOutputParams, StatusUpdate,
)
from contract.wire import adapter

from .robot.responses import (
    CapabilitiesRobotResponse, CapabilitiesUnavailableError, CommandRejectedRobotResponse,
    CommandsDescriptionRobotResponse,
    DispatchErrorRobotResponse, DispatchOkRobotResponse, RobotResponse, StatusRobotResponse,
    StrRobotResponse,
)

logger = logging.getLogger(__name__)


def parse_command(raw: str) -> JsonRpcRequest:
    """Valida un string JSON como request JSON-RPC. Levanta `ValidationError`."""
    return adapter(JsonRpcRequest).validate_json(raw)


async def dispatch(command: JsonRpcRequest, robot: Any) -> RobotResponse:
    """Atiende un request y devuelve SÓLO su resultado (nunca levanta).

    - `capabilities.get`: lo responde el agente (pide al driver si no las tiene).
    - `execute_sequence`: `params.commands` es una lista de nombres de comando.
    - cualquier otro método: `RobotCommand(name=method, params=params)`.
    """
    loop = asyncio.get_running_loop()
    try:
        if command.method == CAPABILITIES_METHOD:
            capabilities = await loop.run_in_executor(None, robot.request_capabilities)
            if capabilities is None:
                raise CapabilitiesUnavailableError("capabilities no disponibles")
            return CapabilitiesRobotResponse(command.id, capabilities)

        if command.method == "execute_sequence":
            commands = command.params.get("commands", [])
            if not isinstance(commands, list) or not all(isinstance(c, str) for c in commands):
                raise ValueError("'commands' debe ser una lista de strings")
            await loop.run_in_executor(None, robot.execute_sequence, commands)
            return DispatchOkRobotResponse(command.id, command.method, commands_count=len(commands))

        robot_command = RobotCommand(name=command.method, params=command.params)  # ValidationError ⊂ ValueError
        await loop.run_in_executor(None, robot.send_command, robot_command)
        return DispatchOkRobotResponse(command.id, command.method)

    except (ValueError, ConnectionError, OSError, CapabilitiesUnavailableError) as e:
        logger.error("Error despachando '%s': %s", command.method, e)
        return DispatchErrorRobotResponse(command.id, command.method, e)

    except Exception as e:  # noqa: BLE001 — "nunca levanta" es un invariante absoluto
        # Una excepción que escape de acá sube por OutboxLocalStrategy.send hasta el
        # TaskGroup de MicroCore y mata el agente entero.
        logger.exception("Fallo inesperado despachando '%s'", command.method)
        return DispatchErrorRobotResponse(command.id, command.method, e)


def _error_code(error: Exception) -> int:
    if isinstance(error, CapabilitiesUnavailableError):
        return ErrorCode.ROBOT_UNAVAILABLE
    if isinstance(error, ValueError):  # incluye InvalidCommandError y ValidationError
        return ErrorCode.INVALID_PARAMS
    return ErrorCode.INTERNAL_ERROR


def to_jsonrpc(resp: RobotResponse) -> RobotMessage:
    """Traduce un RobotResponse al sobre del contrato. El TIPO decide el sobre."""
    if isinstance(resp, DispatchOkRobotResponse):
        assert resp.request_id is not None
        return JsonRpcSuccess(
            result=DispatchResult(method=resp.method, response=resp.detail, commands_count=resp.commands_count),
            id=resp.request_id,
        )
    if isinstance(resp, CapabilitiesRobotResponse):
        assert resp.request_id is not None
        return JsonRpcSuccess(result=resp.capabilities, id=resp.request_id)
    if isinstance(resp, DispatchErrorRobotResponse):
        return JsonRpcFailure(
            error=JsonRpcErrorBody(code=_error_code(resp.error), message=str(resp.error)),
            id=resp.request_id,
        )
    if isinstance(resp, CommandsDescriptionRobotResponse):
        return CommandUpdate(params=resp.capabilities)
    if isinstance(resp, StatusRobotResponse):
        return StatusUpdate(params=resp.status)
    if isinstance(resp, CommandRejectedRobotResponse):
        return CommandRejectedUpdate(params=resp.rejection)
    if isinstance(resp, StrRobotResponse):
        return RobotOutput(params=RobotOutputParams(data=resp.text))

    logger.warning("RobotResponse sin traducción específica: %s", type(resp).__name__)
    return RobotOutput(params=RobotOutputParams(data=str(resp)))


def to_wire(resp: RobotResponse) -> dict[str, Any]:
    """`to_jsonrpc` serializado a un dict JSON-able (lo que viaja por el WS)."""
    return adapter(RobotMessage).dump_python(to_jsonrpc(resp), mode="json")
