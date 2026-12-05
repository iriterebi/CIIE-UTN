# Aviso de comandos rechazados — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que la UI muestre, justo debajo de los controles, por qué se rechazó un comando, venga el rechazo del firmware, del driver, del agente o de la API.

**Architecture:** El contrato suma un `DriverMessage` (`CommandRejected`) y una notificación JSON-RPC (`command.rejected`). El driver publica `CommandRejected` ante las líneas `error=` del firmware y ante los comandos que el firmware no anunció; el agente lo reenvía como notificación; la API lo deja pasar porque valida contra la unión `RobotMessage`. En la UI, un módulo puro decide qué mensajes generan aviso y maneja el temporizador de 10 s; `useRobotSocket` lo conecta y `RobotCommandPanel` lo muestra.

**Tech Stack:** Python 3.14 (pydantic dataclasses, pytest), ROS 2 rclpy (solo en contenedor; tests del host con stubs), Vue 3 + TypeScript, Vitest, `json2ts`.

**Spec:** `docs/superpowers/specs/2026-11-27-rechazos-de-comandos-design.md`

## Global Constraints

- Rama actual de `labs-remoto` (`feature/contratos-compartidos`). **No hacer push.** El firmware (`lab2`) no cambia.
- No editar `services/WebClient/src/contract/generated.ts` a mano: `make -C packages/contract contract.ts`.
- Documentación en español; README en inglés y español; comentarios en español o inglés, como el código vecino.
- Texto del aviso: `<comando>: <motivo>`; sin nombre de comando, solo `<motivo>`. Los errores JSON-RPC se muestran con su `message` tal cual.
- El aviso desaparece a los **10 s** o al enviar el siguiente comando; un rechazo nuevo reemplaza al anterior y reinicia los 10 s; se limpia al desconectarse.
- Se muestran todas las respuestas de error JSON-RPC salvo la de `capabilities.get` (`id === capabilitiesRequestId`); no se registran los `id` enviados.
- Motivo del driver para un comando no anunciado: `el firmware no anunció este comando`.
- Despliegue conjunto de driver, agente, API y WebClient (lo hace el usuario).

## Review Focus

1. **Línea `error=` cuya parte de comando contiene `:`** (`error=a:b:comando desconocido`) → `command="a:b"`, `reason="comando desconocido"`. Test en Task 2 (`test_parse_firmware_error`).
2. **Una línea `error=` no es telemetría** → `next_telemetry` sigue devolviendo `None` y `read_serial` no publica telemetría por ella. Test en Task 2 (`test_firmware_error_publishes_command_rejected`).
3. **`CommandRejected` en el agente** → no cae en el `case _` de `_on_data` (que lo guardaría como telemetría). Test en Task 3 (`test_command_rejected_is_forwarded_not_stored_as_telemetry`).
4. **El error de `capabilities.get`** (ej. `robot no disponible` mientras reintenta) → no genera aviso. Test en Task 4 (`commandErrorFrom` con `id === capabilitiesRequestId`).
5. **Un rechazo nuevo mientras se ve el anterior** → reemplaza el texto y el temporizador viejo no lo borra antes de tiempo. Test en Task 4 (`notice: un rechazo nuevo reinicia los 10 s`).

---

### Task 1: Contrato — `CommandRejected` y la notificación `command.rejected`

**Files:**
- Modify: `packages/contract/src/contract/commands.py` (nueva dataclass)
- Modify: `packages/contract/src/contract/ros.py:28` (`DriverMessage`)
- Modify: `packages/contract/src/contract/robot.py` (notificación y unión `RobotMessage`)
- Test: `packages/contract/tests/test_ros.py`, `packages/contract/tests/test_jsonrpc_robot.py`, `packages/contract/tests/test_export.py`
- Regenerate: `services/WebClient/src/contract/generated.ts`

**Interfaces:**
- Produces:
  ```python
  # contract/commands.py
  @export_ts
  @dataclass(frozen=True)
  class CommandRejected:
      """El robot rechazó un comando (firmware o driver). `command` puede venir vacío."""
      command: str
      reason: str
      message: Literal["command_rejected"] = "command_rejected"

  # contract/ros.py
  type DriverMessage = Annotated[Telemetry | RobotCapabilities | CommandRejected, Field(discriminator="message")]

  # contract/robot.py
  @export_ts
  @dataclass(frozen=True)
  class CommandRejectedUpdate:
      params: CommandRejected
      method: Literal["command.rejected"] = "command.rejected"
      jsonrpc: Literal["2.0"] = "2.0"
  # RobotMessage suma: Annotated[CommandRejectedUpdate, Tag("command.rejected")]
  ```

