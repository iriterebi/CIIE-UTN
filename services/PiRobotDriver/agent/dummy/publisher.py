"""Dummy publisher: publica `DummyTelemetry` fluctuante cada 1 s en el topic de datos.
Sirve para probar el pipeline sin hardware."""

import random

from rclpy.node import Node
from rclpy.publisher import Publisher as RclPublisher
from std_msgs.msg import String

from contract.telemetry import DummyTelemetry

from ..domain.publisher_info import TopicInfo
from ..domain.wire import DataFormat, encode_telemetry


class Publisher(Node):
    def __init__(self, topic_info: TopicInfo, data_format: DataFormat = "json"):
        super().__init__('dummy_publisher_node')
        self.publisher_: RclPublisher[String] = self.create_publisher(String, topic_info.topic, topic_info.qos_profile)
        self._data_format: DataFormat = data_format
        self.timer = self.create_timer(1.0, self.timer_callback)
        _ = self.get_logger().info('Nodo Publicador Dummy Iniciado')

    def timer_callback(self):
        msg = String()
        msg.data = encode_telemetry(DummyTelemetry(valor=round(random.uniform(20.0, 30.0), 2)), self._data_format)
        self.publisher_.publish(msg)
        _ = self.get_logger().info(f'Publicando: {msg.data}')
