"""Validación de los mensajes que la Pi manda por /m2m/robot/connect (contrato RobotMessage)."""

import logging
from typing import Any

from pydantic import ValidationError

from contract.robot import RobotMessage
from contract.wire import adapter

logger = logging.getLogger(__name__)


def validate_robot_message(message: Any) -> dict[str, Any] | None:
    """El mensaje validado y re-serializado (sin claves de relleno), o None si no
    cumple el contrato (se descarta con warning)."""
    try:
        parsed = adapter(RobotMessage).validate_python(message)
    except ValidationError:
        logger.warning("Mensaje del robot mal formado, descartando: %s", message)
        return None
    return adapter(RobotMessage).dump_python(parsed, mode="json")
