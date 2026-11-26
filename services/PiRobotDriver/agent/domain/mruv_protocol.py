"""Protocolo serial del firmware MRUV → contrato.

Firmware de referencia: lab2/Arduino/rozamiento/src/main.cpp (otro repo). Puro: no
importa rclpy ni serial, para poder testearlo en el host.
"""

import logging
import re

from contract.commands import (
    CommandDescriptor, KnownCapabilities, LiteralCommandDescriptor, RobotCommand,
    ToggleCommandDescriptor, TypedCommandDescriptor,
)
from contract.telemetry import Modo, MruvTelemetry

logger = logging.getLogger(__name__)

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
COMMANDS_PREFIX = "commands="
# Capabilities asumidas hasta que el firmware envíe su propio anuncio `commands=`.
DEFAULT_COMMANDS = (
    COMMANDS_PREFIX
    + "restart,"  # reinicia todos los valores
    + "<toggle:start|stop>play,"  # par toggle para iniciar/detener
    + "<type:ufloat>motor_speed"  # valor [0-10] → PWM (el firmware recorta fuera de rango)
)

_PWM_RE = re.compile(r"pwm=(\d+)")
_IN_RE = re.compile(r"in=(\d+(?:\.\d+)?)")
_ITEM_RE = re.compile(r"(?:<(?P<descriptor>[^>]+)>)?(?P<meta>[a-z_]+)")
_DESCRIPTOR_RE = re.compile(r"(?P<classifier>[a-z]+):(?P<arg>[a-z_|]+)")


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


def _parse_item(item: str) -> CommandDescriptor | None:
    match = _ITEM_RE.fullmatch(item)
    if match is None:
        return None
    meta, descriptor = match["meta"], match["descriptor"]
    if descriptor is None:
        return LiteralCommandDescriptor(command=meta)
    inner = _DESCRIPTOR_RE.fullmatch(descriptor)
    if inner is None:
        return None
    match inner["classifier"], inner["arg"].split("|"):
        case "toggle", [on, off] if on and off:
            return ToggleCommandDescriptor(
                meta_name=meta,
                true=LiteralCommandDescriptor(command=on),
                false=LiteralCommandDescriptor(command=off),
            )
        case "type", ["uint"]:
            return TypedCommandDescriptor(command=meta, type="uint")
        case "type", ["float"]:
            return TypedCommandDescriptor(command=meta, type="float")
        case "type", ["ufloat"]:
            return TypedCommandDescriptor(command=meta, type="ufloat")
        case _:
            return None


def parse_commands(line: str, kind: str) -> KnownCapabilities:
    """Parsea el anuncio `commands=a,<toggle:x|y>b,<type:uint>c` del firmware.

    Los ítems inválidos se descartan con un warning que los nombra.
    """
    if not line.startswith(COMMANDS_PREFIX):
        raise ValueError(f"no es un anuncio de comandos: {line!r}")
    commands: list[CommandDescriptor] = []
    for raw_item in line[len(COMMANDS_PREFIX):].split(","):
        item = raw_item.strip()
        descriptor = _parse_item(item)
        if descriptor is None:
            logger.warning("Descriptor de comando inválido, se descarta: %r", item)
            continue
        commands.append(descriptor)
    return KnownCapabilities(kind=kind, commands=commands)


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
