import pytest
from pydantic import ValidationError

from agent.domain.mruv_protocol import INITIAL_TELEMETRY, command_to_serial, next_telemetry, parse_firmware_error
from agent.domain.robot_catalog import parse_command_items
from contract.commands import CommandRejected, RobotCommand
from contract.telemetry import Modo, MruvTelemetry

MRUV1_COMMANDS = ["restart", "<toggle:start|stop>play", "<type:ufloat>motor_speed"]
# Anuncio del firmware anterior al código de robot: ya no se interpreta.
LEGACY_ANNOUNCE = "commands=restart,<toggle:start|stop>play,<type:ufloat>motor_speed"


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
    "Send value [0-10] + newline", "basura", LEGACY_ANNOUNCE,
    "ack=robot", "robot=MRUV1", "ack=motor_speed:7.50", "error=robot:comando desconocido",
])
def test_non_telemetry_lines_return_none(line):
    assert next_telemetry(INITIAL_TELEMETRY, line) is None


@pytest.mark.parametrize("line", ["pwm=999", "sensor_stop pwm=999"])
def test_next_telemetry_rejects_out_of_range_pwm(line):
    with pytest.raises(ValidationError):
        next_telemetry(INITIAL_TELEMETRY, line)


def test_command_to_serial():
    caps = parse_command_items(MRUV1_COMMANDS, kind="mruv")
    assert command_to_serial(RobotCommand(name="start"), caps) == "start"
    assert command_to_serial(RobotCommand(name="restart"), caps) == "restart"
    assert command_to_serial(RobotCommand(name="motor_speed", params={"value": 5}), caps) == "5"
    assert command_to_serial(RobotCommand(name="motor_speed", params={"value": 7.5}), caps) == "7.5"
    assert command_to_serial(RobotCommand(name="play"), caps) is None
    assert command_to_serial(RobotCommand(name="start"), None) is None


@pytest.mark.parametrize("line,expected", [
    ("error=motor_speed:barrido en curso", ("motor_speed", "barrido en curso")),
    ("error=:linea vacia", ("", "linea vacia")),
    # La línea cruda puede traer ":": se separa por el último.
    ("error=a:b:comando desconocido", ("a:b", "comando desconocido")),
    ("error=sin motivo", ("", "sin motivo")),
    ("ack=start", None),
    ("pwm=3", None),
    ("robot=MRUV1", None),
])
def test_parse_firmware_error(line, expected):
    result = parse_firmware_error(line)
    if expected is None:
        assert result is None
    else:
        assert result == CommandRejected(command=expected[0], reason=expected[1])
