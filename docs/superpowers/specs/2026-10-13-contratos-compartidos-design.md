# Diseño: contratos de datos compartidos (`packages/contract`)

- **Fecha**: 2026-10-13
- **Servicios**: `packages/contract/` (nuevo), `services/PiRobotDriver/`, `services/PiSystemAgent/`,
  `services/Api/`, `services/WebClient/`
- **Estado**: aprobado, pendiente de plan de implementación
- **Research de base**: `tmp/research.contratos.md`. Ahí está el inventario de los contratos actuales,
  sacado del código, con citas `archivo:línea`.
- **Firmware de referencia del robot MRUV**: `../lab2/Arduino/rozamiento/src/main.cpp`. Es otro repo y
  queda fuera de este. Es el que produce las líneas seriales que lee el scraper.

## Problema

Los mensajes que cruzan servicios no tienen un contrato compartido. Cada lado declara sus propios
modelos, o directamente no los declara, y los de un lado y otro divergen. Este diseño ataca los defectos
siguientes:

1. **La telemetría no tiene esquema.**
   - Por ROS 2 viaja como texto `Key=Value`, con claves que dependen de quién la produce
     (`Modo`/`Tension`/`Velocidad` en el scraper, `data_dummy` en el dummy) y valores siempre `str`.
   - El scraper publica tres mensajes por lectura en lugar de un snapshot.
   - En `status.update` el mock manda `sensors` (int) y ROS 2 manda `telemetry` (str) más `node`. El front
     solo entiende `sensors`.
2. **El anuncio de comandos se pierde.**
   - El firmware MRUV anuncia lo que soporta al arrancar
     (`commands=restart,<toggle:start|stop>play,<type:uint>motor_speed`, `main.cpp:89-94`).
   - El scraper descarta esa línea: no está en `MODO_MAP` ni matchea sus regex.
   - Sin anuncio, el agente acepta **cualquier** comando (`responses.py:117-118`).
   - `TypedRobotCommand.valid` ignora el nombre del comando.
   - El scraper le escribe `name` al serial. El firmware espera que el comando tipado llegue como el
     **valor numérico** (`"7.5"`).
3. **La Api recorta el comando del usuario a `{method}`**
   (`services/Api/src/robot/adapters/user_stream_source.py:44-45`). Se pierden `params` e `id`, ninguna
   respuesta se puede correlacionar y `execute_sequence` no se puede alcanzar.
4. **No se respeta JSON-RPC 2.0.** La Pi serializa `result` y `error` juntos, y las notificaciones con
   `id: null`. La Api rellena las seis claves con `null` antes de reenviar.
5. **Los mensajes de control están duplicados como literales** (`ping`/`pong`, avisos `robot_*`, errores
   al usuario) en la Api y en la Pi.
6. **El scraper oculta tensiones negativas.** Con `0` el firmware calcula `map(0, 80, 255, 50, 250) = -41`
   (`main.cpp:121`). El regex `=(\d+)` no matchea el signo y el snapshot queda con la tensión anterior.

## Objetivo

Robustecer la comunicación entre servicios con un paquete Python compartido que declare los contratos
como `pydantic.dataclasses`. El trabajo tiene tres partes:

- declarar los contratos;
- corregir los defectos listados arriba;
- rediseñar el wire Driver ↔ Agente, incluido el anuncio y la validación de comandos.

Los tres servicios Python importan el paquete. El WebClient (TS) consume tipos generados desde el JSON
Schema del contrato.

## Fuera de alcance (TODOs registrados)

- **Evaluar `key=value` como contrato Driver ↔ Agente.** Por ahora es solo un formato de salida opcional
  del driver, pensado para InOrbit, y el agente no lo consume.
- **Contratos de auth** (nice-to-have). Incluye:
  - registro y handshake HTTP, y `AccessToken`;
  - el challenge `send_credentials`;
  - las credenciales WS, tanto m2m como de usuario;
  - `success auth` y sus errores;
  - los campos `access_token`/`robot_id` que el front manda en cada comando.

  Nada de esto cambia de forma ni entra al paquete.
