"""Controlador ROS 2 del robot (IPC interno de la Pi vía DDS).

Expone la misma interfaz duck-typed que `RobotMockController`, sobre el wire del
contrato (`contract.ros`):

- publica `AgentMessage` (JSON en `std_msgs/String`) en `command_topic`:
  `RobotCommand` o `CapabilitiesRequest`;
- se suscribe a `data_topic`, donde el driver publica `DriverMessage`: telemetría
  (snapshot completo, reemplaza al anterior y se empuja al instante como status),
  capabilities o un comando rechazado (se reenvía como `command.rejected`).

Sin `KnownCapabilities` del driver se rechaza todo comando. `connect()` pide las
capabilities; `request_capabilities()` (para `capabilities.get`) espera la respuesta del
driver con timeout. No hay reintentos en segundo plano.
"""

import logging
import queue
import threading

import rclpy  # requiere entorno ROS 2 sourceado (en el host, conftest instala stubs)
from pydantic import ValidationError
from rclpy.executors import Executor
from rclpy.node import Node
from rclpy.publisher import Publisher
from std_msgs.msg import String

from contract.commands import (
    CommandRejected, KnownCapabilities, RobotCapabilities, RobotCommand, UnknownCapabilities,
)
from contract.robot import RobotStatus
from contract.ros import AgentMessage, CapabilitiesRequest, DriverMessage
from contract.telemetry import Telemetry
from contract.wire import adapter

from ..domain import AtomicVar
from .responses import (
    CommandRejectedRobotResponse,
    CommandsDescriptionRobotResponse,
    InvalidCommandError,
    RobotResponse,
    StatusRobotResponse,
    invalid_command_error,
)

logger = logging.getLogger(__name__)


