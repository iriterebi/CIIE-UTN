"""Tests del controlador/strategy ROS 2 (rclpy mockeado: ver conftest.py)."""

import asyncio
import json
import logging
import threading
import types

import pytest

from contract.commands import (
    CommandRejected, KnownCapabilities, LiteralCommandDescriptor, RobotCommand, ToggleCommandDescriptor,
)
from contract.telemetry import DummyTelemetry

from ..robot import ros2_controller
from ..robot.responses import (
    CommandRejectedRobotResponse, CommandsDescriptionRobotResponse, InvalidCommandError, StatusRobotResponse,
)
from ..robot.ros2_controller import Ros2Controller
from ..strategy.local.ros2_strategy import Ros2Strategy

CAPS_JSON = json.dumps({
    "message": "capabilities", "status": "known", "kind": "dummy",
    "commands": [
        {"_type": "literal", "command": "restart"},
        {"_type": "toggle", "meta_name": "play",
         "true": {"_type": "literal", "command": "start"},
         "false": {"_type": "literal", "command": "stop"}},
    ],
})
UNKNOWN_JSON = '{"message":"capabilities","status":"unknown"}'
TELEMETRY_JSON = '{"message":"telemetry","kind":"dummy","valor":24.5}'
REQUEST = {"message": "capabilities_request"}


class _FakeExecutor:
    def __init__(self):
        self.nodes: list[object] = []

    def add_node(self, node):
        self.nodes.append(node)
        return True

    def remove_node(self, node):
        self.nodes.remove(node)


def _install_fake_ros(monkeypatch):
    """Reemplaza Node/String/rclpy en `ros2_controller`. Devuelve (published, hooks).

    `published` guarda los mensajes publicados ya decodificados de JSON.
    """
    published: list[dict] = []
    hooks: dict[str, object] = {}

    class String:
        def __init__(self):
            self.data = ""

    class FakePublisher:
        def publish(self, msg):
            published.append(json.loads(msg.data))
            on_publish = hooks.get("on_publish")
            if callable(on_publish):
                on_publish(msg.data)

    class FakeNode:
        def __init__(self, name):
            self.name = name
            self.context = types.SimpleNamespace(get_domain_id=lambda: 42)

        def create_publisher(self, msg_type, topic, depth):
            return FakePublisher()

        def create_subscription(self, msg_type, topic, callback, depth):
            hooks["on_data"] = callback
            return object()

        def destroy_node(self):
            hooks["destroyed"] = True

    monkeypatch.setattr(ros2_controller, "rclpy", types.SimpleNamespace(ok=lambda: True))
    monkeypatch.setattr(ros2_controller, "Node", FakeNode)
    monkeypatch.setattr(ros2_controller, "String", String)
    hooks["String"] = String
    return published, hooks


def _feed(hooks, data: str):
    msg = hooks["String"]()
    msg.data = data
    hooks["on_data"](msg)


def _controller(executor=None):
    return Ros2Controller(
        node_name="test_node", command_topic="cmd", data_topic="data",
        rclExecutor=executor if executor is not None else _FakeExecutor(),
    )


# --- conexión ---

def test_connect_adds_node_and_requests_capabilities(monkeypatch):
    published, _ = _install_fake_ros(monkeypatch)
    executor = _FakeExecutor()
    ctrl = _controller(executor)
    ctrl.connect()
    assert [n.name for n in executor.nodes] == ["test_node"]
    assert published == [REQUEST]


def test_connect_logs_domain_id_from_rclpy_context(monkeypatch, caplog):
    monkeypatch.delenv("ROS_DOMAIN_ID", raising=False)
    _install_fake_ros(monkeypatch)
    caplog.set_level(logging.INFO)
    _controller().connect()
    assert "domain=42" in caplog.text


def test_disconnect_removes_node(monkeypatch):
    _, hooks = _install_fake_ros(monkeypatch)
    executor = _FakeExecutor()
    ctrl = _controller(executor)
    ctrl.connect()
    ctrl.disconnect()
    assert executor.nodes == []
    assert hooks.get("destroyed") is True


# --- telemetría ---

def test_telemetry_replaces_snapshot(monkeypatch):
    _, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    assert ctrl.get_status().telemetry is None
    _feed(hooks, TELEMETRY_JSON)
    _feed(hooks, '{"message":"telemetry","kind":"dummy","valor":30.0}')
    status = ctrl.get_status()
    assert status.telemetry == DummyTelemetry(valor=30.0)
    assert (status.mock, status.node, status.status) == (False, "test_node", "online")


