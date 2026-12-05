import pytest
from pydantic import ValidationError

from contract.commands import CommandRejected, KnownCapabilities, UnknownCapabilities
from contract.jsonrpc import ErrorCode, JsonRpcErrorBody, JsonRpcFailure, JsonRpcRequest
from contract.robot import (
    CAPABILITIES_METHOD, CommandRejectedUpdate, CommandUpdate, DispatchResult, JsonRpcSuccess,
    RobotMessage, RobotOutput, RobotOutputParams, RobotStatus, StatusUpdate,
)
from contract.telemetry import DummyTelemetry
from contract.wire import adapter, dump


def test_request_ignores_extras_and_requires_id():
    req = adapter(JsonRpcRequest).validate_python(
        {"jsonrpc": "2.0", "method": "start", "id": 1, "access_token": "t", "robot_id": "r"})
    assert dump(req) == {"method": "start", "id": 1, "params": {}, "jsonrpc": "2.0"}
    with pytest.raises(ValidationError):
        adapter(JsonRpcRequest).validate_python({"jsonrpc": "2.0", "method": "start"})
    with pytest.raises(ValidationError):
        adapter(JsonRpcRequest).validate_python({"jsonrpc": "1.0", "method": "start", "id": 1})


def test_success_has_no_error_and_failure_has_no_result():
    ok = JsonRpcSuccess(result=DispatchResult(method="start", response="mensaje enviado", commands_count=None), id=3)
    assert dump(ok, RobotMessage) == {
        "result": {"method": "start", "response": "mensaje enviado", "commands_count": None, "status": "ok"},
        "id": 3, "jsonrpc": "2.0",
    }
    ko = JsonRpcFailure(error=JsonRpcErrorBody(code=ErrorCode.INVALID_PARAMS, message="x"), id=None)
    assert dump(ko, RobotMessage) == {"error": {"code": -32602, "message": "x"}, "id": None, "jsonrpc": "2.0"}


def test_notifications_have_no_id():
    status = StatusUpdate(params=RobotStatus(status="online", mock=False, node="n", telemetry=DummyTelemetry(valor=1.5)))
    data = dump(status, RobotMessage)
    assert "id" not in data
    assert data["method"] == "status.update"
    assert data["params"]["telemetry"] == {"valor": 1.5, "kind": "dummy", "message": "telemetry"}


@pytest.mark.parametrize("msg,cls", [
    ({"jsonrpc": "2.0", "result": {"status": "ok", "method": "m", "response": "r", "commands_count": 2}, "id": 1}, JsonRpcSuccess),
    ({"jsonrpc": "2.0", "result": {"status": "unknown", "message": "capabilities"}, "id": 2}, JsonRpcSuccess),
    ({"jsonrpc": "2.0", "error": {"code": -32000, "message": "x"}, "id": None}, JsonRpcFailure),
    ({"jsonrpc": "2.0", "method": "status.update", "params": {"status": "online", "mock": True, "node": None, "telemetry": None}}, StatusUpdate),
    ({"jsonrpc": "2.0", "method": "command.update", "params": {"kind": "arm", "commands": [], "status": "known", "message": "capabilities"}}, CommandUpdate),
    ({"jsonrpc": "2.0", "method": "robot.output", "params": {"data": "OK"}}, RobotOutput),
])
def test_robot_message_discriminates_all_variants(msg, cls):
    assert isinstance(adapter(RobotMessage).validate_python(msg), cls)


def test_command_result_discriminates_dispatch_vs_capabilities():
    ok = adapter(RobotMessage).validate_python(
        {"jsonrpc": "2.0", "result": {"kind": "arm", "commands": [], "status": "known", "message": "capabilities"}, "id": 9})
    assert isinstance(ok.result, KnownCapabilities)
    unk = adapter(RobotMessage).validate_python(
        {"jsonrpc": "2.0", "result": {"status": "unknown", "message": "capabilities"}, "id": 9})
    assert isinstance(unk.result, UnknownCapabilities)


@pytest.mark.parametrize("msg", [
    {"jsonrpc": "2.0", "method": "otra.cosa", "params": {}},
    {"jsonrpc": "2.0", "result": {"status": "ok"}, "id": 1},
    {"foo": 1},
])
def test_robot_message_rejects_unknown(msg):
    with pytest.raises(ValidationError):
        adapter(RobotMessage).validate_python(msg)


def test_robot_output_and_reserved_method():
    assert dump(RobotOutput(params=RobotOutputParams(data="OK")), RobotMessage) == {
        "params": {"data": "OK"}, "method": "robot.output", "jsonrpc": "2.0"}
    assert CAPABILITIES_METHOD == "capabilities.get"


def test_robot_message_command_rejected_notification():
    raw = {
        "jsonrpc": "2.0", "method": "command.rejected",
        "params": {"command": "", "reason": "linea vacia", "message": "command_rejected"},
    }
    msg = adapter(RobotMessage).validate_python(raw)
    assert isinstance(msg, CommandRejectedUpdate)
    assert msg.params == CommandRejected(command="", reason="linea vacia")
    assert adapter(RobotMessage).dump_python(msg, mode="json") == raw
