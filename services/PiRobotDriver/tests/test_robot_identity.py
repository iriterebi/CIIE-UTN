import pytest

from agent.domain.robot_identity import RobotCodeQuery, parse_robot_line


def test_parse_robot_line():
    assert parse_robot_line("robot=MRUV1") == "MRUV1"
    assert parse_robot_line("robot=") == ""


@pytest.mark.parametrize("line", ["robot", "ack=robot", "pwm=12", "robots=X"])
def test_parse_robot_line_ignores_other_lines(line):
    assert parse_robot_line(line) is None


def test_first_query_after_3s():
    query = RobotCodeQuery(opened_at=100.0)
    assert not query.due(102.9)
    assert query.due(103.0)
    assert not query.due(103.1)


def test_retries_every_5s_from_the_last_query():
    query = RobotCodeQuery(opened_at=100.0)
    assert query.due(103.0)
    assert not query.due(107.9)
    assert query.due(108.0)
    # Tick tardío: la siguiente consulta se cuenta desde este.
    assert query.due(120.0)
    assert not query.due(120.1)
    assert query.due(125.0)


def test_resolve_before_first_query_stops_queries():
    query = RobotCodeQuery(opened_at=100.0)
    query.resolve()
    assert not query.due(103.0)
    assert not query.due(1000.0)


def test_resolve_after_a_query_stops_queries():
    query = RobotCodeQuery(opened_at=100.0)
    assert query.due(103.0)
    query.resolve()
    assert not query.due(108.0)
    assert not query.due(1000.0)
