# Diseño: paradas y valores de la telemetría MRUV

- **Fecha**: 2026-11-26
- **Repos y servicios**: `lab2/Arduino/rozamiento/` (firmware, otro repo), `services/PiRobotDriver/`,
  `packages/contract/`, `services/WebClient/` (solo tipos regenerados)
- **Estado**: aprobado en conversación, pendiente de plan de implementación. No se implementa todavía.

Las decisiones marcadas *(propuesta de Claude)* las propuso Claude y el usuario las aceptó
explícitamente en la conversación. El resto las tomó el usuario.

## Problema

La UI muestra valores que no reflejan lo que pasa con el robot. Los findings del review del
firmware (`firmware-rozamiento-review-findings`) con la prioridad que fijó el usuario son:

1. **Finding 4 (prioritario): las paradas por sensor no avisan.** Cuando el sensor detiene el
   motor fuera del barrido (`laserLogic` en `loop()`), el firmware no envía nada y la UI sigue
   mostrando el motor en marcha. Dentro del barrido, la parada por sensor y un `stop` manual
   terminan los dos en `barridoAbortado`, así que no se distingue cuándo el bloque se movió, que
   es la medición del experimento.
2. **Finding 7 (prioritario), en su parte de reporte: `restart` deja valores congelados.** El
   driver pasa el modo a `reinicio`, pero `pwm` y `tension_g` conservan el último valor aunque el
   motor quedó parado. Lo mismo ocurre con `stop`, `sweep_end` y `sweep_aborted`: el driver
   arrastra el valor anterior (`next_telemetry` en `agent/domain/mruv_protocol.py`).
3. **Finding 6: la tensión se calcula con fórmulas distintas y arbitrarias.** Con `motor_speed` se
   usa `map(pwm, 80, 255, 50, 250)`, que da valores negativos por debajo de PWM 80; en el barrido,
   `map(pwm, 70, 255, 50, 250)` con 0 por debajo de 70. El usuario confirmó que esos números son
   arbitrarios, y que la tensión no debería calcularla el firmware sino la Raspi o la API.
4. **Valores que la UI no muestra:** el valor que aplicó `motor_speed` ya recortado (`in=` en la
   línea `t=... in=7.50 pwm=208`). El driver lo descarta hoy.

## Objetivo

Que la UI refleje el estado real del motor: cuándo y por qué se detuvo, a qué PWM se detuvo por el
sensor y qué velocidad aplicó `motor_speed`. Que el firmware deje de calcular la tensión.

## Fuera de alcance

- **El proceso físico del `restart`:** cuánto retrocede el motor, a qué PWM, cuánto tiempo y si
  revisa el sensor mientras retrocede. Sirve para destensar el hilo y reposicionar el bloque; se
  ajustará más adelante.
- **Calcular la tensión en otro lugar.** Queda como TODO (ver sección 3).
- **Una presentación propia en la UI.** El WebClient sigue mostrando la telemetría como pares
  campo-valor (`KeyValueMap`); por ahora alcanza con `modo: detenidoPorSensor` y
  `pwm_disparo: 143`.
- **El campo `t=`** (milisegundos desde que arrancó el Arduino): no se muestra.
- **Mostrar el retroceso del `restart` mientras ocurre:** alcanza con el estado final.
- **Finding 2 (failsafe):** diferido por el usuario.
- **El resultado de los comandos (ack) en la UI:** es otro trabajo, descrito en
  `tmp/handoff.md`.

## Qué sería un fracaso aunque funcione

- Que la parada por sensor inunde el serial: el sensor queda activado mientras el bloque esté
  fuera de lugar, y `laserLogic` se ejecuta en cada vuelta del `loop`.
- Que el motivo de la parada se pierda porque otra línea lo pisa (por ejemplo, un `sweep_aborted`
  después del aviso del sensor).
- Que la UI muestre como actual un PWM que ya no aplica.

## Decisiones

### 1. Firmware (`lab2/Arduino/rozamiento/src/main.cpp`)

**Aviso de parada por sensor** *(propuesta de Claude)*

- El firmware guarda el PWM actual del motor en una variable (por ejemplo `currentPwm`), que
  actualizan `setMotorSpeed()` y `stopMotor()`. Hoy no existe.
