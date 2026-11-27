"""Tests del adapter JSON-RPC: despacho y traducción a RobotMessage del contrato."""

import asyncio

import pytest

from contract.commands import CommandRejected, KnownCapabilities, RobotCommand, UnknownCapabilities
from contract.jsonrpc import JsonRpcFailure, JsonRpcRequest
from contract.robot import CommandUpdate, JsonRpcSuccess, RobotOutput, RobotStatus, StatusUpdate

from controller.json_rpc import dispatch, parse_command, to_jsonrpc, to_wire
from controller.robot.responses import (
    SENT_ACK, CapabilitiesRobotResponse, CommandRejectedRobotResponse, CommandsDescriptionRobotResponse,
    DispatchErrorRobotResponse, DispatchOkRobotResponse, InvalidCommandError,
    RobotResponse, StatusRobotResponse, StrRobotResponse,
)

CAPS = KnownCapabilities(kind="arm", commands=[])


class FakeRobot:
    """Doble del controlador: registra lo despachado y puede fallar a pedido."""

    def __init__(self, raises: Exception | None = None, capabilities=CAPS):
        self.sent: list[RobotCommand] = []
        self.sequences: list[list[str]] = []
        self.raises = raises
        self.capabilities = capabilities

    def send_command(self, cmd: RobotCommand) -> None:
        if self.raises is not None:
            raise self.raises
        self.sent.append(cmd)

    def execute_sequence(self, commands: list[str]) -> None:
        if self.raises is not None:
            raise self.raises
        self.sequences.append(commands)

    def request_capabilities(self, timeout: float = 2.0):
        return self.capabilities


def _req(**kwargs) -> JsonRpcRequest:
    return JsonRpcRequest(**kwargs)


def _run(coro):
    return asyncio.run(coro)


# --- parse_command ---

def test_parse_command_requires_id_and_ignores_extras():
    cmd = parse_command('{"jsonrpc":"2.0","method":"start","id":1,"access_token":"x"}')
    assert cmd == JsonRpcRequest(method="start", id=1)


# --- dispatch ---

def test_dispatch_method_is_the_command_and_params_its_params():
    robot = FakeRobot()
    resp = _run(dispatch(_req(method="motor_speed", params={"value": 5}, id=7), robot))
    assert robot.sent == [RobotCommand(name="motor_speed", params={"value": 5})]
    assert isinstance(resp, DispatchOkRobotResponse)
    assert (resp.request_id, resp.method, resp.detail) == (7, "motor_speed", SENT_ACK)


def test_dispatch_invalid_command_returns_error():
    resp = _run(dispatch(_req(method="jump", id=1), FakeRobot(raises=InvalidCommandError("x"))))
    assert isinstance(resp, DispatchErrorRobotResponse)
    assert resp.request_id == 1


def test_dispatch_nested_params_is_invalid_params():
    resp = _run(dispatch(_req(method="start", params={"x": {"y": 1}}, id=2), FakeRobot()))
    assert isinstance(resp, DispatchErrorRobotResponse)
    assert to_wire(resp)["error"]["code"] == -32602


def test_dispatch_transport_failure_returns_error():
    resp = _run(dispatch(_req(method="start", id=1), FakeRobot(raises=ConnectionError("down"))))
    assert to_wire(resp)["error"]["code"] == -32603


def test_dispatch_execute_sequence():
    robot = FakeRobot()
    resp = _run(dispatch(_req(method="execute_sequence", params={"commands": ["start", "stop"]}, id=3), robot))
    assert robot.sequences == [["start", "stop"]]
    assert resp.commands_count == 2


@pytest.mark.parametrize("commands", ["start", [1, 2]])
def test_dispatch_execute_sequence_rejects_non_string_list(commands):
    resp = _run(dispatch(_req(method="execute_sequence", params={"commands": commands}, id=3), FakeRobot()))
    assert to_wire(resp)["error"]["code"] == -32602


def test_dispatch_never_raises_on_unexpected_exception():
    resp = _run(dispatch(_req(method="start", id=1), FakeRobot(raises=RuntimeError("bug"))))
    assert to_wire(resp)["error"]["code"] == -32603


def test_dispatch_capabilities_get_returns_known_or_unknown():
    known = _run(dispatch(_req(method="capabilities.get", id=4), FakeRobot()))
    assert isinstance(known, CapabilitiesRobotResponse) and known.capabilities == CAPS
    unknown = _run(dispatch(_req(method="capabilities.get", id=5), FakeRobot(capabilities=UnknownCapabilities())))
    assert to_wire(unknown)["result"] == {"status": "unknown", "message": "capabilities"}


def test_dispatch_capabilities_timeout_is_robot_unavailable():
    resp = _run(dispatch(_req(method="capabilities.get", id=6), FakeRobot(capabilities=None)))
    wire = to_wire(resp)
    assert wire["error"]["code"] == -32000
    assert wire["id"] == 6


def test_capabilities_get_is_not_sent_to_the_robot():
    robot = FakeRobot()
    _run(dispatch(_req(method="capabilities.get", id=1), robot))
    assert robot.sent == []


# --- to_jsonrpc / to_wire ---

def test_dispatch_ok_becomes_success_without_error_key():
    wire = to_wire(DispatchOkRobotResponse(7, "start"))
    assert wire == {"result": {"method": "start", "response": SENT_ACK, "commands_count": None, "status": "ok"},
                    "id": 7, "jsonrpc": "2.0"}


def test_dispatch_error_becomes_failure_without_result_key():
    wire = to_wire(DispatchErrorRobotResponse(3, "jump", InvalidCommandError("comando desconocido: jump")))
    assert wire == {"error": {"code": -32602, "message": "comando desconocido: jump"}, "id": 3, "jsonrpc": "2.0"}
    assert isinstance(to_jsonrpc(DispatchErrorRobotResponse(3, "x", ValueError("v"))), JsonRpcFailure)


def test_notifications_have_no_id():
    status = RobotStatus(status="online", mock=True, node=None, telemetry=None)
    for resp, cls in [
        (StatusRobotResponse(status), StatusUpdate),
        (CommandsDescriptionRobotResponse(CAPS), CommandUpdate),
        (StrRobotResponse("OK"), RobotOutput),
    ]:
        assert isinstance(to_jsonrpc(resp), cls)
        assert "id" not in to_wire(resp)


def test_capabilities_response_is_success():
    assert isinstance(to_jsonrpc(CapabilitiesRobotResponse(1, CAPS)), JsonRpcSuccess)


def test_unknown_response_type_falls_back_to_robot_output():
    assert to_wire(RobotResponse()) == {"params": {"data": "RobotResponse"}, "method": "robot.output", "jsonrpc": "2.0"}


def test_command_rejected_wire():
    wire = to_wire(CommandRejectedRobotResponse(CommandRejected(command="motor_speed", reason="barrido en curso")))
    assert wire == {
        "jsonrpc": "2.0", "method": "command.rejected",
        "params": {"command": "motor_speed", "reason": "barrido en curso", "message": "command_rejected"},
    }
