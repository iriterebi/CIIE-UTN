import logging

import pytest
from pydantic import ValidationError

from agent.domain.mruv_protocol import (
    DEFAULT_COMMANDS, INITIAL_TELEMETRY, command_to_serial, next_telemetry, parse_commands,
)
from contract.commands import (
    KnownCapabilities, LiteralCommandDescriptor, RobotCommand, ToggleCommandDescriptor,
    TypedCommandDescriptor,
)
from contract.telemetry import Modo, MruvTelemetry

FIRMWARE_ANNOUNCE = "commands=restart,<toggle:start|stop>play,<type:ufloat>motor_speed"


@pytest.mark.parametrize("line,modo", [
    ("sweep_start", Modo.BARRIDO_EN_CURSO),
    ("sweep_end", Modo.BARRIDO_COMPLETADO),
    ("sweep_aborted", Modo.BARRIDO_ABORTADO),
    ("experiment_restart", Modo.REINICIO),
    ("motor_stopped", Modo.MOTOR_DETENIDO),
    ("MRUV motor controller ready", Modo.LISTO),
])
def test_mode_lines(line, modo):
    t = next_telemetry(INITIAL_TELEMETRY, line)
    assert t == MruvTelemetry(modo=modo, tension_g=0, pwm=0)


def test_operation_line_from_firmware():
    t = next_telemetry(INITIAL_TELEMETRY, "t=12345 in=7.50 pwm=208 tension en gramos=193")
    assert t == MruvTelemetry(modo=Modo.EN_OPERACION, tension_g=193, pwm=208)


def test_sweep_line_keeps_sweeping_mode():
    t = next_telemetry(INITIAL_TELEMETRY, "pwm=120 tension en gramos=107")
    assert t == MruvTelemetry(modo=Modo.BARRIDO_EN_CURSO, tension_g=107, pwm=120)


def test_negative_tension_becomes_zero():
    # Con "0" el firmware calcula map(0, 80, 255, 50, 250) = -41 (main.cpp:121).
    prev = MruvTelemetry(modo=Modo.EN_OPERACION, tension_g=150, pwm=200)
    t = next_telemetry(prev, "t=1 in=0.00 pwm=0 tension en gramos=-41")
    assert t == MruvTelemetry(modo=Modo.EN_OPERACION, tension_g=0, pwm=0)


@pytest.mark.parametrize("line", ["Send value [0-10] + newline", "basura", FIRMWARE_ANNOUNCE])
def test_non_telemetry_lines_return_none(line):
    assert next_telemetry(INITIAL_TELEMETRY, line) is None


def test_next_telemetry_rejects_out_of_range_pwm():
    with pytest.raises(ValidationError):
        next_telemetry(INITIAL_TELEMETRY, "pwm=999 tension en gramos=10")


def test_parse_real_firmware_announcement():
    caps = parse_commands(FIRMWARE_ANNOUNCE, kind="mruv")
    assert caps == KnownCapabilities(kind="mruv", commands=[
        LiteralCommandDescriptor(command="restart"),
        ToggleCommandDescriptor(
            meta_name="play",
            true=LiteralCommandDescriptor(command="start"),
            false=LiteralCommandDescriptor(command="stop"),
        ),
        TypedCommandDescriptor(command="motor_speed", type="ufloat"),
    ])


def test_parse_commands_strips_and_skips_invalid(caplog):
    caplog.set_level(logging.WARNING)
    caps = parse_commands("commands=restart, <toggle:start|stop>play,Jump,<toggle:a>x,<type:int>y", kind="mruv")
    assert [type(d).__name__ for d in caps.commands] == ["LiteralCommandDescriptor", "ToggleCommandDescriptor"]
    assert "Jump" in caplog.text and "<toggle:a>x" in caplog.text and "<type:int>y" in caplog.text


def test_parse_commands_requires_prefix():
    with pytest.raises(ValueError):
        parse_commands("restart", kind="mruv")


def test_command_to_serial():
    caps = parse_commands(FIRMWARE_ANNOUNCE, kind="mruv")
    assert command_to_serial(RobotCommand(name="start"), caps) == "start"
    assert command_to_serial(RobotCommand(name="restart"), caps) == "restart"
    assert command_to_serial(RobotCommand(name="motor_speed", params={"value": 5}), caps) == "5"
    assert command_to_serial(RobotCommand(name="motor_speed", params={"value": 7.5}), caps) == "7.5"
    assert command_to_serial(RobotCommand(name="play"), caps) is None
    assert command_to_serial(RobotCommand(name="start"), None) is None


def test_default_commands_match_firmware_announcement():
    assert parse_commands(DEFAULT_COMMANDS, kind="mruv") == parse_commands(FIRMWARE_ANNOUNCE, kind="mruv")