def test_telemetry_emits_status_immediately(monkeypatch):
    """Cada snapshot del driver sale como status al instante, sin esperar al loop
    periódico de la strategy (que sólo queda como latido)."""
    _, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    _feed(hooks, TELEMETRY_JSON)
    _feed(hooks, '{"message":"telemetry","kind":"dummy","valor":30.0}')
    ctrl.stop_reading()
    # Cada respuesta lleva SU snapshot, no el último: no se pierden estados intermedios.
    # Se lee de a una para que, sin encolado, el test falle con el sentinel en vez de colgarse.
    first = ctrl.read_response()
    assert isinstance(first, StatusRobotResponse)
    assert first.status.telemetry == DummyTelemetry(valor=24.5)
    second = ctrl.read_response()
    assert isinstance(second, StatusRobotResponse)
    assert second.status.telemetry == DummyTelemetry(valor=30.0)
    assert ctrl.read_response() is None


@pytest.mark.parametrize("raw", ["valor=24.5", "commands=restart", '{"message":"telemetry","kind":"x"}', "{"])
def test_invalid_driver_messages_are_dropped(monkeypatch, raw, caplog):
    _, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    _feed(hooks, TELEMETRY_JSON)
    caplog.set_level(logging.WARNING)
    _feed(hooks, raw)  # no debe levantar
    assert ctrl.get_status().telemetry == DummyTelemetry(valor=24.5)
    assert "inválido" in caplog.text


def test_get_status_reflects_connection(monkeypatch):
    _install_fake_ros(monkeypatch)
    ctrl = _controller()
    assert ctrl.get_status().status == "disconnected"
    ctrl.connect()
    assert ctrl.get_status().status == "online"
    ctrl.disconnect()
    assert ctrl.get_status().status == "disconnected"


# --- comandos ---

def test_commands_rejected_until_capabilities_arrive(monkeypatch):
    published, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    with pytest.raises(InvalidCommandError):
        ctrl.send_command(RobotCommand(name="start"))
    _feed(hooks, CAPS_JSON)
    ctrl.send_command(RobotCommand(name="start"))
    with pytest.raises(InvalidCommandError):
        ctrl.send_command(RobotCommand(name="play"))
    assert published == [REQUEST, {"name": "start", "params": {}, "message": "command"}]


def test_rejection_tells_unknown_command_from_bad_params(monkeypatch):
    _, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    _feed(hooks, CAPS_JSON)
    with pytest.raises(InvalidCommandError, match="comando desconocido: jump"):
        ctrl.send_command(RobotCommand(name="jump"))
    with pytest.raises(InvalidCommandError, match="parámetros inválidos para start"):
        ctrl.send_command(RobotCommand(name="start", params={"value": 1}))


def test_unknown_capabilities_invalidate_cached_known(monkeypatch):
    published, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    _feed(hooks, CAPS_JSON)
    ctrl.send_command(RobotCommand(name="start"))
    _feed(hooks, UNKNOWN_JSON)
    with pytest.raises(InvalidCommandError):
        ctrl.send_command(RobotCommand(name="start"))
    assert len(published) == 2  # request + el primer start


def test_send_command_without_connect_raises():
    with pytest.raises(ConnectionError):
        _controller().send_command(RobotCommand(name="start"))


def test_execute_sequence_publishes_in_order(monkeypatch):
    published, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    _feed(hooks, CAPS_JSON)
    ctrl.execute_sequence(["start", "", "stop"])
    assert [p["name"] for p in published[1:]] == ["start", "stop"]


# --- capabilities ---

def test_new_capabilities_emit_command_update(monkeypatch):
    _, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    _feed(hooks, CAPS_JSON)
    resp = ctrl.read_response()
    assert isinstance(resp, CommandsDescriptionRobotResponse)
    assert resp.capabilities.kind == "dummy"


def test_same_capabilities_twice_emits_one_update(monkeypatch):
    _, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    _feed(hooks, CAPS_JSON)
    _feed(hooks, CAPS_JSON)
    ctrl.stop_reading()
    assert isinstance(ctrl.read_response(), CommandsDescriptionRobotResponse)
    assert ctrl.read_response() is None


