# Contratos compartidos (`packages/contract`): plan de implementación

> **Para agentes:** SUB-SKILL REQUERIDA: usar superpowers:subagent-driven-development (recomendado) o superpowers:executing-plans para implementar este plan tarea por tarea. Los pasos usan checkboxes (`- [ ]`) para el seguimiento.

**Objetivo:** crear `packages/contract`, un paquete Python con `pydantic.dataclasses` que declara los contratos de datos entre PiRobotDriver, PiSystemAgent y Api. Los tres servicios lo adoptan: se corrigen los defectos de wire, se suma el anuncio y la validación de capabilities, y se generan los tipos TS del WebClient.

**Arquitectura:** el paquete tiene un módulo por frontera (`telemetry`, `commands`, `ros`, `jsonrpc`, `robot`, `control`), un helper de serialización (`wire`) y un registro de export a TS (`export`).
- **Driver ↔ Agente:** JSON del contrato dentro de `std_msgs/String`.
- **Agente ↔ Api ↔ Web:** JSON-RPC 2.0 estricto.
- **Front:** usa TS generado desde el JSON Schema, solo de lo marcado con `export_ts`.

**Stack:** Python 3.14, pydantic 2.12, uv workspace (`uv_build`), ROS 2 Lyrical (rclpy), FastAPI, Vue 3 + TS, json-schema-to-typescript 15, Podman.

**Spec:** `docs/superpowers/specs/2026-10-13-contratos-compartidos-design.md` (leerla completa antes de la Task 1). Hay un research de apoyo en `tmp/research.contratos.md`.

## Restricciones globales

- `requires-python = ">=3.14"` en el paquete nuevo. Dependencia única: `pydantic>=2.12` (se usa `Field(exclude_if=...)`; el lock tiene 2.12.5).
- Nombre de distribución `ciie-remote-lab-contract` y nombre de import `contract`. Build backend `uv_build`, layout `src/contract/`.
- Todas las dataclasses del contrato: `@dataclass(frozen=True)` de `pydantic.dataclasses`.
- Los campos discriminadores (`message`, `kind`, `status`, `method`, `jsonrpc`, `_type`, `type`) llevan su `Literal` como default.
- Topics y QoS de ROS **no** van en el paquete. Cada servicio conserva sus defaults y sus variables de entorno.
- No agregar `CONTRACT_VERSION`. No tocar contratos de auth (registro, handshake, `send_credentials`, credenciales WS, `success auth`, `UserWsAuthentication`).
- No tocar `ros_tryouts/`. No sobrescribir `services/PiSystemAgent/robot-metadata.json`. No desplegar a la Pi ni a producción.
- `pylock.toml` se regenera **solo** con `uv export --format pylock.toml -o pylock.toml` (raíz).
- Documentación y comentarios nuevos: en español. Los READMEs van en dos versiones (`README.md` en inglés y `README.es.md` en español, cada uno enlazando al otro).
- Firmware MRUV de referencia (otro repo, solo lectura): `../lab2/Arduino/rozamiento/src/main.cpp`. Anuncia `commands=restart,<toggle:start|stop>play,<type:uint>motor_speed` y espera los comandos tipados como el número solo (`"7.5"`).
- Mensajes inválidos: ningún callback ni loop propaga excepciones. Se loguea un warning y se descarta (ver la tabla "Manejo de errores" de la spec).

## Resoluciones respecto de la spec (decididas al escribir el plan)

- **`JsonRpcSuccess` no es genérico.** Va con `result: CommandResult` y vive en `contract.robot`, no en `contract.jsonrpc`. Motivo: el genérico genera el `$def` `JsonRpcSuccess_CommandResult_`, y con eso el nombre en TS queda feo. Verificado en un prototipo. La spec lo permitía.
- **`RobotCommand` se define en `contract.commands`**, para que `accepts()` lo use sin import circular. `contract.ros` lo re-exporta, así que `from contract.ros import RobotCommand` sigue funcionando.
- **Se suma `contract/wire.py`** (`adapter`, `dump`, `dump_json`) para no repetir `TypeAdapter(...)` en tres servicios.
- **Se suma un post-proceso del schema en `contract.export`.** Todo campo con `const` pasa a `required`. En modo `validation`, pydantic deja opcionales los discriminadores con default (`kind?: "mruv"`), y eso rompe el narrowing en TS. Verificado: con el post-proceso salen `kind: "mruv"`.
- **`JsonRpcErrorBody.data` y `RobotAvailability.message` usan `Field(default=None, exclude_if=lambda v: v is None)`.** Así el wire no cambia: `{"status": "robot_reconnected"}` y `{"code": -32000, "message": "..."}` salen sin `null`. Verificado.
- **`python -m contract.export` delega a `contract.export.main()`, importado por nombre.** Si no, el módulo `__main__` tendría un registro vacío distinto del que llenan los `export_ts`.
- **Las funciones puras del driver van en `agent/domain/`** (`mruv_protocol.py`, `wire.py`, `dummy_capabilities.py`). `agent/serial_scraper/__init__.py` y `agent/dummy/__init__.py` importan rclpy/serial, así que esas funciones no se podrían testear en el host.
- **`_reject_command_while_waiting` de la Api responde con el `id` del request rechazado** (antes iba `null`). Es consecuencia directa del "comando completo": ahora el request trae `id` y el front puede correlacionar el rechazo.
- **La validación de los mensajes del robot en la Api se extrae a `src/robot/adapters/robot_message.py`** (`validate_robot_message`). Así se testea sin importar la ruta (que importa la config con variables de entorno).

## Foco de revisión

Casos que la spec implica y que ningún test de tarea cubre por sí mismo. A cada uno se le agregó su test en la tarea dueña:

1. **Anuncio `commands=` con espacios o mayúsculas** (`commands=restart, <toggle:start|stop>play,Jump`): se esperan los ítems válidos tras `strip`, y `Jump` descartado con warning. Test en la Task 4 (`test_parse_commands_strips_and_skips_invalid`).
2. **Dos anuncios `KnownCapabilities` idénticos seguidos** (el Arduino resetea y vuelve a anunciar lo mismo): no se emite un segundo `command.update`. Test en la Task 6 (`test_same_capabilities_twice_emits_one_update`).
3. **Comando con `params` anidados** (`{method: "start", params: {x: {y: 1}}}`): se espera -32602, sin excepción hacia el core. Test en la Task 6 (`test_dispatch_nested_params_is_invalid_params`).
4. **Reconexión del agente** (`connect()` → `disconnect()` → `connect()`): las capabilities del ciclo anterior se descartan y se vuelve a pedir. Test en la Task 6 (`test_reconnect_clears_capabilities_and_requests_again`).
5. **Línea `pwm=` con valor > 255** (ruido serial): se espera que se descarte con warning, sin tumbar el timer del scraper. Test en la Task 4 (`test_next_telemetry_rejects_out_of_range_pwm`).

## Mapa de archivos

| Archivo | Responsabilidad |
|---|---|
| `packages/contract/pyproject.toml`, `Makefile`, `.gitignore`, `README.md`, `README.es.md` | Paquete instalable y targets `test` / `contract.ts` |
| `packages/contract/src/contract/export.py` | `export_ts`, `build_schema`, `main` (CLI) |
| `packages/contract/src/contract/wire.py` | `adapter`, `dump`, `dump_json` |
| `packages/contract/src/contract/telemetry.py` | `Modo`, `MruvTelemetry`, `DummyTelemetry`, `ArmTelemetry`, `Telemetry` |
| `packages/contract/src/contract/commands.py` | `RobotCommand`, descriptores con `accepts`, `Known/UnknownCapabilities`, `RobotCapabilities` |
| `packages/contract/src/contract/ros.py` | `CapabilitiesRequest`, `AgentMessage`, `DriverMessage` (+ re-export `RobotCommand`) |
| `packages/contract/src/contract/jsonrpc.py` | `ErrorCode`, `JsonRpcRequest`, `JsonRpcErrorBody`, `JsonRpcFailure` |
| `packages/contract/src/contract/robot.py` | `CAPABILITIES_METHOD`, `RobotStatus`, `DispatchResult`, `CommandResult`, `JsonRpcSuccess`, notificaciones, `RobotMessage` |
| `packages/contract/src/contract/control.py` | `Ping`, `Pong`, `RobotAvailability`, `UserError` |
| `services/PiRobotDriver/agent/domain/{mruv_protocol,wire,dummy_capabilities}.py` | Lógica pura del driver |
| `services/PiRobotDriver/agent/{serial_scraper/scraper.py,dummy/*.py,__main__.py}` | Nodos ROS que usan esa lógica |
| `services/PiSystemAgent/controller/{robot/*.py,json_rpc.py,strategy/base.py,strategy/remote/ws_strategy.py}` | Adopción en el agente |
| `services/Api/src/robot/{adapters/*.py,routes/m2m.py,repositories/stream_entities.py,services/*.py,entities/*.py}` | Adopción en la Api |
| `services/WebClient/src/{contract/generated.ts,composables/useRobotSocket.ts,components/RobotStatusPanel.vue,components/RobotCommandPanel.vue,pages/RobotControlPage.vue}` | Adopción en el front |
| `services/{Api,PiSystemAgent,PiRobotDriver}/Dockerfile` | Una línea COPY del contract |

Comandos de test base (verificados el 2026-10-13, antes de empezar): `cd services/PiSystemAgent && uv run pytest -q` → `108 passed`; `cd services/Api && uv run pytest -q` → `132 passed`.

---

### Task 1: paquete `contract` con telemetría, comandos y wiring del workspace

**Files:**
- Create: `packages/contract/pyproject.toml`, `packages/contract/.gitignore`, `packages/contract/src/contract/__init__.py`, `packages/contract/src/contract/export.py`, `packages/contract/src/contract/wire.py`, `packages/contract/src/contract/telemetry.py`, `packages/contract/src/contract/commands.py`
- Test: `packages/contract/tests/test_telemetry.py`, `packages/contract/tests/test_commands.py`
- Modify: `pyproject.toml` (raíz), `uv.lock`
- Delete: `packages/.gitkeep`

**Interfaces:**
- Produces:
  - `contract.export.export_ts(obj) -> obj`
  - `contract.wire.adapter(tp) -> TypeAdapter`, `dump(obj, tp=None) -> Any`, `dump_json(obj, tp=None) -> str`
  - `contract.telemetry.{Modo, Servo, MruvTelemetry, DummyTelemetry, ArmTelemetry, Telemetry}`
  - `contract.commands.{RobotCommand, LiteralCommandDescriptor, ToggleCommandDescriptor, TypedCommandDescriptor, CommandDescriptor, KnownCapabilities, UnknownCapabilities, RobotCapabilities}`
  - Cada descriptor y `KnownCapabilities` tienen `accepts(cmd: RobotCommand) -> bool`.

- [ ] **Step 1: crear el esqueleto del paquete y conectarlo al workspace**

`packages/contract/pyproject.toml`:
```toml
[project]
name = "ciie-remote-lab-contract"
version = "0.1.0"
description = "Contratos de datos compartidos entre Api, PiSystemAgent y PiRobotDriver"
requires-python = ">=3.14"
dependencies = ["pydantic>=2.12"]

[dependency-groups]
dev = ["pytest>=8.3.0"]

[build-system]
requires = ["uv_build>=0.8,<1"]
build-backend = "uv_build"

[tool.uv.build-backend]
module-name = "contract"

[tool.pytest.ini_options]
testpaths = ["tests"]
```

`packages/contract/.gitignore`:
```
build/
```

`packages/contract/src/contract/__init__.py`:
```python
"""Contratos de datos compartidos entre los servicios de labs-remoto.

Un módulo por frontera: `telemetry`, `commands`, `ros` (Driver↔Agente), `jsonrpc`,
`robot` (Pi→Api→Web), `control` (mensajes de control no JSON-RPC). `wire` serializa,
`export` genera el JSON Schema para los tipos TS del WebClient.
"""
```

`packages/contract/src/contract/export.py` (primera versión; la Task 3 suma `build_schema`/`main`):
```python
"""Registro de tipos del contrato que se exportan a TypeScript (WebClient)."""

from typing import Any

_REGISTRY: dict[str, Any] = {}


def export_ts[T](obj: T) -> T:
    """Marca `obj` (dataclass o alias `type`) para exportarlo a TS y lo devuelve.

    Sirve como decorador (`@export_ts`) y como llamada (`export_ts(Alias)`).
    """
    name = getattr(obj, "__name__", None)
    if not isinstance(name, str) or not name:
        raise TypeError(f"export_ts necesita un objeto con __name__: {obj!r}")
    previous = _REGISTRY.get(name)
    if previous is not None and previous is not obj:
        raise ValueError(f"export_ts: nombre duplicado {name!r}")
    _REGISTRY[name] = obj
    return obj


def registered() -> dict[str, Any]:
    """Copia del registro (nombre → tipo)."""
    return dict(_REGISTRY)
```

`packages/contract/src/contract/wire.py`:
```python
"""Serialización de los tipos del contrato (con TypeAdapter cacheado por tipo)."""

from functools import cache
from typing import Any

from pydantic import TypeAdapter


@cache
def adapter(tp: Any) -> TypeAdapter[Any]:
    """TypeAdapter cacheado para un tipo o alias `type` del contrato."""
    return TypeAdapter(tp)


def dump(obj: Any, tp: Any = None) -> Any:
    """`obj` como valor JSON-able. `tp`: tipo/alias a usar (default: `type(obj)`)."""
    return adapter(type(obj) if tp is None else tp).dump_python(obj, mode="json")


def dump_json(obj: Any, tp: Any = None) -> str:
    """`obj` como string JSON. `tp`: tipo/alias a usar (default: `type(obj)`)."""
    return adapter(type(obj) if tp is None else tp).dump_json(obj).decode()
```

En el `pyproject.toml` de la raíz, agregar el miembro y el include de pyright:
```toml
[tool.uv.workspace]
members = [
    "services/Api",
    "services/PiSystemAgent",
    "services/PiRobotDriver",
    "packages/contract",
]
```
```toml
[tool.pyright]
include = [
    "services/Api",
    "services/PiSystemAgent",
    "services/PiRobotDriver",
    "packages/contract",
]
```

Run: `git rm packages/.gitkeep && uv lock`
Expected: `Resolved N packages`, y `uv.lock` contiene `name = "ciie-remote-lab-contract"` con `source = { editable = "packages/contract" }`.

- [ ] **Step 2: escribir los tests de telemetría (fallan)**

`packages/contract/tests/test_telemetry.py`:
```python
import pytest
from pydantic import ValidationError

from contract.telemetry import ArmTelemetry, DummyTelemetry, Modo, MruvTelemetry, Telemetry
from contract.wire import adapter, dump


def test_mruv_roundtrip_by_kind():
    t = MruvTelemetry(modo=Modo.LISTO, tension_g=0, pwm=120)
    data = dump(t, Telemetry)
    assert data == {"modo": "listo", "tension_g": 0, "pwm": 120, "kind": "mruv", "message": "telemetry"}
    assert adapter(Telemetry).validate_python(data) == t


def test_union_dispatches_on_kind():
    assert isinstance(adapter(Telemetry).validate_json('{"kind":"dummy","valor":24.5}'), DummyTelemetry)
    arm = adapter(Telemetry).validate_python({
        "kind": "arm", "base": 0, "cuerpo": 1, "hombro": 2, "brazo": 3,
        "antebrazo_1": 4, "antebrazo_2": 5, "mano": 180,
    })
    assert isinstance(arm, ArmTelemetry)


@pytest.mark.parametrize("payload", [
    {"kind": "mruv", "modo": "listo", "tension_g": 0, "pwm": 256},
    {"kind": "mruv", "modo": "listo", "tension_g": -1, "pwm": 0},
    {"kind": "mruv", "modo": "volando", "tension_g": 0, "pwm": 0},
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
        "barridoAbortado", "reinicio", "motorDetenido",
    }
```

Run: `cd packages/contract && uv run pytest tests/test_telemetry.py -q`
Expected: FAIL (`ModuleNotFoundError: No module named 'contract.telemetry'`).

- [ ] **Step 3: implementar `contract/telemetry.py`**

