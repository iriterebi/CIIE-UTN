# Diseño: contratos de datos compartidos (`packages/contract`)

- **Fecha**: 2026-10-13
- **Servicios**: `packages/contract/` (nuevo), `services/PiRobotDriver/`, `services/PiSystemAgent/`,
  `services/Api/`, `services/WebClient/`
- **Estado**: aprobado, pendiente de plan de implementación
- **Research de base**: `tmp/research.contratos.md`. Es el inventario de los contratos actuales, sacado del
  código, con citas `archivo:línea`.

## Problema

Los mensajes que cruzan servicios no tienen un contrato compartido. Cada lado declara sus propios
modelos, o directamente no los declara, y entre ellos divergen. Los defectos que este diseño ataca:

1. **Telemetría sin esquema.** Por ROS 2 viaja como texto `Key=Value`, con claves que dependen de cada
   productor (`Modo`/`Tension`/`Velocidad` en el scraper, `data_dummy` en el dummy) y valores siempre `str`.
   Además, el scraper publica tres mensajes por lectura en lugar de un snapshot. En `status.update` el mock
   manda `sensors` (int) y ROS 2 manda `telemetry` (str) más `node`. El front solo entiende `sensors`.
2. **La Api recorta el comando del usuario a `{method}`**
   (`services/Api/src/robot/adapters/user_stream_source.py:44-45`). Se pierden `params` e `id`, así que
   ninguna respuesta se puede correlacionar con su comando y `execute_sequence` no se puede alcanzar.
3. **No se respeta JSON-RPC 2.0.** La Pi serializa `result` y `error` juntos y las notificaciones con
   `id: null`. La Api rellena las seis claves con `null` antes de reenviar.
4. **Mensajes de control duplicados como literales** (`ping`/`pong`, avisos `robot_*`, errores al
   usuario) en la Api y en la Pi.
5. **Modelos duplicados entre la Pi y la Api** (sobres JSON-RPC, códigos de error) sin código en común.

## Objetivo

Robustecer la comunicación entre servicios con un paquete Python compartido que declare los
contratos como `pydantic.dataclasses`. La idea es declararlos, corregir los defectos listados y
rediseñar el wire Driver ↔ Agente. Los tres servicios Python importan el paquete. El WebClient (TS)
consume tipos generados desde el JSON Schema del contrato.

## Fuera de alcance (TODOs registrados)

- **Validación de comandos por robot.** El principio es que *el robot-driver es quien emite qué
  comandos soporta*. En esta iteración el contrato solo tipa el sobre del comando (`RobotCommand`), y el
  agente no valida contra el robot ROS 2, igual que en la práctica de hoy. Se elimina la gramática
  `commands=` del topic de datos, que no la emitía nadie.
- **Evaluar `key=value` como contrato Driver ↔ Agente.** Hoy queda solo como formato de salida opcional
  del driver para InOrbit, y el agente no lo consume.
- **Contratos de auth** (nice-to-have): registro y handshake HTTP, `AccessToken`, challenge
  `send_credentials`, credenciales WS m2m y de usuario, `success auth` y sus errores, y los campos
  `access_token`/`robot_id` que el front manda en cada comando. Ninguno de estos mensajes cambia de forma
  ni pasa al paquete.
- **Responder `JsonRpcFailure` ante un request inválido que llega a la Pi.** Hoy se descarta con un log,
  y se mantiene así.
- **Versionado del contrato.** No hay `CONTRACT_VERSION`: los despliegues son siempre totales.
- **Topics y QoS de ROS** no entran en el paquete. Cada servicio conserva sus defaults y variables de
  entorno.
- **Chequeo de desalineación del `.ts` generado.** Se genera sin chequeo automático.
- El Unix socket CLI ↔ core (`PiSystemAgent/controller/type_defs.py`), que es interno de la Pi, y el
  video (bytes JPEG).

## Decisiones

