# Telemetría MRUV y código de robot — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que la UI refleje las paradas reales del motor (por sensor, `stop`, fin de barrido, `restart`) y la velocidad aplicada, sin tensión calculada en el firmware; y que el Arduino se identifique con un código que la Raspi traduce a comandos con un map configurado.

**Architecture:** Dos specs, implementados en el orden de prioridad del usuario. Primero la telemetría: el contrato `MruvTelemetry` cambia de campos, `next_telemetry` del driver aplica las reglas nuevas y el firmware envía `sensor_stop pwm=<n>` una sola vez por parada y deja de enviar la tensión. Después el código de robot: el driver carga `robots.toml` (código → capabilities), consulta el código al firmware si no lo recibió al arrancar y publica las capabilities de ese código; el firmware anuncia `robot=MRUV1` y responde la consulta `robot`. La lógica nueva del driver vive en módulos puros de `agent/domain/` (testeables en el host, como `mruv_protocol.py`) y `SerialScraper` queda como pegamento, testeado en el host con stubs de rclpy.

**Tech Stack:** Python 3.14 (pydantic dataclasses, `tomllib`, pytest), ROS 2 rclpy (solo en el contenedor), Arduino C++ (PlatformIO, Uno), arnés g++ en el host, TypeScript generado con `json2ts`.

**Spec:**
- `docs/superpowers/specs/2026-11-26-telemetria-mruv-paradas-design.md` (Tasks 1–2)
- `docs/superpowers/specs/2026-11-26-codigo-de-robot-design.md` (Tasks 3–6)

## Global Constraints

- Repos: `labs-remoto` (este) y `lab2` (firmware, en `../lab2` relativo a la raíz de `labs-remoto`). Trabajar en la rama actual de cada uno. **No hacer push.**
- Commits en `lab2` con la identidad de `labs-remoto`, solo para el commit (el repo no tiene identidad configurada; el usuario autorizó esta forma en `2bb1679` y `187be7e`):
  `git -c user.name="$(git -C ../labs-remoto config user.name)" -c user.email="$(git -C ../labs-remoto config user.email)" commit ...` (ejecutado desde `lab2/`).
- Sin dependencias nuevas: `tomllib` es de la biblioteca estándar de Python 3.14.
- Documentación en español; comentarios de código en español o inglés, como el código vecino.
- No editar `services/WebClient/src/contract/generated.ts` a mano: `make -C packages/contract contract.ts`.
- No hay toolchain de AVR. El firmware se verifica con el arnés del host en `tmp/firmware-harness/` (ignorado por git: sus cambios **no** se commitean):
  ```bash
  cd tmp/firmware-harness
  g++ -std=gnu++17 -Wall -Wextra -I. -include Arduino.h -x c++ \
    ../../../lab2/Arduino/rozamiento/src/main.cpp harness.cpp -o /tmp/fw-harness && /tmp/fw-harness
  ```
  El reloj falso (`millis()`) solo avanza dentro de `delay()`; `g_ir` es el sensor y `g_onDelay` se ejecuta en cada `delay()`.
- Cadenas del firmware en flash con `F(...)`.
- Formatos serial fijados por los specs: `sensor_stop pwm=<n>`; telemetría `t=<ms> in=<v> pwm=<n>` (con `motor_speed`) y `pwm=<n>` (barrido); `robot=<código>`; consulta `robot` → `ack=robot` + `robot=<código>`.
- Código de robot: `MRUV1`, caracteres `[A-Za-z0-9_-]`, sensible a mayúsculas. `robot` está reservado y no puede ser un comando del map.
- Consulta del código: a los **3 s** de abrir el puerto si no hay código; luego cada **5 s** hasta recibir un `robot=` (conocido o no).
- Firmware y driver se despliegan juntos; el despliegue lo hace el usuario.

## Review Focus

1. **El sensor queda activado durante muchas vueltas del `loop`** → el firmware envía un solo `sensor_stop`. Test en Task 2 ("sensor_stop una sola vez").
2. **El driver arranca con el Arduino ya encendido (sin anuncio de arranque)** → consulta a los 3 s, reintenta cada 5 s y deja de consultar al recibir el código. Tests en Task 4 (`RobotCodeQuery`) y Task 5 (`test_queries_code_after_3s_and_retries_every_5s`).
3. **La consulta `robot` llega durante un barrido** → se responde y el barrido sigue. Test en Task 6 ("robot durante el barrido").
4. **`sensor_stop pwm=143` contiene `pwm=`** → no debe interpretarse como barrido en curso. Test en Task 1 (`test_sensor_stop_line`).
5. **`robots.toml` usa `robot` como un lado de un toggle** (`<toggle:robot|stop>play`) → el driver no arranca. Test en Task 3 (caso `reserved_toggle`).

---

### Task 1: Contrato y driver — telemetría MRUV sin tensión, con `velocidad` y `pwm_disparo`