```python
"""Telemetría del robot: una dataclass por tipo de robot, discriminada por `kind`.

La publica el driver por ROS (dentro de `DriverMessage`) y viaja en `status.update`
(`RobotStatus.telemetry`).
"""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field
from pydantic.dataclasses import dataclass

from .export import export_ts


class Modo(StrEnum):
    """Estado del experimento MRUV (derivado de las líneas seriales del firmware)."""

    LISTO = "listo"
    EN_OPERACION = "enOperacion"
    BARRIDO_EN_CURSO = "barridoEnCurso"
    BARRIDO_COMPLETADO = "barridoCompletado"
    BARRIDO_ABORTADO = "barridoAbortado"
    REINICIO = "reinicio"
    MOTOR_DETENIDO = "motorDetenido"


type Servo = Annotated[int, Field(ge=0, le=180)]


@export_ts
@dataclass(frozen=True)
class MruvTelemetry:
    """Motor MRUV. `tension_g` la estima el firmware a partir del pwm (no es medida)."""

    modo: Modo
    tension_g: Annotated[int, Field(ge=0)]
    pwm: Annotated[int, Field(ge=0, le=255)]  # PWM de 8 bits (PWM_MAX = 255 en main.cpp)
    kind: Literal["mruv"] = "mruv"
    message: Literal["telemetry"] = "telemetry"


@export_ts
@dataclass(frozen=True)
class DummyTelemetry:
    valor: float
    kind: Literal["dummy"] = "dummy"
    message: Literal["telemetry"] = "telemetry"


@export_ts
@dataclass(frozen=True)
class ArmTelemetry:
    """Brazo de 7 servos (lo emite el mock del agente)."""

    base: Servo
    cuerpo: Servo
    hombro: Servo
    brazo: Servo
    antebrazo_1: Servo
    antebrazo_2: Servo
    mano: Servo
    kind: Literal["arm"] = "arm"
    message: Literal["telemetry"] = "telemetry"


type Telemetry = Annotated[MruvTelemetry | DummyTelemetry | ArmTelemetry, Field(discriminator="kind")]
export_ts(Telemetry)
```

Run: `cd packages/contract && uv run pytest tests/test_telemetry.py -q`
Expected: `8 passed`.

- [ ] **Step 4: escribir los tests de comandos (fallan)**

`packages/contract/tests/test_commands.py`:
```python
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


def test_known_capabilities_accepts_if_any_descriptor_does():
    caps = KnownCapabilities(kind="mruv", commands=[RESTART, PLAY, SPEED_UINT])
    assert caps.accepts(RobotCommand(name="stop"))
    assert caps.accepts(RobotCommand(name="motor_speed", params={"value": 3}))
    assert not caps.accepts(RobotCommand(name="jump"))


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
```

Run: `cd packages/contract && uv run pytest tests/test_commands.py -q`
Expected: FAIL (`ModuleNotFoundError: No module named 'contract.commands'`).

- [ ] **Step 5: implementar `contract/commands.py`**

```python
"""Comandos del robot: el comando que se envía y los descriptores con que el robot
anuncia qué acepta (capabilities). El driver es la fuente de verdad: parsea el anuncio
`commands=` del firmware y lo publica como `KnownCapabilities`.
"""

import math
from dataclasses import field
from typing import Annotated, Literal

from pydantic import Field
from pydantic.dataclasses import dataclass

from .export import export_ts


@dataclass(frozen=True)
class RobotCommand:
    """Comando hacia el robot (agente → driver). Tipados: `params == {"value": v}`."""

    name: str
    params: dict[str, int | float | str | bool] = field(default_factory=dict)
    message: Literal["command"] = "command"


@export_ts
@dataclass(frozen=True)
class LiteralCommandDescriptor:
    command: str
    _type: Literal["literal"] = "literal"

    def accepts(self, cmd: RobotCommand) -> bool:
        return cmd.name == self.command and not cmd.params


@export_ts
@dataclass(frozen=True)
class ToggleCommandDescriptor:
    """Par de comandos (ej. start/stop). `meta_name` (ej. "play") NO es un comando."""

    meta_name: str
    true: LiteralCommandDescriptor
    false: LiteralCommandDescriptor
    _type: Literal["toggle"] = "toggle"

    def accepts(self, cmd: RobotCommand) -> bool:
        return self.true.accepts(cmd) or self.false.accepts(cmd)


@export_ts
@dataclass(frozen=True)
class TypedCommandDescriptor:
    """Comando con un valor: `RobotCommand(name=command, params={"value": v})`."""

    command: str
    type: Literal["uint", "float"]
    _type: Literal["typed-literal"] = "typed-literal"

    def accepts(self, cmd: RobotCommand) -> bool:
        if cmd.name != self.command or set(cmd.params) != {"value"}:
            return False
        value = cmd.params["value"]
        if isinstance(value, bool):  # bool es subclase de int: no cuenta como número
            return False
        match self.type:
            case "uint":
                return isinstance(value, int) and value >= 0
            case "float":
                return isinstance(value, (int, float)) and math.isfinite(value)


type CommandDescriptor = Annotated[
    LiteralCommandDescriptor | ToggleCommandDescriptor | TypedCommandDescriptor,
    Field(discriminator="_type"),
]
export_ts(CommandDescriptor)


@export_ts
@dataclass(frozen=True)
class KnownCapabilities:
    kind: str  # tipo de robot (mismo valor que Telemetry.kind)
    commands: list[CommandDescriptor]
    status: Literal["known"] = "known"
    message: Literal["capabilities"] = "capabilities"

    def accepts(self, cmd: RobotCommand) -> bool:
        return any(d.accepts(cmd) for d in self.commands)


@export_ts
@dataclass(frozen=True)
class UnknownCapabilities:
    """El driver todavía no recibió el anuncio del firmware."""

    status: Literal["unknown"] = "unknown"
    message: Literal["capabilities"] = "capabilities"


type RobotCapabilities = Annotated[KnownCapabilities | UnknownCapabilities, Field(discriminator="status")]
export_ts(RobotCapabilities)
```

Run: `cd packages/contract && uv run pytest -q`
Expected: `27 passed` (8 de telemetría + 19 de comandos).

- [ ] **Step 6: commit**

```bash
git add pyproject.toml uv.lock packages/
git commit -m "feat(contract): paquete compartido con telemetría y comandos"
```

---

### Task 2: wire ROS, JSON-RPC, mensajes del robot y control

**Files:**
- Create: `packages/contract/src/contract/ros.py`, `jsonrpc.py`, `robot.py`, `control.py`
- Test: `packages/contract/tests/test_ros.py`, `test_jsonrpc_robot.py`, `test_control.py`

**Interfaces:**
- Consumes: Task 1 (`Telemetry`, `RobotCommand`, `KnownCapabilities`, `RobotCapabilities`, `adapter`, `dump`, `export_ts`).
- Produces:
  - `contract.ros.{RobotCommand, CapabilitiesRequest, AgentMessage, DriverMessage}`
  - `contract.jsonrpc.{ErrorCode, JsonRpcRequest, JsonRpcErrorBody, JsonRpcFailure}`
  - `contract.robot.{CAPABILITIES_METHOD, RobotStatus, DispatchResult, CommandResult, JsonRpcSuccess, StatusUpdate, CommandUpdate, RobotOutputParams, RobotOutput, RobotMessage}`
  - `contract.control.{Ping, Pong, RobotAvailability, UserError}`

- [ ] **Step 1: escribir los tests (fallan)**

`packages/contract/tests/test_ros.py`:
```python
import pytest
from pydantic import ValidationError

from contract.commands import KnownCapabilities, LiteralCommandDescriptor, UnknownCapabilities
from contract.ros import AgentMessage, CapabilitiesRequest, DriverMessage, RobotCommand
from contract.telemetry import Modo, MruvTelemetry
from contract.wire import adapter, dump_json


def test_agent_message_discriminates_command_and_request():
    assert adapter(AgentMessage).validate_json('{"message":"capabilities_request"}') == CapabilitiesRequest()
    cmd = adapter(AgentMessage).validate_json('{"message":"command","name":"start"}')
    assert cmd == RobotCommand(name="start")


def test_driver_message_nested_union():
    t = MruvTelemetry(modo=Modo.LISTO, tension_g=0, pwm=0)
    assert adapter(DriverMessage).validate_json(dump_json(t, DriverMessage)) == t
    caps = KnownCapabilities(kind="dummy", commands=[LiteralCommandDescriptor(command="restart")])
    assert adapter(DriverMessage).validate_json(dump_json(caps, DriverMessage)) == caps
    assert adapter(DriverMessage).validate_json('{"message":"capabilities","status":"unknown"}') == UnknownCapabilities()


@pytest.mark.parametrize("raw", ["modo=listo pwm=0", '{"message":"otra"}', '{"kind":"mruv"}', "commands=restart"])
def test_driver_message_rejects_non_contract(raw):
    with pytest.raises(ValidationError):
        adapter(DriverMessage).validate_json(raw)
```

`packages/contract/tests/test_jsonrpc_robot.py`:
```python
import pytest
from pydantic import ValidationError

from contract.commands import KnownCapabilities, UnknownCapabilities
from contract.jsonrpc import ErrorCode, JsonRpcErrorBody, JsonRpcFailure, JsonRpcRequest
from contract.robot import (
    CAPABILITIES_METHOD, CommandUpdate, DispatchResult, JsonRpcSuccess, RobotMessage,
    RobotOutput, RobotOutputParams, RobotStatus, StatusUpdate,
)
from contract.telemetry import DummyTelemetry
from contract.wire import adapter, dump


def test_request_ignores_extras_and_requires_id():
    req = adapter(JsonRpcRequest).validate_python(
        {"jsonrpc": "2.0", "method": "start", "id": 1, "access_token": "t", "robot_id": "r"})
    assert dump(req) == {"method": "start", "id": 1, "params": {}, "jsonrpc": "2.0"}
    with pytest.raises(ValidationError):
        adapter(JsonRpcRequest).validate_python({"jsonrpc": "2.0", "method": "start"})
    with pytest.raises(ValidationError):
        adapter(JsonRpcRequest).validate_python({"jsonrpc": "1.0", "method": "start", "id": 1})


def test_success_has_no_error_and_failure_has_no_result():
    ok = JsonRpcSuccess(result=DispatchResult(method="start", response="mensaje enviado", commands_count=None), id=3)
    assert dump(ok, RobotMessage) == {
        "result": {"method": "start", "response": "mensaje enviado", "commands_count": None, "status": "ok"},
        "id": 3, "jsonrpc": "2.0",
    }
    ko = JsonRpcFailure(error=JsonRpcErrorBody(code=ErrorCode.INVALID_PARAMS, message="x"), id=None)
    assert dump(ko, RobotMessage) == {"error": {"code": -32602, "message": "x"}, "id": None, "jsonrpc": "2.0"}


def test_notifications_have_no_id():
    status = StatusUpdate(params=RobotStatus(status="online", mock=False, node="n", telemetry=DummyTelemetry(valor=1.5)))
    data = dump(status, RobotMessage)
    assert "id" not in data
    assert data["method"] == "status.update"
    assert data["params"]["telemetry"] == {"valor": 1.5, "kind": "dummy", "message": "telemetry"}


@pytest.mark.parametrize("msg,cls", [
    ({"jsonrpc": "2.0", "result": {"status": "ok", "method": "m", "response": "r", "commands_count": 2}, "id": 1}, JsonRpcSuccess),
    ({"jsonrpc": "2.0", "result": {"status": "unknown", "message": "capabilities"}, "id": 2}, JsonRpcSuccess),
    ({"jsonrpc": "2.0", "error": {"code": -32000, "message": "x"}, "id": None}, JsonRpcFailure),
    ({"jsonrpc": "2.0", "method": "status.update", "params": {"status": "online", "mock": True, "node": None, "telemetry": None}}, StatusUpdate),
    ({"jsonrpc": "2.0", "method": "command.update", "params": {"kind": "arm", "commands": [], "status": "known", "message": "capabilities"}}, CommandUpdate),
    ({"jsonrpc": "2.0", "method": "robot.output", "params": {"data": "OK"}}, RobotOutput),
])
def test_robot_message_discriminates_all_variants(msg, cls):
    assert isinstance(adapter(RobotMessage).validate_python(msg), cls)


def test_command_result_discriminates_dispatch_vs_capabilities():
    ok = adapter(RobotMessage).validate_python(
        {"jsonrpc": "2.0", "result": {"kind": "arm", "commands": [], "status": "known", "message": "capabilities"}, "id": 9})
    assert isinstance(ok.result, KnownCapabilities)
    unk = adapter(RobotMessage).validate_python(
        {"jsonrpc": "2.0", "result": {"status": "unknown", "message": "capabilities"}, "id": 9})
    assert isinstance(unk.result, UnknownCapabilities)


@pytest.mark.parametrize("msg", [
    {"jsonrpc": "2.0", "method": "otra.cosa", "params": {}},
    {"jsonrpc": "2.0", "result": {"status": "ok"}, "id": 1},
    {"foo": 1},
])
def test_robot_message_rejects_unknown(msg):
    with pytest.raises(ValidationError):
        adapter(RobotMessage).validate_python(msg)


def test_robot_output_and_reserved_method():
    assert dump(RobotOutput(params=RobotOutputParams(data="OK")), RobotMessage) == {
        "params": {"data": "OK"}, "method": "robot.output", "jsonrpc": "2.0"}
    assert CAPABILITIES_METHOD == "capabilities.get"
```

`packages/contract/tests/test_control.py`:
```python
from contract.control import Ping, Pong, RobotAvailability, UserError
from contract.wire import dump


def test_control_wire_shapes_are_unchanged():
    assert dump(Ping()) == {"type": "ping"}
    assert dump(Pong()) == {"type": "pong"}
    assert dump(RobotAvailability(status="robot_reconnected")) == {"status": "robot_reconnected"}
    assert dump(RobotAvailability(status="robot_disconnected", message="m")) == {
        "status": "robot_disconnected", "message": "m"}
    assert dump(UserError(message="Invalid JSON: x")) == {"message": "Invalid JSON: x", "status": "error"}
```

Run: `cd packages/contract && uv run pytest -q`
Expected: FAIL en los tres archivos nuevos (`ModuleNotFoundError`); los 27 anteriores pasan.

- [ ] **Step 2: implementar `contract/ros.py`**

```python
"""Wire Driver↔Agente: JSON del contrato dentro de `std_msgs/String`.

Topic de comandos (agente → driver): `AgentMessage`.
Topic de datos (driver → agente): `DriverMessage`.
"""

from typing import Annotated, Literal

from pydantic import Field
from pydantic.dataclasses import dataclass

from .commands import RobotCapabilities, RobotCommand
from .telemetry import Telemetry

__all__ = ["AgentMessage", "CapabilitiesRequest", "DriverMessage", "RobotCommand"]


@dataclass(frozen=True)
class CapabilitiesRequest:
    """El agente pide que el driver (re)publique sus capabilities."""

    message: Literal["capabilities_request"] = "capabilities_request"


type AgentMessage = Annotated[RobotCommand | CapabilitiesRequest, Field(discriminator="message")]

# Unión anidada: afuera por `message`, adentro por `kind` (telemetría) o `status` (capabilities).
type DriverMessage = Annotated[Telemetry | RobotCapabilities, Field(discriminator="message")]
```

- [ ] **Step 3: implementar `contract/jsonrpc.py`**

```python
"""Sobres JSON-RPC 2.0 estrictos: cada sobre sólo tiene sus campos."""

from dataclasses import field
from enum import IntEnum
from typing import Literal

from pydantic import Field, JsonValue
from pydantic.dataclasses import dataclass

from .export import export_ts


class ErrorCode(IntEnum):
    PARSE_ERROR = -32700
    INVALID_REQUEST = -32600
    METHOD_NOT_FOUND = -32601
    INVALID_PARAMS = -32602
    INTERNAL_ERROR = -32603
    ROBOT_UNAVAILABLE = -32000


@export_ts
@dataclass(frozen=True)
class JsonRpcRequest:
    """Request con id obligatorio. Los campos extra (ej. `access_token`) se ignoran."""

    method: str
    id: str | int
    params: dict[str, JsonValue] = field(default_factory=dict)
    jsonrpc: Literal["2.0"] = "2.0"


@export_ts
@dataclass(frozen=True)
class JsonRpcErrorBody:
    code: int  # valores de ErrorCode
    message: str
    data: JsonValue | None = Field(default=None, exclude_if=lambda v: v is None)


@export_ts
@dataclass(frozen=True)
class JsonRpcFailure:
    error: JsonRpcErrorBody
    id: str | int | None
    jsonrpc: Literal["2.0"] = "2.0"
```

- [ ] **Step 4: implementar `contract/robot.py`**

