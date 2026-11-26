import os
from contextlib import ExitStack
from pathlib import Path
from typing import Literal

import rclpy
from dotenv import load_dotenv
from rclpy.executors import MultiThreadedExecutor
from tap import Tap

from .camera import CameraNode
from .domain.publisher_info import TopicInfo
from .domain.robot_catalog import RobotCatalog, RobotCatalogError, load_robot_catalog
from .dummy import DummyListener, DummyPublisher
from .serial_scraper import SerialScraper

_ = load_dotenv()

CAMERA_DEVICE = os.getenv("CAMERA_DEVICE", "/dev/video0")
SERIAL_PORT = os.getenv("SERIAL_PORT", "/dev/ttyUSB0")
BAUD_RATE = int(os.getenv("BAUD_RATE", "9600"))
CAMERA_PUBLISH_TOPIC = os.getenv("CAMERA_PUBLISH_TOPIC", "/usb_cam/image_raw")
SERIAL_PUBLISH_TOPIC = os.getenv("SERIAL_PUBLISH_TOPIC", "/inorbit/custom_data")
SERIAL_SUBSCRIPTION_TOPIC = os.getenv(
    "SERIAL_SUBSCRIPTION_TOPIC", "/inorbit/custom_command"
)
# Código de robot → comandos (relativo al directorio del servicio, desde donde arranca start.sh)
ROBOTS_FILE = os.getenv("ROBOTS_FILE", "robots.toml")


class MainArguments(Tap):
    camera: bool = False  # Enable Camera
    robot_type: Literal["serial", "dummy"] = "serial"  # comunication type
    data_format: Literal["json", "keyvalue"] = "json"  # formato del topic de datos (keyvalue: InOrbit)


args = MainArguments().parse_args()

print(args)

# Antes de rclpy.init: un robots.toml inválido corta el arranque con un mensaje claro.
catalog: RobotCatalog = {}
if args.robot_type == "serial":
    try:
        catalog = load_robot_catalog(Path(ROBOTS_FILE))
    except RobotCatalogError as e:
        raise SystemExit(f"robots.toml inválido ({ROBOTS_FILE}): {e}") from e


with (
    rclpy.init(args=None),
    ExitStack() as stack,
    MultiThreadedExecutor(3) as executor,
):
    if args.camera:
        cameraNode = CameraNode(
            camera_device=CAMERA_DEVICE,
            publisher_info=TopicInfo(topic=CAMERA_PUBLISH_TOPIC, qos_profile=10),
        )
        _ = stack.push(cameraNode)
        _ = executor.add_node(cameraNode)

    match args.robot_type:
        case "serial":
            serialNode = SerialScraper(
                serial_port=SERIAL_PORT,
                baud_rate=BAUD_RATE,
                publisher_info=TopicInfo(topic=SERIAL_PUBLISH_TOPIC, qos_profile=10),
                subscription_info=TopicInfo(
                    topic=SERIAL_SUBSCRIPTION_TOPIC, qos_profile=10
                ),
                catalog=catalog,
                data_format=args.data_format,
            )
            _ = stack.push(serialNode)
            _ = executor.add_node(serialNode)

        case "dummy":
            _ = executor.add_node(
                stack.push(
                    DummyListener(
                        TopicInfo(topic=SERIAL_SUBSCRIPTION_TOPIC, qos_profile=10),
                        reply_info=TopicInfo(topic=SERIAL_PUBLISH_TOPIC, qos_profile=10),
                    )
                )
            )
            _ = executor.add_node(
                stack.push(
                    DummyPublisher(
                        TopicInfo(topic=SERIAL_PUBLISH_TOPIC, qos_profile=10),
                        data_format=args.data_format,
                    )
                )
            )

    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