**Files:**
- Modify: `packages/contract/src/contract/telemetry.py:16-40`
- Modify: `packages/contract/tests/test_telemetry.py`, `packages/contract/tests/test_export.py:33`, `packages/contract/tests/test_ros.py:17`
- Modify: `services/PiRobotDriver/agent/domain/mruv_protocol.py:18-66` (`MODO_MAP`, `INITIAL_TELEMETRY`, regex, `next_telemetry`)
- Modify: `services/PiRobotDriver/agent/domain/wire.py:27-30` (`to_key_value`)
- Modify: `services/PiRobotDriver/agent/serial_scraper/scraper.py:117-119` (línea de log)
- Modify: `services/PiRobotDriver/agent/serial_scraper/README.md:5` (formato `keyvalue`)
- Modify: `services/PiRobotDriver/tests/test_mruv_protocol.py:18-55`, `services/PiRobotDriver/tests/test_wire.py`
- Regenerate: `services/WebClient/src/contract/generated.ts`

**Interfaces:**
- Produces:
  ```python
  class Modo(StrEnum): ...  # suma DETENIDO_POR_SENSOR = "detenidoPorSensor"

  class MruvTelemetry:  # orden de campos fijo
      modo: Modo
      pwm: Annotated[int, Field(ge=0, le=255)]
      velocidad: Annotated[float, Field(ge=0)] | None = None      # in= de motor_speed, ya recortado
      pwm_disparo: Annotated[int, Field(ge=0, le=255)] | None = None  # PWM al que el sensor frenó
      kind: Literal["mruv"] = "mruv"
      message: Literal["telemetry"] = "telemetry"
  ```
  `tension_g` desaparece. `next_telemetry(prev: MruvTelemetry, line: str) -> MruvTelemetry | None` mantiene su firma. `INITIAL_TELEMETRY = MruvTelemetry(modo=Modo.LISTO, pwm=0)`. `to_key_value` omite los campos `None`.

- [ ] **Step 1: Tests del contrato.** En `test_telemetry.py`:
  - `test_mruv_roundtrip_by_kind`: `MruvTelemetry(modo=Modo.LISTO, pwm=120)` se serializa como `{"modo": "listo", "pwm": 120, "velocidad": None, "pwm_disparo": None, "kind": "mruv", "message": "telemetry"}` y vuelve igual.
  - `test_rejects_invalid`: reemplazar los payloads con `tension_g` por `{"kind": "mruv", "modo": "listo", "pwm": 256}`, `{"kind": "mruv", "modo": "listo", "pwm": 0, "velocidad": -0.5}`, `{"kind": "mruv", "modo": "listo", "pwm": 0, "pwm_disparo": 256}`, `{"kind": "mruv", "modo": "volando", "pwm": 0}`.
  - `test_modo_values_match_scraper_vocabulary`: el conjunto suma `"detenidoPorSensor"`.
  - En `test_export.py:33`: `{"kind", "message", "modo", "pwm"} <= set(mruv["required"])`, `"tension_g" not in mruv["properties"]` y `{"velocidad", "pwm_disparo"} <= set(mruv["properties"])`.
  - En `test_ros.py:17`: `MruvTelemetry(modo=Modo.LISTO, pwm=0)`.

- [ ] **Step 2: Correr y ver fallar.** `make -C packages/contract test` → FAIL (`tension_g` requerido, `velocidad` desconocido, falta `detenidoPorSensor`).

- [ ] **Step 3: Implementar el contrato** con los campos de Interfaces. Reescribir el docstring de `MruvTelemetry` (ya no dice que el firmware estima la tensión) y agregarle el TODO, con este texto:
  `TODO: la tensión debe calcularse a partir del pwm en la Raspi o en la API, nunca en el firmware. Falta definir cómo: hoy no hay ninguna fórmula válida.`

- [ ] **Step 4: Correr.** `make -C packages/contract test` → PASS.