```python
"""Mensajes que viajan Pi → Api → Web: respuestas JSON-RPC y notificaciones del robot."""

from typing import Annotated, Any, Literal

from pydantic import Discriminator, Tag
from pydantic.dataclasses import dataclass

from .commands import KnownCapabilities, RobotCapabilities
from .export import export_ts
from .jsonrpc import JsonRpcFailure
from .telemetry import Telemetry

CAPABILITIES_METHOD = "capabilities.get"
"""Método reservado: lo responde el agente, no el robot. No choca con los comandos
del robot (la gramática `commands=` sólo admite `[a-z_]`)."""


@export_ts
@dataclass(frozen=True)
class RobotStatus:
    status: Literal["online", "disconnected"]
    mock: bool
    node: str | None
    telemetry: Telemetry | None  # None mientras no llegó ninguna lectura


@export_ts
@dataclass(frozen=True)
class DispatchResult:
    """El comando se validó y salió. NO afirma que el robot lo haya ejecutado."""

    method: str
    response: str
    commands_count: int | None
    status: Literal["ok"] = "ok"


def _field(value: Any, name: str) -> Any:
    return value.get(name) if isinstance(value, dict) else getattr(value, name, None)


def _result_tag(value: Any) -> str:
    return "capabilities" if _field(value, "message") == "capabilities" else "dispatch"


type CommandResult = Annotated[
    Annotated[DispatchResult, Tag("dispatch")] | Annotated[RobotCapabilities, Tag("capabilities")],
    Discriminator(_result_tag),
]
export_ts(CommandResult)


@export_ts
@dataclass(frozen=True)
class JsonRpcSuccess:
    result: CommandResult
    id: str | int
    jsonrpc: Literal["2.0"] = "2.0"


@export_ts
@dataclass(frozen=True)
class StatusUpdate:
    params: RobotStatus
    method: Literal["status.update"] = "status.update"
    jsonrpc: Literal["2.0"] = "2.0"


@export_ts
@dataclass(frozen=True)
class CommandUpdate:
    """El agente recibió un anuncio de capabilities nuevo."""

    params: KnownCapabilities
    method: Literal["command.update"] = "command.update"
    jsonrpc: Literal["2.0"] = "2.0"


@export_ts
@dataclass(frozen=True)
class RobotOutputParams:
    data: str


@export_ts
@dataclass(frozen=True)
class RobotOutput:
    params: RobotOutputParams
    method: Literal["robot.output"] = "robot.output"
    jsonrpc: Literal["2.0"] = "2.0"


def _robot_message_tag(value: Any) -> str | None:
    method = _field(value, "method")
    if method is not None:
        return method
    if _field(value, "error") is not None:
        return "failure"
    if _field(value, "result") is not None:
        return "success"
    return None


type RobotMessage = Annotated[
    Annotated[JsonRpcSuccess, Tag("success")]
    | Annotated[JsonRpcFailure, Tag("failure")]
    | Annotated[StatusUpdate, Tag("status.update")]
    | Annotated[CommandUpdate, Tag("command.update")]
    | Annotated[RobotOutput, Tag("robot.output")],
    Discriminator(_robot_message_tag),
]
export_ts(RobotMessage)
```

- [ ] **Step 5: implementar `contract/control.py`**

```python
"""Mensajes de control que no son JSON-RPC (heartbeat, avisos de la Api al usuario)."""

from typing import Literal

from pydantic import Field
from pydantic.dataclasses import dataclass

from .export import export_ts


@export_ts
@dataclass(frozen=True)
class Ping:
    type: Literal["ping"] = "ping"


@export_ts
@dataclass(frozen=True)
class Pong:
    type: Literal["pong"] = "pong"


@export_ts
@dataclass(frozen=True)
class RobotAvailability:
    """Api → usuario. `message` se omite del wire cuando es None."""

    status: Literal["robot_disconnected", "robot_reconnected", "robot_unavailable"]
    message: str | None = Field(default=None, exclude_if=lambda v: v is None)


@export_ts
@dataclass(frozen=True)
class UserError:
    """Api → usuario: payload/JSON inválido (y errores de auth, de forma intacta)."""

    message: str
    status: Literal["error"] = "error"
```

Run: `cd packages/contract && uv run pytest -q`
Expected: todos pasan (27 + 6 de ros + 14 de jsonrpc/robot + 1 de control = `48 passed`).

- [ ] **Step 6: commit**

```bash
git add packages/contract
git commit -m "feat(contract): wire ROS, JSON-RPC estricto, mensajes del robot y control"
```

---

### Task 3: export a JSON Schema, Makefile y READMEs del paquete

**Files:**
- Modify: `packages/contract/src/contract/export.py`
- Create: `packages/contract/Makefile`, `packages/contract/README.md`, `packages/contract/README.es.md`
- Test: `packages/contract/tests/test_export.py`

**Interfaces:**
- Consumes: el registro `_REGISTRY` de la Task 1 y todos los módulos de las Tasks 1 y 2.
- Produces: `contract.export.build_schema() -> dict[str, Any]`, `contract.export.main() -> None`, y los targets `make test`, `make contract.schema` y `make contract.ts` en `packages/contract/Makefile`.

- [ ] **Step 1: escribir el test (falla)**

`packages/contract/tests/test_export.py`:
```python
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
    assert {"kind", "message", "modo", "tension_g", "pwm"} <= set(mruv["required"])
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
```

Run: `cd packages/contract && uv run pytest tests/test_export.py -q`
Expected: FAIL (`ImportError: cannot import name 'build_schema'`).

- [ ] **Step 2: implementar `build_schema` y `main` en `contract/export.py`**

Agregar al final del archivo de la Task 1:
```python
import importlib
import json

from pydantic import TypeAdapter
from pydantic.json_schema import GenerateJsonSchema

# Módulos que registran tipos con export_ts (se importan antes de armar el schema).
_MODULES = (
    "contract.telemetry", "contract.commands", "contract.ros",
    "contract.jsonrpc", "contract.robot", "contract.control",
)


class _NoFieldTitles(GenerateJsonSchema):
    """Sin `title` por campo: evita alias TS ruidosos (`Kind1`, `TensionG`)."""

    def field_title_should_be_set(self, schema: Any) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        return False


def build_schema() -> dict[str, Any]:
    """Un único JSON Schema con un `$defs` por cada tipo registrado con export_ts."""
    for module in _MODULES:
        importlib.import_module(module)

    defs: dict[str, Any] = {}
    for name, obj in _REGISTRY.items():
        schema = TypeAdapter(obj).json_schema(
            mode="validation", schema_generator=_NoFieldTitles, ref_template="#/$defs/{model}",
        )
        defs.update(schema.pop("$defs", {}))
        defs.setdefault(name, schema)

    # En modo validation los discriminadores con default salen opcionales; para que TS
    # pueda hacer narrowing (`kind: "mruv"`), todo campo `const` es obligatorio.
    for definition in defs.values():
        consts = [k for k, v in definition.get("properties", {}).items() if "const" in v]
        if consts:
            definition["required"] = sorted(set(definition.get("required", [])) | set(consts))

    return {"title": "Contract", "type": "object", "additionalProperties": False, "$defs": defs}


def main() -> None:
    print(json.dumps(build_schema(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    # `python -m contract.export` corre este archivo como `__main__`, con un _REGISTRY
    # propio y vacío: hay que usar el del módulo `contract.export` real.
    from contract.export import main as _main

    _main()
```
Mover los imports nuevos (`importlib`, `json`, `TypeAdapter`, `GenerateJsonSchema`) al bloque de imports del principio del archivo.

Run: `cd packages/contract && uv run pytest -q`
Expected: todos pasan (`52 passed`).

- [ ] **Step 3: Makefile y READMEs**

`packages/contract/Makefile`:
```make
# Contratos compartidos. `contract.ts` regenera los tipos TS del WebClient: correrlo
# después de tocar cualquier tipo marcado con export_ts.
REPO_ROOT := $(abspath $(CURDIR)/../..)
WEBCLIENT := $(REPO_ROOT)/services/WebClient
SCHEMA := $(CURDIR)/build/contract.schema.json

.PHONY: test contract.schema contract.ts
.DEFAULT_GOAL := test

test:
	uv run pytest

contract.schema:
	mkdir -p $(CURDIR)/build
	uv run python -m contract.export > $(SCHEMA)

contract.ts: contract.schema
	mkdir -p $(WEBCLIENT)/src/contract
	$(WEBCLIENT)/node_modules/.bin/json2ts --unreachableDefinitions --additionalProperties false \
		--bannerComment "/* Generado desde packages/contract con 'make contract.ts'. NO EDITAR A MANO. */" \
		-i $(SCHEMA) -o $(WEBCLIENT)/src/contract/generated.ts
```

`packages/contract/README.es.md`:
```markdown
# contract

> English version: [README.md](README.md)

Contratos de datos compartidos entre `services/Api`, `services/PiSystemAgent` y
`services/PiRobotDriver`, declarados como `pydantic.dataclasses`. Diseño:
`docs/superpowers/specs/2026-10-13-contratos-compartidos-design.md`.

| Módulo | Frontera |
|---|---|
| `telemetry` | Telemetría por tipo de robot (`kind`) |
| `commands` | `RobotCommand`, descriptores y capabilities |
| `ros` | Wire Driver↔Agente (JSON en `std_msgs/String`) |
| `jsonrpc`, `robot` | JSON-RPC 2.0 Pi → Api → Web |
| `control` | Ping/pong y avisos de la Api al usuario |

## Flujo de capabilities

El driver es la fuente de verdad: parsea el anuncio `commands=` del firmware y lo publica
como `KnownCapabilities`. El agente lo pide (`CapabilitiesRequest`) al conectar y cuando
el front llama `capabilities.get`; si el driver todavía no lo tiene, responde
`UnknownCapabilities`. El front reintenta cada 2 s hasta obtener `known`.

## Comandos

    make test          # pytest
    make contract.ts   # regenera services/WebClient/src/contract/generated.ts

**Después de tocar un tipo marcado con `export_ts`, correr `make contract.ts`** y commitear
el `.ts` generado (no hay chequeo automático de desalineación).
```

`packages/contract/README.md`: la misma estructura en inglés, con `> Versión en español: [README.es.md](README.es.md)` en la segunda línea.

- [ ] **Step 4: commit**

```bash
git add packages/contract
git commit -m "feat(contract): export a JSON Schema para los tipos TS del WebClient"
```

---

### Task 4: lógica pura del driver (protocolo MRUV, wire, capabilities del dummy)

**Files:**
- Create: `services/PiRobotDriver/agent/domain/mruv_protocol.py`, `services/PiRobotDriver/agent/domain/wire.py`, `services/PiRobotDriver/agent/domain/dummy_capabilities.py`
- Test: `services/PiRobotDriver/tests/test_mruv_protocol.py`, `services/PiRobotDriver/tests/test_wire.py`
- Modify: `services/PiRobotDriver/pyproject.toml`, `uv.lock`

**Interfaces:**
- Consumes: `contract.commands.*`, `contract.telemetry.*`, `contract.ros.{AgentMessage, DriverMessage}`, `contract.wire.adapter`.
- Produces:
  - `agent.domain.mruv_protocol`:
    - `MODO_MAP: dict[str, Modo]`, `INITIAL_TELEMETRY: MruvTelemetry`, `COMMANDS_PREFIX = "commands="`
    - `next_telemetry(prev: MruvTelemetry, line: str) -> MruvTelemetry | None`
    - `parse_commands(line: str, kind: str) -> KnownCapabilities`
    - `command_to_serial(cmd: RobotCommand, caps: KnownCapabilities | None) -> str | None`
  - `agent.domain.wire`:
    - `type DataFormat = Literal["json", "keyvalue"]`
    - `encode_driver_message(msg) -> str`, `to_key_value(t) -> str`, `encode_telemetry(t, fmt) -> str`
    - `decode_agent_message(raw: str) -> AgentMessage | None`
  - `agent.domain.dummy_capabilities.DUMMY_CAPABILITIES: KnownCapabilities`

- [ ] **Step 1: dependencias del driver**

En `services/PiRobotDriver/pyproject.toml`, agregar `"ciie-remote-lab-contract"` a `dependencies` y sumar al final:
```toml
[dependency-groups]
dev = ["pytest>=8.3.0"]

[tool.uv.sources]
ciie-remote-lab-contract = { workspace = true }

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]
```

Run: `uv lock` (desde la raíz)
Expected: `ciie-remote-lab-robot-driver` lista `ciie-remote-lab-contract` entre sus dependencias en `uv.lock`.

- [ ] **Step 2: escribir los tests (fallan)**

`services/PiRobotDriver/tests/test_mruv_protocol.py`:
```python
import logging

import pytest
from pydantic import ValidationError

from agent.domain.mruv_protocol import (
    INITIAL_TELEMETRY, command_to_serial, next_telemetry, parse_commands,
)
from contract.commands import (
    KnownCapabilities, LiteralCommandDescriptor, RobotCommand, ToggleCommandDescriptor,
    TypedCommandDescriptor,
)
from contract.telemetry import Modo, MruvTelemetry

FIRMWARE_ANNOUNCE = "commands=restart,<toggle:start|stop>play,<type:uint>motor_speed"


@pytest.mark.parametrize("line,modo", [
    ("sweep_start", Modo.BARRIDO_EN_CURSO),
    ("sweep_end", Modo.BARRIDO_COMPLETADO),
    ("sweep_aborted", Modo.BARRIDO_ABORTADO),
    ("experiment_restart", Modo.REINICIO),
    ("motor_stopped", Modo.MOTOR_DETENIDO),
    ("MRUV motor controller ready", Modo.LISTO),
])
def test_mode_lines(line, modo):
    t = next_telemetry(INITIAL_TELEMETRY, line)
    assert t == MruvTelemetry(modo=modo, tension_g=0, pwm=0)


def test_operation_line_from_firmware():
    t = next_telemetry(INITIAL_TELEMETRY, "t=12345 in=7.50 pwm=208 tension en gramos=193")
    assert t == MruvTelemetry(modo=Modo.EN_OPERACION, tension_g=193, pwm=208)


def test_sweep_line_keeps_sweeping_mode():
    t = next_telemetry(INITIAL_TELEMETRY, "pwm=120 tension en gramos=107")
    assert t == MruvTelemetry(modo=Modo.BARRIDO_EN_CURSO, tension_g=107, pwm=120)


def test_negative_tension_becomes_zero():
    # Con "0" el firmware calcula map(0, 80, 255, 50, 250) = -41 (main.cpp:121).
    prev = MruvTelemetry(modo=Modo.EN_OPERACION, tension_g=150, pwm=200)
    t = next_telemetry(prev, "t=1 in=0.00 pwm=0 tension en gramos=-41")
    assert t == MruvTelemetry(modo=Modo.EN_OPERACION, tension_g=0, pwm=0)


@pytest.mark.parametrize("line", ["Send value [0-10] + newline", "basura", FIRMWARE_ANNOUNCE])
def test_non_telemetry_lines_return_none(line):
    assert next_telemetry(INITIAL_TELEMETRY, line) is None


def test_next_telemetry_rejects_out_of_range_pwm():
    with pytest.raises(ValidationError):
        next_telemetry(INITIAL_TELEMETRY, "pwm=999 tension en gramos=10")


def test_parse_real_firmware_announcement():
    caps = parse_commands(FIRMWARE_ANNOUNCE, kind="mruv")
    assert caps == KnownCapabilities(kind="mruv", commands=[
        LiteralCommandDescriptor(command="restart"),
        ToggleCommandDescriptor(
            meta_name="play",
            true=LiteralCommandDescriptor(command="start"),
            false=LiteralCommandDescriptor(command="stop"),
        ),
        TypedCommandDescriptor(command="motor_speed", type="uint"),
    ])


def test_parse_commands_strips_and_skips_invalid(caplog):
    caplog.set_level(logging.WARNING)
    caps = parse_commands("commands=restart, <toggle:start|stop>play,Jump,<toggle:a>x,<type:int>y", kind="mruv")
    assert [type(d).__name__ for d in caps.commands] == ["LiteralCommandDescriptor", "ToggleCommandDescriptor"]
    assert "Jump" in caplog.text and "<toggle:a>x" in caplog.text and "<type:int>y" in caplog.text


def test_parse_commands_requires_prefix():
    with pytest.raises(ValueError):
        parse_commands("restart", kind="mruv")


def test_command_to_serial():
    caps = parse_commands(FIRMWARE_ANNOUNCE, kind="mruv")
    assert command_to_serial(RobotCommand(name="start"), caps) == "start"
    assert command_to_serial(RobotCommand(name="restart"), caps) == "restart"
    assert command_to_serial(RobotCommand(name="motor_speed", params={"value": 5}), caps) == "5"
    assert command_to_serial(RobotCommand(name="play"), caps) is None
    assert command_to_serial(RobotCommand(name="start"), None) is None
```