- [ ] **Step 1: Tests.**
  - `test_driver_message_carries_command_rejected` (en `test_ros.py`): `CommandRejected(command="motor_speed", reason="barrido en curso")` hace ida y vuelta por `adapter(DriverMessage)` (`dump_json` → `validate_json`) y vuelve igual.
  - `test_robot_message_command_rejected_notification` (en `test_jsonrpc_robot.py`): `adapter(RobotMessage).validate_python({"jsonrpc": "2.0", "method": "command.rejected", "params": {"command": "", "reason": "linea vacia", "message": "command_rejected"}})` es un `CommandRejectedUpdate` con `params == CommandRejected(command="", reason="linea vacia")`, y `dump_python(..., mode="json")` devuelve el mismo dict.
  - En `test_export.py`: `EXPECTED_NAMES` suma `"CommandRejected"` y `"CommandRejectedUpdate"`.
- [ ] **Step 2: Correr y ver fallar.** `make -C packages/contract test` → FAIL (`CommandRejected` no existe).
- [ ] **Step 3: Implementar** según Interfaces. Actualizar el docstring de `contract/ros.py` (el topic de datos también trae rechazos de comandos).
- [ ] **Step 4: Correr.** `make -C packages/contract test` → PASS.
- [ ] **Step 5: Regenerar tipos.** `make -C packages/contract contract.ts`; el diff de `generated.ts` suma `CommandRejected`, `CommandRejectedUpdate` y el miembro nuevo de `RobotMessage`. `cd services/WebClient && npm test && npx vue-tsc -b` → pasan.
- [ ] **Step 6: Commit.** `git add packages/contract services/WebClient/src/contract/generated.ts` → `"feat(contract): CommandRejected y la notificación command.rejected"`.

---

### Task 2: Driver — publicar los rechazos del firmware y del driver

**Files:**
- Modify: `services/PiRobotDriver/agent/domain/mruv_protocol.py` (parseo de `error=`)
- Modify: `services/PiRobotDriver/agent/serial_scraper/scraper.py` (`read_serial`, `command_callback`; se quita el TODO de `read_serial`)
- Modify: `services/PiRobotDriver/agent/serial_scraper/README.md`
- Test: `services/PiRobotDriver/tests/test_mruv_protocol.py`, `services/PiRobotDriver/tests/test_scraper.py`

**Interfaces:**
- Consumes: `CommandRejected` (Task 1).
- Produces (`mruv_protocol.py`, puro):
  ```python
  ERROR_PREFIX = "error="
  UNANNOUNCED_COMMAND_REASON = "el firmware no anunció este comando"

  def parse_firmware_error(line: str) -> CommandRejected | None
  # "error=<comando>:<motivo>" → CommandRejected, separando por el ÚLTIMO ":"; sin ":" → command="" y
  # reason = todo lo que sigue a "error="; cualquier línea que no empiece con "error=" → None
  ```

- [ ] **Step 1: Tests.**
  - `test_parse_firmware_error` parametrizado (línea → `(command, reason)` o `None`):
    `"error=motor_speed:barrido en curso"` → `("motor_speed", "barrido en curso")`; `"error=:linea vacia"` → `("", "linea vacia")`; `"error=a:b:comando desconocido"` → `("a:b", "comando desconocido")`; `"error=sin motivo"` → `("", "sin motivo")`; `"ack=start"`, `"pwm=3"`, `"robot=MRUV1"` → `None`.
  - En `test_scraper.py` (stubs de rclpy, fixture `setup` existente):
    - `test_firmware_error_publishes_command_rejected`: el serial entrega `"error=motor_speed:barrido en curso\n"`; tras `read_serial()` el último mensaje publicado decodifica (`adapter(DriverMessage)`) a `CommandRejected(command="motor_speed", reason="barrido en curso")`, y no se publicó telemetría por esa línea.
    - `test_unannounced_command_publishes_command_rejected`: sin código de robot, `command_callback` con `RobotCommand(name="start")` → no escribe al serial y el último mensaje publicado es `CommandRejected(command="start", reason="el firmware no anunció este comando")`.