- [ ] **Step 5: Tests del driver** en `test_mruv_protocol.py` (reemplazan los que usan `tension_g`). Con `PREV = MruvTelemetry(modo=Modo.EN_OPERACION, pwm=200, velocidad=7.5, pwm_disparo=143)`:
  - `test_mode_lines` parametrizado `(línea, modo, pwm_disparo esperado)` sobre `PREV`, siempre con `pwm=0` y `velocidad=None`:
    `("sweep_start", BARRIDO_EN_CURSO, None)`, `("sweep_end", BARRIDO_COMPLETADO, 143)`, `("sweep_aborted", BARRIDO_ABORTADO, 143)`, `("motor_stopped", MOTOR_DETENIDO, 143)`, `("experiment_restart", REINICIO, None)`, `("MRUV motor controller ready", LISTO, None)`.
  - `test_operation_line_from_firmware`: `next_telemetry(PREV, "t=12345 in=7.50 pwm=208") == MruvTelemetry(modo=EN_OPERACION, pwm=208, velocidad=7.5)` (`pwm_disparo` vacío).
  - `test_old_firmware_line_with_tension_is_still_parsed`: `next_telemetry(PREV, "t=1 in=0.00 pwm=0 tension en gramos=-41") == MruvTelemetry(modo=EN_OPERACION, pwm=0, velocidad=0.0)`.
  - `test_sweep_line_keeps_sweeping_mode`: `next_telemetry(MruvTelemetry(modo=BARRIDO_EN_CURSO, pwm=5), "pwm=120") == MruvTelemetry(modo=BARRIDO_EN_CURSO, pwm=120)`.
  - `test_sensor_stop_line`: `next_telemetry(MruvTelemetry(modo=EN_OPERACION, pwm=208, velocidad=7.5), "sensor_stop pwm=143") == MruvTelemetry(modo=DETENIDO_POR_SENSOR, pwm=0, pwm_disparo=143)`; también desde `MruvTelemetry(modo=BARRIDO_EN_CURSO, pwm=143)` da `DETENIDO_POR_SENSOR` (no `BARRIDO_EN_CURSO`).
  - `test_non_telemetry_lines_return_none`: suma `"ack=robot"`, `"robot=MRUV1"`, `"ack=motor_speed:7.50"`, `"error=robot:comando desconocido"`.
  - `test_next_telemetry_rejects_out_of_range_pwm`: `"pwm=999"` y `"sensor_stop pwm=999"` levantan `ValidationError`.
  - Borrar `test_negative_tension_becomes_zero`.
  En `test_wire.py`, con `T = MruvTelemetry(modo=Modo.LISTO, pwm=120)`: el JSON incluye `"velocidad": None, "pwm_disparo": None`; `to_key_value(T) == "modo=listo pwm=120"`; `to_key_value(MruvTelemetry(modo=Modo.EN_OPERACION, pwm=208, velocidad=7.5)) == "modo=enOperacion pwm=208 velocidad=7.5"`.

- [ ] **Step 6: Correr y ver fallar.** `cd services/PiRobotDriver && uv run pytest -q` → FAIL.

- [ ] **Step 7: Implementar `next_telemetry`** según la tabla de la sección 2 del spec de telemetría. `sensor_stop` se reconoce por prefijo **antes** de la regla genérica de `pwm=`. `in=` se lee con una regex propia (`in=(\d+(?:\.\d+)?)`); se borra `_TENSION_RE`. `MODO_MAP` sigue mapeando las líneas de modo; las reglas de `pwm`/`velocidad`/`pwm_disparo` por línea salen de la tabla. `to_key_value` omite los valores `None` y su docstring pasa a `modo=listo pwm=120`. La línea de log de `read_serial` imprime `Modo`, `PWM`, `Velocidad` y `PWM disparo`. En el README del scraper, el ejemplo `keyvalue` pasa a `modo=… pwm=… velocidad=… pwm_disparo=…` (los vacíos se omiten).

- [ ] **Step 8: Correr.** `cd services/PiRobotDriver && uv run pytest -q` → PASS. `grep -rn tension_g services/ packages/ --include=*.py --include=*.md` → sin resultados.

- [ ] **Step 9: Regenerar tipos y verificar el WebClient.**
  `make -C packages/contract contract.ts`; `git diff services/WebClient/src/contract/generated.ts` muestra `velocidad`, `pwm_disparo`, `detenidoPorSensor` y no `tension_g`.
  `cd services/WebClient && npm test && npx vue-tsc -b` → tests pasan y sin errores de tipos.

- [ ] **Step 10: Commit.**
  ```bash
  git add packages/contract services/PiRobotDriver services/WebClient/src/contract/generated.ts
  git commit -m "feat(contract): telemetría MRUV sin tensión, con velocidad y pwm_disparo"
  ```

---

### Task 2: Firmware — aviso de parada por sensor y telemetría sin tensión

**Files:**
- Modify: `../lab2/Arduino/rozamiento/src/main.cpp` (cabecera 17-33, `loop` 134-171, `setMotorSpeed`/`stopMotor` 328-353, `laserLogic` 355-363, `delayWithLaserCheck` 365-390, `reportSweepPoint` 392-399, `runSweep` 401-431)
- Test (sin commit): `tmp/firmware-harness/harness.cpp`

