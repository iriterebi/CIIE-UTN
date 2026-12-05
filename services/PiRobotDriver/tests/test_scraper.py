import pytest
import rclpy

pytestmark = pytest.mark.skipif(not getattr(rclpy, "__stub__", False), reason="usa los stubs de rclpy del host")

from agent.domain.publisher_info import TopicInfo  # noqa: E402
from agent.domain.robot_catalog import parse_command_items  # noqa: E402
from agent.domain.wire import encode_driver_message  # noqa: E402
from agent.serial_scraper import scraper as scraper_module  # noqa: E402
from contract.commands import CommandRejected, UnknownCapabilities  # noqa: E402
from contract.ros import AgentMessage, CapabilitiesRequest, DriverMessage, RobotCommand  # noqa: E402
from contract.wire import adapter  # noqa: E402
from std_msgs.msg import String  # noqa: E402

CATALOG = {
    "MRUV1": parse_command_items(["restart", "<toggle:start|stop>play", "<type:ufloat>motor_speed"], "mruv"),
    "MRUV2": parse_command_items(["restart"], "mruv"),
}


class FakeSerial:
    def __init__(self) -> None:
        self.lines: list[bytes] = []
        self.written: list[bytes] = []

    @property
    def in_waiting(self) -> int:
        return sum(len(line) for line in self.lines)

    def readline(self) -> bytes:
        return self.lines.pop(0) if self.lines else b""

    def write(self, data: bytes) -> int:
        self.written.append(data)
        return len(data)

    def close(self) -> None:
        pass

    def feed(self, line: str) -> None:
        self.lines.append((line + "\n").encode())


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def setup(monkeypatch):
    serial = FakeSerial()
    clock = FakeClock()
    monkeypatch.setattr(scraper_module.serial, "Serial", lambda *_args, **_kwargs: serial)
    node = scraper_module.SerialScraper(
        serial_port="/dev/fake",
        baud_rate=9600,
        publisher_info=TopicInfo(topic="data", qos_profile=10),
        subscription_info=TopicInfo(topic="commands", qos_profile=10),
        catalog=CATALOG,
        clock=clock,
    )
    return node, serial, clock


def published(node):
    return [adapter(DriverMessage).validate_json(raw) for raw in node.publisher_.messages]


def agent_message(message) -> String:
    msg = String()
    msg.data = adapter(AgentMessage).dump_json(message).decode()
    return msg


def test_publishes_unknown_capabilities_at_startup(setup):
    node, _, _ = setup
    assert published(node) == [UnknownCapabilities()]


def test_known_code_publishes_its_capabilities(setup):
    node, serial, _ = setup
    serial.feed("robot=MRUV1")
    node.read_serial()
    assert node.publisher_.messages[-1] == encode_driver_message(CATALOG["MRUV1"])
    node.command_callback(agent_message(CapabilitiesRequest()))
    assert node.publisher_.messages[-1] == encode_driver_message(CATALOG["MRUV1"])


def test_unknown_code_publishes_unknown_and_stops_querying(setup):
    node, serial, clock = setup
    serial.feed("robot=ZZZ9")
    clock.now = 0.1
    node.read_serial()
    assert published(node)[-1] == UnknownCapabilities()
    clock.now = 100.0
    node.read_serial()
    assert serial.written == []


def test_queries_code_after_3s_and_retries_every_5s(setup):
    node, serial, clock = setup
    for now, expected_queries in [(2.9, 0), (3.0, 1), (7.9, 1), (8.0, 2)]:
        clock.now = now
        node.read_serial()
        assert serial.written == [b"robot\n"] * expected_queries, now
    serial.feed("robot=MRUV1")
    node.read_serial()
    clock.now = 20.0
    node.read_serial()
    assert serial.written == [b"robot\n"] * 2


def test_ack_robot_is_ignored(setup):
    node, serial, _ = setup
    serial.feed("ack=robot")
    node.read_serial()
    assert published(node) == [UnknownCapabilities()]


def test_new_code_replaces_capabilities(setup):
    node, serial, _ = setup
    serial.feed("robot=MRUV1")
    node.read_serial()
    serial.feed("robot=MRUV2")
    node.read_serial()
    assert node.publisher_.messages[-1] == encode_driver_message(CATALOG["MRUV2"])


def test_commands_dropped_until_code_known(setup):
    node, serial, _ = setup
    node.command_callback(agent_message(RobotCommand(name="start")))
    assert serial.written == []
    serial.feed("robot=MRUV1")
    node.read_serial()
    node.command_callback(agent_message(RobotCommand(name="start")))
    assert serial.written == [b"start\n"]


def test_each_query_republishes_unknown_capabilities(setup):
    # El Unknown del arranque puede perderse antes de que DDS conecte con el agente; mientras
    # no haya código, cada consulta lo repite para invalidar capabilities viejas del agente.
    node, _, clock = setup
    for now, expected_unknowns in [(3.0, 2), (8.0, 3)]:
        clock.now = now
        node.read_serial()
        assert published(node) == [UnknownCapabilities()] * expected_unknowns, now


def test_firmware_error_publishes_command_rejected(setup):
    node, serial, _ = setup
    serial.feed("robot=MRUV1")
    node.read_serial()
    before = len(node.publisher_.messages)
    serial.feed("error=motor_speed:barrido en curso")
    node.read_serial()
    # Un solo mensaje nuevo: el rechazo, y nada de telemetría por esa línea.
    assert published(node)[before:] == [CommandRejected(command="motor_speed", reason="barrido en curso")]


def test_unannounced_command_publishes_command_rejected(setup):
    node, serial, _ = setup
    node.command_callback(agent_message(RobotCommand(name="start")))
    assert serial.written == []
    assert published(node)[-1] == CommandRejected(command="start", reason="el firmware no anunció este comando")