`services/PiRobotDriver/tests/test_wire.py`:
```python
import json

from agent.domain.dummy_capabilities import DUMMY_CAPABILITIES
from agent.domain.wire import decode_agent_message, encode_driver_message, encode_telemetry, to_key_value
from contract.commands import RobotCommand
from contract.ros import CapabilitiesRequest
from contract.telemetry import DummyTelemetry, Modo, MruvTelemetry

T = MruvTelemetry(modo=Modo.LISTO, tension_g=0, pwm=120)


def test_json_is_the_default_format():
    assert json.loads(encode_telemetry(T, "json")) == {
        "modo": "listo", "tension_g": 0, "pwm": 120, "kind": "mruv", "message": "telemetry"}


def test_key_value_for_inorbit():
    assert to_key_value(T) == "modo=listo tension_g=0 pwm=120"
    assert encode_telemetry(DummyTelemetry(valor=24.5), "keyvalue") == "valor=24.5"


def test_capabilities_always_json():
    assert json.loads(encode_driver_message(DUMMY_CAPABILITIES))["message"] == "capabilities"


def test_decode_agent_message():
    assert decode_agent_message('{"message":"capabilities_request"}') == CapabilitiesRequest()
    assert decode_agent_message('{"message":"command","name":"start"}') == RobotCommand(name="start")
    assert decode_agent_message("start") is None
    assert decode_agent_message('{"message":"command"}') is None


def test_dummy_capabilities_accept_start_but_not_play():
    assert DUMMY_CAPABILITIES.accepts(RobotCommand(name="start"))
    assert DUMMY_CAPABILITIES.accepts(RobotCommand(name="restart"))
    assert not DUMMY_CAPABILITIES.accepts(RobotCommand(name="play"))
```

Run: `cd services/PiRobotDriver && uv run pytest -q`
Expected: FAIL (`ModuleNotFoundError: No module named 'agent.domain.mruv_protocol'`).

- [ ] **Step 3: implementar `agent/domain/mruv_protocol.py`**

```python
"""Protocolo serial del firmware MRUV → contrato.

Firmware de referencia: lab2/Arduino/rozamiento/src/main.cpp (otro repo). Puro: no
importa rclpy ni serial, para poder testearlo en el host.
"""

import logging
import re

from contract.commands import (
    CommandDescriptor, KnownCapabilities, LiteralCommandDescriptor, RobotCommand,
    ToggleCommandDescriptor, TypedCommandDescriptor,
)
from contract.telemetry import Modo, MruvTelemetry

logger = logging.getLogger(__name__)

MODO_MAP: dict[str, Modo] = {
    "sweep_start": Modo.BARRIDO_EN_CURSO,
    "sweep_end": Modo.BARRIDO_COMPLETADO,
    "sweep_aborted": Modo.BARRIDO_ABORTADO,
    "experiment_restart": Modo.REINICIO,
    "motor_stopped": Modo.MOTOR_DETENIDO,
    "MRUV motor controller ready": Modo.LISTO,
}

INITIAL_TELEMETRY = MruvTelemetry(modo=Modo.LISTO, tension_g=0, pwm=0)
COMMANDS_PREFIX = "commands="

_PWM_RE = re.compile(r"pwm=(\d+)")
_TENSION_RE = re.compile(r"tension en gramos=(-?\d+)")
_ITEM_RE = re.compile(r"(?:<(?P<descriptor>[^>]+)>)?(?P<meta>[a-z_]+)")
_DESCRIPTOR_RE = re.compile(r"(?P<classifier>[a-z]+):(?P<arg>[a-z_|]+)")


def next_telemetry(prev: MruvTelemetry, line: str) -> MruvTelemetry | None:
    """Snapshot nuevo tras una línea serial, o None si la línea no es de modo/telemetría.

    Levanta `ValidationError` si la línea trae valores fuera de rango (ej. pwm=999).
    """
    pwm_match = _PWM_RE.search(line)
    tension_match = _TENSION_RE.search(line)

    if line in MODO_MAP:
        modo = MODO_MAP[line]
    elif line.startswith("t="):
        modo = Modo.EN_OPERACION
    elif pwm_match:
        modo = Modo.BARRIDO_EN_CURSO
    elif tension_match:
        modo = prev.modo
    else:
        return None

    pwm = int(pwm_match.group(1)) if pwm_match else prev.pwm
    # Con pwm=0 el firmware estima una tensión negativa (map fuera de rango): motor
    # detenido = 0 g.
    tension_g = max(int(tension_match.group(1)), 0) if tension_match else prev.tension_g
    return MruvTelemetry(modo=modo, tension_g=tension_g, pwm=pwm)


def _parse_item(item: str) -> CommandDescriptor | None:
    match = _ITEM_RE.fullmatch(item)
    if match is None:
        return None
    meta, descriptor = match["meta"], match["descriptor"]
    if descriptor is None:
        return LiteralCommandDescriptor(command=meta)
    inner = _DESCRIPTOR_RE.fullmatch(descriptor)
    if inner is None:
        return None
    match inner["classifier"], inner["arg"].split("|"):
        case "toggle", [on, off] if on and off:
            return ToggleCommandDescriptor(
                meta_name=meta,
                true=LiteralCommandDescriptor(command=on),
                false=LiteralCommandDescriptor(command=off),
            )
        case "type", ["uint"]:
            return TypedCommandDescriptor(command=meta, type="uint")
        case "type", ["float"]:
            return TypedCommandDescriptor(command=meta, type="float")
        case _:
            return None


def parse_commands(line: str, kind: str) -> KnownCapabilities:
    """Parsea el anuncio `commands=a,<toggle:x|y>b,<type:uint>c` del firmware.

    Los ítems inválidos se descartan con un warning que los nombra.
    """
    if not line.startswith(COMMANDS_PREFIX):
        raise ValueError(f"no es un anuncio de comandos: {line!r}")
    commands: list[CommandDescriptor] = []
    for raw_item in line[len(COMMANDS_PREFIX):].split(","):
        item = raw_item.strip()
        descriptor = _parse_item(item)
        if descriptor is None:
            logger.warning("Descriptor de comando inválido, se descarta: %r", item)
            continue
        commands.append(descriptor)
    return KnownCapabilities(kind=kind, commands=commands)


def command_to_serial(cmd: RobotCommand, caps: KnownCapabilities | None) -> str | None:
    """Línea serial para `cmd` según el descriptor que lo acepta, o None si ninguno.

    Literal/toggle → el nombre; tipado → sólo el valor (el firmware espera "7.5").
    """
    if caps is None:
        return None
    for descriptor in caps.commands:
        if descriptor.accepts(cmd):
            if isinstance(descriptor, TypedCommandDescriptor):
                return str(cmd.params["value"])
            return cmd.name
    return None
```

- [ ] **Step 4: implementar `agent/domain/wire.py` y `agent/domain/dummy_capabilities.py`**

`agent/domain/wire.py`:
```python
"""(De)serialización del wire Driver↔Agente y formato keyvalue opcional (InOrbit).

TODO (spec): evaluar `key=value` como contrato Driver↔Agente. Hoy sólo es un formato
de salida para InOrbit; el agente no lo consume.
"""

import logging
from typing import Literal

from pydantic import ValidationError

from contract.ros import AgentMessage, DriverMessage
from contract.telemetry import Telemetry
from contract.wire import adapter

logger = logging.getLogger(__name__)

type DataFormat = Literal["json", "keyvalue"]

_ENVELOPE_FIELDS = ("kind", "message")


def encode_driver_message(msg: DriverMessage) -> str:
    return adapter(DriverMessage).dump_json(msg).decode()


def to_key_value(t: Telemetry) -> str:
    """`modo=listo tension_g=0 pwm=120` (sin los campos de sobre)."""
    data = adapter(Telemetry).dump_python(t, mode="json")
    return " ".join(f"{k}={v}" for k, v in data.items() if k not in _ENVELOPE_FIELDS)


def encode_telemetry(t: Telemetry, fmt: DataFormat) -> str:
    return to_key_value(t) if fmt == "keyvalue" else encode_driver_message(t)


def decode_agent_message(raw: str) -> AgentMessage | None:
    try:
        return adapter(AgentMessage).validate_json(raw)
    except ValidationError:
        logger.warning("Mensaje del agente inválido, se descarta: %r", raw)
        return None
```

`agent/domain/dummy_capabilities.py`:
```python
"""Capabilities fijas del driver dummy (conocidas desde el arranque)."""

from contract.commands import KnownCapabilities, LiteralCommandDescriptor, ToggleCommandDescriptor

DUMMY_CAPABILITIES = KnownCapabilities(
    kind="dummy",
    commands=[
        LiteralCommandDescriptor(command="restart"),
        ToggleCommandDescriptor(
            meta_name="play",
            true=LiteralCommandDescriptor(command="start"),
            false=LiteralCommandDescriptor(command="stop"),
        ),
    ],
)
```

Run: `cd services/PiRobotDriver && uv run pytest -q`
Expected: todos pasan (`22 passed`: 17 de protocolo + 5 de wire).

- [ ] **Step 5: commit**

```bash
git add uv.lock services/PiRobotDriver/pyproject.toml services/PiRobotDriver/agent/domain services/PiRobotDriver/tests
git commit -m "feat(driver): protocolo MRUV y wire del contrato como funciones puras"
```

---

### Task 5: nodos ROS del driver, Dockerfile y docs

**Files:**
- Modify: `services/PiRobotDriver/agent/serial_scraper/scraper.py`, `services/PiRobotDriver/agent/serial_scraper/__main__.py`, `services/PiRobotDriver/agent/dummy/publisher.py`, `services/PiRobotDriver/agent/dummy/listener.py`, `services/PiRobotDriver/agent/__main__.py`, `services/PiRobotDriver/Dockerfile`, `services/PiRobotDriver/agent/serial_scraper/README.md`

**Interfaces:**
- Consumes: todo lo de la Task 4, `contract.commands.UnknownCapabilities`, `contract.ros.{CapabilitiesRequest, RobotCommand}`.
- Produces:
  - `SerialScraper(*, serial_port, baud_rate, publisher_info, subscription_info, data_format: DataFormat = "json")`
  - `DummyPublisher(topic_info, data_format: DataFormat = "json")`
  - `DummyListener(topic_info, reply_info: TopicInfo)`
  - El CLI `python -m agent --robot_type dummy --data_format json|keyvalue`.

- [ ] **Step 1: reescribir `agent/serial_scraper/scraper.py`**

```python
"""Serial scraper: dueño del puerto serial del Arduino (firmware MRUV).

- Arduino → agente: cada línea de modo/telemetría se publica como un snapshot
  `MruvTelemetry` en el topic de datos; el anuncio `commands=` como `KnownCapabilities`.
- Agente → Arduino: `RobotCommand` del topic de comandos se traduce a la línea serial;
  `CapabilitiesRequest` se responde con las capabilities (o `UnknownCapabilities`).
"""

from typing import override

import serial
from pydantic import ValidationError
from rclpy.node import Node
from rclpy.publisher import Publisher
from rclpy.subscription import Subscription
from rclpy.timer import Timer
from std_msgs.msg import String

from contract.commands import KnownCapabilities, UnknownCapabilities
from contract.ros import CapabilitiesRequest, RobotCommand
from contract.telemetry import MruvTelemetry

from ..domain.mruv_protocol import (
    COMMANDS_PREFIX, INITIAL_TELEMETRY, command_to_serial, next_telemetry, parse_commands,
)
from ..domain.publisher_info import TopicInfo
from ..domain.wire import DataFormat, decode_agent_message, encode_driver_message, encode_telemetry


class SerialScraper(Node):
    def __init__(
        self,
        *,
        serial_port: str,
        baud_rate: int,
        publisher_info: TopicInfo,
        subscription_info: TopicInfo,
        data_format: DataFormat = "json",
    ):
        super().__init__("serial_scraper_node")
        self.publisher_: Publisher[String] = self.create_publisher(String, publisher_info.topic, publisher_info.qos_profile)
        self.subscription: Subscription[String] = self.create_subscription(
            String, subscription_info.topic, self.command_callback, subscription_info.qos_profile
        )
        self.ser: serial.Serial = serial.Serial(serial_port, baud_rate, timeout=1)
        self._data_format: DataFormat = data_format
        self._telemetry: MruvTelemetry = INITIAL_TELEMETRY
        self._capabilities: KnownCapabilities | None = None
        _ = self.get_logger().info(
            f"Serial scraper started on {serial_port} at {baud_rate} baud (data_format={data_format})"
        )
        self.timer: Timer = self.create_timer(0.1, self.read_serial)

    def _publish(self, data: str) -> None:
        msg = String()
        msg.data = data
        self.publisher_.publish(msg)

    def command_callback(self, msg: String):
        match decode_agent_message(msg.data):
            case None:
                return
            case CapabilitiesRequest():
                caps = self._capabilities if self._capabilities is not None else UnknownCapabilities()
                self._publish(encode_driver_message(caps))
            case RobotCommand() as cmd:
                line = command_to_serial(cmd, self._capabilities)
                if line is None:
                    _ = self.get_logger().warning(f"Comando no anunciado por el firmware, se descarta: {cmd}")
                    return
                _ = self.ser.write((line + "\n").encode("utf-8"))
                _ = self.get_logger().info(f"Sent to serial: {line}")

    def read_serial(self):
        if self.ser.in_waiting <= 0:
            return
        raw = self.ser.readline().decode("utf-8", errors="ignore").strip()
        if not raw:
            return

        if raw.startswith(COMMANDS_PREFIX):
            self._capabilities = parse_commands(raw, kind="mruv")
            self._publish(encode_driver_message(self._capabilities))
            _ = self.get_logger().info(f"Capabilities anunciadas: {raw}")
            return

        if raw.startswith("error="):
            _ = self.get_logger().warning(f"Error del firmware: {raw}")
            return

        try:
            telemetry = next_telemetry(self._telemetry, raw)
        except ValidationError:
            _ = self.get_logger().warning(f"Línea de telemetría fuera de rango, se descarta: {raw}")
            return
        if telemetry is None:
            return

        self._telemetry = telemetry
        self._publish(encode_telemetry(telemetry, self._data_format))
        _ = self.get_logger().info(
            f"Modo={telemetry.modo} Tension={telemetry.tension_g} PWM={telemetry.pwm}"
        )

    @override
    def destroy_node(self):
        self.ser.close()
        super().destroy_node()
```

- [ ] **Step 2: reescribir los nodos dummy**

`agent/dummy/publisher.py`:
```python
"""Dummy publisher: publica `DummyTelemetry` fluctuante cada 1 s en el topic de datos.
Sirve para probar el pipeline sin hardware."""

import random

from rclpy.node import Node
from rclpy.publisher import Publisher as RclPublisher
from std_msgs.msg import String

from contract.telemetry import DummyTelemetry

from ..domain.publisher_info import TopicInfo
from ..domain.wire import DataFormat, encode_telemetry


class Publisher(Node):
    def __init__(self, topic_info: TopicInfo, data_format: DataFormat = "json"):
        super().__init__('dummy_publisher_node')
        self.publisher_: RclPublisher[String] = self.create_publisher(String, topic_info.topic, topic_info.qos_profile)
        self._data_format: DataFormat = data_format
        self.timer = self.create_timer(1.0, self.timer_callback)
        _ = self.get_logger().info('Nodo Publicador Dummy Iniciado')

    def timer_callback(self):
        msg = String()
        msg.data = encode_telemetry(DummyTelemetry(valor=round(random.uniform(20.0, 30.0), 2)), self._data_format)
        self.publisher_.publish(msg)
        _ = self.get_logger().info(f'Publicando: {msg.data}')
```

`agent/dummy/listener.py`:
```python
"""Dummy listener: atiende el topic de comandos sin hardware.

Responde `CapabilitiesRequest` con `DUMMY_CAPABILITIES` (también las anuncia al arrancar)
y loguea cada `RobotCommand` (aceptado o no por esas capabilities). No escribe a ningún
puerto serial.
"""

from rclpy.node import Node
from rclpy.publisher import Publisher as RclPublisher
from std_msgs.msg import String

from contract.ros import CapabilitiesRequest, RobotCommand

from ..domain.dummy_capabilities import DUMMY_CAPABILITIES
from ..domain.publisher_info import TopicInfo
from ..domain.wire import decode_agent_message, encode_driver_message


class CommandListener(Node):

    def __init__(self, topic_info: TopicInfo, reply_info: TopicInfo):
        super().__init__('command_listener_node')
        self.subscription = self.create_subscription(
            String, topic_info.topic, self.on_command, topic_info.qos_profile,
        )
        self._reply: RclPublisher[String] = self.create_publisher(String, reply_info.topic, reply_info.qos_profile)
        self._publish_capabilities()

    def _publish_capabilities(self) -> None:
        msg = String()
        msg.data = encode_driver_message(DUMMY_CAPABILITIES)
        self._reply.publish(msg)

    def on_command(self, msg: String):
        match decode_agent_message(msg.data):
            case None:
                return
            case CapabilitiesRequest():
                self._publish_capabilities()
            case RobotCommand() as cmd:
                if DUMMY_CAPABILITIES.accepts(cmd):
                    _ = self.get_logger().info(f'Comando recibido: {cmd.name} {cmd.params}')
                else:
                    _ = self.get_logger().warning(f'Comando no soportado por el dummy: {cmd}')
```