**Interfaces:**
- Produces (en `main.cpp`):
  ```cpp
  int currentPwm = 0;  // PWM aplicado; lo actualizan setMotorSpeed() y stopMotor()

  enum SensorCheck : uint8_t { SENSOR_CLEAR, SENSOR_STOPPED_MOTOR, SENSOR_BLOCKED };
  // IR LOW → SENSOR_CLEAR. IR HIGH con currentPwm > 0 → guarda el pwm, frena y envía
  // "sensor_stop pwm=<pwm>" → SENSOR_STOPPED_MOTOR. IR HIGH con el motor parado → frena, no envía nada → SENSOR_BLOCKED.
  SensorCheck checkSensor();

  enum WaitResult : uint8_t { WAIT_DONE, WAIT_SENSOR_STOPPED_MOTOR, WAIT_SENSOR_BLOCKED, WAIT_STOP_COMMAND };
  WaitResult delayWithLaserCheck(int ms);   // usa checkSensor() en cada paso de 20 ms

  void reportSweepPoint(int pwm);           // "pwm=<pwm>"
  ```
  `runSweep()`: ante `SENSOR_STOPPED_MOTOR` / `WAIT_SENSOR_STOPPED_MOTOR` termina **sin** `sweep_aborted`; ante `SENSOR_BLOCKED`, `WAIT_SENSOR_BLOCKED` o `WAIT_STOP_COMMAND` envía `sweep_aborted` como hoy. Aplica al chequeo del comienzo de cada vuelta de la rampa, al `delayWithLaserCheck(SWEEP_POLL_MS)` y al sostén final. `laserLogic()` llama a `checkSensor()` y conserva el `digitalWrite(PIN_LASER, LOW)` cuando el sensor está activado.

- [ ] **Step 1: Actualizar las salidas esperadas existentes** en `harness.cpp`, quitando la tensión: `motor_speed 7.5` → `"ack=motor_speed:7.50\nt=0 in=7.50 pwm=208\n"`; `12` → `"ack=motor_speed:10.00\nt=0 in=10.00 pwm=255\n"`; `0` → `"ack=motor_speed:0.00\nt=0 in=0.00 pwm=0\n"`; en el escenario del barrido, `"pwm=0 tension en gramos=0\n"` → `"pwm=0\n"`.

- [ ] **Step 2: Escenarios nuevos en `harness.cpp`** (resetear `g_ir`, `g_now` y `g_onDelay` entre escenarios; tras cada uno, `stop` para dejar `currentPwm` en 0):
  - **"sensor_stop una sola vez"**: `g_ir=LOW`, `feed("7.5\n")`, `loop()`; luego `g_ir=HIGH` y 50 llamadas a `loop()`. Salida exacta: `"ack=motor_speed:7.50\nt=0 in=7.50 pwm=208\nsensor_stop pwm=208\n"`.
  - **"motor_speed con el sensor ya activado"**: `g_ir=HIGH`, `feed("7.5\n")`, dos llamadas a `loop()`. Salida exacta: `"ack=motor_speed:7.50\nt=0 in=7.50 pwm=208\nsensor_stop pwm=208\n"`.
  - **"barrido: sensor a mitad de rampa"**: `g_ir=LOW`, `g_onDelay` pone `g_ir=HIGH` cuando `g_now >= 30000`, `feed("start\n")`, `loop()`. La salida termina en `"sensor_stop pwm=N\n"`, donde `N` es el valor de la última línea `pwm=` anterior, y no contiene `sweep_aborted`.
  - **"barrido completo sin tensión"**: `g_ir=LOW`, sin inyecciones, `feed("start\n")`, `loop()`. La salida termina en `"pwm=255\nsweep_end\n"` y no contiene `"tension"`.
  - Los escenarios "start con IR ya disparado" (`"ack=start\nsweep_start\nsweep_aborted\n"`) y "barrido: rechaza con error y acepta stop" (termina en `"ack=stop\nmotor_stopped\nsweep_aborted\n"`) quedan como están: cubren el bloque fuera de lugar y el `stop` manual.

- [ ] **Step 3: Correr el arnés y ver fallar** (comando en Global Constraints) → los escenarios nuevos y los actualizados fallan.

- [ ] **Step 4: Implementar** según Interfaces. Telemetría de `motor_speed`: `t=<millis> in=<value con 2 decimales> pwm=<pwm>`; se borran las dos fórmulas de tensión y `tensionGramos`. Cabecera: describe `sensor_stop pwm=<n>` (una vez por parada, también en el barrido, sin `sweep_aborted`), la telemetría sin tensión y que `sweep_aborted` queda para el `stop` manual y el bloque fuera de lugar al arrancar.

- [ ] **Step 5: Correr el arnés** → `0 fallos`, sin warnings de `main.cpp`. `grep -n "tension" ../lab2/Arduino/rozamiento/src/main.cpp` → sin resultados.

- [ ] **Step 6: Commit en `lab2`** (desde `lab2/`, con la identidad de Global Constraints):
  `git add Arduino/rozamiento/src/main.cpp` y commit `"rozamiento: aviso de parada por sensor y telemetría sin tensión"`.

---

### Task 3: Driver — catálogo de robots (`robots.toml`)

