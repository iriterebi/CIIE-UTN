"""Dummy listener: atiende el topic de comandos sin hardware.

Responde `CapabilitiesRequest` con `DUMMY_CAPABILITIES` (también las anuncia al arrancar)
y loguea cada `RobotCommand` (aceptado o no por esas capabilities). No escribe a ningún
puerto serial.
"""

from rclpy.node import Node
from rclpy.publisher import Publisher as RclPublisher
from std_msgs.msg import String

from contract.ros import CapabilitiesRequest, RobotCommand

from ..domain.dummy_capabilities import DUMMY_CAPABILITIES
from ..domain.publisher_info import TopicInfo
from ..domain.wire import decode_agent_message, encode_driver_message


class CommandListener(Node):

    def __init__(self, topic_info: TopicInfo, reply_info: TopicInfo):
        super().__init__('command_listener_node')
        self.subscription = self.create_subscription(
            String, topic_info.topic, self.on_command, topic_info.qos_profile,
        )
        self._reply: RclPublisher[String] = self.create_publisher(String, reply_info.topic, reply_info.qos_profile)
        self._publish_capabilities()

    def _publish_capabilities(self) -> None:
        msg = String()
        msg.data = encode_driver_message(DUMMY_CAPABILITIES)
        self._reply.publish(msg)

    def on_command(self, msg: String):
        match decode_agent_message(msg.data):
            case None:
                return
            case CapabilitiesRequest():
                self._publish_capabilities()
            case RobotCommand() as cmd:
                if DUMMY_CAPABILITIES.accepts(cmd):
                    _ = self.get_logger().info(f'Comando recibido: {cmd.name} {cmd.params}')
                else:
                    _ = self.get_logger().warning(f'Comando no soportado por el dummy: {cmd}')
