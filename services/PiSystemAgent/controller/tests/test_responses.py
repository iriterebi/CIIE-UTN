"""Tests del árbol RobotResponse (vocabulario interno antes de traducir a JSON-RPC)."""

from contract.commands import KnownCapabilities, UnknownCapabilities
from contract.robot import RobotStatus

from controller.robot.responses import (
    SENT_ACK, CapabilitiesRobotResponse, CapabilitiesUnavailableError,
    CommandsDescriptionRobotResponse, DispatchErrorRobotResponse, DispatchOkRobotResponse,
    InvalidCommandError, RobotResponse, StatusRobotResponse, StrRobotResponse,
)


def test_robot_response_has_no_request_id_by_default():
    assert RobotResponse().request_id is None
    assert StrRobotResponse("x").request_id is None


def test_dispatch_responses_carry_request_id():
    assert DispatchOkRobotResponse(5, "m").request_id == 5
    assert DispatchErrorRobotResponse("a", "m", ValueError("x")).request_id == "a"
    assert CapabilitiesRobotResponse(9, UnknownCapabilities()).request_id == 9


def test_dispatch_ok_defaults_to_sent_ack():
    resp = DispatchOkRobotResponse(1, "start")
    assert resp.detail == SENT_ACK
    assert str(resp) == SENT_ACK


def test_dispatch_ok_carries_commands_count():
    assert DispatchOkRobotResponse(1, "execute_sequence", commands_count=3).commands_count == 3


def test_contract_payloads():
    caps = KnownCapabilities(kind="arm", commands=[])
    assert CommandsDescriptionRobotResponse(caps).capabilities is caps
    status = RobotStatus(status="online", mock=True, node=None, telemetry=None)
    assert StatusRobotResponse(status).status is status


def test_str_responses_stringify():
    assert str(StrRobotResponse("hola")) == "hola"
    assert str(DispatchErrorRobotResponse(1, "m", ValueError("boom"))) == "boom"


def test_base_response_str_does_not_crash():
    assert str(RobotResponse()) == "RobotResponse"


def test_error_hierarchy():
    assert issubclass(InvalidCommandError, ValueError)
    assert not issubclass(CapabilitiesUnavailableError, ValueError)
