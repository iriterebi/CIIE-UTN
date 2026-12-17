"""Tests del controlador mock con el contrato."""

import threading

import pytest

from contract.commands import RobotCommand
from contract.telemetry import ArmTelemetry

from controller.robot.responses import CommandsDescriptionRobotResponse, InvalidCommandError, StrRobotResponse
from controller.robot.robot_mock_controller import MOCK_CAPABILITIES, RobotMockController


def test_announces_capabilities_on_connect():
    ctrl = RobotMockController()
    ctrl.connect()
    resp = ctrl.read_response()
    assert isinstance(resp, CommandsDescriptionRobotResponse)
    assert resp.capabilities == MOCK_CAPABILITIES
    assert [d._type for d in MOCK_CAPABILITIES.commands] == ["toggle", "literal", "typed-literal"]


def test_request_capabilities_returns_known():
    assert RobotMockController().request_capabilities() == MOCK_CAPABILITIES


def test_send_command_emits_robot_output():
    ctrl = RobotMockController()
    ctrl.connect()
    _ = ctrl.read_response()
    ctrl.send_command(RobotCommand(name="start"))
    resp = ctrl.read_response()
    assert isinstance(resp, StrRobotResponse) and resp.text == "OK"


@pytest.mark.parametrize("name", ["jump", "play"])
def test_send_command_rejects_unknown(name):
    ctrl = RobotMockController()
    ctrl.connect()
    with pytest.raises(InvalidCommandError):
        ctrl.send_command(RobotCommand(name=name))


def test_get_status_carries_arm_telemetry():
    status = RobotMockController().get_status()
    assert status.mock is True and status.status == "online"
    assert isinstance(status.telemetry, ArmTelemetry)


def test_stop_reading_unblocks():
    ctrl = RobotMockController()
    ctrl.connect()
    ctrl.stop_reading()
    _ = ctrl.read_response()  # capabilities
    assert ctrl.read_response() is None


def test_survives_disconnect_reconnect_cycle():
    """Finding 1: connect() resetea la cola; un None huérfano no debe sobrevivir."""
    ctrl = RobotMockController()
    ctrl.connect()
    _ = ctrl.read_response()
    ctrl.stop_reading()
    assert ctrl.read_response() is None
    ctrl.disconnect()

    ctrl.connect()
    assert isinstance(ctrl.read_response(), CommandsDescriptionRobotResponse)

    got: list = []
    unblocked = threading.Event()

    def reader():
        got.append(ctrl.read_response())
        unblocked.set()

    threading.Thread(target=reader, daemon=True).start()
    assert not unblocked.wait(timeout=0.2)
    ctrl.send_command(RobotCommand(name="start"))
    assert unblocked.wait(timeout=2.0)
    assert isinstance(got[0], StrRobotResponse)


def test_mock_accepts_typed_motor_speed():
    ctrl = RobotMockController()
    ctrl.connect()
    _ = ctrl.read_response()  # anuncio de capabilities
    ctrl.send_command(RobotCommand(name="motor_speed", params={"value": 7.5}))
    assert isinstance(ctrl.read_response(), StrRobotResponse)
    with pytest.raises(InvalidCommandError, match="parámetros inválidos para motor_speed"):
        ctrl.send_command(RobotCommand(name="motor_speed", params={"value": -1.5}))
    with pytest.raises(InvalidCommandError, match="comando desconocido: jump"):
        ctrl.send_command(RobotCommand(name="jump"))
