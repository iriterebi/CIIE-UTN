from pathlib import Path

import pytest

from agent.domain.robot_catalog import RobotCatalogError, capabilities_for, load_robot_catalog
from contract.commands import (
    KnownCapabilities, LiteralCommandDescriptor, ToggleCommandDescriptor, TypedCommandDescriptor,
    UnknownCapabilities,
)

MRUV1 = KnownCapabilities(kind="mruv", commands=[
    LiteralCommandDescriptor(command="restart"),
    ToggleCommandDescriptor(
        meta_name="play",
        true=LiteralCommandDescriptor(command="start"),
        false=LiteralCommandDescriptor(command="stop"),
    ),
    TypedCommandDescriptor(command="motor_speed", type="ufloat"),
])

HEADER = "[robots.MRUV1]\n"
KIND = 'kind = "mruv"\n'
COMMANDS = 'commands = ["restart"]\n'


def test_loads_the_repo_robots_toml():
    assert load_robot_catalog(Path("robots.toml"))["MRUV1"] == MRUV1


@pytest.mark.parametrize("content,expected_in_message", [
    pytest.param("[robots.MRUV1", None, id="malformed"),
    pytest.param("# vacío\n", "robots", id="no_robots"),
    pytest.param(HEADER + COMMANDS, "MRUV1", id="missing_kind"),
    pytest.param(HEADER + 'kind = ""\n' + COMMANDS, "MRUV1", id="empty_kind"),
    pytest.param(HEADER + KIND, "MRUV1", id="missing_commands"),
    pytest.param(HEADER + KIND + "commands = []\n", "MRUV1", id="empty_commands"),
    pytest.param(HEADER + KIND + 'commands = ["restart", "<toggle:a>x"]\n', "<toggle:a>x", id="invalid_item"),
    pytest.param(HEADER + KIND + 'commands = ["robot"]\n', "robot", id="reserved_literal"),
    pytest.param(HEADER + KIND + 'commands = ["<toggle:robot|stop>play"]\n', "robot", id="reserved_toggle"),
    pytest.param(HEADER + KIND + 'commands = ["restart", "restart"]\n', "restart", id="duplicate"),
    pytest.param('[robots."MRUV 1"]\n' + KIND + COMMANDS, "MRUV 1", id="bad_code"),
])
def test_invalid_catalogs(tmp_path, content, expected_in_message):
    path = tmp_path / "robots.toml"
    path.write_text(content)
    with pytest.raises(RobotCatalogError) as excinfo:
        load_robot_catalog(path)
    assert (expected_in_message or str(path)) in str(excinfo.value)


def test_missing_file(tmp_path):
    with pytest.raises(RobotCatalogError):
        load_robot_catalog(tmp_path / "no.toml")


def test_capabilities_for():
    catalog = {"MRUV1": MRUV1}
    assert capabilities_for(catalog, "MRUV1") == MRUV1
    assert capabilities_for(catalog, "MRUV2") == UnknownCapabilities()