- [ ] **Step 3: CLI `agent/__main__.py` y `agent/serial_scraper/__main__.py`**

En `agent/__main__.py`:
- importar `from .domain.wire import DataFormat`;
- agregar a `MainArguments`:
  ```python
      data_format: Literal["json", "keyvalue"] = "json"  # formato del topic de datos (keyvalue: InOrbit)
  ```
- pasar `data_format=args.data_format` a `SerialScraper(...)`;
- reemplazar el bloque `case "dummy":` por:
```python
        case "dummy":
            _ = executor.add_node(
                stack.push(
                    DummyListener(
                        TopicInfo(topic=SERIAL_SUBSCRIPTION_TOPIC, qos_profile=10),
                        reply_info=TopicInfo(topic=SERIAL_PUBLISH_TOPIC, qos_profile=10),
                    )
                )
            )
            _ = executor.add_node(
                stack.push(
                    DummyPublisher(
                        TopicInfo(topic=SERIAL_PUBLISH_TOPIC, qos_profile=10),
                        data_format=args.data_format,
                    )
                )
            )
```
`DataFormat` es un alias `type`, así que `Literal` se repite en el Tap porque Tap necesita el `Literal` literal.

En `agent/serial_scraper/__main__.py`, pasar `data_format=os.getenv("DATA_FORMAT", "json")` a `SerialScraper` (validar que sea `"json"` o `"keyvalue"` con `assert`).

- [ ] **Step 4: Dockerfile y README del scraper**

En `services/PiRobotDriver/Dockerfile`, stage `base`, justo después de `COPY services/PiRobotDriver/agent /app/services/PiRobotDriver/agent`, agregar:
```dockerfile
# Contratos compartidos: el segundo `uv sync --no-editable` los instala dentro de .venv.
COPY packages/contract ./packages/contract
```

En `agent/serial_scraper/README.md`, reemplazar las dos viñetas de dirección por:
```markdown
- **Arduino → agent:** reads serial lines and publishes one JSON `MruvTelemetry` snapshot per line to `/inorbit/custom_data` (or `modo=… tension_g=… pwm=…` with `DATA_FORMAT=keyvalue`, for InOrbit). The firmware's `commands=` announcement is published as JSON `KnownCapabilities`.
- **Agent → Arduino:** subscribes to `/inorbit/custom_command` (JSON `RobotCommand` / `CapabilitiesRequest`, see `packages/contract`) and writes the translated command to serial.
```

- [ ] **Step 5: verificación en contenedor (no hay tests unitarios de nodos)**

```bash
podman build -f services/PiRobotDriver/Dockerfile -t localhost/labs-remoto/robot-driver:contract .
podman run -d --rm --name drv-check --network host localhost/labs-remoto/robot-driver:contract sh /app/start.sh --robot_type dummy
podman run --rm --network host -e ROS_DOMAIN_ID=42 -e FASTDDS_BUILTIN_TRANSPORTS=UDPv4 docker.io/library/ros:lyrical \
  bash -c 'source /opt/ros/lyrical/setup.bash; timeout 8 ros2 topic echo /inorbit/custom_data --once'
```
Expected: `data: '{"valor":2x.xx,"kind":"dummy","message":"telemetry"}'`.

```bash
podman run --rm --network host -e ROS_DOMAIN_ID=42 -e FASTDDS_BUILTIN_TRANSPORTS=UDPv4 docker.io/library/ros:lyrical \
  bash -c 'source /opt/ros/lyrical/setup.bash; (timeout 10 ros2 topic echo /inorbit/custom_data | grep -m1 capabilities) & sleep 3; ros2 topic pub --once /inorbit/custom_command std_msgs/msg/String "{data: \"{\\\"message\\\":\\\"capabilities_request\\\"}\"}"; wait'
podman stop drv-check
```
Expected: una línea con `"message":"capabilities"` y `"kind":"dummy"`.

Run: `cd services/PiRobotDriver && uv run pytest -q`
Expected: `22 passed`.

- [ ] **Step 6: commit**

```bash
git add services/PiRobotDriver
git commit -m "feat(driver): publicar telemetría y capabilities del contrato, atender CapabilitiesRequest"
```

---

### Task 6: el agente adopta el contrato (dominio, JSON-RPC, controladores)

**Files:**
- Modify: `services/PiSystemAgent/pyproject.toml`, `uv.lock`, `controller/robot/responses.py`, `controller/robot/robot_mock_controller.py`, `controller/robot/ros2_controller.py`, `controller/json_rpc.py`, `controller/strategy/base.py`, `controller/strategy/remote/ws_strategy.py` (solo `_parse_message`)
- Test (reescritos): `controller/tests/test_responses.py`, `controller/tests/test_json_rpc.py`, `controller/tests/test_mock_controller.py`, `controller/tests/test_ros2.py`
- Test (editados): `controller/tests/test_outbox_strategy.py`, `controller/tests/test_ws_strategy.py`

(Rutas relativas a `services/PiSystemAgent/`.)

**Interfaces:**
- Consumes: `contract.*` (Tasks 1 y 2).
- Produces. El contrato de controlador que usan `dispatch` y las strategies:
  - `send_command(cmd: RobotCommand) -> None`, que levanta `InvalidCommandError` o `ConnectionError`.
  - `execute_sequence(commands: list[str]) -> None`.
  - `request_capabilities(timeout: float = 2.0) -> RobotCapabilities | None`.
  - `get_status() -> RobotStatus`, `read_response() -> RobotResponse | None`, `stop_reading() -> None`.
  - `controller.json_rpc`: `parse_command(raw: str) -> JsonRpcRequest`, `dispatch(command: JsonRpcRequest, robot) -> RobotResponse`, `to_jsonrpc(resp) -> RobotMessage`, `to_wire(resp) -> dict[str, Any]`.
  - `controller.robot.responses`: `CapabilitiesRobotResponse(request_id, capabilities)`, `CapabilitiesUnavailableError`, `CommandsDescriptionRobotResponse(capabilities: KnownCapabilities)`, `StatusRobotResponse(status: RobotStatus)`.

- [ ] **Step 1: dependencia**

En `services/PiSystemAgent/pyproject.toml`, agregar `"ciie-remote-lab-contract"` a `dependencies` y:
```toml
[tool.uv.sources]
ciie-remote-lab-contract = { workspace = true }
```
Run: `uv lock` (raíz)
Expected: `ciie-remote-lab-native` depende de `ciie-remote-lab-contract` en `uv.lock`.

- [ ] **Step 2: reescribir `controller/tests/test_responses.py` (falla)**

```python
"""Tests del árbol RobotResponse (vocabulario interno antes de traducir a JSON-RPC)."""

from contract.commands import KnownCapabilities, UnknownCapabilities
from contract.robot import RobotStatus

from controller.robot.responses import (
    SENT_ACK, CapabilitiesRobotResponse, CapabilitiesUnavailableError,
    CommandsDescriptionRobotResponse, DispatchErrorRobotResponse, DispatchOkRobotResponse,
    InvalidCommandError, RobotResponse, StatusRobotResponse, StrRobotResponse,
)


def test_robot_response_has_no_request_id_by_default():
    assert RobotResponse().request_id is None
    assert StrRobotResponse("x").request_id is None


def test_dispatch_responses_carry_request_id():
    assert DispatchOkRobotResponse(5, "m").request_id == 5
    assert DispatchErrorRobotResponse("a", "m", ValueError("x")).request_id == "a"
    assert CapabilitiesRobotResponse(9, UnknownCapabilities()).request_id == 9


def test_dispatch_ok_defaults_to_sent_ack():
    resp = DispatchOkRobotResponse(1, "start")
    assert resp.detail == SENT_ACK
    assert str(resp) == SENT_ACK


def test_dispatch_ok_carries_commands_count():
    assert DispatchOkRobotResponse(1, "execute_sequence", commands_count=3).commands_count == 3


def test_contract_payloads():
    caps = KnownCapabilities(kind="arm", commands=[])
    assert CommandsDescriptionRobotResponse(caps).capabilities is caps
    status = RobotStatus(status="online", mock=True, node=None, telemetry=None)
    assert StatusRobotResponse(status).status is status


def test_str_responses_stringify():
    assert str(StrRobotResponse("hola")) == "hola"
    assert str(DispatchErrorRobotResponse(1, "m", ValueError("boom"))) == "boom"


def test_base_response_str_does_not_crash():
    assert str(RobotResponse()) == "RobotResponse"


def test_error_hierarchy():
    assert issubclass(InvalidCommandError, ValueError)
    assert not issubclass(CapabilitiesUnavailableError, ValueError)
```

Run: `cd services/PiSystemAgent && uv run pytest controller/tests/test_responses.py -q`
Expected: FAIL (`ImportError: cannot import name 'CapabilitiesRobotResponse'`).

- [ ] **Step 3: reescribir `controller/robot/responses.py`**

```python
"""Vocabulario interno del agente: lo que sale del robot antes de traducirse a JSON-RPC.

Los descriptores de comandos y las capabilities viven en el contrato
(`contract.commands`); acá sólo quedan las respuestas y los errores de dominio.

Regla de correlación: el TIPO decide el sobre JSON-RPC. `DispatchOk`/`DispatchError`/
`Capabilities` son el resultado de un request del usuario y llevan `request_id`; todo
lo demás es output espontáneo del robot y sale como notification.
"""

from typing import Final, override

from contract.commands import KnownCapabilities, RobotCapabilities
from contract.robot import RobotStatus

# Payload por defecto del ack de despacho: lo único afirmable es que el comando salió.
SENT_ACK = "mensaje enviado"


class InvalidCommandError(ValueError):
    """El comando no matchea ninguna capability anunciada por el robot (o no hay anuncio)."""


class CapabilitiesUnavailableError(Exception):
    """El driver no respondió el pedido de capabilities a tiempo (o no hay driver)."""


class RobotResponse:
    """Algo que sale del robot hacia el usuario. `request_id` sólo lo setean las
    respuestas a un request."""

    request_id: Final[str | int | None]

    def __init__(self, request_id: str | int | None = None) -> None:
        self.request_id = request_id

    @override
    def __str__(self) -> str:
        return type(self).__name__


class StrRobotResponse(RobotResponse):
    """Output crudo del robot (ej. el "OK" del mock)."""

    text: Final[str]

    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text

    @override
    def __str__(self) -> str:
        return self.text


class CommandsDescriptionRobotResponse(RobotResponse):
    """El robot anunció capabilities nuevas → notification `command.update`."""

    capabilities: Final[KnownCapabilities]

    def __init__(self, capabilities: KnownCapabilities) -> None:
        super().__init__()
        self.capabilities = capabilities


class StatusRobotResponse(RobotResponse):
    """Snapshot de estado. Lo produce el loop periódico, no el robot."""

    status: Final[RobotStatus]

    def __init__(self, status: RobotStatus) -> None:
        super().__init__()
        self.status = status


class CapabilitiesRobotResponse(RobotResponse):
    """Resultado de `capabilities.get` (known o unknown) → JsonRpcSuccess."""

    capabilities: Final[RobotCapabilities]

    def __init__(self, request_id: str | int, capabilities: RobotCapabilities) -> None:
        super().__init__(request_id)
        self.capabilities = capabilities


class DispatchOkRobotResponse(RobotResponse):
    """El comando se validó y salió. NO afirma que el robot lo haya ejecutado."""

    method: Final[str]
    detail: Final[str]
    commands_count: Final[int | None]

    def __init__(
        self,
        request_id: str | int,
        method: str,
        detail: str = SENT_ACK,
        commands_count: int | None = None,
    ) -> None:
        super().__init__(request_id)
        self.method = method
        self.detail = detail
        self.commands_count = commands_count

    @override
    def __str__(self) -> str:
        return self.detail


class DispatchErrorRobotResponse(RobotResponse):
    """El request no se pudo atender: inválido, sin capabilities o falló el transporte."""

    method: Final[str]
    error: Final[Exception]

    def __init__(self, request_id: str | int | None, method: str, error: Exception) -> None:
        super().__init__(request_id)
        self.method = method
        self.error = error

    @override
    def __str__(self) -> str:
        return str(self.error)
```

Run: `cd services/PiSystemAgent && uv run pytest controller/tests/test_responses.py -q`
Expected: `8 passed`. El resto de la suite queda roto hasta el Step 9: se arregla en los pasos siguientes.

- [ ] **Step 4: reescribir `controller/tests/test_json_rpc.py` (falla)**

```python
"""Tests del adapter JSON-RPC: despacho y traducción a RobotMessage del contrato."""

import asyncio

import pytest

from contract.commands import KnownCapabilities, RobotCommand, UnknownCapabilities
from contract.jsonrpc import JsonRpcFailure, JsonRpcRequest
from contract.robot import CommandUpdate, JsonRpcSuccess, RobotOutput, RobotStatus, StatusUpdate

from controller.json_rpc import dispatch, parse_command, to_jsonrpc, to_wire
from controller.robot.responses import (
    SENT_ACK, CapabilitiesRobotResponse, CommandsDescriptionRobotResponse,
    DispatchErrorRobotResponse, DispatchOkRobotResponse, InvalidCommandError,
    RobotResponse, StatusRobotResponse, StrRobotResponse,
)

CAPS = KnownCapabilities(kind="arm", commands=[])


class FakeRobot:
    """Doble del controlador: registra lo despachado y puede fallar a pedido."""

    def __init__(self, raises: Exception | None = None, capabilities=CAPS):
        self.sent: list[RobotCommand] = []
        self.sequences: list[list[str]] = []
        self.raises = raises
        self.capabilities = capabilities

    def send_command(self, cmd: RobotCommand) -> None:
        if self.raises is not None:
            raise self.raises
        self.sent.append(cmd)

    def execute_sequence(self, commands: list[str]) -> None:
        if self.raises is not None:
            raise self.raises
        self.sequences.append(commands)

    def request_capabilities(self, timeout: float = 2.0):
        return self.capabilities


def _req(**kwargs) -> JsonRpcRequest:
    return JsonRpcRequest(**kwargs)


def _run(coro):
    return asyncio.run(coro)


# --- parse_command ---

def test_parse_command_requires_id_and_ignores_extras():
    cmd = parse_command('{"jsonrpc":"2.0","method":"start","id":1,"access_token":"x"}')
    assert cmd == JsonRpcRequest(method="start", id=1)


# --- dispatch ---

def test_dispatch_method_is_the_command_and_params_its_params():
    robot = FakeRobot()
    resp = _run(dispatch(_req(method="motor_speed", params={"value": 5}, id=7), robot))
    assert robot.sent == [RobotCommand(name="motor_speed", params={"value": 5})]
    assert isinstance(resp, DispatchOkRobotResponse)
    assert (resp.request_id, resp.method, resp.detail) == (7, "motor_speed", SENT_ACK)


def test_dispatch_invalid_command_returns_error():
    resp = _run(dispatch(_req(method="jump", id=1), FakeRobot(raises=InvalidCommandError("x"))))
    assert isinstance(resp, DispatchErrorRobotResponse)
    assert resp.request_id == 1


def test_dispatch_nested_params_is_invalid_params():
    resp = _run(dispatch(_req(method="start", params={"x": {"y": 1}}, id=2), FakeRobot()))
    assert isinstance(resp, DispatchErrorRobotResponse)
    assert to_wire(resp)["error"]["code"] == -32602


def test_dispatch_transport_failure_returns_error():
    resp = _run(dispatch(_req(method="start", id=1), FakeRobot(raises=ConnectionError("down"))))
    assert to_wire(resp)["error"]["code"] == -32603


def test_dispatch_execute_sequence():
    robot = FakeRobot()
    resp = _run(dispatch(_req(method="execute_sequence", params={"commands": ["start", "stop"]}, id=3), robot))
    assert robot.sequences == [["start", "stop"]]
    assert resp.commands_count == 2


@pytest.mark.parametrize("commands", ["start", [1, 2]])
def test_dispatch_execute_sequence_rejects_non_string_list(commands):
    resp = _run(dispatch(_req(method="execute_sequence", params={"commands": commands}, id=3), FakeRobot()))
    assert to_wire(resp)["error"]["code"] == -32602


def test_dispatch_never_raises_on_unexpected_exception():
    resp = _run(dispatch(_req(method="start", id=1), FakeRobot(raises=RuntimeError("bug"))))
    assert to_wire(resp)["error"]["code"] == -32603


def test_dispatch_capabilities_get_returns_known_or_unknown():
    known = _run(dispatch(_req(method="capabilities.get", id=4), FakeRobot()))
    assert isinstance(known, CapabilitiesRobotResponse) and known.capabilities == CAPS
    unknown = _run(dispatch(_req(method="capabilities.get", id=5), FakeRobot(capabilities=UnknownCapabilities())))
    assert to_wire(unknown)["result"] == {"status": "unknown", "message": "capabilities"}


def test_dispatch_capabilities_timeout_is_robot_unavailable():
    resp = _run(dispatch(_req(method="capabilities.get", id=6), FakeRobot(capabilities=None)))
    wire = to_wire(resp)
    assert wire["error"]["code"] == -32000
    assert wire["id"] == 6


def test_capabilities_get_is_not_sent_to_the_robot():
    robot = FakeRobot()
    _run(dispatch(_req(method="capabilities.get", id=1), robot))
    assert robot.sent == []


# --- to_jsonrpc / to_wire ---

def test_dispatch_ok_becomes_success_without_error_key():
    wire = to_wire(DispatchOkRobotResponse(7, "start"))
    assert wire == {"result": {"method": "start", "response": SENT_ACK, "commands_count": None, "status": "ok"},
                    "id": 7, "jsonrpc": "2.0"}


def test_dispatch_error_becomes_failure_without_result_key():
    wire = to_wire(DispatchErrorRobotResponse(3, "jump", InvalidCommandError("comando desconocido: jump")))
    assert wire == {"error": {"code": -32602, "message": "comando desconocido: jump"}, "id": 3, "jsonrpc": "2.0"}
    assert isinstance(to_jsonrpc(DispatchErrorRobotResponse(3, "x", ValueError("v"))), JsonRpcFailure)


def test_notifications_have_no_id():
    status = RobotStatus(status="online", mock=True, node=None, telemetry=None)
    for resp, cls in [
        (StatusRobotResponse(status), StatusUpdate),
        (CommandsDescriptionRobotResponse(CAPS), CommandUpdate),
        (StrRobotResponse("OK"), RobotOutput),
    ]:
        assert isinstance(to_jsonrpc(resp), cls)
        assert "id" not in to_wire(resp)


def test_capabilities_response_is_success():
    assert isinstance(to_jsonrpc(CapabilitiesRobotResponse(1, CAPS)), JsonRpcSuccess)


def test_unknown_response_type_falls_back_to_robot_output():
    assert to_wire(RobotResponse()) == {"params": {"data": "RobotResponse"}, "method": "robot.output", "jsonrpc": "2.0"}
```

