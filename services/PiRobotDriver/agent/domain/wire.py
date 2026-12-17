"""(De)serialización del wire Driver↔Agente y formato keyvalue opcional (InOrbit).

TODO (spec): evaluar `key=value` como contrato Driver↔Agente. Hoy sólo es un formato
de salida para InOrbit; el agente no lo consume.
"""

import logging
from typing import Literal

from pydantic import ValidationError

from contract.ros import AgentMessage, DriverMessage
from contract.telemetry import Telemetry
from contract.wire import adapter

logger = logging.getLogger(__name__)

type DataFormat = Literal["json", "keyvalue"]

_ENVELOPE_FIELDS = ("kind", "message")


def encode_driver_message(msg: DriverMessage) -> str:
    return adapter(DriverMessage).dump_json(msg).decode()


def to_key_value(t: Telemetry) -> str:
    """`modo=listo pwm=120` (sin los campos de sobre ni los vacíos)."""
    data = adapter(Telemetry).dump_python(t, mode="json")
    return " ".join(f"{k}={v}" for k, v in data.items() if k not in _ENVELOPE_FIELDS and v is not None)


def encode_telemetry(t: Telemetry, fmt: DataFormat) -> str:
    return to_key_value(t) if fmt == "keyvalue" else encode_driver_message(t)


def decode_agent_message(raw: str) -> AgentMessage | None:
    try:
        return adapter(AgentMessage).validate_json(raw)
    except ValidationError:
        logger.warning("Mensaje del agente inválido, se descarta: %r", raw)
        return None