**Files:**
- Create: `services/PiRobotDriver/agent/domain/robot_catalog.py`
- Create: `services/PiRobotDriver/robots.toml`
- Create: `services/PiRobotDriver/tests/test_robot_catalog.py`
- Modify: `services/PiRobotDriver/agent/domain/mruv_protocol.py` (el parser del mini-lenguaje se muda; `parse_commands` lo importa hasta que Task 5 la borre)

**Interfaces:**
- Produces (`agent/domain/robot_catalog.py`, puro: sin rclpy ni serial):
  ```python
  type RobotCatalog = dict[str, KnownCapabilities]

  class RobotCatalogError(ValueError): ...   # el mensaje nombra el código y el ítem con problemas

  RESERVED_COMMAND = "robot"

  def parse_command_item(item: str) -> CommandDescriptor | None
  def parse_command_items(items: list[str], kind: str) -> KnownCapabilities   # ValueError ante ítem inválido, reservado o duplicado
  def load_robot_catalog(path: Path) -> RobotCatalog                            # RobotCatalogError
  def capabilities_for(catalog: RobotCatalog, code: str) -> KnownCapabilities | UnknownCapabilities
  ```
  `parse_command_item` es el `_parse_item` actual de `mruv_protocol.py`, movido con `_ITEM_RE` y `_DESCRIPTOR_RE`. Un comando es "reservado" si `robot` aparece como literal, como cualquiera de los dos lados de un toggle o como comando tipado; "duplicado" si dos descriptores aceptan el mismo nombre de comando.

- [ ] **Step 1: Crear `robots.toml`** con el contenido de la sección 3 del spec de código de robot: comentario de cabecera con la referencia `lab2/Arduino/rozamiento/COMANDOS.md` y la entrada `[robots.MRUV1]` con `kind = "mruv"` y `commands = ["restart", "<toggle:start|stop>play", "<type:ufloat>motor_speed"]`.

- [ ] **Step 2: Tests** en `test_robot_catalog.py`:
  - `test_loads_the_repo_robots_toml`: `load_robot_catalog(Path("robots.toml"))["MRUV1"] == KnownCapabilities(kind="mruv", commands=[LiteralCommandDescriptor("restart"), ToggleCommandDescriptor(meta_name="play", true=LiteralCommandDescriptor("start"), false=LiteralCommandDescriptor("stop")), TypedCommandDescriptor(command="motor_speed", type="ufloat")])`. Los tests corren desde `services/PiRobotDriver`.
  - `test_invalid_catalogs` parametrizado: cada caso escribe `tmp_path / "robots.toml"` y espera `RobotCatalogError` cuyo mensaje contiene el texto indicado. Salvo que la fila diga otra cosa, la entrada es `[robots.MRUV1]` con `kind = "mruv"` y `commands = ["restart"]`, y la fila reemplaza la parte indicada:

    | id | contenido | el mensaje contiene |
    |---|---|---|
    | `malformed` | `[robots.MRUV1` | la ruta del archivo |
    | `no_robots` | `# vacío` | `robots` |
    | `missing_kind` | sin la línea `kind` | `MRUV1` |
    | `empty_kind` | `kind = ""` | `MRUV1` |
    | `missing_commands` | sin la línea `commands` | `MRUV1` |
    | `empty_commands` | `commands = []` | `MRUV1` |
    | `invalid_item` | `commands = ["restart", "<toggle:a>x"]` | `<toggle:a>x` |
    | `reserved_literal` | `commands = ["robot"]` | `robot` |
    | `reserved_toggle` | `commands = ["<toggle:robot\|stop>play"]` | `robot` |
    | `duplicate` | `commands = ["restart", "restart"]` | `restart` |
    | `bad_code` | la tabla se llama `[robots."MRUV 1"]` | `MRUV 1` |
  - `test_missing_file`: `load_robot_catalog(tmp_path / "no.toml")` → `RobotCatalogError`.
  - `test_capabilities_for`: código conocido → su `KnownCapabilities`; `"MRUV2"` → `UnknownCapabilities()`.

- [ ] **Step 3: Correr y ver fallar.** `cd services/PiRobotDriver && uv run pytest tests/test_robot_catalog.py -q` → FAIL (módulo inexistente).

- [ ] **Step 4: Implementar `robot_catalog.py`** según Interfaces: `tomllib.load` en modo binario; tabla `robots` obligatoria y no vacía; código validado con `[A-Za-z0-9_-]+` (`fullmatch`). En `mruv_protocol.py`, `parse_commands` pasa a usar `parse_command_item` importado de `robot_catalog` (su comportamiento no cambia hasta Task 5).

- [ ] **Step 5: Correr.** `uv run pytest -q` → PASS (los tests viejos de `parse_commands` siguen pasando).

- [ ] **Step 6: Commit.**
  ```bash
  git add services/PiRobotDriver/agent/domain services/PiRobotDriver/robots.toml services/PiRobotDriver/tests/test_robot_catalog.py
  git commit -m "feat(PiRobotDriver): catálogo robots.toml de código de robot a capabilities"
  ```