| Tema | Decisión | Motivo |
|---|---|---|
| Librería | `pydantic.dataclasses` (pydantic v2) | La Api y la Pi ya la usan. Medido en la imagen del agente: unos 10 MB de disco (el 0,8 % de la imagen del driver, 1285 MB), unos 85 ms de import y unos 4 µs por `validate_json`. FastAPI las acepta y exportan JSON Schema |
| Estructura | Un paquete, un módulo por frontera | Respeta las fronteras sin multiplicar `pyproject`, miembros del workspace ni COPYs |
| Wire ROS | JSON de una dataclass del contrato dentro de `std_msgs/String` | Tipado y atómico, y no exige compilar interfaces ROS (`.msg`) |
| Telemetría | Unión discriminada por `kind`, una dataclass por tipo de robot | Validación estricta de punta a punta. El front puede distinguir cada tipo |
| Front | TS generado desde JSON Schema, solo para lo marcado con `export_ts` | El front no puede importar Python. El `.ts` commiteado no cambia el contexto de build del WebClient |

## Paquete

```
packages/contract/
  pyproject.toml            # name = "ciie-remote-lab-contract"; requires-python >=3.14;
                            # dependencies = ["pydantic>=2.11"]; build-backend uv_build;
                            # [tool.uv.build-backend] module-name = "contract"
  Makefile                  # test, contract.ts
  README.md / README.es.md
  src/contract/
    __init__.py
    telemetry.py            # Modo, *Telemetry, type Telemetry
    ros.py                  # RobotCommand
    jsonrpc.py              # sobres JSON-RPC 2.0, ErrorCode
    robot.py                # notificaciones y resultados del robot, type RobotMessage
    control.py              # Ping, Pong, RobotAvailability, UserError
    export.py               # export_ts + `python -m contract.export`
  tests/
```

Es el primer miembro **no virtual** del workspace. Necesita `[build-system]` para que el
`uv sync --no-editable` lo instale dentro de `.venv`.

### `contract.telemetry`

```python
class Modo(StrEnum):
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
    kind: Literal["mruv"]
    modo: Modo
    tension_g: Annotated[int, Field(ge=0)]
    pwm: Annotated[int, Field(ge=0, le=255)]

@export_ts
@dataclass(frozen=True)
class DummyTelemetry:
    kind: Literal["dummy"]
    valor: float

@export_ts
@dataclass(frozen=True)
class ArmTelemetry:          # el que emite el mock del agente (brazo de 7 servos)
    kind: Literal["arm"]
    base: Servo
    cuerpo: Servo
    hombro: Servo
    brazo: Servo
    antebrazo_1: Servo
    antebrazo_2: Servo
    mano: Servo

type Telemetry = Annotated[MruvTelemetry | DummyTelemetry | ArmTelemetry, Field(discriminator="kind")]
```

Respecto del wire actual: `Velocidad` pasa a llamarse `pwm`, porque eso es lo que mide el scraper, y
`Tension` pasa a `tension_g` (gramos).