- [ ] **Step 2: Correr y ver fallar.** `cd services/PiRobotDriver && uv run pytest -q` → FAIL.
- [ ] **Step 3: Implementar** según Interfaces. En `read_serial`, la rama `error=` publica `encode_driver_message(rejection)` y mantiene el log de warning; en `command_callback`, cuando `command_to_serial` devuelve `None`, publica el `CommandRejected` además del log. Se quita el TODO de `read_serial` sobre propagar `ack=`/`error=` (los `ack=` siguen ignorándose a propósito: el spec deja fuera los acks de éxito). README del scraper: las líneas `error=` y los comandos no anunciados se publican como `CommandRejected`.
- [ ] **Step 4: Correr.** `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit.** `git add services/PiRobotDriver` → `"feat(PiRobotDriver): publicar los comandos rechazados como CommandRejected"`.

---

### Task 3: Agente — reenviar `CommandRejected` como notificación

**Files:**
- Modify: `services/PiSystemAgent/controller/robot/responses.py` (nuevo `RobotResponse`)
- Modify: `services/PiSystemAgent/controller/robot/ros2_controller.py:107-124` (`_on_data`)
- Modify: `services/PiSystemAgent/controller/json_rpc.py` (`to_jsonrpc`)
- Test: `services/PiSystemAgent/controller/tests/test_ros2.py`, `services/PiSystemAgent/controller/tests/test_json_rpc.py`

**Interfaces:**
- Consumes: `CommandRejected`, `CommandRejectedUpdate` (Task 1).
- Produces:
  ```python
  class CommandRejectedRobotResponse(RobotResponse):  # output espontáneo: sin request_id
      rejection: Final[CommandRejected]
      def __init__(self, rejection: CommandRejected) -> None
  ```
  `_on_data` suma `case CommandRejected():` **antes** del `case _`, que encola `CommandRejectedRobotResponse(message)` sin tocar `self._telemetry`. `to_jsonrpc` lo traduce a `CommandRejectedUpdate(params=resp.rejection)`.

- [ ] **Step 1: Tests.**
  - `test_command_rejected_is_forwarded_not_stored_as_telemetry` (en `test_ros2.py`, con `_install_fake_ros`/`_feed`): tras alimentar `{"message": "command_rejected", "command": "motor_speed", "reason": "barrido en curso"}`, `read_response()` devuelve un `CommandRejectedRobotResponse` con ese rechazo y `get_status().telemetry is None`.
  - `test_command_rejected_wire` (en `test_json_rpc.py`): `to_wire(CommandRejectedRobotResponse(CommandRejected(command="motor_speed", reason="barrido en curso")))` == `{"jsonrpc": "2.0", "method": "command.rejected", "params": {"command": "motor_speed", "reason": "barrido en curso", "message": "command_rejected"}}`.
- [ ] **Step 2: Correr y ver fallar.** `cd services/PiSystemAgent && uv run pytest -q` → FAIL.
- [ ] **Step 3: Implementar** según Interfaces. Actualizar el docstring de `ros2_controller.py` (el topic de datos trae también rechazos de comandos).
- [ ] **Step 4: Correr.** `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit.** `git add services/PiSystemAgent/controller` → `"feat(pi): reenviar los comandos rechazados del driver como command.rejected"`.

---

### Task 4: WebClient — el aviso debajo de los controles

**Files:**
- Create: `services/WebClient/src/commands/commandError.ts`
- Create: `services/WebClient/src/commands/commandError.test.ts`
- Modify: `services/WebClient/src/composables/useRobotSocket.ts` (`onmessage`, `sendCommand`, `onclose`, `disconnect`; se quita el TODO de mostrar resultados)
- Modify: `services/WebClient/src/components/RobotCommandPanel.vue` (prop y aviso)
- Modify: `services/WebClient/src/pages/RobotControlPage.vue` (pasa el aviso)