def test_request_capabilities_uses_cache(monkeypatch):
    published, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    _feed(hooks, CAPS_JSON)
    caps = ctrl.request_capabilities(timeout=0.1)
    assert isinstance(caps, KnownCapabilities)
    assert published == [REQUEST]  # no volvió a pedir


def test_request_capabilities_waits_for_driver_reply(monkeypatch):
    published, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    # El driver contesta "unknown" cuando le llega el request.
    hooks["on_publish"] = lambda data: (
        threading.Timer(0.05, _feed, (hooks, UNKNOWN_JSON)).start()
        if json.loads(data) == REQUEST else None
    )
    caps = ctrl.request_capabilities(timeout=2.0)
    assert caps is not None and caps.status == "unknown"
    assert published == [REQUEST, REQUEST]


def test_request_capabilities_times_out(monkeypatch):
    _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    assert ctrl.request_capabilities(timeout=0.1) is None


def test_reconnect_clears_capabilities_and_requests_again(monkeypatch):
    published, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    _feed(hooks, CAPS_JSON)
    ctrl.disconnect()
    ctrl.connect()
    with pytest.raises(InvalidCommandError):
        ctrl.send_command(RobotCommand(name="start"))
    assert published == [REQUEST, REQUEST]


# --- cola de respuestas ---

def test_read_response_blocks_until_driver_message(monkeypatch):
    _, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    got: list = []
    t = threading.Thread(target=lambda: got.append(ctrl.read_response()))
    t.start()
    t.join(timeout=0.2)
    assert t.is_alive()
    _feed(hooks, TELEMETRY_JSON)  # telemetría: encola un status
    t.join(timeout=2)
    assert isinstance(got[0], StatusRobotResponse)


def test_stop_reading_unblocks_with_none(monkeypatch):
    _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    ctrl.stop_reading()
    assert ctrl.read_response() is None


def test_survives_disconnect_reconnect_cycle(monkeypatch):
    """Finding 1: connect() resetea la cola; el None huérfano de disconnect() no
    debe entregarse en el ciclo nuevo."""
    _, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    ctrl.stop_reading()
    assert ctrl.read_response() is None
    ctrl.disconnect()
    ctrl.connect()
    unblocked = threading.Event()
    got: list = []

    def reader():
        got.append(ctrl.read_response())
        unblocked.set()

    threading.Thread(target=reader, daemon=True).start()
    assert not unblocked.wait(timeout=0.2)
    _feed(hooks, CAPS_JSON)
    assert unblocked.wait(timeout=2.0)
    assert isinstance(got[0], CommandsDescriptionRobotResponse)


# --- Ros2Strategy ---

def test_strategy_send_publishes_and_acks(monkeypatch):
    published, hooks = _install_fake_ros(monkeypatch)
    strat = Ros2Strategy(node_name="n", command_topic="cmd", data_topic="data", rclExecutor=_FakeExecutor())

    async def scenario():
        await strat.start()
        _feed(hooks, CAPS_JSON)
        update = await asyncio.wait_for(strat.receive(), 2.0)
        await strat.send({"jsonrpc": "2.0", "method": "start", "id": 7})
        msg = await asyncio.wait_for(strat.receive(), 2.0)
        await strat.stop()
        return update, msg

    update, msg = asyncio.run(scenario())
    assert update["method"] == "command.update"
    assert published[-1] == {"name": "start", "params": {}, "message": "command"}
    assert msg["id"] == 7 and msg["result"]["status"] == "ok"


def test_strategy_set_telemetry_disable_without_loop():
    strat = Ros2Strategy(node_name="n", command_topic="cmd", data_topic="data", rclExecutor=_FakeExecutor())
    assert strat.get_telemetry_enabled() is True
    strat.set_telemetry(False)
    assert strat.get_telemetry_enabled() is False


def test_command_rejected_is_forwarded_not_stored_as_telemetry(monkeypatch):
    """Un rechazo del driver sale como su propio RobotResponse; no cae en el `case _` de
    `_on_data`, que lo guardaría como telemetría."""
    _, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    _feed(hooks, '{"message":"command_rejected","command":"motor_speed","reason":"barrido en curso"}')
    ctrl.stop_reading()
    resp = ctrl.read_response()
    assert isinstance(resp, CommandRejectedRobotResponse)
    assert resp.rejection == CommandRejected(command="motor_speed", reason="barrido en curso")
    assert ctrl.get_status().telemetry is None
