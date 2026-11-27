import json
import subprocess
import sys

from contract.export import build_schema

EXPECTED_NAMES = {
    # telemetry
    "MruvTelemetry", "DummyTelemetry", "ArmTelemetry", "Telemetry", "Modo",
    # commands
    "LiteralCommandDescriptor", "ToggleCommandDescriptor", "TypedCommandDescriptor",
    "CommandDescriptor", "KnownCapabilities", "UnknownCapabilities", "RobotCapabilities",
    "CommandRejected", "CommandRejectedUpdate",
    # jsonrpc / robot
    "JsonRpcRequest", "JsonRpcErrorBody", "JsonRpcFailure", "JsonRpcSuccess",
    "RobotStatus", "DispatchResult", "CommandResult", "StatusUpdate", "CommandUpdate",
    "RobotOutputParams", "RobotOutput", "RobotMessage",
    # control
    "Ping", "Pong", "RobotAvailability", "UserError",
}


def test_schema_contains_exactly_the_exported_names():
    defs = build_schema()["$defs"]
    assert EXPECTED_NAMES <= set(defs)
    # Lo que no se marca con export_ts (wire ROS) no debe aparecer.
    assert not {"RobotCommand", "CapabilitiesRequest", "AgentMessage", "DriverMessage"} & set(defs)


def test_fields_have_no_title_and_consts_are_required():
    defs = build_schema()["$defs"]
    mruv = defs["MruvTelemetry"]
    assert all("title" not in prop for prop in mruv["properties"].values())
    assert {"kind", "message", "modo", "pwm"} <= set(mruv["required"])
    assert "tension_g" not in mruv["properties"]
    assert {"velocidad", "pwm_disparo"} <= set(mruv["properties"])
    request = defs["JsonRpcRequest"]
    assert "jsonrpc" in request["required"]
    assert "params" not in request["required"]  # default: opcional al enviar


def test_unions_are_named_refs():
    defs = build_schema()["$defs"]
    telemetry_field = defs["RobotStatus"]["properties"]["telemetry"]
    assert {"$ref": "#/$defs/Telemetry"} in telemetry_field["anyOf"]


def test_cli_prints_the_schema():
    out = subprocess.run([sys.executable, "-m", "contract.export"], capture_output=True, text=True, check=True)
    assert "RobotMessage" in json.loads(out.stdout)["$defs"]
