"""Protocolo serial del firmware MRUV → contrato: telemetría y traducción de comandos.

Firmware de referencia: lab2/Arduino/rozamiento/src/main.cpp (otro repo). Las
capabilities salen del código de robot (`robot_catalog`, `robot_identity`). Puro: no
importa rclpy ni serial, para poder testearlo en el host.
"""

import re

from contract.commands import CommandRejected, KnownCapabilities, RobotCommand, TypedCommandDescriptor
from contract.telemetry import Modo, MruvTelemetry

MODO_MAP: dict[str, Modo] = {
    "sweep_start": Modo.BARRIDO_EN_CURSO,
    "sweep_end": Modo.BARRIDO_COMPLETADO,
    "sweep_aborted": Modo.BARRIDO_ABORTADO,
    "experiment_restart": Modo.REINICIO,
    "motor_stopped": Modo.MOTOR_DETENIDO,
    "MRUV motor controller ready": Modo.LISTO,
}

INITIAL_TELEMETRY = MruvTelemetry(modo=Modo.LISTO, pwm=0)
SENSOR_STOP_PREFIX = "sensor_stop"
ERROR_PREFIX = "error="
# Motivo del rechazo cuando el driver no puede traducir un comando (no está en las capabilities).
UNANNOUNCED_COMMAND_REASON = "el firmware no anunció este comando"

_PWM_RE = re.compile(r"pwm=(\d+)")
_IN_RE = re.compile(r"in=(\d+(?:\.\d+)?)")


def next_telemetry(prev: MruvTelemetry, line: str) -> MruvTelemetry | None:
    """Snapshot nuevo tras una línea serial, o None si la línea no es de modo/telemetría.

    Toda parada deja `pwm` en 0. `velocidad` sólo tiene valor en modo manual (`t=`).
    `pwm_disparo` lo fija `sensor_stop` y se vacía al iniciar otro movimiento o con
    `restart`. Levanta `ValidationError` si la línea trae valores fuera de rango (ej. pwm=999).
    """
    pwm_match = _PWM_RE.search(line)

    # Antes que la regla genérica de pwm=: "sensor_stop pwm=143" no es un barrido en curso.
    if line.startswith(SENSOR_STOP_PREFIX) and pwm_match:
        return MruvTelemetry(modo=Modo.DETENIDO_POR_SENSOR, pwm=0, pwm_disparo=int(pwm_match.group(1)))

    if line in MODO_MAP:
        modo = MODO_MAP[line]
        starts_new_run = modo in (Modo.BARRIDO_EN_CURSO, Modo.REINICIO, Modo.LISTO)
        return MruvTelemetry(modo=modo, pwm=0, pwm_disparo=None if starts_new_run else prev.pwm_disparo)

    if line.startswith("t=") and pwm_match:
        in_match = _IN_RE.search(line)
        velocidad = float(in_match.group(1)) if in_match else None
        return MruvTelemetry(modo=Modo.EN_OPERACION, pwm=int(pwm_match.group(1)), velocidad=velocidad)

    if pwm_match:
        return MruvTelemetry(
            modo=Modo.BARRIDO_EN_CURSO, pwm=int(pwm_match.group(1)), pwm_disparo=prev.pwm_disparo)

    return None


def parse_firmware_error(line: str) -> CommandRejected | None:
    """`error=<comando>:<motivo>` → `CommandRejected`, o None si la línea no es un error.

    Se separa por el ÚLTIMO `:` porque, si el firmware no reconoció la línea, `<comando>` es la
    línea cruda y puede contener `:`. `<comando>` puede venir vacío (`error=:linea vacia`).
    """
    if not line.startswith(ERROR_PREFIX):
        return None
    # Sin ":", rpartition deja todo en `reason` y `command` vacío.
    command, _, reason = line[len(ERROR_PREFIX):].rpartition(":")
    return CommandRejected(command=command, reason=reason)


def command_to_serial(cmd: RobotCommand, caps: KnownCapabilities | None) -> str | None:
    """Línea serial para `cmd` según el descriptor que lo acepta, o None si ninguno.

    Literal/toggle → el nombre; tipado → sólo el valor (el firmware espera "7.5").
    """
    if caps is None:
        return None
    for descriptor in caps.commands:
        if descriptor.accepts(cmd):
            if isinstance(descriptor, TypedCommandDescriptor):
                return str(cmd.params["value"])
            return cmd.name
    return None
