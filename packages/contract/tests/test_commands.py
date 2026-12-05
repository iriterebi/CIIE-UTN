import pytest

from contract.commands import (
    KnownCapabilities, LiteralCommandDescriptor, RobotCapabilities, RobotCommand,
    ToggleCommandDescriptor, TypedCommandDescriptor, UnknownCapabilities,
)
from contract.wire import adapter, dump

RESTART = LiteralCommandDescriptor(command="restart")
PLAY = ToggleCommandDescriptor(
    meta_name="play",
    true=LiteralCommandDescriptor(command="start"),
    false=LiteralCommandDescriptor(command="stop"),
)
SPEED_UINT = TypedCommandDescriptor(command="motor_speed", type="uint")
SPEED_FLOAT = TypedCommandDescriptor(command="motor_speed", type="float")
SPEED_UFLOAT = TypedCommandDescriptor(command="motor_speed", type="ufloat")


def test_literal_accepts_only_its_name_without_params():
    assert RESTART.accepts(RobotCommand(name="restart"))
    assert not RESTART.accepts(RobotCommand(name="start"))
    assert not RESTART.accepts(RobotCommand(name="restart", params={"value": 1}))


def test_toggle_accepts_its_two_literals_not_the_meta_name():
    assert PLAY.accepts(RobotCommand(name="start"))
    assert PLAY.accepts(RobotCommand(name="stop"))
    assert not PLAY.accepts(RobotCommand(name="play"))


@pytest.mark.parametrize("cmd,expected", [
    (RobotCommand(name="motor_speed", params={"value": 5}), True),
    (RobotCommand(name="motor_speed", params={"value": 0}), True),
    (RobotCommand(name="motor_speed", params={"value": -1}), False),
    (RobotCommand(name="motor_speed", params={"value": True}), False),
    (RobotCommand(name="motor_speed", params={"value": "5"}), False),
    (RobotCommand(name="motor_speed", params={"value": 7.5}), False),
    (RobotCommand(name="motor_speed"), False),
    (RobotCommand(name="otro", params={"value": 5}), False),
])
def test_typed_uint(cmd, expected):
    assert SPEED_UINT.accepts(cmd) is expected


@pytest.mark.parametrize("value,expected", [(7.5, True), (5, True), (True, False), ("7.5", False), (float("inf"), False)])
def test_typed_float(value, expected):
    assert SPEED_FLOAT.accepts(RobotCommand(name="motor_speed", params={"value": value})) is expected


@pytest.mark.parametrize("value,expected", [
    (7.5, True), (5, True), (0, True), (0.0, True),
    (-0.5, False), (-1, False), (True, False), ("7.5", False), (float("inf"), False), (float("nan"), False),
])
def test_typed_ufloat(value, expected):
    assert SPEED_UFLOAT.accepts(RobotCommand(name="motor_speed", params={"value": value})) is expected


def test_known_capabilities_accepts_if_any_descriptor_does():
    caps = KnownCapabilities(kind="mruv", commands=[RESTART, PLAY, SPEED_UINT])
    assert caps.accepts(RobotCommand(name="stop"))
    assert caps.accepts(RobotCommand(name="motor_speed", params={"value": 3}))
    assert not caps.accepts(RobotCommand(name="jump"))


def test_known_capabilities_declares_command_names():
    caps = KnownCapabilities(kind="mruv", commands=[RESTART, PLAY, SPEED_UINT])
    assert all(caps.declares(name) for name in ("restart", "start", "stop", "motor_speed"))
    assert not caps.declares("play")  # meta_name: etiqueta del toggle, no un comando
    assert not caps.declares("jump")


def test_capabilities_wire_shape_and_roundtrip():
    caps = KnownCapabilities(kind="mruv", commands=[RESTART, PLAY, SPEED_UINT])
    data = dump(caps, RobotCapabilities)
    assert data == {
        "kind": "mruv",
        "commands": [
            {"command": "restart", "_type": "literal"},
            {"meta_name": "play",
             "true": {"command": "start", "_type": "literal"},
             "false": {"command": "stop", "_type": "literal"},
             "_type": "toggle"},
            {"command": "motor_speed", "type": "uint", "_type": "typed-literal"},
        ],
        "status": "known",
        "message": "capabilities",
    }
    assert adapter(RobotCapabilities).validate_python(data) == caps


def test_unknown_capabilities_by_status():
    parsed = adapter(RobotCapabilities).validate_json('{"status":"unknown","message":"capabilities"}')
    assert isinstance(parsed, UnknownCapabilities)


def test_robot_command_wire_shape():
    assert dump(RobotCommand(name="start")) == {"name": "start", "params": {}, "message": "command"}
