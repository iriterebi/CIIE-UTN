from src.robot.adapters.robot_message import validate_robot_message


def test_valid_notification_is_forwarded_without_padding():
    msg = {"jsonrpc": "2.0", "method": "robot.output", "params": {"data": "OK"}}
    assert validate_robot_message(msg) == {"params": {"data": "OK"}, "method": "robot.output", "jsonrpc": "2.0"}


def test_valid_failure_keeps_null_id_and_has_no_result():
    out = validate_robot_message({"jsonrpc": "2.0", "error": {"code": -32602, "message": "x"}, "id": None})
    assert out == {"error": {"code": -32602, "message": "x"}, "id": None, "jsonrpc": "2.0"}


def test_invalid_messages_are_dropped():
    assert validate_robot_message({"jsonrpc": "2.0", "method": "otra"}) is None
    assert validate_robot_message("texto") is None
    assert validate_robot_message({"jsonrpc": "2.0", "result": {"status": "ok"}, "id": 1}) is None