> La cota `pwm ≤ 255` supone un PWM de 8 bits. El firmware que produce esas líneas ("MRUV motor
> controller") no está en el repo. Si la cota resulta incorrecta, se corrige en el contrato.

### `contract.ros`

```python
@dataclass(frozen=True)
class RobotCommand:
    name: str
    params: dict[str, int | float | str | bool] = field(default_factory=dict)
```

Viaja como JSON dentro de `std_msgs/String`, del agente al driver. La validación de `name` y `params`
contra lo que soporta cada robot queda como TODO (ver Fuera de alcance).

### `contract.jsonrpc`

```python
from pydantic import JsonValue   # tipo recursivo de valores JSON de pydantic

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
    method: str
    id: str | int
    params: dict[str, JsonValue] = field(default_factory=dict)
    jsonrpc: Literal["2.0"] = "2.0"

@export_ts
@dataclass(frozen=True)
class JsonRpcErrorBody:
    code: int            # valores de ErrorCode
    message: str
    data: JsonValue | None = None

@export_ts
@dataclass(frozen=True)
class JsonRpcSuccess[R]:
    result: R
    id: str | int
    jsonrpc: Literal["2.0"] = "2.0"

@export_ts
@dataclass(frozen=True)
class JsonRpcFailure:
    error: JsonRpcErrorBody
    id: str | int | None
    jsonrpc: Literal["2.0"] = "2.0"
```

- **Campos extra.** `JsonRpcRequest` ignora los campos extra al validar, que es el default de pydantic.
  El front sigue mandando `access_token` y `robot_id` (TODO de auth); la Api los descarta y no le llegan a
  la Pi, igual que hoy.
- **`id` obligatorio.** En un request el `id` es obligatorio: un request sin `id` es inválido.
- **Genérico de `JsonRpcSuccess`.** Que `JsonRpcSuccess` sea genérico es una sugerencia de
  implementación. Si pydantic o el export TS no lo soportan bien con dataclasses, alcanza con
  `result: DispatchResult`, que es el único resultado que existe hoy.

### `contract.robot`

Los mensajes que viajan Pi → Api → Web.

```python
@export_ts
@dataclass(frozen=True)
class RobotStatus:
    status: Literal["online", "disconnected"]
    mock: bool
    node: str | None
    telemetry: Telemetry | None      # None mientras no llegó ninguna lectura

@export_ts
@dataclass(frozen=True)
class DispatchResult:
    status: Literal["ok"]
    method: str
    response: str
    commands_count: int | None

@export_ts
@dataclass(frozen=True)
class StatusUpdate:
    params: RobotStatus
    method: Literal["status.update"] = "status.update"
    jsonrpc: Literal["2.0"] = "2.0"

# Descriptores de comandos (los actuales de PiSystemAgent/controller/robot/responses.py, con el typo
# `mets_name` → `meta_name` corregido). Hoy solo los emite el mock y quedan atados al TODO de comandos.
@export_ts
@dataclass(frozen=True)
class LiteralCommandDescriptor:
    _type: Literal["literal"]
    command: str

@export_ts
@dataclass(frozen=True)
class ToggleCommandDescriptor:
    _type: Literal["toggle"]
    meta_name: str
    true: LiteralCommandDescriptor
    false: LiteralCommandDescriptor

@export_ts
@dataclass(frozen=True)
class TypedCommandDescriptor:
    _type: Literal["typed-literal"]
    command: str
    type: str

type CommandDescriptor = Annotated[
    LiteralCommandDescriptor | ToggleCommandDescriptor | TypedCommandDescriptor,
    Field(discriminator="_type"),
]

@export_ts
@dataclass(frozen=True)
class CommandUpdateParams:
    commands: list[CommandDescriptor]

@export_ts
@dataclass(frozen=True)
class CommandUpdate:
    params: CommandUpdateParams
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

type RobotMessage = Annotated[
    JsonRpcSuccess[DispatchResult] | JsonRpcFailure | StatusUpdate | CommandUpdate | RobotOutput,
    Discriminator(_robot_message_tag),
]
export_ts(RobotMessage)
```

- **Discriminador.** `_robot_message_tag` es explícito:
  - si el mensaje tiene `method`, el tag es el valor de `method`;
  - si no, y tiene `error`, el tag es `failure`;
  - si no, y tiene `result`, el tag es `success`.

  No se confía en el modo "smart" de pydantic.
- **Cómo usarlo.** La Pi produce `RobotMessage`. La Api lo valida con `TypeAdapter(RobotMessage)` y lo
  reenvía serializado (`dump_python(mode="json")`). Ya no se rellenan claves ajenas a cada variante.

> **`_type` en dataclasses.** Un nombre que empieza con `_` puede chocar con las convenciones de
> pydantic. Si da problemas, el campo se declara como `type_` con `alias="_type"` para que el wire no
> cambie.

### `contract.control`

Los mensajes de control que no son JSON-RPC. Su forma en el wire se mantiene.

```python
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
class RobotAvailability:     # Api → usuario
    status: Literal["robot_disconnected", "robot_reconnected", "robot_unavailable"]
    message: str | None = None

@export_ts
@dataclass(frozen=True)
class UserError:             # Api → usuario: payload o JSON inválido (y los errores de auth, cuya forma no cambia)
    message: str
    status: Literal["error"] = "error"
```

- **Heartbeat.** `Ping` y `Pong` se usan igual en m2m y en el WS de usuario.
- **Serialización de `RobotAvailability`.** Hoy `robot_reconnected` se manda sin `message`. Al
  serializarlo se omite `message` cuando es `None`, para no cambiar el wire.

### `contract.export`

- **Registro.** `export_ts(obj)` agrega `obj` a un registro de módulo y lo devuelve. Funciona como
  decorador sobre clases (`@export_ts`) y como llamada sobre alias `type` (`export_ts(RobotMessage)`).
- **Nombres de las uniones.** Se declaran con la sentencia `type` (PEP 695). Así pydantic las emite como
  `$defs` con nombre y los campos las referencian por `$ref`; verificado en una prueba. `Telemetry` toma
  nombre sola porque `RobotStatus` la referencia. `RobotMessage` necesita su `export_ts` explícito, porque
  nada la referencia.
- **`python -m contract.export`.** Escribe en stdout **un único** JSON Schema con los `$defs` de todo lo
  registrado.
  - Combina el `TypeAdapter(x).json_schema(mode="validation")` de cada entrada.
  - Usa una subclase de `GenerateJsonSchema` que no emite los `title` de los campos, para evitar alias TS
    ruidosos como `Kind1` o `TensionG`.
  - Con el modo `validation`, los campos con default salen opcionales en TS.
- **Importa todos los módulos.** El script importa los módulos del paquete para que se ejecuten los
  `export_ts`.

## Wire Driver ↔ Agente (ROS 2)

- **Datos** (driver → agente, el topic de datos de siempre):
  - El `std_msgs/String.data` es una `Telemetry` en JSON (`TypeAdapter(Telemetry).dump_json`).
  - **El scraper publica un único snapshot `MruvTelemetry` por línea serial no vacía**, en lugar de tres
    mensajes. Las reglas que derivan `modo`, `tension_g` y `pwm` de la línea serial no cambian (ver
    `MODO_MAP` y las regex del scraper actual).
  - El dummy publica `DummyTelemetry` cada 1 s.
- **Formato opcional `keyvalue`.** El driver acepta `--data-format json|keyvalue` (default `json`). En modo
  `keyvalue` publica los campos de la telemetría como `clave=valor` separados por espacio (por ejemplo,
  `modo=listo tension_g=0 pwm=120`), para InOrbit. Este serializador vive **en el driver**, no en el
  contrato. Evaluar `key=value` como contrato es un TODO.
- **Comandos** (agente → driver, el topic de comandos de siempre):
  - El `std_msgs/String.data` es un `RobotCommand` en JSON.
  - El scraper escribe `name` en el serial, igual que hoy con el string crudo.
  - El dummy listener lo registra en el log.
- **Cámara.** No cambia (`sensor_msgs/Image`).

### Agente: `Ros2Controller`

- **Recepción.** `_on_data` hace `TypeAdapter(Telemetry).validate_json(msg.data)`. Si el mensaje es
  inválido, incluido cualquier `keyvalue`, lo registra con un warning y lo descarta. No propaga nunca: se
  mantiene el invariante actual del callback.
- **Snapshot.** Es la **última `Telemetry` completa**. Se reemplaza en cada mensaje en lugar de
  fusionarse, y `connect()` lo limpia (vuelve a `None`).
- **Lo que se elimina.** `parse_key_value` y la rama `commands=`. Con eso `parse_commands`
  (`responses.py:131-171`) queda sin uso fuera de los tests, y se elimina junto con sus tests. El mock
  sigue armando su `RobotCommandRecord` a mano. El descubrimiento de comandos es un TODO.
- **`send_command`.** Publica `RobotCommand(name=command)` en JSON.
- **`get_status()`.** Devuelve `RobotStatus`, con `telemetry` igual al snapshot. El mock devuelve
  `RobotStatus(..., telemetry=ArmTelemetry(...))`.

## Agente ↔ Api ↔ Web (JSON-RPC y control)

- **Comando completo.**
  - **Front:** manda `{jsonrpc: "2.0", method, params, id, access_token, robot_id}`, con un `id` entero
    incremental por sesión.
  - **Api:** `UserStreamSource` valida con `JsonRpcRequest` y reenvía la dataclass serializada, completa
    (sin los extras). Ya no la recorta a `{method}`.
  - **Pi:** valida con `JsonRpcRequest` (reemplaza a `JsonRpcCommand`) y responde con el mismo `id`.
- **Respuestas y notificaciones.**
  - **Pi:** `to_jsonrpc` produce variantes de `RobotMessage` y `receive()` las serializa con el
    `TypeAdapter` del contrato. Así salen notificaciones sin `id` y respuestas con `result` o `error`,
    nunca las dos cosas.
  - **Api:** el loop m2m valida con `TypeAdapter(RobotMessage)` (reemplaza a `RobotResponse`) y reenvía
    sin rellenar con `null`. Se mantiene el gating `pipe_active`.
- **Control.**
  - `WsStrategy` (Pi) y la Api usan `Ping`/`Pong` de `contract.control`.
  - La Api emite `RobotAvailability` y `UserError` desde `contract.control`.
- **Lo que se elimina en la Api.** `RRobotCommand`, `RobotResponse` y los códigos sueltos de
  `entities/errors.py` (pasan a `ErrorCode`). `UserWsAuthentication` se queda, porque es auth y está fuera
  de alcance.

## WebClient

- **Generación del `.ts`.** `json-schema-to-typescript` entra como `devDependency`, con la versión fijada
  en `package-lock.json`. El archivo generado vive en `src/contract/generated.ts`, se commitea y lleva un
  encabezado de "no editar a mano".
- **`useRobotSocket.ts`.**
  - Se usan los tipos generados.
  - Type guards reemplazan a `isJSONRPC`: notificación por `method`, `JsonRpcSuccess` y `JsonRpcFailure`.
  - `robotState` pasa a ser `RobotStatus | null`.
  - `sendCommand` manda el request completo.
  - El tipo del comando enviado es local, no del contrato: `JsonRpcRequest & {access_token: string;
    robot_id: string}`, con un TODO que apunta al de auth.
- **`RobotStatusPanel.vue`.** Muestra `telemetry` con `KeyValueMap` en lugar de `sensors`, y el resto
  (`status`, `mock`, `node`) en el bloque general.
- **Verificación.** `vue-tsc -b` tiene que pasar.

## Infraestructura

- **Workspace raíz.** Se agrega `"packages/contract"` a `[tool.uv.workspace].members` y a
  `[tool.pyright].include`.
- **Cada servicio.** Declara `ciie-remote-lab-contract` en `dependencies` y
  `[tool.uv.sources] ciie-remote-lab-contract = { workspace = true }`. El driver suma pydantic de forma
  transitiva.
- **Lockfiles.** `uv.lock` y `pylock.toml` se regeneran con uv.
- **Dockerfiles** (Api, PiSystemAgent y PiRobotDriver): se agrega **una sola línea**,
  `COPY packages/contract ./packages/contract`, junto al COPY del código del servicio y antes del segundo
  `uv sync --frozen --no-editable`.
  - **Verificado** con un workspace descartable que replica el patrón:
    - el primer sync (`--no-install-workspace`) instala las dependencias del contract a partir del
      `uv.lock`, sin que el contract esté en el contexto;
    - el segundo sync construye el paquete y lo instala dentro de `.venv`;
    - `import contract` funciona con `packages/` borrado, así que el stage final no necesita otro COPY;
    - que falte el `pyproject` de otro miembro del workspace no rompe `--frozen`.
- **Make.** El target `make contract.ts` (en `packages/contract/Makefile`) ejecuta
  `uv run python -m contract.export > build/contract.schema.json`, seguido de
  `npm --prefix services/WebClient exec -- json2ts --unreachableDefinitions -i build/contract.schema.json -o services/WebClient/src/contract/generated.ts`.

## Manejo de errores

Ningún callback ni loop propaga excepciones por un mensaje inválido.

| Dónde | Entrada inválida | Comportamiento |
|---|---|---|
| Agente, topic de datos | No es una `Telemetry` JSON (incluye `keyvalue`) | Warning y se descarta. El snapshot no cambia |
| Driver, topic de comandos | No es un `RobotCommand` JSON | Warning y se descarta. No se escribe al serial |
| Api, WS de usuario | No es un `JsonRpcRequest` | `UserError` al usuario (como hoy) y no se reenvía |
| Api, WS m2m | No es un `RobotMessage` | Warning y se descarta (como hoy) |
| Pi, WS m2m | No es un `JsonRpcRequest` | Log y se descarta (como hoy). Responder `JsonRpcFailure` es un TODO |

## Tests

- **`packages/contract`.**
  - Ida y vuelta (dump → validate) de cada mensaje.
  - Rechazos: `kind` desconocido, `pwm=256`, `Servo=181`, request sin `id`, `jsonrpc` distinto de `"2.0"`.
  - `JsonRpcRequest` ignora `access_token` y `robot_id`.
  - Discriminación de `RobotMessage` en sus cinco variantes.
  - Que `JsonRpcSuccess` no serializa `error` y las notificaciones no serializan `id`.
  - Que el export emite exactamente los nombres registrados, con `Telemetry` y `RobotMessage` como
    `$defs` con nombre y sin `title` en los campos.
- **PiRobotDriver** (suite pytest nueva):
  - Máquina de estados del scraper (línea serial → `MruvTelemetry`), extraída como función pura.
  - Serializador `keyvalue`.
  - Validación y descarte de `RobotCommand`.
- **PiSystemAgent.** Se actualiza la suite existente (108 tests, en el host y con `make ros.test`). Casos
  nuevos:
  - el snapshot se reemplaza y se limpia en `connect()`;
  - `keyvalue` y el JSON inválido se descartan;
  - `send_command` publica JSON;
  - `to_jsonrpc` produce variantes estrictas.
- **Api.** Se actualizan los tests de `UserStreamSource` (ahora se reenvía el request completo, sin
  extras) y del loop m2m (valida `RobotMessage` y no rellena con `null`).
- **WebClient.** `vue-tsc -b` pasa con los tipos generados.
- **E2E.** Se repite la validación empírica del 2026-10-13: driver dummy → agente real (imagen `final`) →
  API falsa. Esta vez la API falsa valida cada mensaje con `TypeAdapter(RobotMessage)` y comprueba que
  `params.telemetry.kind == "dummy"`.

## Documentación

Se corrigen las discrepancias del research que esta iteración toca:

- `services/PiRobotDriver/agent/serial_scraper/README.md` (formato publicado).
- El docstring de `services/PiRobotDriver/agent/dummy/listener.py` (no escribe al serial).
- Referencias a `packages/` en `CLAUDE.md` (la raíz dice "vacío por ahora").
- Docstring de `ros2_controller.py` (formato de telemetría).

Además, el paquete lleva `README.md` y `README.es.md`, y ahí se explica que hay que correr
`make contract.ts` después de tocar algo marcado con `export_ts`.