---

### Task 4: Driver — identidad del robot (línea `robot=` y temporizador de la consulta)

**Files:**
- Create: `services/PiRobotDriver/agent/domain/robot_identity.py`
- Create: `services/PiRobotDriver/tests/test_robot_identity.py`

**Interfaces:**
- Produces (`agent/domain/robot_identity.py`, puro):
  ```python
  ROBOT_PREFIX = "robot="
  QUERY_LINE = "robot"

  def parse_robot_line(line: str) -> str | None   # "robot=MRUV1" → "MRUV1"; "robot=" → ""; cualquier otra línea → None

  class RobotCodeQuery:
      FIRST_DELAY_S = 3.0
      RETRY_S = 5.0
      def __init__(self, opened_at: float) -> None
      def due(self, now: float) -> bool   # True si hay que enviar la consulta ahora; la siguiente queda en now + RETRY_S
      def resolve(self) -> None           # llegó un robot= (conocido o no): due() ya no devuelve True
  ```
  El código no se valida acá: uno con caracteres inválidos o vacío simplemente no está en el catálogo, que valida sus claves.

- [ ] **Step 1: Tests** en `test_robot_identity.py`:
  - `test_parse_robot_line`: `"robot=MRUV1"` → `"MRUV1"`; `"robot="` → `""`; `"robot"`, `"ack=robot"`, `"pwm=12"`, `"robots=X"` → `None`.
  - `test_first_query_after_3s`: con `RobotCodeQuery(opened_at=100.0)`: `due(102.9)` False, `due(103.0)` True, `due(103.1)` False.
  - `test_retries_every_5s_from_the_last_query`: tras `due(103.0)`: `due(107.9)` False, `due(108.0)` True; un tick tardío `due(120.0)` True, `due(120.1)` False, `due(125.0)` True.
  - `test_resolve_stops_queries`: `resolve()` antes de los 3 s → `due(103.0)` y `due(1000.0)` False; `resolve()` después de una consulta → no hay más.

- [ ] **Step 2: Correr y ver fallar.** `uv run pytest tests/test_robot_identity.py -q` → FAIL.

- [ ] **Step 3: Implementar** según Interfaces.

- [ ] **Step 4: Correr.** `uv run pytest -q` → PASS.

- [ ] **Step 5: Commit.**
  ```bash
  git add services/PiRobotDriver/agent/domain/robot_identity.py services/PiRobotDriver/tests/test_robot_identity.py
  git commit -m "feat(PiRobotDriver): lectura de robot= y temporizador de la consulta del código"
  ```

---

### Task 5: Driver — `SerialScraper` usa el código de robot; se retira `commands=`

**Files:**
- Modify: `services/PiRobotDriver/agent/serial_scraper/scraper.py` (docstring, `__init__`, `command_callback`, `read_serial`)
- Modify: `services/PiRobotDriver/agent/__main__.py` (carga del catálogo)
- Modify: `services/PiRobotDriver/agent/domain/mruv_protocol.py` (borrar `COMMANDS_PREFIX`, `DEFAULT_COMMANDS`, `parse_commands`; docstring)
- Modify: `services/PiRobotDriver/tests/test_mruv_protocol.py` (borrar los tests de `parse_commands`, `DEFAULT_COMMANDS` y el anuncio; `test_command_to_serial` arma sus capabilities con `parse_command_items`)
- Create: `services/PiRobotDriver/tests/conftest.py` (stubs de rclpy y std_msgs)
- Create: `services/PiRobotDriver/tests/test_scraper.py`
- Modify: `services/PiRobotDriver/Dockerfile` (runtime: `COPY services/PiRobotDriver/robots.toml ./services/PiRobotDriver/robots.toml`, junto a `inorbit_configs`)
- Modify: `services/PiRobotDriver/.env.example` (`ROBOTS_FILE=robots.toml`, comentado como opcional)
- Modify (docs): `services/PiRobotDriver/agent/serial_scraper/README.md`, `packages/contract/README.md` y `README.es.md` ("Flujo de capabilities"), docstring de `packages/contract/src/contract/commands.py`