- **Responder `JsonRpcFailure` ante un request inválido que llega a la Pi.** Hoy se descarta con un log, y
  se mantiene así.
- **Generar la UI de comandos a partir de las capabilities.** El front las pide y las guarda, pero el panel
  sigue con sus botones fijos y su input libre.
- **El tipo declarado de `motor_speed`.** El firmware lo declara `uint` y acepta un float entre 0 y 10. El
  agente valida lo que se declara (`uint`). Para mandar decimales hay que cambiar la declaración en `lab2`,
  que es otro repo; queda como aviso para quien mantenga ese firmware.
- **El campo `in` de la línea `t=`** (la fuerza enviada, de 0 a 10) no se agrega a `MruvTelemetry`, porque
  ningún consumidor lo usa.
- **Versionado del contrato.** No hay `CONTRACT_VERSION`: los despliegues son siempre totales.
- **Topics y QoS de ROS** no entran al paquete. Cada servicio conserva sus defaults y sus variables de
  entorno.
- **Chequeo de desalineación del `.ts` generado.** Se genera sin chequeo automático.
- **Lo que no cruza servicios:** el Unix socket CLI ↔ core (`PiSystemAgent/controller/type_defs.py`, es
  interno de la Pi) y el video (bytes JPEG).

## Decisiones

| Tema | Decisión | Motivo |
|---|---|---|
| Librería | `pydantic.dataclasses` (pydantic v2) | Api y Pi ya la usan. Medido en la imagen del agente: ~10 MB de disco (0,8 % de la imagen del driver, que pesa 1285 MB), ~85 ms de import y ~4 µs por `validate_json`. FastAPI las acepta y exportan JSON Schema |
| Estructura | Un paquete, un módulo por frontera | Respeta las fronteras sin multiplicar `pyproject`, miembros del workspace ni COPYs |
| Wire ROS | JSON de una dataclass del contrato dentro de `std_msgs/String` | Es tipado y atómico, y no obliga a compilar interfaces ROS (`.msg`) |
| Telemetría | Unión discriminada por `kind`, una dataclass por tipo de robot | Validación estricta de punta a punta. El front puede distinguir cada tipo |
| Comandos | El driver es la fuente de verdad: anuncia las capabilities y las reemite cuando se le piden | Así lo dispone el firmware, que ya se autodescribe |
| Capabilities | Se piden activamente (front → agente → driver); no hay reemisión periódica | Sin tráfico de fondo. Quien las necesita, las pide |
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
    commands.py             # descriptores de comando (con accepts), Known/UnknownCapabilities
    ros.py                  # wire Driver↔Agente: RobotCommand, CapabilitiesRequest,
                            #   type AgentMessage, type DriverMessage
    jsonrpc.py              # sobres JSON-RPC 2.0, ErrorCode
    robot.py                # resultados y notificaciones del robot, CAPABILITIES_METHOD, type RobotMessage
    control.py              # Ping, Pong, RobotAvailability, UserError
    export.py               # export_ts + `python -m contract.export`
  tests/
```

Es el primer miembro **no virtual** del workspace. Necesita `[build-system]` para que
`uv sync --no-editable` lo instale dentro de `.venv`.

En todas las dataclasses del contrato, los campos con un `Literal` de un solo valor que funcionan como
discriminador (`message`, `kind`, `status`, `method`, `jsonrpc`) llevan ese valor como default. Así el que
produce el mensaje no tiene que repetirlo.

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
    modo: Modo
    tension_g: Annotated[int, Field(ge=0)]
    pwm: Annotated[int, Field(ge=0, le=255)]     # PWM de 8 bits: PWM_MAX = 255 en main.cpp:38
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
class ArmTelemetry:          # lo emite el mock del agente (brazo de 7 servos)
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
```

