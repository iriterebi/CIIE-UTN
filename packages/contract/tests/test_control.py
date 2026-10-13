from contract.control import Ping, Pong, RobotAvailability, UserError
from contract.wire import dump


def test_control_wire_shapes_are_unchanged():
    assert dump(Ping()) == {"type": "ping"}
    assert dump(Pong()) == {"type": "pong"}
    assert dump(RobotAvailability(status="robot_reconnected")) == {"status": "robot_reconnected"}
    assert dump(RobotAvailability(status="robot_disconnected", message="m")) == {
        "status": "robot_disconnected", "message": "m"}
    assert dump(UserError(message="Invalid JSON: x")) == {"message": "Invalid JSON: x", "status": "error"}
