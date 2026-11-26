"""Telemetría del robot: una dataclass por tipo de robot, discriminada por `kind`.

La publica el driver por ROS (dentro de `DriverMessage`) y viaja en `status.update`
(`RobotStatus.telemetry`).
"""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field
from pydantic.dataclasses import dataclass

from .export import export_ts


class Modo(StrEnum):
    """Estado del experimento MRUV (derivado de las líneas seriales del firmware)."""

    LISTO = "listo"
    EN_OPERACION = "enOperacion"
    BARRIDO_EN_CURSO = "barridoEnCurso"
    BARRIDO_COMPLETADO = "barridoCompletado"
    BARRIDO_ABORTADO = "barridoAbortado"
    REINICIO = "reinicio"
    MOTOR_DETENIDO = "motorDetenido"
    DETENIDO_POR_SENSOR = "detenidoPorSensor"


type Servo = Annotated[int, Field(ge=0, le=180)]


@export_ts
@dataclass(frozen=True)
class MruvTelemetry:
    """Motor MRUV: PWM actual, velocidad aplicada con `motor_speed` y PWM de la última
    parada por sensor.

    TODO: la tensión debe calcularse a partir del pwm en la Raspi o en la API, nunca en el
    firmware. Falta definir cómo: hoy no hay ninguna fórmula válida.
    """

    modo: Modo
    pwm: Annotated[int, Field(ge=0, le=255)]  # PWM de 8 bits (PWM_MAX = 255 en main.cpp); 0 con el motor parado
    velocidad: Annotated[float, Field(ge=0)] | None = None  # `in=` de motor_speed, ya recortado a 0-10
    pwm_disparo: Annotated[int, Field(ge=0, le=255)] | None = None  # PWM al que el sensor detuvo el motor
    kind: Literal["mruv"] = "mruv"
    message: Literal["telemetry"] = "telemetry"


@export_ts
@dataclass(frozen=True)
class DummyTelemetry:
    valor: float
    kind: Literal["dummy"] = "dummy"
    message: Literal["telemetry"] = "telemetry"


@export_ts
@dataclass(frozen=True)
class ArmTelemetry:
    """Brazo de 7 servos (lo emite el mock del agente)."""

    base: Servo
    cuerpo: Servo
    hombro: Servo
    brazo: Servo
    antebrazo_1: Servo
    antebrazo_2: Servo
    mano: Servo
    kind: Literal["arm"] = "arm"
    message: Literal["telemetry"] = "telemetry"


type Telemetry = Annotated[MruvTelemetry | DummyTelemetry | ArmTelemetry, Field(discriminator="kind")]
export_ts(Telemetry)
