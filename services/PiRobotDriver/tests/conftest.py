"""Stubs mínimos de ROS 2 para importar `SerialScraper` en el host, sin ROS instalado.

Mismo patrón que `services/PiSystemAgent/controller/tests/conftest.py`: si el import real
falla se registran módulos stub. `Node` guarda en `.messages` lo que publica cada
publicador, para que los tests lo lean. Con ROS disponible no se instalan.
"""

import importlib
import logging
import sys
import types


class _StubType:
    """Clase stub; soporta `Stub[T]` en anotaciones (ej. `Publisher[String]`)."""

    def __class_getitem__(cls, _item):
        return cls


class _FakePublisher(_StubType):
    def __init__(self) -> None:
        self.messages: list[str] = []

    def publish(self, msg) -> None:
        self.messages.append(msg.data)


# rclpy guarda su reloj ROS en `Node._clock` y `create_timer` lo usa: una subclase que pise
# ese atributo rompe los timers con rclpy real. El stub lo reproduce para detectarlo en el host.
_ROS_CLOCK = object()


class _Node(_StubType):
    def __init__(self, name: str) -> None:
        self._name = name
        self._clock = _ROS_CLOCK

    def create_publisher(self, _msg_type, _topic, _qos) -> _FakePublisher:
        return _FakePublisher()

    def create_subscription(self, _msg_type, _topic, _callback, _qos) -> object:
        return object()

    def create_timer(self, _period, _callback) -> object:
        if self._clock is not _ROS_CLOCK:
            raise AttributeError("Node._clock fue reemplazado: rclpy lo usa en create_timer")
        return object()

    def get_logger(self) -> logging.Logger:
        return logging.getLogger(f"stub.{self._name}")

    def destroy_node(self) -> None:
        pass


class _String(_StubType):
    def __init__(self) -> None:
        self.data = ""


def _stub_package(name: str, submodules: dict[str, dict[str, object]]) -> None:
    try:
        _ = importlib.import_module(name)
        return
    except ImportError:
        pass

    package = types.ModuleType(name)
    package.__stub__ = True
    sys.modules[name] = package
    for sub, attrs in submodules.items():
        module = types.ModuleType(f"{name}.{sub}")
        module.__dict__.update(attrs)
        sys.modules[f"{name}.{sub}"] = module
        setattr(package, sub, module)


def _stub_class(name: str) -> type:
    return type(name, (_StubType,), {})


_stub_package("rclpy", {
    "node": {"Node": _Node},
    "publisher": {"Publisher": _stub_class("Publisher")},
    "subscription": {"Subscription": _stub_class("Subscription")},
    "timer": {"Timer": _stub_class("Timer")},
    "qos": {"QoSProfile": _stub_class("QoSProfile")},
})
_stub_package("std_msgs", {"msg": {"String": _String}})
_stub_package("sensor_msgs", {"msg": {"Image": _stub_class("Image")}})
