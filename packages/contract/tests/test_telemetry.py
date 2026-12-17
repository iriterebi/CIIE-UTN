import pytest
from pydantic import ValidationError

from contract.telemetry import ArmTelemetry, DummyTelemetry, Modo, MruvTelemetry, Telemetry
from contract.wire import adapter, dump


def test_mruv_roundtrip_by_kind():
    t = MruvTelemetry(modo=Modo.LISTO, pwm=120)
    data = dump(t, Telemetry)
    assert data == {
        "modo": "listo", "pwm": 120, "velocidad": None, "pwm_disparo": None,
        "kind": "mruv", "message": "telemetry",
    }
    assert adapter(Telemetry).validate_python(data) == t


def test_union_dispatches_on_kind():
    assert isinstance(adapter(Telemetry).validate_json('{"kind":"dummy","valor":24.5}'), DummyTelemetry)
    arm = adapter(Telemetry).validate_python({
        "kind": "arm", "base": 0, "cuerpo": 1, "hombro": 2, "brazo": 3,
        "antebrazo_1": 4, "antebrazo_2": 5, "mano": 180,
    })
    assert isinstance(arm, ArmTelemetry)


@pytest.mark.parametrize("payload", [
    {"kind": "mruv", "modo": "listo", "pwm": 256},
    {"kind": "mruv", "modo": "listo", "pwm": 0, "velocidad": -0.5},
    {"kind": "mruv", "modo": "listo", "pwm": 0, "pwm_disparo": 256},
    {"kind": "mruv", "modo": "volando", "pwm": 0},
    {"kind": "otro", "valor": 1.0},
    {"kind": "arm", "base": 181, "cuerpo": 0, "hombro": 0, "brazo": 0,
     "antebrazo_1": 0, "antebrazo_2": 0, "mano": 0},
])
def test_rejects_invalid(payload):
    with pytest.raises(ValidationError):
        adapter(Telemetry).validate_python(payload)


def test_modo_values_match_scraper_vocabulary():
    assert {m.value for m in Modo} == {
        "listo", "enOperacion", "barridoEnCurso", "barridoCompletado",
        "barridoAbortado", "reinicio", "motorDetenido", "detenidoPorSensor",
    }