Run: `cd services/PiSystemAgent && uv run pytest controller/tests/test_json_rpc.py -q`
Expected: FAIL (`ImportError: cannot import name 'to_wire'`).

- [ ] **Step 5: reescribir `controller/json_rpc.py`**

```python
"""Adapter JSON-RPC 2.0 del agente: despacha requests y traduce RobotResponse al
`RobotMessage` del contrato (`contract.robot`)."""

import asyncio
import logging
from typing import Any

from contract.commands import RobotCommand
from contract.jsonrpc import ErrorCode, JsonRpcErrorBody, JsonRpcFailure, JsonRpcRequest
from contract.robot import (
    CAPABILITIES_METHOD, CommandUpdate, DispatchResult, JsonRpcSuccess, RobotMessage,
    RobotOutput, RobotOutputParams, StatusUpdate,
)
from contract.wire import adapter

from .robot.responses import (
    CapabilitiesRobotResponse, CapabilitiesUnavailableError, CommandsDescriptionRobotResponse,
    DispatchErrorRobotResponse, DispatchOkRobotResponse, RobotResponse, StatusRobotResponse,
    StrRobotResponse,
)

logger = logging.getLogger(__name__)


def parse_command(raw: str) -> JsonRpcRequest:
    """Valida un string JSON como request JSON-RPC. Levanta `ValidationError`."""
    return adapter(JsonRpcRequest).validate_json(raw)


async def dispatch(command: JsonRpcRequest, robot: Any) -> RobotResponse:
    """Atiende un request y devuelve SÓLO su resultado (nunca levanta).

    - `capabilities.get`: lo responde el agente (pide al driver si no las tiene).
    - `execute_sequence`: `params.commands` es una lista de nombres de comando.
    - cualquier otro método: `RobotCommand(name=method, params=params)`.
    """
    loop = asyncio.get_running_loop()
    try:
        if command.method == CAPABILITIES_METHOD:
            capabilities = await loop.run_in_executor(None, robot.request_capabilities)
            if capabilities is None:
                raise CapabilitiesUnavailableError("capabilities no disponibles")
            return CapabilitiesRobotResponse(command.id, capabilities)

        if command.method == "execute_sequence":
            commands = command.params.get("commands", [])
            if not isinstance(commands, list) or not all(isinstance(c, str) for c in commands):
                raise ValueError("'commands' debe ser una lista de strings")
            await loop.run_in_executor(None, robot.execute_sequence, commands)
            return DispatchOkRobotResponse(command.id, command.method, commands_count=len(commands))

        robot_command = RobotCommand(name=command.method, params=command.params)  # ValidationError ⊂ ValueError
        await loop.run_in_executor(None, robot.send_command, robot_command)
        return DispatchOkRobotResponse(command.id, command.method)

    except (ValueError, ConnectionError, OSError, CapabilitiesUnavailableError) as e:
        logger.error("Error despachando '%s': %s", command.method, e)
        return DispatchErrorRobotResponse(command.id, command.method, e)

    except Exception as e:  # noqa: BLE001 — "nunca levanta" es un invariante absoluto
        # Una excepción que escape de acá sube por OutboxLocalStrategy.send hasta el
        # TaskGroup de MicroCore y mata el agente entero.
        logger.exception("Fallo inesperado despachando '%s'", command.method)
        return DispatchErrorRobotResponse(command.id, command.method, e)


def _error_code(error: Exception) -> int:
    if isinstance(error, CapabilitiesUnavailableError):
        return ErrorCode.ROBOT_UNAVAILABLE
    if isinstance(error, ValueError):  # incluye InvalidCommandError y ValidationError
        return ErrorCode.INVALID_PARAMS
    return ErrorCode.INTERNAL_ERROR


def to_jsonrpc(resp: RobotResponse) -> RobotMessage:
    """Traduce un RobotResponse al sobre del contrato. El TIPO decide el sobre."""
    if isinstance(resp, DispatchOkRobotResponse):
        assert resp.request_id is not None
        return JsonRpcSuccess(
            result=DispatchResult(method=resp.method, response=resp.detail, commands_count=resp.commands_count),
            id=resp.request_id,
        )
    if isinstance(resp, CapabilitiesRobotResponse):
        assert resp.request_id is not None
        return JsonRpcSuccess(result=resp.capabilities, id=resp.request_id)
    if isinstance(resp, DispatchErrorRobotResponse):
        return JsonRpcFailure(
            error=JsonRpcErrorBody(code=_error_code(resp.error), message=str(resp.error)),
            id=resp.request_id,
        )
    if isinstance(resp, CommandsDescriptionRobotResponse):
        return CommandUpdate(params=resp.capabilities)
    if isinstance(resp, StatusRobotResponse):
        return StatusUpdate(params=resp.status)
    if isinstance(resp, StrRobotResponse):
        return RobotOutput(params=RobotOutputParams(data=resp.text))

    logger.warning("RobotResponse sin traducción específica: %s", type(resp).__name__)
    return RobotOutput(params=RobotOutputParams(data=str(resp)))


def to_wire(resp: RobotResponse) -> dict[str, Any]:
    """`to_jsonrpc` serializado a un dict JSON-able (lo que viaja por el WS)."""
    return adapter(RobotMessage).dump_python(to_jsonrpc(resp), mode="json")
```

Run: `cd services/PiSystemAgent && uv run pytest controller/tests/test_json_rpc.py -q`
Expected: `17 passed`.

- [ ] **Step 6: `strategy/base.py` usa el contrato**

En `controller/strategy/base.py`:
- reemplazar `from ..json_rpc import JsonRpcCommand, dispatch, to_jsonrpc` por
  ```python
  from contract.jsonrpc import JsonRpcRequest
  from contract.wire import adapter

  from ..json_rpc import dispatch, to_wire
  ```
- en `send()`, reemplazar `command = JsonRpcCommand.model_validate(message)` por `command = adapter(JsonRpcRequest).validate_python(message)`;
- en `receive()`, reemplazar `return to_jsonrpc(resp).model_dump(mode="json")` por `return to_wire(resp)`.

En `controller/strategy/remote/ws_strategy.py` (`parse_command` ahora devuelve una dataclass, sin `model_dump`):
- imports: agregar `from contract.jsonrpc import JsonRpcRequest` y `from contract.wire import adapter`;
- en `_parse_message`, reemplazar `return command.model_dump(mode="json")` por `return adapter(JsonRpcRequest).dump_python(command, mode="json")` y, en su docstring, `JsonRpcCommand` por `JsonRpcRequest`.

Antes de ese cambio, agregar a `controller/tests/test_ws_strategy.py`, dentro de `TestParseMessage`, y verlos fallar (`AttributeError: ... 'model_dump'`):
```python
    def test_request_sin_id_se_descarta(self):
        strategy = _make_strategy()
        assert strategy._parse_message('{"jsonrpc": "2.0", "method": "start"}') is None

    def test_request_valido_se_entrega_como_dict_del_contrato(self):
        strategy = _make_strategy()
        assert strategy._parse_message('{"jsonrpc": "2.0", "method": "start", "id": 1, "x": 2}') == {
            "method": "start", "id": 1, "params": {}, "jsonrpc": "2.0"}
```

En `controller/tests/test_outbox_strategy.py`:
- **imports:**
  - quitar `RobotCommandRecord`;
  - agregar `from contract.commands import KnownCapabilities, RobotCommand` y `from contract.robot import RobotStatus`.
- **`FakeRobot`:**
  - `send_command(self, cmd: RobotCommand)`: compara y guarda `cmd.name` (`self.sent.append(cmd.name)`, y valida contra `self.valid_commands` con `cmd.name`);
  - `execute_sequence`: llama `self.send_command(RobotCommand(name=c))`;
  - `get_status`: devuelve `RobotStatus(status="online", mock=True, node=None, telemetry=None)`;
  - agregar `request_capabilities(self, timeout: float = 2.0)`, que devuelve `KnownCapabilities(kind="fake", commands=[])`.
- **`test_send_emits_dispatch_response_with_id`:** mandar `{"jsonrpc": "2.0", "method": "base", "params": {"value": 90}, "id": 7}` y esperar `strat._robot.sent == ["base"]`.
- **`test_send_invalid_command_emits_error_with_id`:** reemplazar `assert msg["result"] is None` por `assert "result" not in msg`.
- **`test_command_descriptors_arrive_as_notifications`:** emitir `CommandsDescriptionRobotResponse(KnownCapabilities(kind="fake", commands=[]))`.
- **Docstring de `test_send_malformed_message_is_dropped_not_raised`:** reemplazar `JsonRpcCommand` por `JsonRpcRequest`.

Run: `cd services/PiSystemAgent && uv run pytest controller/tests/test_outbox_strategy.py controller/tests/test_ws_strategy.py -q`
Expected: todos pasan.

- [ ] **Step 7: mock controller (tests primero)**

Reescribir `controller/tests/test_mock_controller.py`:
```python
"""Tests del controlador mock con el contrato."""

import threading

import pytest

from contract.commands import RobotCommand
from contract.telemetry import ArmTelemetry

from controller.robot.responses import CommandsDescriptionRobotResponse, InvalidCommandError, StrRobotResponse
from controller.robot.robot_mock_controller import MOCK_CAPABILITIES, RobotMockController


def test_announces_capabilities_on_connect():
    ctrl = RobotMockController()
    ctrl.connect()
    resp = ctrl.read_response()
    assert isinstance(resp, CommandsDescriptionRobotResponse)
    assert resp.capabilities == MOCK_CAPABILITIES
    assert [d._type for d in MOCK_CAPABILITIES.commands] == ["toggle", "literal"]


def test_request_capabilities_returns_known():
    assert RobotMockController().request_capabilities() == MOCK_CAPABILITIES


def test_send_command_emits_robot_output():
    ctrl = RobotMockController()
    ctrl.connect()
    _ = ctrl.read_response()
    ctrl.send_command(RobotCommand(name="start"))
    resp = ctrl.read_response()
    assert isinstance(resp, StrRobotResponse) and resp.text == "OK"


@pytest.mark.parametrize("name", ["jump", "play"])
def test_send_command_rejects_unknown(name):
    ctrl = RobotMockController()
    ctrl.connect()
    with pytest.raises(InvalidCommandError):
        ctrl.send_command(RobotCommand(name=name))


def test_get_status_carries_arm_telemetry():
    status = RobotMockController().get_status()
    assert status.mock is True and status.status == "online"
    assert isinstance(status.telemetry, ArmTelemetry)


def test_stop_reading_unblocks():
    ctrl = RobotMockController()
    ctrl.connect()
    ctrl.stop_reading()
    _ = ctrl.read_response()  # capabilities
    assert ctrl.read_response() is None


def test_survives_disconnect_reconnect_cycle():
    """Finding 1: connect() resetea la cola; un None huérfano no debe sobrevivir."""
    ctrl = RobotMockController()
    ctrl.connect()
    _ = ctrl.read_response()
    ctrl.stop_reading()
    assert ctrl.read_response() is None
    ctrl.disconnect()

    ctrl.connect()
    assert isinstance(ctrl.read_response(), CommandsDescriptionRobotResponse)

    got: list = []
    unblocked = threading.Event()

    def reader():
        got.append(ctrl.read_response())
        unblocked.set()

    threading.Thread(target=reader, daemon=True).start()
    assert not unblocked.wait(timeout=0.2)
    ctrl.send_command(RobotCommand(name="start"))
    assert unblocked.wait(timeout=2.0)
    assert isinstance(got[0], StrRobotResponse)
```

Run: `cd services/PiSystemAgent && uv run pytest controller/tests/test_mock_controller.py -q`
Expected: FAIL (`ImportError: cannot import name 'MOCK_CAPABILITIES'`).

Reescribir `controller/robot/robot_mock_controller.py`:
```python
import logging
import queue
import random

from contract.commands import (
    KnownCapabilities, LiteralCommandDescriptor, RobotCapabilities, RobotCommand,
    ToggleCommandDescriptor,
)
from contract.robot import RobotStatus
from contract.telemetry import ArmTelemetry

from .responses import CommandsDescriptionRobotResponse, InvalidCommandError, RobotResponse, StrRobotResponse

MOCK_CAPABILITIES = KnownCapabilities(
    kind="arm",
    commands=[
        ToggleCommandDescriptor(
            meta_name="play",
            true=LiteralCommandDescriptor(command="start"),
            false=LiteralCommandDescriptor(command="stop"),
        ),
        LiteralCommandDescriptor(command="restart"),
    ],
)


class RobotMockController:
    """Robot simulado (brazo de 7 servos). Replica el contrato real, validación de
    comandos incluida, para que el modo demo ejercite las capabilities."""

    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.logger.warning("RobotMockController is active. No physical robot commands will be sent.")
        self._responses: queue.Queue[RobotResponse | None] = queue.Queue()

    def connect(self):
        # Resetear la cola sobrevive un segundo connect() tras disconnect() (Finding 1).
        self._responses = queue.Queue()
        # Anunciar al conectar imita al driver real, que publica sus capabilities al arrancar.
        self._responses.put(CommandsDescriptionRobotResponse(MOCK_CAPABILITIES))
        self.logger.info("Mock robot connected (no-op).")

    def disconnect(self):
        self.stop_reading()
        self.logger.info("Mock robot disconnected (no-op).")

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.disconnect()

    def request_capabilities(self, timeout: float = 2.0) -> RobotCapabilities:
        return MOCK_CAPABILITIES

    def send_command(self, cmd: RobotCommand):
        if not MOCK_CAPABILITIES.accepts(cmd):
            self.logger.warning("Comando inválido: %s", cmd)
            raise InvalidCommandError(f"comando desconocido: {cmd.name}")
        self.logger.info("Mock robot received command: %s", cmd)
        self._responses.put(StrRobotResponse("OK"))

    def read_response(self) -> RobotResponse | None:
        return self._responses.get()

    def stop_reading(self) -> None:
        self._responses.put(None)

    def execute_sequence(self, commands: list[str]):
        self.logger.info("Mock robot executing command sequence (simulated):")
        for command in commands:
            if command:
                self.send_command(RobotCommand(name=command))

    def get_status(self) -> RobotStatus:
        def servo() -> int:
            return random.randint(0, 180)

        return RobotStatus(
            status="online",
            mock=True,
            node=None,
            telemetry=ArmTelemetry(
                base=servo(), cuerpo=servo(), hombro=servo(), brazo=servo(),
                antebrazo_1=servo(), antebrazo_2=servo(), mano=servo(),
            ),
        )
```