Respecto del wire actual cambian dos nombres: `Velocidad` pasa a ser `pwm`, que es lo que mide el scraper,
y `Tension` pasa a ser `tension_g` (gramos). Ojo: la tensión no es una medición, la estima el firmware a
partir del pwm.

### `contract.commands`

Los descriptores conservan la semántica de los actuales `RobotCommand`/`RobotCommandRecord`
(`PiSystemAgent/controller/robot/responses.py`), con dos correcciones: el typo `mets_name` pasa a ser
`meta_name`, y el comando tipado ahora valida también el nombre.

```python
@export_ts
@dataclass(frozen=True)
class LiteralCommandDescriptor:
    command: str
    _type: Literal["literal"] = "literal"

    def accepts(self, cmd: RobotCommand) -> bool:
        return cmd.name == self.command

@export_ts
@dataclass(frozen=True)
class ToggleCommandDescriptor:
    meta_name: str                      # ej. "play" (no se acepta como comando)
    true: LiteralCommandDescriptor      # ej. "start"
    false: LiteralCommandDescriptor     # ej. "stop"
    _type: Literal["toggle"] = "toggle"

    def accepts(self, cmd: RobotCommand) -> bool:
        return self.true.accepts(cmd) or self.false.accepts(cmd)

@export_ts
@dataclass(frozen=True)
class TypedCommandDescriptor:
    command: str                        # ej. "motor_speed"
    type: Literal["uint", "float"]
    _type: Literal["typed-literal"] = "typed-literal"

    def accepts(self, cmd: RobotCommand) -> bool:
        # cmd.name == command y cmd.params == {"value": v}, con v del tipo declarado:
        #   uint  → int ≥ 0 (bool no cuenta)
        #   float → int o float finito (bool no cuenta)
        ...

type CommandDescriptor = Annotated[
    LiteralCommandDescriptor | ToggleCommandDescriptor | TypedCommandDescriptor,
    Field(discriminator="_type"),
]

@export_ts
@dataclass(frozen=True)
class KnownCapabilities:
    kind: str                           # tipo de robot, el mismo valor que Telemetry.kind
    commands: list[CommandDescriptor]
    status: Literal["known"] = "known"
    message: Literal["capabilities"] = "capabilities"

    def accepts(self, cmd: RobotCommand) -> bool:
        return any(d.accepts(cmd) for d in self.commands)

@export_ts
@dataclass(frozen=True)
class UnknownCapabilities:              # el driver todavía no recibió el anuncio del firmware
    status: Literal["unknown"] = "unknown"
    message: Literal["capabilities"] = "capabilities"

type RobotCapabilities = Annotated[KnownCapabilities | UnknownCapabilities, Field(discriminator="status")]
```

> **`_type` en dataclasses.** Un nombre que empieza con `_` puede chocar con las convenciones de pydantic.
> Si da problemas, el campo se declara como `type_` con `alias="_type"`, y el wire no cambia.

### `contract.ros`

Este módulo define el wire Driver ↔ Agente. Cada mensaje viaja como JSON dentro de un `std_msgs/String`.

```python
@dataclass(frozen=True)
class RobotCommand:
    name: str
    params: dict[str, int | float | str | bool] = field(default_factory=dict)
    message: Literal["command"] = "command"

@dataclass(frozen=True)
class CapabilitiesRequest:
    message: Literal["capabilities_request"] = "capabilities_request"

# topic de comandos (agente → driver)
type AgentMessage = Annotated[RobotCommand | CapabilitiesRequest, Field(discriminator="message")]

# topic de datos (driver → agente)
type DriverMessage = Annotated[Telemetry | RobotCapabilities, Field(discriminator="message")]
```

`DriverMessage` es una unión discriminada anidada. Afuera discrimina por `message` (`telemetry` o
`capabilities`) y adentro por `kind` o `status`. Pydantic soporta las uniones discriminadas anidadas. Si en
la práctica no funcionan con alias `type`, se pasa a un `Discriminator` callable.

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

