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

INITIAL_TELEMETRY = MruvTelemetry(modo=Modo.LISTO, tension_g=0, pwm=0)
COMMANDS_PREFIX = "commands="
# Capabilities asumidas hasta que el firmware envíe su propio anuncio `commands=`.
DEFAULT_COMMANDS = (
    COMMANDS_PREFIX
    + "restart,"  # reinicia todos los valores
    + "<toggle:start|stop>play,"  # par toggle para iniciar/detener
    + "<type:ufloat>motor_speed"  # valor [0-10] → PWM (el firmware recorta fuera de rango)
)

_PWM_RE = re.compile(r"pwm=(\d+)")
_TENSION_RE = re.compile(r"tension en gramos=(-?\d+)")
_ITEM_RE = re.compile(r"(?:<(?P<descriptor>[^>]+)>)?(?P<meta>[a-z_]+)")
_DESCRIPTOR_RE = re.compile(r"(?P<classifier>[a-z]+):(?P<arg>[a-z_|]+)")


def next_telemetry(prev: MruvTelemetry, line: str) -> MruvTelemetry | None:
    """Snapshot nuevo tras una línea serial, o None si la línea no es de modo/telemetría.

    Levanta `ValidationError` si la línea trae valores fuera de rango (ej. pwm=999).
    """
    pwm_match = _PWM_RE.search(line)
    tension_match = _TENSION_RE.search(line)

    if line in MODO_MAP:
        modo = MODO_MAP[line]
    elif line.startswith("t="):
        modo = Modo.EN_OPERACION
    elif pwm_match:
        modo = Modo.BARRIDO_EN_CURSO
    elif tension_match:
        modo = prev.modo
    else:
        return None

    pwm = int(pwm_match.group(1)) if pwm_match else prev.pwm
    # Con pwm=0 el firmware estima una tensión negativa (map fuera de rango): motor
    # detenido = 0 g.
    tension_g = max(int(tension_match.group(1)), 0) if tension_match else prev.tension_g
    return MruvTelemetry(modo=modo, tension_g=tension_g, pwm=pwm)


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
