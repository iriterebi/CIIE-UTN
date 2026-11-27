"""Serial scraper: dueño del puerto serial del Arduino (firmware MRUV).

- Arduino → agente: cada línea de modo/telemetría se publica como un snapshot
  `MruvTelemetry` en el topic de datos. El firmware se identifica con `robot=<código>`
  (al arrancar, o al responder la consulta `robot`) y se publican las capabilities que
  `robots.toml` define para ese código. Hasta tenerlo se publica `UnknownCapabilities`.
- Agente → Arduino: `RobotCommand` del topic de comandos se traduce a la línea serial;
  `CapabilitiesRequest` se responde con las capabilities (o `UnknownCapabilities`).
"""

import time
from collections.abc import Callable
from typing import override

import serial
from contract.commands import CommandRejected, KnownCapabilities, UnknownCapabilities
from contract.ros import CapabilitiesRequest, RobotCommand
from contract.telemetry import MruvTelemetry
from pydantic import ValidationError
from rclpy.node import Node
from rclpy.publisher import Publisher
from rclpy.subscription import Subscription
from rclpy.timer import Timer
from std_msgs.msg import String

from ..domain.mruv_protocol import (
    INITIAL_TELEMETRY,
    UNANNOUNCED_COMMAND_REASON,
    command_to_serial,
    next_telemetry,
    parse_firmware_error,
)
from ..domain.publisher_info import TopicInfo
from ..domain.robot_catalog import RobotCatalog, capabilities_for
from ..domain.robot_identity import QUERY_LINE, RobotCodeQuery, parse_robot_line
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
        catalog: RobotCatalog,
        data_format: DataFormat = "json",
        clock: Callable[[], float] = time.monotonic,
    ):
        super().__init__("serial_scraper_node")
        self.publisher_: Publisher[String] = self.create_publisher(String, publisher_info.topic, publisher_info.qos_profile)
        self.subscription: Subscription[String] = self.create_subscription(
            String, subscription_info.topic, self.command_callback, subscription_info.qos_profile
        )
        self.ser: serial.Serial = serial.Serial(serial_port, baud_rate, timeout=1)
        self._data_format: DataFormat = data_format
        self._telemetry: MruvTelemetry = INITIAL_TELEMETRY
        self._catalog: RobotCatalog = catalog
        # No `_clock`: ese atributo es del Node de rclpy (lo usa create_timer).
        self._monotonic: Callable[[], float] = clock
        # Sin código no hay capabilities: el agente rechaza los comandos hasta tenerlo.
        self._capabilities: KnownCapabilities | None = None
        self._code_query: RobotCodeQuery = RobotCodeQuery(opened_at=clock())
        _ = self.get_logger().info(
            f"Serial scraper started on {serial_port} at {baud_rate} baud (data_format={data_format})"
        )
        # Invalida en el agente las capabilities que hubiera cacheado de un driver anterior.
        self._publish(encode_driver_message(UnknownCapabilities()))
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
                    self._publish(encode_driver_message(
                        CommandRejected(command=cmd.name, reason=UNANNOUNCED_COMMAND_REASON)))
                    return
                _ = self.ser.write((line + "\n").encode("utf-8"))
                _ = self.get_logger().info(f"Sent to serial: {line}")

    def read_serial(self):
        if self._code_query.due(self._monotonic()):
            _ = self.ser.write((QUERY_LINE + "\n").encode("utf-8"))
            # El Unknown del arranque puede perderse antes de que DDS conecte con el agente:
            # se repite para que no se quede con capabilities viejas mientras no haya código.
            self._publish(encode_driver_message(UnknownCapabilities()))
            _ = self.get_logger().info("Sin código de robot: se lo consulta al firmware")

        if self.ser.in_waiting <= 0:
            return
        raw = self.ser.readline().decode("utf-8", errors="ignore").strip()
        if not raw:
            return

        if (code := parse_robot_line(raw)) is not None:
            self._on_robot_code(code)
            return

        # Los rechazos (`error=`) llegan a la UI; los `ack=` de éxito se ignoran a propósito
        # (next_telemetry devuelve None para ellos).
        if (rejection := parse_firmware_error(raw)) is not None:
            _ = self.get_logger().warning(f"Error del firmware: {raw}")
            self._publish(encode_driver_message(rejection))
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

    def _on_robot_code(self, code: str) -> None:
        self._code_query.resolve()
        match capabilities_for(self._catalog, code):
            case KnownCapabilities() as caps:
                self._capabilities = caps
                self._publish(encode_driver_message(caps))
                _ = self.get_logger().info(f"Código de robot {code!r}: {len(caps.commands)} comandos")
            case unknown:
                self._capabilities = None
                self._publish(encode_driver_message(unknown))
                _ = self.get_logger().warning(f"Código de robot desconocido, no está en robots.toml: {code!r}")

    @override
    def destroy_node(self):
        self.ser.close()
        super().destroy_node()