- **Campos extra.** `JsonRpcRequest` ignora los campos extra al validar, que es el default de pydantic. El
  front sigue mandando `access_token`/`robot_id` (TODO de auth). La Api los descarta y no le llegan a la Pi,
  igual que hoy.
- **`id` obligatorio.** En un request el `id` es obligatorio.
- **`JsonRpcSuccess` genérico.** Es una sugerencia de implementación. Si pydantic o el export TS no lo
  soportan bien con dataclasses, alcanza con `result: CommandResult` (ver `contract.robot`).

### `contract.robot`

Son los mensajes que viajan Pi → Api → Web.

```python
CAPABILITIES_METHOD = "capabilities.get"   # método reservado; lo responde el agente, no el robot.
# No choca con los comandos del robot: la gramática commands= solo admite [a-z_].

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
    method: str
    response: str
    commands_count: int | None
    status: Literal["ok"] = "ok"

# result de una respuesta: despacho de comando o capabilities.get.
# Discriminator callable: "capabilities" si result.message == "capabilities", si no "dispatch".
type CommandResult = Annotated[DispatchResult | RobotCapabilities, Discriminator(_result_tag)]

@export_ts
@dataclass(frozen=True)
class StatusUpdate:
    params: RobotStatus
    method: Literal["status.update"] = "status.update"
    jsonrpc: Literal["2.0"] = "2.0"

@export_ts
@dataclass(frozen=True)
class CommandUpdate:                 # el agente recibió un anuncio KnownCapabilities nuevo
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

type RobotMessage = Annotated[
    JsonRpcSuccess[CommandResult] | JsonRpcFailure | StatusUpdate | CommandUpdate | RobotOutput,
    Discriminator(_robot_message_tag),
]
export_ts(RobotMessage)
```

- **`_robot_message_tag`.** Si el mensaje tiene `method`, devuelve su valor. Si no, devuelve `failure`
  cuando hay `error` y `success` cuando hay `result`. No se confía en el modo "smart" de pydantic.
- **Producción y reenvío.** La Pi produce `RobotMessage`. La Api lo valida con `TypeAdapter(RobotMessage)`
  y lo reenvía serializado (`dump_python(mode="json")`), sin rellenar claves ajenas a cada variante.

### `contract.control`

Mensajes de control que no son JSON-RPC. Su forma en el wire no cambia.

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
class UserError:             # Api → usuario: payload/JSON inválido (y errores de auth, de forma intacta)
    message: str
    status: Literal["error"] = "error"