- Cuando el sensor se activa y el motor estaba girando (`currentPwm > 0`), el firmware guarda el
  PWM, frena el motor y envía **una sola vez**:

  ```
  sensor_stop pwm=143
  ```

  Si el motor ya estaba parado, no envía nada. Así el aviso sale solo en la transición y no en
  cada vuelta del `loop` mientras el sensor sigue activado. El PWM se guarda antes de frenar
  porque después ya es 0.
- Vale igual en los tres lugares donde se revisa el sensor: `laserLogic()` en `loop()`,
  `delayWithLaserCheck()` y el chequeo al principio de cada vuelta de la rampa en `runSweep()`.
- **Durante el barrido**, la parada por sensor envía solo `sensor_stop pwm=...`, **sin** el
  `sweep_aborted` posterior, para que no pise el motivo. `sweep_aborted` queda reservado para el
  `stop` manual.
- **Caso borde:** si el sensor está activado cuando el motor no está girando, por ejemplo porque el
  bloque ya estaba fuera de lugar al iniciar el barrido, el barrido sigue terminando en
  `sweep_aborted`, sin `sensor_stop`.
- Un `motor_speed` con el sensor ya activado arranca el motor y, en la vuelta siguiente del
  `loop`, el sensor lo frena: sale la línea `t=... in=... pwm=...` seguida de `sensor_stop pwm=...`.
  Es correcto: el usuario ve que el sensor lo detuvo.

**Se quita la tensión** *(decisión del usuario)*

- Se eliminan las dos fórmulas y la parte ` tension en gramos=...` de todas las líneas: la
  telemetría de `motor_speed` queda como `t=... in=7.50 pwm=208` y la del barrido como `pwm=120`.
  Con esto el finding 6 desaparece en vez de corregirse.

**`restart`:** sin cambios en el firmware. Ya envía `experiment_restart` después de frenar; el
driver es quien deja el PWM en 0 (sección 2).

**Cabecera:** se actualiza la descripción del protocolo con `sensor_stop`, la telemetría sin
tensión y que la parada por sensor del barrido no envía `sweep_aborted`.

### 2. Driver (`services/PiRobotDriver`, `agent/domain/mruv_protocol.py`)

Reglas de `next_telemetry` *(propuesta de Claude)*:

| Línea del firmware | `modo` | `pwm` | `velocidad` | `pwm_disparo` |
|---|---|---|---|---|
| `MRUV motor controller ready` | `listo` | 0 | vacío | vacío |
| `t=... in=X pwm=P` | `enOperacion` | P | X | vacío |
| `sweep_start` | `barridoEnCurso` | 0 | vacío | vacío |
| `pwm=P` (barrido) | `barridoEnCurso` | P | vacío | se conserva (vacío) |
| `sensor_stop pwm=P` | `detenidoPorSensor` | 0 | vacío | P |
| `sweep_end` | `barridoCompletado` | 0 | vacío | se conserva |
| `sweep_aborted` | `barridoAbortado` | 0 | vacío | se conserva |
| `motor_stopped` | `motorDetenido` | 0 | vacío | se conserva |
| `experiment_restart` | `reinicio` | 0 | vacío | vacío |

- `pwm_disparo` se vacía al iniciar otro movimiento (`sweep_start`, una línea `t=`) o con
  `restart`. Un `stop` después de una parada por sensor no lo vacía, porque no es un movimiento.
- `sensor_stop` se reconoce **antes** que la regla genérica de `pwm=`, que hoy pasaría el modo a
  `barridoEnCurso`.
- La línea de log de `SerialScraper.read_serial` que hoy imprime la tensión pasa a imprimir los
  campos nuevos.
- **Formato `keyvalue` (InOrbit):** los campos vacíos se omiten, para no imprimir `velocidad=None`.
  `inorbit_configs/` no usa ningún campo MRUV (solo `valor`).
- Se actualiza `agent/serial_scraper/README.md`, que muestra el formato `keyvalue` con
  `tension_g`, y el docstring de `wire.to_key_value`.

### 3. Contrato (`packages/contract/src/contract/telemetry.py`)

`MruvTelemetry` queda así *(nombres: propuesta de Claude)*:

