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


PREV = MruvTelemetry(modo=Modo.EN_OPERACION, pwm=200, velocidad=7.5, pwm_disparo=143)


@pytest.mark.parametrize("line,modo,pwm_disparo", [
    ("sweep_start", Modo.BARRIDO_EN_CURSO, None),
    ("sweep_end", Modo.BARRIDO_COMPLETADO, 143),
    ("sweep_aborted", Modo.BARRIDO_ABORTADO, 143),
    ("motor_stopped", Modo.MOTOR_DETENIDO, 143),
    ("experiment_restart", Modo.REINICIO, None),
    ("MRUV motor controller ready", Modo.LISTO, None),
])
def test_mode_lines(line, modo, pwm_disparo):
    t = next_telemetry(PREV, line)
    assert t == MruvTelemetry(modo=modo, pwm=0, velocidad=None, pwm_disparo=pwm_disparo)


def test_operation_line_from_firmware():
    t = next_telemetry(PREV, "t=12345 in=7.50 pwm=208")
    assert t == MruvTelemetry(modo=Modo.EN_OPERACION, pwm=208, velocidad=7.5)


def test_old_firmware_line_with_tension_is_still_parsed():
    t = next_telemetry(PREV, "t=1 in=0.00 pwm=0 tension en gramos=-41")
    assert t == MruvTelemetry(modo=Modo.EN_OPERACION, pwm=0, velocidad=0.0)


def test_sweep_line_keeps_sweeping_mode():
    t = next_telemetry(MruvTelemetry(modo=Modo.BARRIDO_EN_CURSO, pwm=5), "pwm=120")
    assert t == MruvTelemetry(modo=Modo.BARRIDO_EN_CURSO, pwm=120)


def test_sensor_stop_line():
    manual = MruvTelemetry(modo=Modo.EN_OPERACION, pwm=208, velocidad=7.5)
    assert next_telemetry(manual, "sensor_stop pwm=143") == MruvTelemetry(
        modo=Modo.DETENIDO_POR_SENSOR, pwm=0, pwm_disparo=143)
    sweeping = MruvTelemetry(modo=Modo.BARRIDO_EN_CURSO, pwm=143)
    assert next_telemetry(sweeping, "sensor_stop pwm=143") == MruvTelemetry(
        modo=Modo.DETENIDO_POR_SENSOR, pwm=0, pwm_disparo=143)


@pytest.mark.parametrize("line", [
    "Send value [0-10] + newline", "basura", FIRMWARE_ANNOUNCE,
    "ack=robot", "robot=MRUV1", "ack=motor_speed:7.50", "error=robot:comando desconocido",
])
def test_non_telemetry_lines_return_none(line):
    assert next_telemetry(INITIAL_TELEMETRY, line) is None


@pytest.mark.parametrize("line", ["pwm=999", "sensor_stop pwm=999"])
def test_next_telemetry_rejects_out_of_range_pwm(line):
    with pytest.raises(ValidationError):
        next_telemetry(INITIAL_TELEMETRY, line)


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