```

- **Heartbeat.** `Ping` y `Pong` se usan igual en m2m y en el WS de usuario.
- **`RobotAvailability` sin `message`.** Hoy `robot_reconnected` se manda sin `message`. Al serializar se
  omite `message` cuando vale `None`, para que el wire no cambie.

### `contract.export`

- **`export_ts(obj)`.** Agrega `obj` a un registro del módulo y lo devuelve. Funciona como decorador sobre
  clases (`@export_ts`) y como llamada sobre alias `type` (`export_ts(RobotMessage)`).
- **Las uniones se declaran con la sentencia `type` (PEP 695).**
  - Así pydantic las emite como `$defs` con nombre, y los campos las referencian por `$ref`. Está
    verificado en una prueba.
  - `Telemetry`, `RobotCapabilities`, `CommandDescriptor` y `CommandResult` toman su nombre solas porque
    otro tipo exportado las referencia.
  - `RobotMessage` necesita su `export_ts` explícito.
- **`python -m contract.export`.** Escribe a stdout **un único** JSON Schema con los `$defs` de todo lo
  registrado.
  - Importa los módulos del paquete para que se ejecuten los `export_ts`.
  - Combina el `TypeAdapter(x).json_schema(mode="validation")` de cada entrada.
  - Usa una subclase de `GenerateJsonSchema` que no emite el `title` de cada campo. Así se evitan alias TS
    ruidosos como `Kind1` o `TensionG`.
  - Con el modo `validation`, los campos con default salen opcionales en TS.
- **Qué no se exporta.** Lo de `contract.ros` (`RobotCommand`, `CapabilitiesRequest`, `AgentMessage`,
  `DriverMessage`) no lleva `export_ts`, porque el front no lo ve.

## Wire Driver ↔ Agente (ROS 2)

### Topic de datos (driver → agente)

- **Contenido.** `std_msgs/String.data` es un `DriverMessage` en JSON.
- **Scraper.**
  - **Publica un único snapshot `MruvTelemetry` por cada línea serial de telemetría o de modo.** Las reglas
    que derivan `modo`, `tension_g` y `pwm` siguen siendo las de hoy (`MODO_MAP` y los regex del scraper).
    El regex de tensión pasa a ser `-?\d+`, y un valor negativo se publica como `tension_g = 0`.
  - **Línea `commands=...`.** El scraper la parsea con `parse_commands`, que se muda al driver porque la
    gramática `commands=` es protocolo serial entre el firmware y el driver. Guarda el resultado como
    `KnownCapabilities(kind="mruv", ...)` y lo publica.
  - **Mejoras del parser.** Hace `strip` de cada ítem, usa `fullmatch` y, ante un ítem inválido, loguea un
    warning nombrando el ítem en lugar de descartarlo en silencio.
  - **Líneas `error=...`** del firmware: se loguean como warning.
  - **Otras líneas** que no matchean nada (por ejemplo `Send value [0-10] + newline`): se ignoran.
- **Dummy.**
  - Publica `DummyTelemetry` cada 1 s.
  - Tiene capabilities fijas, conocidas desde el arranque: `KnownCapabilities(kind="dummy", commands=[restart,
    <toggle:start|stop>play])`. Así el modo demo y el E2E ejercitan la validación.
- **Formato `keyvalue`.**
  - El driver acepta `--data-format json|keyvalue`, con `json` como default.
  - En modo `keyvalue` publica la telemetría como `clave=valor` separados por espacio
    (`modo=listo tension_g=0 pwm=120`), para InOrbit. Las capabilities se siguen publicando en JSON.
  - Este serializador vive **en el driver**, no en el contrato. Evaluarlo como contrato es un TODO.

### Topic de comandos (agente → driver)

- **Contenido.** `std_msgs/String.data` es un `AgentMessage` en JSON.
- **`CapabilitiesRequest`.** El driver responde por el topic de datos: con `KnownCapabilities` si ya tiene
  el anuncio y con `UnknownCapabilities` si todavía no lo tiene.
- **`RobotCommand`.** El driver lo traduce a la línea serial según el descriptor del anuncio:
  - literal o toggle: escribe `name`;
  - tipado: escribe `str(params["value"])`, que es lo que espera el firmware (`"7.5"`).

  Si el driver no tiene anuncio o el comando no matchea ningún descriptor, loguea un warning y no escribe
  nada al serial. Es una segunda línea de defensa: el agente ya validó.
- **Dummy listener.** Loguea el `RobotCommand` recibido.

### Cámara

No cambia: sigue siendo `sensor_msgs/Image`.

## Agente (PiSystemAgent)

### `Ros2Controller`

- **`_on_data`.** Hace `TypeAdapter(DriverMessage).validate_json(msg.data)`.
  - Si es `Telemetry`, **reemplaza** el snapshot (no lo fusiona).
  - Si es `KnownCapabilities`, guarda el anuncio. Si es distinto del anterior, encola un `CommandUpdate`.
  - Si es `UnknownCapabilities`, despierta a quien esté esperando capabilities.
  - Si es inválido (incluido `keyvalue`), loguea un warning y lo descarta.
  - No propaga excepciones nunca: se mantiene el invariante actual del callback.
- **`connect()`.** Limpia el snapshot y las capabilities (vuelven a `None`) y publica un
  `CapabilitiesRequest`.
- **`request_capabilities(timeout=2.0) -> RobotCapabilities | None`.**
  - Si ya tiene `KnownCapabilities`, las devuelve sin publicar nada.
  - Si no, publica un `CapabilitiesRequest` y bloquea hasta que llega un `RobotCapabilities` o vence el
    timeout. Al vencer, devuelve `None`.
  - Se implementa con un `threading.Event` que despierta `_on_data`. `dispatch` lo llama en el executor.
- **`send_command(cmd)`.**
  - Si no hay `KnownCapabilities`, o si `capabilities.accepts(cmd)` es falso, levanta
    `InvalidCommandError`, que llega al usuario como -32602.
  - **Sin anuncio, se rechaza todo comando.** Desaparece el criterio actual de que "lista vacía es aceptar
    todo".
  - Si pasa la validación, publica `RobotCommand` en JSON.
- **Lo que se elimina.** `parse_key_value`, la rama `commands=` de `_on_data`, `parse_commands` (se muda al
  driver) y las clases `RobotCommand*`/`RobotCommandRecord` de `responses.py`, reemplazadas por los
  descriptores del contrato.
- **`get_status()`.** Devuelve `RobotStatus` con `telemetry` igual al snapshot.

### `dispatch` / `to_jsonrpc`

- **`capabilities.get`.** Lo responde el agente:
  - Llama `request_capabilities(timeout=2.0)` y devuelve `JsonRpcSuccess(result=<RobotCapabilities>, id)`,
    tanto si son `known` como `unknown`.
  - Si el resultado es `None` (el driver no respondió, o no hay driver), devuelve
    `JsonRpcFailure(ROBOT_UNAVAILABLE, "capabilities no disponibles")`.
- **`execute_sequence`.** Sigue igual, ahora alcanzable porque la Api reenvía `params`.
- **Cualquier otro método.** El comando es `RobotCommand(name=method, params=params)`.
  - Por ejemplo, el front manda `{method: "motor_speed", params: {value: 5}}` o `{method: "start"}`.
  - Se elimina el fallback `params.command` de hoy, que existía solo porque la Api no reenviaba `params`.
  - En `execute_sequence`, cada string de `params.commands` se convierte en `RobotCommand(name=s)`.
- **`to_jsonrpc`.** Produce variantes de `RobotMessage`, y `receive()` las serializa con el `TypeAdapter`
  del contrato.
- **Sin reintentos en segundo plano.** El agente pide capabilities solo en `connect()` y cuando llega un
  `capabilities.get`. Si el primer request se pierde por la carrera de discovery de DDS, lo cubre el
  siguiente `capabilities.get` del front.

### Mock

- `get_status()` devuelve `RobotStatus(..., telemetry=ArmTelemetry(...))`.
- Sus capabilities son `KnownCapabilities(kind="arm", commands=[restart, <toggle:start|stop>play])`, la
  semántica actual del mock. Las devuelve en `request_capabilities` y las anuncia con `command.update` al
  conectar, igual que hoy.
- Valida con `accepts`.

### Mensajes de control

`WsStrategy` usa `Ping`/`Pong` de `contract.control`.

## Api

- **`UserStreamSource`.**
  - Valida `JsonRpcRequest` (en lugar de `RRobotCommand`) y reenvía la dataclass serializada completa, sin
    los extras.
  - Si el request es inválido, responde `UserError`, como hoy.
- **Loop m2m.**
  - Valida con `TypeAdapter(RobotMessage)` (en lugar de `RobotResponse`) y reenvía sin rellenar con `null`.
  - Se mantiene el gating `pipe_active`.
- **Control.** `Ping`/`Pong`, `RobotAvailability` y `UserError` salen de `contract.control`.
- **Lo que se elimina.** `RRobotCommand`, `RobotResponse` y los códigos sueltos de `entities/errors.py`, que
  pasan a `ErrorCode`.
- **Lo que se queda.** `UserWsAuthentication`, porque es auth y está fuera de alcance.

## WebClient

- **Tipos generados.** `json-schema-to-typescript` entra como `devDependency`, con la versión fijada en
  `package-lock.json`. El generado es `src/contract/generated.ts`, se commitea y lleva el encabezado "no
  editar a mano".
- **`useRobotSocket.ts`.**
  - Usa los tipos generados. Hay type guards por `method` (notificaciones), `JsonRpcSuccess` y
    `JsonRpcFailure`, que reemplazan a `isJSONRPC`.
  - `robotState` pasa a ser `RobotStatus | null`.
  - `sendCommand` manda el request completo `{jsonrpc, method, params, id, access_token, robot_id}`, con un
    `id` entero incremental por sesión.
  - El tipo del request enviado es local, no del contrato: `JsonRpcRequest & {access_token: string;
    robot_id: string}`, con un TODO que apunta al de auth.
  - **Capabilities.**
    - Al recibir "success auth", manda `capabilities.get`.
    - Si recibe `unknown` o `ROBOT_UNAVAILABLE`, reintenta cada 2 s hasta obtener `known`.
    - Guarda `known` en un ref `capabilities`.
    - Cada `command.update` lo reemplaza.
    - El reintento se cancela al desconectar.
- **`RobotStatusPanel.vue`.** Muestra `telemetry` con `KeyValueMap` en lugar de `sensors`, y el resto
  (`status`, `mock`, `node`) en el bloque general.
- **Validación.** `vue-tsc -b` tiene que pasar.

## Infraestructura

- **Workspace raíz.** Agregar `"packages/contract"` a `[tool.uv.workspace].members` y a
  `[tool.pyright].include`.
- **Cada servicio.**
  - Declara `ciie-remote-lab-contract` en `dependencies` con
    `[tool.uv.sources] ciie-remote-lab-contract = { workspace = true }`.
  - El driver suma pydantic de forma transitiva.
- **Lockfiles.** `uv.lock` y `pylock.toml` se regeneran con uv.
- **Dockerfiles (Api, PiSystemAgent y PiRobotDriver).** Llevan **una sola línea**
  `COPY packages/contract ./packages/contract`, junto al COPY del código del servicio y antes del segundo
  `uv sync --frozen --no-editable`.
  - Verificado con un workspace descartable que replica el patrón:
    - el primer sync (`--no-install-workspace`) instala las dependencias del contract desde el `uv.lock`
      sin que el contract esté en el contexto;
    - el segundo sync construye el paquete y lo instala dentro de `.venv`;
    - `import contract` funciona con `packages/` borrado, así que el stage final no necesita otro COPY;
    - que falte el `pyproject` de otro miembro no rompe `--frozen`.
- **`make contract.ts`** (en `packages/contract/Makefile`). Corre dos pasos:
  1. `uv run python -m contract.export > build/contract.schema.json`
  2. `npm --prefix services/WebClient exec -- json2ts --unreachableDefinitions -i build/contract.schema.json -o services/WebClient/src/contract/generated.ts`

## Manejo de errores

Ningún callback ni loop propaga excepciones por un mensaje inválido.

| Dónde | Entrada | Comportamiento |
|---|---|---|
| Agente, topic de datos | No es un `DriverMessage` JSON (incluye `keyvalue`) | Warning y se descarta. El snapshot no cambia |
| Agente, `send_command` | Sin `KnownCapabilities`, o el comando no es aceptado | `InvalidCommandError` → -32602 al usuario |
| Agente, `capabilities.get` | El driver no responde en 2 s | `JsonRpcFailure` `ROBOT_UNAVAILABLE` |
| Driver, topic de comandos | No es un `AgentMessage` JSON | Warning y se descarta |
| Driver, `RobotCommand` | Sin anuncio, o no matchea ningún descriptor | Warning. No escribe al serial |
| Driver, serial | `commands=` con ítems inválidos | Warning por ítem. Publica los válidos |
| Driver, serial | Línea `error=...` del firmware | Warning |
| Api, WS de usuario | No es un `JsonRpcRequest` | `UserError` al usuario (como hoy). No se reenvía |
| Api, WS m2m | No es un `RobotMessage` | Warning y se descarta (como hoy) |
| Pi, WS m2m | No es un `JsonRpcRequest` | Log y se descarta (como hoy). Responder `JsonRpcFailure` es un TODO |

## Tests

- **`packages/contract`.**
  - Ida y vuelta (dump → validate) de cada mensaje.
  - Rechazos: `kind` desconocido, `pwm=256`, `Servo=181`, request sin `id`, `jsonrpc` distinto de `"2.0"`.
  - `JsonRpcRequest` ignora `access_token`/`robot_id`.
  - Discriminación de `RobotMessage` en sus cinco variantes, de `CommandResult` (despacho y capabilities)
    y de `DriverMessage` (las telemetrías, `known` y `unknown`).
  - `accepts`:
    - literal;
    - toggle (`start`/`stop` sí, `play` no);
    - tipado (nombre correcto con `{"value": 5}` sí; nombre incorrecto, `-1`, `true` y `"5"` no; `float`
      acepta `7.5` y `uint` no).
  - `KnownCapabilities.accepts` agregado.
  - Export: emite exactamente los nombres registrados, con las uniones como `$defs` con nombre y sin
    `title` en los campos.
- **PiRobotDriver** (suite pytest nueva).
  - Máquina de estados del scraper (línea serial → `MruvTelemetry`), extraída como función pura. Incluye la
    tensión negativa → 0.
  - `parse_commands` con la línea real del firmware
    (`commands=restart,<toggle:start|stop>play,<type:uint>motor_speed`) y con ítems inválidos.
  - Traducción `RobotCommand` → línea serial (literal, toggle y tipado → `"5"`).
  - Respuesta a `CapabilitiesRequest` (`known` o `unknown`).
  - Serializador `keyvalue`.
  - Descarte de `AgentMessage` inválido.
- **PiSystemAgent.** Se actualiza la suite existente (108 tests, en el host y con `make ros.test`). Casos
  nuevos:
  - el snapshot se reemplaza y se limpia en `connect()`;
  - `keyvalue` y el JSON inválido se descartan;
  - sin anuncio se rechaza todo comando;
  - con anuncio, solo se aceptan los comandos aceptados;
  - `send_command` publica JSON;
  - `connect()` publica `CapabilitiesRequest`;
  - `capabilities.get` en sus tres resultados (`known` en cache, respuesta del driver, timeout →
    `ROBOT_UNAVAILABLE`);
  - un `KnownCapabilities` nuevo emite `command.update`;
  - `to_jsonrpc` produce variantes estrictas.
- **Api.**
  - Tests de `UserStreamSource`: el request se reenvía completo, sin extras.
  - Tests del loop m2m: valida `RobotMessage` y no rellena con `null`.
- **WebClient.** `vue-tsc -b` pasa con los tipos generados.
- **E2E.** Repetir la validación empírica del 2026-10-13: driver dummy → agente real (imagen `final`) → API
  falsa. Esta vez la API falsa:
  - valida cada mensaje con `TypeAdapter(RobotMessage)`;
  - comprueba `params.telemetry.kind == "dummy"`;
  - manda `capabilities.get` y espera `known` con los comandos del dummy;
  - manda `start` (se acepta) y `play` (-32602).

## Documentación

- **Discrepancias del research que esta iteración toca:**
  - `services/PiRobotDriver/agent/serial_scraper/README.md` (formato publicado);
  - el docstring de `services/PiRobotDriver/agent/dummy/listener.py` (no escribe al serial);
  - las referencias a `packages/` en `CLAUDE.md` (la raíz dice "vacío por ahora");
  - el docstring de `ros2_controller.py` (formato de telemetría y capabilities).
- **README del paquete.** El paquete lleva `README.md` y `README.es.md`. Ahí se indica que hay que correr
  `make contract.ts` después de tocar algo marcado con `export_ts`, y se describe el flujo de capabilities.