Run: `cd services/PiSystemAgent && uv run pytest controller/tests/test_mock_controller.py -q`
Expected: `8 passed`.

- [ ] **Step 8: reescribir `controller/tests/test_ros2.py` (falla)**

```python
"""Tests del controlador/strategy ROS 2 (rclpy mockeado: ver conftest.py)."""

import asyncio
import json
import logging
import threading
import types

import pytest

from contract.commands import KnownCapabilities, LiteralCommandDescriptor, RobotCommand, ToggleCommandDescriptor
from contract.telemetry import DummyTelemetry

from ..robot import ros2_controller
from ..robot.responses import CommandsDescriptionRobotResponse, InvalidCommandError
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

def test_read_response_blocks_until_capabilities(monkeypatch):
    _, hooks = _install_fake_ros(monkeypatch)
    ctrl = _controller()
    ctrl.connect()
    got: list = []
    t = threading.Thread(target=lambda: got.append(ctrl.read_response()))
    t.start()
    t.join(timeout=0.2)
    assert t.is_alive()
    _feed(hooks, TELEMETRY_JSON)  # telemetría: no encola
    _feed(hooks, CAPS_JSON)       # capabilities nuevas: encola
    t.join(timeout=2)
    assert isinstance(got[0], CommandsDescriptionRobotResponse)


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
```

Run: `cd services/PiSystemAgent && uv run pytest controller/tests/test_ros2.py -q`
Expected: FAIL (fallan las aserciones nuevas; por ejemplo, `published == [REQUEST]` no se cumple).

- [ ] **Step 9: reescribir `controller/robot/ros2_controller.py`**

```python
"""Controlador ROS 2 del robot (IPC interno de la Pi vía DDS).

Expone la misma interfaz duck-typed que `RobotMockController`, sobre el wire del
contrato (`contract.ros`):

- publica `AgentMessage` (JSON en `std_msgs/String`) en `command_topic`:
  `RobotCommand` o `CapabilitiesRequest`;
- se suscribe a `data_topic`, donde el driver publica `DriverMessage`: telemetría
  (snapshot completo, reemplaza al anterior) o capabilities.

Sin `KnownCapabilities` del driver se rechaza todo comando. `connect()` pide las
capabilities; `request_capabilities()` (para `capabilities.get`) espera la respuesta del
driver con timeout. No hay reintentos en segundo plano.
"""

import logging
import queue
import threading

import rclpy  # requiere entorno ROS 2 sourceado (en el host, conftest instala stubs)
from pydantic import ValidationError
from rclpy.executors import Executor
from rclpy.node import Node
from rclpy.publisher import Publisher
from std_msgs.msg import String

from contract.commands import KnownCapabilities, RobotCapabilities, RobotCommand, UnknownCapabilities
from contract.robot import RobotStatus
from contract.ros import AgentMessage, CapabilitiesRequest, DriverMessage
from contract.telemetry import Telemetry
from contract.wire import adapter

from ..domain import AtomicVar
from .responses import CommandsDescriptionRobotResponse, InvalidCommandError, RobotResponse

logger = logging.getLogger(__name__)


class Ros2Controller:
    """Wrappea un nodo rclpy con la interfaz duck-typed del controlador del robot."""

    def __init__(self, *, node_name: str, command_topic: str, data_topic: str, rclExecutor: Executor):
        self.node_name: str = node_name
        self.command_topic: str = command_topic
        self.data_topic: str = data_topic
        self.rclExecutor: Executor = rclExecutor

        self._node: Node | None = None
        self._publisher: Publisher[String] | None = None
        self._connected: bool = False

        self._telemetry: AtomicVar[Telemetry | None] = AtomicVar(None)
        self._capabilities: AtomicVar[KnownCapabilities | None] = AtomicVar(None)
        self._capabilities_reply: AtomicVar[RobotCapabilities | None] = AtomicVar(None)
        self._capabilities_event: threading.Event = threading.Event()

        self.logger: logging.Logger = logging.getLogger(__name__)
        self._robot_responses: queue.Queue[RobotResponse | None] = queue.Queue()

    def connect(self):
        # Resetear la cola sobrevive un segundo connect() tras disconnect(): el None de
        # disconnect() quedaría huérfano (Finding 1).
        self._robot_responses = queue.Queue()
        self._telemetry.set(None)
        self._capabilities.set(None)
        self._capabilities_reply.set(None)

        self._node = Node(self.node_name)
        self._publisher = self._node.create_publisher(String, self.command_topic, 10)
        _ = self._node.create_subscription(String, self.data_topic, self._on_data, 10)
        _ = self.rclExecutor.add_node(self._node)
        self._connected = True

        self.logger.info(
            "Ros2Controller conectado (node=%s, domain=%s, command_topic=%s, data_topic=%s)",
            self.node_name, self._node.context.get_domain_id(), self.command_topic, self.data_topic,
        )
        # Puede perderse si DDS aún no hizo match con el driver: lo cubre el próximo
        # capabilities.get del front.
        self._publish(CapabilitiesRequest())

    def _publish(self, message: AgentMessage) -> None:
        assert self._publisher is not None
        msg = String()
        msg.data = adapter(AgentMessage).dump_json(message).decode()
        self._publisher.publish(msg)

    def _on_data(self, msg: String):
        """Callback del topic de datos (thread de spin). Nunca propaga: una excepción
        acá saldría por el executor y cortaría el spin con `_connected` en True."""
        try:
            message = adapter(DriverMessage).validate_json(msg.data)
        except ValidationError:
            self.logger.warning("Mensaje del driver inválido, se descarta: %r", msg.data)
            return
        except Exception:
            self.logger.exception("Error procesando mensaje del driver: %r", msg.data)
            return

        try:
            match message:
                case KnownCapabilities():
                    previous = self._capabilities.get()
                    self._capabilities.set(message)
                    self._capabilities_reply.set(message)
                    self._capabilities_event.set()
                    if message != previous:
                        self._robot_responses.put(CommandsDescriptionRobotResponse(message))
                case UnknownCapabilities():
                    self._capabilities_reply.set(message)
                    self._capabilities_event.set()
                case _:
                    self._telemetry.set(message)
        except Exception:
            self.logger.exception("Error procesando mensaje del driver: %r", msg.data)

    def disconnect(self):
        self.stop_reading()
        if self._node is not None:
            try:
                _ = self.rclExecutor.remove_node(self._node)
                self._node.destroy_node()
            except Exception:
                self.logger.exception("destroy_node falló")
        self._connected = False
        self.logger.info("Ros2Controller desconectado")

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.disconnect()

    def request_capabilities(self, timeout: float = 2.0) -> RobotCapabilities | None:
        """Capabilities del driver: cache si ya son conocidas; si no, las pide y espera
        hasta `timeout`. None = el driver no contestó (o no hay conexión)."""
        known = self._capabilities.get()
        if known is not None:
            return known
        if not self._connected or self._publisher is None:
            return None
        self._capabilities_event.clear()
        self._capabilities_reply.set(None)
        self._publish(CapabilitiesRequest())
        if not self._capabilities_event.wait(timeout):
            return None
        return self._capabilities_reply.get()

    def send_command(self, cmd: RobotCommand):
        if not self._connected or self._publisher is None:
            raise ConnectionError("Ros2Controller no conectado. Llama a connect() primero.")
        capabilities = self._capabilities.get()
        if capabilities is None:
            raise InvalidCommandError("el robot todavía no anunció sus comandos")
        if not capabilities.accepts(cmd):
            self.logger.warning("Comando inválido: %s", cmd)
            raise InvalidCommandError(f"comando desconocido: {cmd.name}")
        self._publish(cmd)
        self.logger.info("Comando publicado en %s: %s", self.command_topic, cmd)

    def read_response(self) -> RobotResponse | None:
        """Bloquea hasta que el robot emita algo. None = señal de parada."""
        return self._robot_responses.get()

    def stop_reading(self) -> None:
        """Desbloquea un read_response() en curso. Idempotente."""
        self._robot_responses.put(None)

    def execute_sequence(self, commands: list[str]):
        self.logger.info("Publicando secuencia de comandos...")
        for command in commands:
            if command:
                self.send_command(RobotCommand(name=command))

    def get_status(self) -> RobotStatus:
        """Último snapshot de telemetría recibido por DDS."""
        return RobotStatus(
            status="online" if (self._connected and rclpy.ok()) else "disconnected",
            mock=False,
            node=self.node_name,
            telemetry=self._telemetry.get(),
        )
```

Run: `cd services/PiSystemAgent && uv run pytest -q`
Expected: toda la suite pasa. Anotar el conteo final de tests en el ledger.

- [ ] **Step 10: commit**

```bash
git add uv.lock services/PiSystemAgent
git commit -m "feat(pi): adoptar el contrato en el dominio, JSON-RPC y controladores (capabilities)"
```

---

### Task 7: agente: WsStrategy, Dockerfile, docs y tests en contenedor

**Files:**
- Modify: `services/PiSystemAgent/controller/strategy/remote/ws_strategy.py`, `services/PiSystemAgent/Dockerfile`, `services/PiSystemAgent/CLAUDE.md`, `services/PiSystemAgent/ARQUITECTURA.md` (solo si menciona `Key=Value`/`commands=`; verificar con grep)

**Interfaces:**
- Consumes: `contract.control.{Ping, Pong}`, `contract.jsonrpc.JsonRpcRequest`, `contract.wire.{adapter, dump}`, `controller.json_rpc.parse_command` (Task 6).

- [ ] **Step 1: ping/pong de `ws_strategy.py` desde el contrato (refactor sin cambio de wire)**

El test existente `TestPingPong.test_ping_se_responde_con_pong_y_no_se_retorna_como_comando` cubre este comportamiento. Correrlo antes y después.

- Imports: agregar `from contract.control import Ping, Pong` y sumar `dump` al import de `contract.wire`.
- En `_handle_if_ping`:
  - reemplazar `data.get("type") == "ping"` por `data.get("type") == Ping().type`;
  - reemplazar `json.dumps({"type": "pong"})` por `json.dumps(dump(Pong()))`.

Run: `cd services/PiSystemAgent && uv run pytest -q`
Expected: toda la suite pasa (mismo conteo que al cierre de la Task 6).

- [ ] **Step 2: Dockerfile**

En `services/PiSystemAgent/Dockerfile`, stage `base`, después de `COPY services/PiSystemAgent/cli /app/services/PiSystemAgent/cli`:
```dockerfile
# Contratos compartidos: el segundo `uv sync --no-editable` los instala dentro de .venv
# (el stage final copia .venv, no necesita otro COPY).
COPY packages/contract ./packages/contract
```

Run:
```bash
cd services/PiSystemAgent && make ros.build && make ros.test
```
Expected: `ros.test` pasa con el mismo conteo que en el host (rclpy real).

- [ ] **Step 3: docs**

En `services/PiSystemAgent/CLAUDE.md`, reemplazar el bloque `> **Ros2Strategy**: ...` (bajo la tabla de variables) por:
```markdown
> **Ros2Strategy**: comunica con el robot vía ROS 2 (IPC interno de la Pi sobre DDS) con el
> wire del contrato (`packages/contract`, módulo `contract.ros`): publica `AgentMessage`
> (`RobotCommand` / `CapabilitiesRequest`, JSON en `std_msgs/String`) en `ROS2_COMMAND_TOPIC`
> y se suscribe a `ROS2_DATA_TOPIC`, donde el driver publica `DriverMessage` (telemetría
> `Telemetry` o `KnownCapabilities`/`UnknownCapabilities`). Sin capabilities anunciadas por el
> driver se rechaza todo comando; `capabilities.get` (método JSON-RPC reservado) las pide al
> driver con timeout de 2 s. **`ROS2_DOMAIN_ID` debe coincidir con el del driver (42)**: el
> dominio lo fija `rclpy.init(domain_id=...)` en `main.py`. `rclpy` **no se instala vía uv**:
> viene del entorno ROS 2 sourceado (en el host, los tests usan stubs de `conftest.py`).
```
Además, en la tabla de variables, cambiar la descripción de `ROS2_DATA_TOPIC` a `Topic del que se leen telemetría y capabilities del driver (Ros2Strategy)`.

Run: `grep -n "Key=Value\|commands=" services/PiSystemAgent/ARQUITECTURA.md services/PiSystemAgent/README*.md`
Si hay coincidencias que describen el wire Driver ↔ Agente, actualizarlas para que digan "JSON del contrato (`contract.ros`)".

- [ ] **Step 4: commit**

```bash
git add services/PiSystemAgent
git commit -m "feat(pi): ping/pong y requests del contrato en WsStrategy; contract en la imagen"
```

---

### Task 8: la Api adopta el contrato

**Files:**
- Create: `services/Api/src/robot/adapters/robot_message.py`
- Test: `services/Api/tests/robot/adapters/test_robot_message.py`
- Modify: `services/Api/pyproject.toml`, `uv.lock`, `services/Api/src/robot/adapters/user_stream_source.py`, `services/Api/src/robot/routes/m2m.py`, `services/Api/src/robot/repositories/stream_entities.py`, `services/Api/src/robot/services/ipc_user_robot_comunication.py`, `services/Api/src/robot/services/__init__.py`, `services/Api/src/robot/entities/json_rpc_commands.py`, `services/Api/src/robot/entities/errors.py`, `services/Api/tests/robot/adapters/test_user_stream_source.py`, `services/Api/tests/robot/repositories/test_stream_entities.py` (solo si alguna aserción depende del wire viejo), `services/Api/Dockerfile`

**Interfaces:**
- Consumes: `contract.jsonrpc.{JsonRpcRequest, JsonRpcFailure, JsonRpcErrorBody, ErrorCode}`, `contract.robot.RobotMessage`, `contract.control.*`, `contract.wire.{adapter, dump}`.
- Produces: `src.robot.adapters.robot_message.validate_robot_message(message: Any) -> dict[str, Any] | None`.

- [ ] **Step 1: dependencia**

En `services/Api/pyproject.toml`, agregar `"ciie-remote-lab-contract"` a `dependencies` y `[tool.uv.sources] ciie-remote-lab-contract = { workspace = true }`.
Run: `uv lock`
Expected: `ciie-remote-lab-api` depende del contract.

- [ ] **Step 2: tests (fallan)**

`services/Api/tests/robot/adapters/test_robot_message.py`:
```python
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
```

En `services/Api/tests/robot/adapters/test_user_stream_source.py`:
- **`test_parsea_json_rpc_valido`:**
  - recibir `'{"jsonrpc": "2.0", "method": "move_arm", "id": 1, "access_token": "t", "robot_id": "r"}'`;
  - esperar `{"method": "move_arm", "id": 1, "params": {}, "jsonrpc": "2.0"}`.
- **`test_payload_invalido_no_mata_la_conexion`:** el segundo mensaje pasa a ser `'{"jsonrpc": "2.0", "method": "move_arm", "id": 2}'`, y la aserción del resultado se ajusta de la misma forma.
- **Test nuevo en `TestReceiveData`:**
```python
    def test_request_sin_id_es_payload_invalido(self):
        ws = _make_ws()
        ws.receive_text.side_effect = ['{"jsonrpc": "2.0", "method": "start"}',
                                       '{"jsonrpc": "2.0", "method": "start", "id": 1}']
        source = UserStreamSource(ws)
        result = asyncio.run(source.receive_data())
        assert result["id"] == 1
        sent = ws.send_json.await_args_list[0].args[0]
        assert sent["status"] == "error" and sent["message"].startswith("Invalid payload")
```

Run: `cd services/Api && uv run pytest tests/robot/adapters -q`
Expected: FAIL (`ModuleNotFoundError: src.robot.adapters.robot_message`, y las aserciones de user_stream_source).

- [ ] **Step 3: implementar**