class Ros2Controller:
    """Wrappea un nodo rclpy con la interfaz duck-typed del controlador del robot."""

    def __init__(self, *, node_name: str, command_topic: str, data_topic: str, rclExecutor: Executor):
        self.node_name: str = node_name
        self.command_topic: str = command_topic
        self.data_topic: str = data_topic
        self.rclExecutor: Executor = rclExecutor

        self._node: Node | None = None
        self._publisher: Publisher[String] | None = None
        self._connected: bool = False

        self._telemetry: AtomicVar[Telemetry | None] = AtomicVar(None)
        self._capabilities: AtomicVar[KnownCapabilities | None] = AtomicVar(None)
        self._capabilities_reply: AtomicVar[RobotCapabilities | None] = AtomicVar(None)
        self._capabilities_event: threading.Event = threading.Event()

        self.logger: logging.Logger = logging.getLogger(__name__)
        self._robot_responses: queue.Queue[RobotResponse | None] = queue.Queue()

    def connect(self):
        # Resetear la cola sobrevive un segundo connect() tras disconnect(): el None de
        # disconnect() quedaría huérfano (Finding 1).
        self._robot_responses = queue.Queue()
        self._telemetry.set(None)
        self._capabilities.set(None)
        self._capabilities_reply.set(None)

        self._node = Node(self.node_name)
        self._publisher = self._node.create_publisher(String, self.command_topic, 10)
        _ = self._node.create_subscription(String, self.data_topic, self._on_data, 10)
        _ = self.rclExecutor.add_node(self._node)
        self._connected = True

        self.logger.info(
            "Ros2Controller conectado (node=%s, domain=%s, command_topic=%s, data_topic=%s)",
            self.node_name, self._node.context.get_domain_id(), self.command_topic, self.data_topic,
        )
        # Puede perderse si DDS aún no hizo match con el driver: lo cubre el próximo
        # capabilities.get del front.
        self._publish(CapabilitiesRequest())

    def _publish(self, message: AgentMessage) -> None:
        assert self._publisher is not None
        msg = String()
        msg.data = adapter(AgentMessage).dump_json(message).decode()
        self._publisher.publish(msg)

    def _on_data(self, msg: String):
        """Callback del topic de datos (thread de spin). Nunca propaga: una excepción
        acá saldría por el executor y cortaría el spin con `_connected` en True."""
        try:
            message = adapter(DriverMessage).validate_json(msg.data)
        except ValidationError:
            self.logger.warning("Mensaje del driver inválido, se descarta: %r", msg.data)
            return
        except Exception:
            self.logger.exception("Error procesando mensaje del driver: %r", msg.data)
            return

        try:
            match message:
                case KnownCapabilities():
                    previous = self._capabilities.get()
                    self._capabilities.set(message)
                    self._capabilities_reply.set(message)
                    self._capabilities_event.set()
                    if message != previous:
                        self._robot_responses.put(CommandsDescriptionRobotResponse(message))
                case UnknownCapabilities():
                    # Sin anuncio válido el agente rechaza todo comando: invalida la cache.
                    self._capabilities.set(None)
                    self._capabilities_reply.set(message)
                    self._capabilities_event.set()
                case CommandRejected():
                    # Antes del `case _`, que trataría el rechazo como telemetría.
                    self._robot_responses.put(CommandRejectedRobotResponse(message))
                case _:
                    self._telemetry.set(message)
                    # Push inmediato: el loop periódico de la strategy sólo es latido
                    # (cada 5 s) y por sí solo retrasaba y colapsaba los cambios de estado.
                    self._robot_responses.put(StatusRobotResponse(self._status(message)))
        except Exception:
            self.logger.exception("Error procesando mensaje del driver: %r", msg.data)

    def disconnect(self):
        self.stop_reading()
        if self._node is not None:
            try:
                _ = self.rclExecutor.remove_node(self._node)
                self._node.destroy_node()
            except Exception:
                self.logger.exception("destroy_node falló")
        self._connected = False
        self.logger.info("Ros2Controller desconectado")

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.disconnect()

    def request_capabilities(self, timeout: float = 2.0) -> RobotCapabilities | None:
        """Capabilities del driver: cache si ya son conocidas; si no, las pide y espera
        hasta `timeout`. None = el driver no contestó (o no hay conexión)."""
        known = self._capabilities.get()
        if known is not None:
            return known
        if not self._connected or self._publisher is None:
            return None
        self._capabilities_event.clear()
        self._capabilities_reply.set(None)
        self._publish(CapabilitiesRequest())
        if not self._capabilities_event.wait(timeout):
            return None
        return self._capabilities_reply.get()

    def send_command(self, cmd: RobotCommand):
        if not self._connected or self._publisher is None:
            raise ConnectionError("Ros2Controller no conectado. Llama a connect() primero.")
        capabilities = self._capabilities.get()
        if capabilities is None:
            raise InvalidCommandError("el robot todavía no anunció sus comandos")
        if not capabilities.accepts(cmd):
            self.logger.warning("Comando inválido: %s", cmd)
            raise invalid_command_error(capabilities, cmd)
        self._publish(cmd)
        self.logger.info("Comando publicado en %s: %s", self.command_topic, cmd)

    def read_response(self) -> RobotResponse | None:
        """Bloquea hasta que el robot emita algo. None = señal de parada."""
        return self._robot_responses.get()

    def stop_reading(self) -> None:
        """Desbloquea un read_response() en curso. Idempotente."""
        self._robot_responses.put(None)

    def execute_sequence(self, commands: list[str]):
        self.logger.info("Publicando secuencia de comandos...")
        for command in commands:
            if command:
                self.send_command(RobotCommand(name=command))

    def get_status(self) -> RobotStatus:
        """Último snapshot de telemetría recibido por DDS."""
        return self._status(self._telemetry.get())

    def _status(self, telemetry: Telemetry | None) -> RobotStatus:
        return RobotStatus(
            status="online" if (self._connected and rclpy.ok()) else "disconnected",
            mock=False,
            node=self.node_name,
            telemetry=telemetry,
        )
