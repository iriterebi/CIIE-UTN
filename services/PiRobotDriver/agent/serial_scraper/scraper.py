"""Serial scraper: dueño del puerto serial del Arduino (firmware MRUV).

- Arduino → agente: cada línea de modo/telemetría se publica como un snapshot
  `MruvTelemetry` en el topic de datos; el anuncio `commands=` como `KnownCapabilities`.
  Al arrancar se publican las capabilities por defecto (`DEFAULT_COMMANDS`) hasta que
  el firmware anuncie las suyas.
- Agente → Arduino: `RobotCommand` del topic de comandos se traduce a la línea serial;
  `CapabilitiesRequest` se responde con las capabilities (o `UnknownCapabilities`).
"""

from typing import override

import serial
from contract.commands import KnownCapabilities, UnknownCapabilities
from contract.ros import CapabilitiesRequest, RobotCommand
from contract.telemetry import MruvTelemetry
from pydantic import ValidationError
from rclpy.node import Node
from rclpy.publisher import Publisher
from rclpy.subscription import Subscription
from rclpy.timer import Timer
from std_msgs.msg import String

from ..domain.mruv_protocol import (
    COMMANDS_PREFIX,
    DEFAULT_COMMANDS,
    INITIAL_TELEMETRY,
    command_to_serial,
    next_telemetry,
    parse_commands,
)
from ..domain.publisher_info import TopicInfo
from ..domain.wire import (
    DataFormat,
    decode_agent_message,
    encode_driver_message,
    encode_telemetry,
)


class SerialScraper(Node):
    def __init__(
        self,
        *,
        serial_port: str,
        baud_rate: int,
        publisher_info: TopicInfo,
        subscription_info: TopicInfo,
        data_format: DataFormat = "json",
    ):
        super().__init__("serial_scraper_node")
        self.publisher_: Publisher[String] = self.create_publisher(String, publisher_info.topic, publisher_info.qos_profile)
        self.subscription: Subscription[String] = self.create_subscription(
            String, subscription_info.topic, self.command_callback, subscription_info.qos_profile
        )
        self.ser: serial.Serial = serial.Serial(serial_port, baud_rate, timeout=1)
        self._data_format: DataFormat = data_format
        self._telemetry: MruvTelemetry = INITIAL_TELEMETRY
        # Default hasta que el firmware anuncie las suyas (`commands=`), que lo reemplazan.
        self._capabilities: KnownCapabilities | None = parse_commands(DEFAULT_COMMANDS, kind="mruv")
        _ = self.get_logger().info(
            f"Serial scraper started on {serial_port} at {baud_rate} baud (data_format={data_format})"
        )
        self._publish(encode_driver_message(self._capabilities))
        self.timer: Timer = self.create_timer(0.1, self.read_serial)

    def _publish(self, data: str) -> None:
        msg = String()
        msg.data = data
        self.publisher_.publish(msg)

    def command_callback(self, msg: String):
        match decode_agent_message(msg.data):
            case None:
                return
            case CapabilitiesRequest():
                caps = self._capabilities if self._capabilities is not None else UnknownCapabilities()
                self._publish(encode_driver_message(caps))
            case RobotCommand() as cmd:
                line = command_to_serial(cmd, self._capabilities)
                if line is None:
                    _ = self.get_logger().warning(f"Comando no anunciado por el firmware, se descarta: {cmd}")
                    return
                _ = self.ser.write((line + "\n").encode("utf-8"))
                _ = self.get_logger().info(f"Sent to serial: {line}")

    def read_serial(self):
        if self.ser.in_waiting <= 0:
            return
        raw = self.ser.readline().decode("utf-8", errors="ignore").strip()
        if not raw:
            return

        if raw.startswith(COMMANDS_PREFIX):
            self._capabilities = parse_commands(raw, kind="mruv")
            self._publish(encode_driver_message(self._capabilities))
            _ = self.get_logger().info(f"Capabilities anunciadas: {raw}")
            return

        # TODO: propagar hacia el agente/UI las respuestas a comandos del firmware. Hoy
        # `ack=<comando>` se ignora (next_telemetry devuelve None) y `error=<comando>:<motivo>`
        # sólo queda en este log.
        if raw.startswith("error="):
            _ = self.get_logger().warning(f"Error del firmware: {raw}")
            return

        try:
            telemetry = next_telemetry(self._telemetry, raw)
        except ValidationError:
            _ = self.get_logger().warning(f"Línea de telemetría fuera de rango, se descarta: {raw}")
            return
        if telemetry is None:
            return

        self._telemetry = telemetry
        self._publish(encode_telemetry(telemetry, self._data_format))
        _ = self.get_logger().info(
            f"Modo={telemetry.modo} PWM={telemetry.pwm} Velocidad={telemetry.velocidad} "
            f"PWM disparo={telemetry.pwm_disparo}"
        )

    @override
    def destroy_node(self):
        self.ser.close()
        super().destroy_node()