**Interfaces:**
- Consumes: `RobotMessage`, `CommandRejectedUpdate`, `JsonRpcFailure` de `generated.ts` (Task 1).
- Produces (`src/commands/commandError.ts`, sin Vue):
  ```ts
  export const COMMAND_ERROR_TIMEOUT_MS = 10_000
  export function rejectionText(command: string, reason: string): string
  // command vacío → reason; si no → `${command}: ${reason}`
  export function commandErrorFrom(msg: RobotMessage, capabilitiesRequestId: number | null): string | null
  // command.rejected → rejectionText(params.command, params.reason); respuesta de error con
  // id !== capabilitiesRequestId → error.message; cualquier otro mensaje → null
  export function createCommandErrorNotice(
    onChange: (text: string | null) => void, timeoutMs?: number,
  ): { show(text: string): void; clear(): void }
  // show reemplaza el texto y reinicia el temporizador; al vencer o con clear → onChange(null)
  ```
  `useRobotSocket` expone `commandError: Readonly<Ref<string | null>>`: en `onmessage`, si `commandErrorFrom(data, capabilitiesRequestId)` devuelve texto, `show(texto)` (antes del `if (data.id !== capabilitiesRequestId) return`, para no perder las respuestas de error de comandos); `sendCommand` llama a `clear()` antes de enviar; `onclose` y `disconnect` llaman a `clear()`. `RobotCommandPanel` recibe la prop `commandError: string | null` y muestra `<p v-if="commandError" role="alert">{{ commandError }}</p>` justo después de `<CapabilityControls>`.

- [ ] **Step 1: Tests** en `commandError.test.ts` (Vitest; `vi.useFakeTimers()` para el temporizador):
  - `rejectionText`: `("motor_speed", "barrido en curso")` → `"motor_speed: barrido en curso"`; `("", "linea vacia")` → `"linea vacia"`.
  - `commandErrorFrom`: notificación `command.rejected` → `"motor_speed: barrido en curso"`; `{jsonrpc: "2.0", id: 7, error: {code: -32602, message: "parámetros inválidos para motor_speed: {\"value\": -1}"}}` con `capabilitiesRequestId = 1` → ese `message`; la misma respuesta con `id: 1` y `capabilitiesRequestId = 1` → `null`; una respuesta de error con `id: null` → su `message`; un `status.update` → `null`; una respuesta exitosa → `null`.
  - `notice`: `show("a")` llama `onChange("a")`; a los 9 999 ms no se limpió; a los 10 000 ms `onChange(null)`.
  - `notice: un rechazo nuevo reinicia los 10 s`: `show("a")`, avanzar 6 s, `show("b")`, avanzar 6 s → el último valor sigue siendo `"b"` (el temporizador de `"a"` no lo borró); avanzar 4 s más → `null`.
  - `notice: clear` limpia de inmediato y no deja un temporizador vivo (avanzar 10 s después no vuelve a llamar `onChange`).
- [ ] **Step 2: Correr y ver fallar.** `cd services/WebClient && npm test` → FAIL (módulo inexistente).
- [ ] **Step 3: Implementar** `commandError.ts` según Interfaces.
- [ ] **Step 4: Correr.** `npm test` → PASS.
- [ ] **Step 5: Conectar** `useRobotSocket`, `RobotCommandPanel` y `RobotControlPage` según Interfaces, y quitar el TODO de `useRobotSocket.ts`. `npm test && npx vue-tsc -b` → pasan sin errores de tipos.
- [ ] **Step 6: Commit.** `git add services/WebClient/src` → `"feat(webclient): aviso de comando rechazado debajo de los controles"`.

---

### Task 5: Verificación end-to-end con el Arduino

Sin código nuevo: comprobar la cadena real. Requiere que la API del host del usuario corra con este contrato (lo redespliega el usuario).

- [ ] **Step 1:** Reconstruir y relanzar los contenedores de prueba con el código nuevo: imagen del driver (`podman build -f services/PiRobotDriver/Dockerfile -t localhost/labs-remoto/robot-driver:e2e .`) e imagen del agente (`make -C services/PiSystemAgent ros.build`); recrear `e2e-driver` y `e2e-agent` con los mismos `podman run` que la prueba anterior (ver `tmp/handoff.md`).
- [ ] **Step 2:** Con el cliente de usuario (o la UI): `start`, y durante el barrido `motor_speed 3` → llega la notificación `command.rejected` con `command: "motor_speed"` y `reason: "barrido en curso"`; `stop`.
- [ ] **Step 3:** `motor_speed -1` → respuesta de error `parámetros inválidos para motor_speed: {"value": -1}`.
- [ ] **Step 4:** En la UI (lo comprueba el usuario): los dos casos muestran el aviso debajo de los controles, que desaparece a los 10 s o al enviar otro comando.
- [ ] **Step 5:** Actualizar `tmp/handoff.md`: la propagación del rechazo quedó hecha; los acks de éxito siguen fuera.