**Interfaces:**
- Consumes: `RobotCatalog`, `load_robot_catalog`, `RobotCatalogError`, `capabilities_for`, `parse_command_items` (Task 3); `parse_robot_line`, `QUERY_LINE`, `RobotCodeQuery` (Task 4).
- Produces:
  ```python
  class SerialScraper(Node):
      def __init__(self, *, serial_port: str, baud_rate: int, publisher_info: TopicInfo,
                   subscription_info: TopicInfo, catalog: RobotCatalog,
                   data_format: DataFormat = "json",
                   clock: Callable[[], float] = time.monotonic) -> None
  ```
  Comportamiento (sección 3 del spec de código de robot): al construirse publica `UnknownCapabilities` y crea `RobotCodeQuery(opened_at=clock())`. En cada tick de `read_serial` (el timer de 0.1 s que ya existe), **antes** de mirar si hay datos, si `due(clock())` escribe `QUERY_LINE + "\n"`. Una línea con `parse_robot_line(...) is not None` se procesa antes que `error=` y la telemetría: `capabilities_for` → si es conocida, `self._capabilities` = esas y se publican; si no, warning con el código, `self._capabilities = None` y se publica `UnknownCapabilities`; en los dos casos, `resolve()`. Un `robot=` posterior repite el proceso. `__main__`: `ROBOTS_FILE = os.getenv("ROBOTS_FILE", "robots.toml")`; con `robot_type == "serial"` carga el catálogo **antes** de `rclpy.init`, y un `RobotCatalogError` termina con `SystemExit` y un mensaje que lo incluye.
- Stubs (`tests/conftest.py`, mismo patrón que `services/PiSystemAgent/controller/tests/conftest.py`: solo se instalan si `import rclpy` falla): `rclpy.node.Node` con `__init__(self, name)`, `create_publisher(...)` que devuelve un publicador falso que guarda en `.messages: list[str]` el `msg.data` de cada `publish`, `create_subscription(...)`, `create_timer(...)`, `get_logger()` (un `logging.Logger`) y `destroy_node()`; `rclpy.publisher.Publisher`, `rclpy.subscription.Subscription`, `rclpy.timer.Timer`; `std_msgs.msg.String` con atributo `data`. `test_scraper.py` reemplaza `scraper.serial.Serial` con un serial falso (`in_waiting`, `readline()`, `write(bytes)` que guarda lo escrito, `close()`) vía `monkeypatch`, y se saltea (`pytest.mark.skipif`) si hay rclpy real.

- [ ] **Step 1: Tests** en `test_scraper.py`, con un catálogo de prueba `{"MRUV1": ..., "MRUV2": ...}` y un reloj falso mutable:
  - `test_publishes_unknown_capabilities_at_startup`: el primer mensaje publicado decodifica a `UnknownCapabilities()`.
  - `test_known_code_publishes_its_capabilities`: el serial entrega `"robot=MRUV1\n"`, `read_serial()` → el último mensaje es `encode_driver_message(catalog["MRUV1"])`; un `CapabilitiesRequest` en `command_callback` responde lo mismo.
  - `test_unknown_code_publishes_unknown_and_stops_querying`: `"robot=ZZZ9\n"` → se publica `UnknownCapabilities()`; con el reloj en 100 s, `read_serial()` no escribe nada.
  - `test_queries_code_after_3s_and_retries_every_5s`: reloj en 0 al construir; 2.9 → no escribe; 3.0 → escribe `b"robot\n"`; 7.9 → nada; 8.0 → `b"robot\n"`; luego llega `"robot=MRUV1\n"` y en 20.0 no escribe.
  - `test_ack_robot_is_ignored`: `"ack=robot\n"` → no se publica nada.
  - `test_new_code_replaces_capabilities`: `"robot=MRUV1\n"` y después `"robot=MRUV2\n"` → el último mensaje son las capabilities de `MRUV2`.
  - `test_commands_dropped_until_code_known`: `RobotCommand(name="start")` antes del código no escribe; después de `"robot=MRUV1\n"` escribe `b"start\n"`.

- [ ] **Step 2: Correr y ver fallar.** `uv run pytest tests/test_scraper.py -q` → FAIL (`catalog` no es parámetro, se publican capabilities por defecto).

- [ ] **Step 3: Implementar** `SerialScraper`, `__main__`, la limpieza de `mruv_protocol.py` y de sus tests, Dockerfile, `.env.example` y docs, según Interfaces. En las docs: el driver recibe `robot=<código>` (o lo consulta) y publica las capabilities que `robots.toml` define para ese código; desaparecen `commands=` y `DEFAULT_COMMANDS`.

- [ ] **Step 4: Correr.** `uv run pytest -q` → PASS. Desde la raíz de `labs-remoto`: `grep -rn "commands=\|DEFAULT_COMMANDS\|parse_commands\b\|COMMANDS_PREFIX" services/ packages/ --include=*.py --include=*.md` → sin resultados. `make -C ../../packages/contract test` → PASS.

- [ ] **Step 5: (si hay docker o podman)** `docker build -f services/PiRobotDriver/Dockerfile -t driver-check .` desde la raíz de `labs-remoto` → la imagen se construye y `docker run --rm --entrypoint ls driver-check /app/services/PiRobotDriver/robots.toml` lo lista. Si no hay motor de contenedores, anotarlo en el reporte. El driver no está en `quadlets/`, así que no hay quadlet que sincronizar.