`services/Api/src/robot/adapters/robot_message.py`:
```python
"""Validación de los mensajes que la Pi manda por /m2m/robot/connect (contrato RobotMessage)."""

import logging
from typing import Any

from pydantic import ValidationError

from contract.robot import RobotMessage
from contract.wire import adapter

logger = logging.getLogger(__name__)


def validate_robot_message(message: Any) -> dict[str, Any] | None:
    """El mensaje validado y re-serializado (sin claves de relleno), o None si no
    cumple el contrato (se descarta con warning)."""
    try:
        parsed = adapter(RobotMessage).validate_python(message)
    except ValidationError:
        logger.warning("Mensaje del robot mal formado, descartando: %s", message)
        return None
    return adapter(RobotMessage).dump_python(parsed, mode="json")
```

`user_stream_source.py`:
- **Imports:** reemplazar `from ..entities.json_rpc_commands import RRobotCommand` por:
  ```python
  from contract.control import Pong, UserError
  from contract.jsonrpc import JsonRpcRequest
  from contract.wire import adapter, dump
  ```
- **TODO de la línea 18:** pasa a ser `# TODO (auth, fuera de alcance): access_token/robot_id llegan en cada request y se descartan sin validar`.
- **En `receive_data`:**
  - `data.get("type") == "pong"` → `data.get("type") == Pong().type`;
  - las dos líneas de `RRobotCommand` →
    ```python
                    command = adapter(JsonRpcRequest).validate_python(data)
                    return adapter(JsonRpcRequest).dump_python(command, mode="json")
    ```
  - los dos `send_json({...})` de error → `send_json(dump(UserError(message=f"Invalid payload: {e.errors()}")))` y `send_json(dump(UserError(message=f"Invalid JSON: {e}")))`.

`routes/m2m.py`:
- **Imports:** quitar `RobotResponse` del import de `..services` y agregar:
  ```python
  from contract.control import Ping, Pong
  from contract.wire import dump

  from ..adapters.robot_message import validate_robot_message
  ```
- **Ping/pong:**
  - `_send_json_locked({"type": "ping"})` → `_send_json_locked(dump(Ping()))`;
  - `message.get("type") == "pong"` → `message.get("type") == Pong().type`.
- **Validación del mensaje del robot:** reemplazar el bloque `try: validated = RobotResponse...` por:
  ```python
            validated = validate_robot_message(message)
            if validated is None:
                continue
            await streamSource.enqueue_data(validated)
  ```

`repositories/stream_entities.py`:
- **Imports:** agregar
  ```python
  from contract.control import RobotAvailability
  from contract.jsonrpc import ErrorCode, JsonRpcErrorBody, JsonRpcFailure
  from contract.wire import dump
  ```
- **Avisos de disponibilidad:** reemplazar los tres `await self.user.send({...})` por
  - `dump(RobotAvailability(status="robot_disconnected", message="robot desconectado, reconectando..."))`;
  - `dump(RobotAvailability(status="robot_unavailable", message="el robot no reconectó a tiempo"))`;
  - `dump(RobotAvailability(status="robot_reconnected"))`.
- **`_reject_command_while_waiting`:** responde con el `id` del request rechazado (antes iba `None`):
  ```python
        await self.user.send(dump(JsonRpcFailure(
            error=JsonRpcErrorBody(code=ErrorCode.ROBOT_UNAVAILABLE, message="robot no disponible"),
            id=message.get("id") if isinstance(message, dict) else None,
        )))
  ```

`services/ipc_user_robot_comunication.py`:
- `send_control({"type": "ping"})` → `send_control(dump(Ping()))`, con `from contract.control import Ping` y `from contract.wire import dump`;
- `JSONRPC_INTERNAL_ERROR` → `ErrorCode.INTERNAL_ERROR`, con `from contract.jsonrpc import ErrorCode`.

`entities/errors.py`:
- borrar las cinco constantes `JSONRPC_*` y su comentario;
- agregar `from contract.jsonrpc import ErrorCode`;
- en `to_jsonrpc`, usar `ErrorCode.INTERNAL_ERROR`.

`entities/json_rpc_commands.py`: borrar `RRobotCommand` y `RobotResponse` (queda solo `UserWsAuthentication`, con sus imports).

`services/__init__.py`: borrar el re-export de `RobotResponse` (líneas 15-16).

Run: `grep -rn "RRobotCommand\|RobotResponse\|JSONRPC_" services/Api/src services/Api/tests`
Expected: sin resultados.

Run: `cd services/Api && uv run pytest -q`
Expected: toda la suite pasa. Si algún test de `test_stream_entities.py` compara el payload exacto de `_reject_command_while_waiting`, ajustar su expectativa al nuevo `id` y comentar el motivo en el test.

- [ ] **Step 4: Dockerfile**

En `services/Api/Dockerfile`, builder, después de `COPY services/Api/src /app/services/Api/src`:
```dockerfile
# Contratos compartidos: el segundo `uv sync --no-editable` los instala dentro de .venv.
COPY packages/contract /app/packages/contract
```
Run: `podman build -f services/Api/Dockerfile -t localhost/labs-remoto/api:contract . && podman run --rm --entrypoint "" localhost/labs-remoto/api:contract python -c "import contract.robot; print('ok')"`
Expected: `ok`.

Aplicar la skill `sync-quadlets` con el argumento `api` (cambió el Dockerfile de la Api). Se espera que no haya cambios en el quadlet: el contexto de build y el CMD siguen iguales.

- [ ] **Step 5: commit**

```bash
git add uv.lock services/Api
git commit -m "feat(api): validar y reenviar con el contrato (request completo, RobotMessage estricto)"
```

---

### Task 9: el WebClient usa los tipos generados y pide capabilities

**Files:**
- Modify: `services/WebClient/package.json`, `services/WebClient/package-lock.json`, `services/WebClient/src/composables/useRobotSocket.ts`, `services/WebClient/src/components/RobotStatusPanel.vue`, `services/WebClient/src/components/RobotCommandPanel.vue`, `services/WebClient/src/pages/RobotControlPage.vue`
- Create: `services/WebClient/src/contract/generated.ts` (generado)

**Interfaces:**
- Consumes: `make contract.ts` (Task 3) y los tipos `RobotMessage`, `RobotStatus`, `KnownCapabilities`, `JsonRpcRequest`, `JsonRpcSuccess`, `JsonRpcFailure` del `.ts` generado.
- Produces: `useRobotSocket()` devuelve además `capabilities: Readonly<Ref<KnownCapabilities | null>>`; `robotState` pasa a ser `Readonly<Ref<RobotStatus | null>>`; `sendCommand(method: string, params?: Record<string, unknown>)`.

- [ ] **Step 1: generar los tipos**

```bash
cd services/WebClient && npm install --save-dev json-schema-to-typescript@^15
cd ../../packages/contract && make contract.ts
```
Expected: se crea `services/WebClient/src/contract/generated.ts`, empieza con `/* Generado desde packages/contract ... NO EDITAR A MANO. */` y contiene `export type RobotMessage =`, `export interface MruvTelemetry {` con `kind: "mruv";` (sin `?`) y sin `[k: string]: unknown`.

- [ ] **Step 2: reescribir el manejo de mensajes en `useRobotSocket.ts`**

Cambios:
- **Tipos:**
  - Borrar `RobotState`, `RobotResponseJSONRPC` e `isJSONRPC`.
  - Agregar:
    ```ts
    import type { JsonRpcFailure, JsonRpcRequest, JsonRpcSuccess, KnownCapabilities, RobotMessage, RobotStatus } from '../contract/generated'

    // TODO (auth, fuera de alcance): access_token/robot_id viajan en cada request y la Api los descarta.
    type OutgoingRequest = JsonRpcRequest & { access_token: string | null; robot_id: string | null }

    const CAPABILITIES_METHOD = 'capabilities.get'
    const CAPABILITIES_RETRY_MS = 2000
    const ROBOT_UNAVAILABLE = -32000

    const isRobotMessage = (data: unknown): data is RobotMessage =>
      typeof data === 'object' && data !== null && (data as { jsonrpc?: unknown }).jsonrpc === '2.0'
    const isSuccess = (m: RobotMessage): m is JsonRpcSuccess => 'result' in m
    const isFailure = (m: RobotMessage): m is JsonRpcFailure => 'error' in m
    ```
- **Estado:**
  - `const robotState = ref<RobotStatus | null>(null)`
  - `const capabilities = ref<KnownCapabilities | null>(null)`
  - `let nextRequestId = 1`
  - `let capabilitiesRequestId: number | null = null`
  - `let capabilitiesRetryTimer: ReturnType<typeof setTimeout> | null = null`
- **Helpers nuevos:**
  ```ts
  function sendRequest(method: string, params: JsonRpcRequest['params'] = {}): number | null {
    if (!ws || status.value !== 'connected') return null
    const id = nextRequestId++
    const request: OutgoingRequest = { jsonrpc: '2.0', method, params, id, access_token: robotAccessToken, robot_id: robotId }
    ws.send(JSON.stringify(request))
    return id
  }

  function requestCapabilities() {
    capabilitiesRetryTimer = null
    capabilitiesRequestId = sendRequest(CAPABILITIES_METHOD)
  }

  function scheduleCapabilitiesRetry() {
    if (capabilitiesRetryTimer === null) capabilitiesRetryTimer = setTimeout(requestCapabilities, CAPABILITIES_RETRY_MS)
  }
  ```
- **`clearTimers()`:** cancelar `capabilitiesRetryTimer` (y ponerlo en `null`).
- **Rama "success auth" de `onmessage`:** después de `startHeartbeatWatchdog()`, llamar `requestCapabilities()`.
- **Último bloque de `onmessage`:** reemplazar `if (isJSONRPC(data) && data.method === "status.update") {...}` por:
  ```ts
      if (!isRobotMessage(data)) return
      if ('method' in data) {
        if (data.method === 'status.update') robotState.value = data.params
        else if (data.method === 'command.update') capabilities.value = data.params
        return
      }
      if (data.id !== capabilitiesRequestId) return
      if (isSuccess(data) && 'message' in data.result && data.result.message === 'capabilities') {
        if (data.result.status === 'known') capabilities.value = data.result
        else scheduleCapabilitiesRetry()
      } else if (isFailure(data) && data.error.code === ROBOT_UNAVAILABLE) {
        scheduleCapabilitiesRetry()
      }
  ```
- **`sendCommand`:**
  ```ts
  function sendCommand(method: string, params: JsonRpcRequest['params'] = {}) {
    sendRequest(method, params)
  }
  ```
- **El objeto que se devuelve:** agregar `capabilities: readonly(capabilities)`.

Si `vue-tsc` no logra el narrowing de `data.result` (unión `DispatchResult | RobotCapabilities`) con `'message' in data.result`, usar un guard explícito, `const isCapabilities = (r: JsonRpcSuccess['result']): r is RobotCapabilities => 'message' in r && r.message === 'capabilities'`, importando `RobotCapabilities`.

- [ ] **Step 3: componentes**

`RobotStatusPanel.vue`:
- `state: RobotState` → `state: RobotStatus | null`, importado de `../contract/generated`;
- reemplazar el `computed` por:
```ts
const robotState = computed(() => {
  if (props.state === null) return { telemetry: {}, rest: {} }
  const { telemetry, ...rest } = props.state
  return { telemetry: (telemetry ?? {}) as Record<string, unknown>, rest: rest as Record<string, unknown> }
})
```
- en el template, `<h4>Sensors</h4>` → `<h4>Telemetría</h4>` y `:map="robotState.sensors"` → `:map="robotState.telemetry"` (con `id="telemetry"`).

`RobotCommandPanel.vue`: no cambia de API (sigue emitiendo `send: [method: string]`).

`RobotControlPage.vue`: quitar `:robotState="robotState"` del `<RobotCommandPanel ...>`, que es una prop no declarada (research, inconsistencia 10).

Run: `cd services/WebClient && npx vue-tsc -b`
Expected: sin errores.

- [ ] **Step 4: commit**

```bash
git add services/WebClient
git commit -m "feat(webclient): tipos generados del contrato, JSON-RPC estricto y pedido de capabilities"
```

---

### Task 10: lockfiles, imágenes y validación E2E

**Files:**
- Modify: `pylock.toml`, `CLAUDE.md` (raíz)
- Create (throwaway, en el scratchpad de la sesión; NO en el repo): `e2e_fake_api.py`

**Interfaces:**
- Consumes: las imágenes de las Tasks 5, 7 y 8.

- [ ] **Step 1: pylock y CLAUDE.md**

```bash
uv export --format pylock.toml -o pylock.toml
git diff --stat pylock.toml
```
Expected: `pylock.toml` incluye `ciie-remote-lab-contract`.

En el `CLAUDE.md` de la raíz:
- en el diagrama de estructura, reemplazar `├── packages/                 # Paquetes compartidos (vacío por ahora)` por `├── packages/contract/        # Contratos de datos compartidos (pydantic.dataclasses) — ver su README`;
- en la viñeta `- **packages/**: Paquetes compartidos entre servicios (vacío por ahora)`, poner `- **packages/contract/**: contratos de datos compartidos entre Api, PiSystemAgent y PiRobotDriver; genera los tipos TS del WebClient (`make contract.ts`)`.

Verificar con `grep -n "vacío por ahora" CLAUDE.md README*.md` que no queden menciones.

- [ ] **Step 2: imagen final del agente**

```bash
cd services/PiSystemAgent && podman build --target final -f Dockerfile -t localhost/labs-remoto/controller:contract ../..
```
Expected: el build termina sin errores.

- [ ] **Step 3: E2E driver dummy → agente real → API falsa con el contrato**

Crear en el scratchpad un `e2e_fake_api.py` (FastAPI). Hace lo siguiente:
- responde `POST /m2m/robot/register` con `{"status": "approved"}` y `POST /m2m/robot/handshake` con `{"access_token": {"access_token": "fake", "token_type": "bearer", "scope": "robot", "expires_in": 3600}}`;
- en `WS /m2m/robot/connect`:
  1. manda `{"method": "send_credentials"}`, recibe el token y responde `{"status": "success auth"}`;
  2. manda `{"jsonrpc": "2.0", "method": "capabilities.get", "id": 1}`, después `{"jsonrpc": "2.0", "method": "start", "id": 2}` y `{"jsonrpc": "2.0", "method": "play", "id": 3}`;
  3. valida cada mensaje recibido con `contract.wire.adapter(contract.robot.RobotMessage)`, salvo los pong;
  4. imprime `E2E <id|method> <json>` por cada uno y manda `{"type": "ping"}` cada 10 s.

Correr:
```bash
podman run -d --rm --name e2e-driver --network host localhost/labs-remoto/robot-driver:contract sh /app/start.sh --robot_type dummy
podman run -d --rm --name e2e-api --network host --entrypoint "" --env-file services/Api/.env.example \
  -v "$SCRATCH/e2e_fake_api.py:/app/e2e_fake_api.py:ro,z" -w /app localhost/labs-remoto/api:contract \
  uvicorn e2e_fake_api:app --host 127.0.0.1 --port 8765
podman run -d --rm --name e2e-agent --network host -e SERVER_URL=http://127.0.0.1:8765/m2m/robot/ \
  -v "$SCRATCH/agentdata:/app/data:z" localhost/labs-remoto/controller:contract
```
Usar Monitor con un loop `until` hasta que `podman logs e2e-api | grep -c E2E` sea ≥ 5, y después `podman logs e2e-api | grep E2E`.

Expected:
- `E2E 1` con `"result": {"kind": "dummy", ..., "status": "known", "message": "capabilities"}`. Si llega `unknown` o `-32000`, la primera solicitud se perdió por el discovery de DDS: repetir el `capabilities.get` una vez, que es el comportamiento esperado del front.
- `E2E 2` con `"result": {"status": "ok", ...}`.
- `E2E 3` con `"error": {"code": -32602, ...}`, porque `play` no es un comando aceptado.
- `E2E status.update` con `"telemetry": {"valor": ..., "kind": "dummy", "message": "telemetry"}` y sin la clave `id`.
- Ninguna línea `INVALID`.

Al final: `podman stop e2e-driver e2e-api e2e-agent`.

- [ ] **Step 4: suites completas**

```bash
(cd packages/contract && uv run pytest -q)
(cd services/PiRobotDriver && uv run pytest -q)
(cd services/PiSystemAgent && uv run pytest -q && make ros.test)
(cd services/Api && uv run pytest -q)
(cd services/WebClient && npx vue-tsc -b)
```
Expected: todo pasa. Anotar los conteos en el ledger.

- [ ] **Step 5: commit**

```bash
git add pylock.toml CLAUDE.md
git commit -m "build: pylock con el contrato y docs del paquete compartido"
```
