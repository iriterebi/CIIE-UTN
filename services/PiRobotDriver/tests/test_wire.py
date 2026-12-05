import json

from agent.domain.dummy_capabilities import DUMMY_CAPABILITIES
from agent.domain.wire import decode_agent_message, encode_driver_message, encode_telemetry, to_key_value
from contract.commands import RobotCommand
from contract.ros import CapabilitiesRequest
from contract.telemetry import DummyTelemetry, Modo, MruvTelemetry

T = MruvTelemetry(modo=Modo.LISTO, pwm=120)


def test_json_is_the_default_format():
    assert json.loads(encode_telemetry(T, "json")) == {
        "modo": "listo", "pwm": 120, "velocidad": None, "pwm_disparo": None,
        "kind": "mruv", "message": "telemetry"}


def test_key_value_for_inorbit():
    assert to_key_value(T) == "modo=listo pwm=120"
    manual = MruvTelemetry(modo=Modo.EN_OPERACION, pwm=208, velocidad=7.5)
    assert to_key_value(manual) == "modo=enOperacion pwm=208 velocidad=7.5"
    assert encode_telemetry(DummyTelemetry(valor=24.5), "keyvalue") == "valor=24.5"


def test_capabilities_always_json():
    assert json.loads(encode_driver_message(DUMMY_CAPABILITIES))["message"] == "capabilities"


def test_decode_agent_message():
    assert decode_agent_message('{"message":"capabilities_request"}') == CapabilitiesRequest()
    assert decode_agent_message('{"message":"command","name":"start"}') == RobotCommand(name="start")
    assert decode_agent_message("start") is None
    assert decode_agent_message('{"message":"command"}') is None


def test_dummy_capabilities_accept_start_but_not_play():
    assert DUMMY_CAPABILITIES.accepts(RobotCommand(name="start"))
    assert DUMMY_CAPABILITIES.accepts(RobotCommand(name="restart"))
    assert not DUMMY_CAPABILITIES.accepts(RobotCommand(name="play"))