- [ ] **Step 6: Commit.**
  ```bash
  git add services/PiRobotDriver packages/contract
  git commit -m "feat(PiRobotDriver): capabilities por código de robot y consulta al firmware"
  ```

---

### Task 6: Firmware — código de robot `MRUV1`, consulta `robot` y manual de uso

**Files:**
- Modify: `../lab2/Arduino/rozamiento/src/main.cpp` (cabecera, `enum Command`, `parseCommand`, `commandName`, `setup`, `loop`, `delayWithLaserCheck`)
- Create: `../lab2/Arduino/rozamiento/COMANDOS.md`
- Test (sin commit): `tmp/firmware-harness/harness.cpp`

**Interfaces:**
- Consumes: `WaitResult delayWithLaserCheck(int ms)` (Task 2).
- Produces (en `main.cpp`):
  ```cpp
  #define ROBOT_CODE "MRUV1"   // cambiarlo si cambia el conjunto de comandos (ver COMANDOS.md)
  void sendRobotCode();        // Serial.println(F("robot=" ROBOT_CODE))
  // enum Command suma CMD_ROBOT; parseCommand reconoce "robot"; commandName(CMD_ROBOT) = "robot"
  ```
  `setup()` llama a `sendRobotCode()` después de las dos líneas de banner, y se borra el bloque `commands=` con su comentario. `loop()`: `CMD_ROBOT` → `sendAck` y `sendRobotCode()`. `delayWithLaserCheck()`: `CMD_ROBOT` → `sendAck` y `sendRobotCode()`, y el barrido sigue (sin `error=robot:barrido en curso`).

- [ ] **Step 1: Escenarios en `harness.cpp`:**
  - **"anuncio al arrancar"**: en `main()`, antes del `Serial.out.clear()` que sigue a `setup()`, la salida es exactamente `"MRUV motor controller ready\nSend value [0-10] + newline\nrobot=MRUV1\n"`.
  - **"consulta robot"**: `feed("robot\n")` → `"ack=robot\nrobot=MRUV1\n"`.
  - **"robot durante el barrido"**: `g_ir=LOW`; `g_onDelay` inyecta `"robot\n"` en el paso 1 y `"stop\n"` en el paso 200; `feed("start\n")`, `loop()`. La salida contiene `"ack=robot\nrobot=MRUV1\n"`, después de eso aparece al menos una línea `pwm=` (el barrido siguió) y termina en `"ack=stop\nmotor_stopped\nsweep_aborted\n"`; no contiene `"error=robot"`.

- [ ] **Step 2: Correr el arnés y ver fallar** → fallan los tres escenarios nuevos (`commands=` en el arranque, `error=robot:comando desconocido`).

- [ ] **Step 3: Implementar** según Interfaces. Cabecera: anuncio `robot=<código>` al arrancar, comando `robot` (respuesta `ack=robot` + `robot=<código>`, aceptado también durante el barrido), regla de versión del código y referencia a `COMANDOS.md`.

- [ ] **Step 4: Escribir `COMANDOS.md`** en español con: para qué sirve (manual de uso para el equipo; lo que manda es `services/PiRobotDriver/robots.toml` en `labs-remoto`); la regla de versión (si cambia el conjunto de comandos, código nuevo, sección nueva acá y entrada nueva en `robots.toml`); la sección `MRUV1` con la tabla de la sección 4 del spec de código de robot; y una sección aparte "Consulta interna" para `robot`, aclarando que la usa el driver y no aparece en la UI.

- [ ] **Step 5: Correr el arnés** → `0 fallos`. `grep -n "commands=" ../lab2/Arduino/rozamiento/src/main.cpp` → sin resultados.

- [ ] **Step 6: Commit en `lab2`** (identidad de Global Constraints):
  `git add Arduino/rozamiento/src/main.cpp Arduino/rozamiento/COMANDOS.md` y commit `"rozamiento: código de robot MRUV1, consulta robot y manual de comandos"`.

---

## Verificación final

- `make -C packages/contract test`, `cd services/PiRobotDriver && uv run pytest -q`, `cd services/WebClient && npm test && npx vue-tsc -b`, y el arnés del firmware: todo pasa.
- Actualizar `tmp/handoff.md` (estado, commits nuevos, que el firmware nuevo exige el driver nuevo) y la memoria `firmware-rozamiento-review-findings` (findings 4, 6 y 7 implementados, sin probar en hardware).
- **Con el robot real (lo hace el usuario al desplegar):** `pio run -t upload` desde `lab2/Arduino/rozamiento`; desplegar el driver. Comprobar en la UI: los comandos de `MRUV1` aparecen; reiniciar solo el driver y ver que los recupera por la consulta; mover el bloque con `motor_speed` y durante el barrido y ver `detenidoPorSensor` con `pwm_disparo`; `stop`, fin de barrido y `restart` dejan `pwm` en 0.
