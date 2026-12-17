import os

import rclpy
from dotenv import load_dotenv

from ..domain.publisher_info import TopicInfo
from ..domain.robot_catalog import DEFAULT_ROBOTS_FILE, load_robot_catalog_or_exit
from . import SerialScraper

_ = load_dotenv()

SERIAL_PORT = os.getenv("SERIAL_PORT", "/dev/ttyUSB0")
BAUD_RATE = int(os.getenv("BAUD_RATE", "9600"))
DATA_FORMAT = os.getenv("DATA_FORMAT", "json")
assert DATA_FORMAT in ("json", "keyvalue"), f"DATA_FORMAT inválido: {DATA_FORMAT}"
ROBOTS_FILE = os.getenv("ROBOTS_FILE", DEFAULT_ROBOTS_FILE)

# Antes de rclpy.init: un robots.toml inválido corta el arranque con un mensaje claro.
catalog = load_robot_catalog_or_exit(ROBOTS_FILE)

with (
    rclpy.init(args=None),
    SerialScraper(
        serial_port=SERIAL_PORT,
        baud_rate=BAUD_RATE,
        publisher_info=TopicInfo("/inorbit/custom_data", 10),
        subscription_info=TopicInfo("/inorbit/custom_command", 10),
        catalog=catalog,
        data_format=DATA_FORMAT,
    ) as node,
):
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
