import pytest
from pydantic import ValidationError

from contract.commands import CommandRejected, KnownCapabilities, LiteralCommandDescriptor, UnknownCapabilities
from contract.ros import AgentMessage, CapabilitiesRequest, DriverMessage, RobotCommand
from contract.telemetry import Modo, MruvTelemetry
from contract.wire import adapter, dump_json


def test_agent_message_discriminates_command_and_request():
    assert adapter(AgentMessage).validate_json('{"message":"capabilities_request"}') == CapabilitiesRequest()
    cmd = adapter(AgentMessage).validate_json('{"message":"command","name":"start"}')
    assert cmd == RobotCommand(name="start")


def test_driver_message_nested_union():
    t = MruvTelemetry(modo=Modo.LISTO, pwm=0)
    assert adapter(DriverMessage).validate_json(dump_json(t, DriverMessage)) == t
    caps = KnownCapabilities(kind="dummy", commands=[LiteralCommandDescriptor(command="restart")])
    assert adapter(DriverMessage).validate_json(dump_json(caps, DriverMessage)) == caps
    assert adapter(DriverMessage).validate_json('{"message":"capabilities","status":"unknown"}') == UnknownCapabilities()


@pytest.mark.parametrize("raw", ["modo=listo pwm=0", '{"message":"otra"}', '{"kind":"mruv"}', "commands=restart"])
def test_driver_message_rejects_non_contract(raw):
    with pytest.raises(ValidationError):
        adapter(DriverMessage).validate_json(raw)


def test_driver_message_carries_command_rejected():
    rejected = CommandRejected(command="motor_speed", reason="barrido en curso")
    assert adapter(DriverMessage).validate_json(dump_json(rejected, DriverMessage)) == rejected