| Campo | Tipo | Significado |
|---|---|---|
| `modo` | `Modo` | Suma el valor `DETENIDO_POR_SENSOR = "detenidoPorSensor"` |
| `pwm` | `int` 0-255 | PWM actual; 0 cuando el motor está parado |
| `velocidad` | `float \| None`, ≥ 0 | Valor que aplicó `motor_speed`, ya recortado a 0-10. Vacío fuera del modo manual |
| `pwm_disparo` | `int \| None`, 0-255 | PWM al que el sensor detuvo el motor |
| `tension_g` | — | **Se quita** |

- Se agrega un TODO en la definición de `MruvTelemetry`: la tensión debe calcularse a partir del
  PWM en la Raspi o en la API, nunca en el firmware, y falta definir cómo. Hoy no hay ninguna
  fórmula válida.
- Se actualiza el docstring de `MruvTelemetry`, que hoy dice que el firmware estima la tensión.
- Se regeneran los tipos del WebClient con `make -C packages/contract contract.ts`. No se edita
  `services/WebClient/src/contract/generated.ts` a mano. El WebClient no necesita otro cambio.

## Restricciones

- **Firmware y driver se despliegan juntos.** Con el firmware nuevo y el driver viejo, la línea
  `sensor_stop pwm=143` entraría en la regla de `pwm=` y la UI mostraría un barrido en curso a
  PWM 143. Con el firmware viejo y el driver nuevo, el driver seguiría recibiendo la tensión y la
  ignoraría, pero nunca vería un `sensor_stop`. El despliegue lo resuelve el usuario.
- **El agente (`PiSystemAgent`) y la API también se redespliegan**, porque cambia el contrato
  compartido. Los dos validan la telemetría contra `MruvTelemetry` y descartan lo que no cumple:
  con el contrato viejo exigen `tension_g`, así que toda la telemetría MRUV desaparecería de la UI.
  El WebClient conviene redesplegarlo con los tipos regenerados, aunque la UI muestra los campos
  tal como llegan. *(Agregado tras la revisión final de la implementación.)*
- Este trabajo es independiente del spec del código de robot
  (`2026-11-26-codigo-de-robot-design.md`). No cambia los comandos, así que no exige un código
  nuevo según la regla de versión de ese spec. Si se implementan los dos, conviene desplegarlos
  juntos.
- No hay toolchain de AVR en la máquina de desarrollo. El firmware se verifica en el host con el
  arnés de `labs-remoto/tmp/firmware-harness/` (ignorado por git) y después con `pio run` y el
  Arduino real.
- La documentación va en español.

## Verificación esperada

- **Firmware (arnés en el host):**
  - Ninguna línea contiene `tension en gramos`.
  - Con `motor_speed` y el sensor que se activa: una sola línea `sensor_stop pwm=P` con el PWM que
    tenía el motor, aunque el sensor siga activado durante muchas vueltas del `loop`.
  - En el barrido: con el sensor a mitad de la rampa, `sensor_stop pwm=P` sin `sweep_aborted`;
    con `stop` manual, `sweep_aborted` como hoy; con el sensor activado antes de arrancar,
    `sweep_aborted` sin `sensor_stop`.
  - `motor_speed` con el sensor ya activado: la línea `t=...` seguida de `sensor_stop`.
  - Se actualizan las salidas esperadas de `harness.cpp`, que hoy incluyen la tensión, y siguen
    pasando los demás escenarios.
- **Driver y contrato (pytest en el host):** cada fila de la tabla de la sección 2; `sensor_stop`
  no cae en la regla de `pwm=`; `keyvalue` omite los campos vacíos; el contrato rechaza
  `velocidad` negativa y `pwm_disparo` fuera de 0-255; se reemplazan los tests que usan
  `tension_g`.
- **WebClient:** `npm test` y el chequeo de tipos pasan con los tipos regenerados.
- **Con el robot real:** mover el bloque con `motor_speed` y durante el barrido, y ver en la UI
  `detenidoPorSensor` con `pwm_disparo`.

## Lo que queda al builder

- Cómo distinguir dentro de `runSweep()` si `delayWithLaserCheck()` cortó por el sensor o por
  `stop`, y cómo organizar el aviso para no repetirlo en tres lugares.
- El texto de los logs y la estructura de los tests.
