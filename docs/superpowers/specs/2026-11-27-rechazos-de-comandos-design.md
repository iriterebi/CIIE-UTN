# Diseño: avisar en la UI los comandos rechazados

- **Fecha**: 2026-11-27
- **Servicios**: `services/PiRobotDriver/`, `packages/contract/`, `services/PiSystemAgent/`,
  `services/WebClient/`. La API no cambia de código, pero se redespliega con el contrato nuevo.
- **Estado**: aprobado en conversación, pendiente de plan de implementación.

Las decisiones marcadas *(propuesta de Claude)* las propuso Claude y el usuario las aceptó
explícitamente en la conversación. El resto las tomó el usuario.

## Problema

Cuando un comando se rechaza, la UI no lo muestra. En la prueba end-to-end del 2026-11-27 se
envió `motor_speed` durante un barrido: el firmware respondió `error=motor_speed:barrido en curso`,
pero el aviso se perdió en el driver (`SerialScraper.read_serial` solo lo registra en el log, con un
TODO). Además, desde que se quitó el panel "Respuestas" (`8b1755d`), la UI descarta también los
errores que sí le llegan: las respuestas de error JSON-RPC del agente y de la API
(`useRobotSocket.ts`, TODO en `onmessage`).

## Objetivo

Que quien usa la UI vea, justo debajo de los controles, por qué se rechazó un comando, sin
importar qué capa lo rechazó.

## Comportamiento

- **Un aviso justo debajo de los controles** (`CapabilityControls`), solo cuando un comando se
  rechaza. Los comandos aceptados no muestran nada.
- **Desaparece a los 10 s o al enviar el siguiente comando**, lo que ocurra primero.
- **Texto** *(propuesta de Claude)*: `<comando>: <motivo>`, por ejemplo
  `motor_speed: barrido en curso`. Si el rechazo no trae nombre de comando, solo el motivo. Los
  errores del agente ya incluyen el nombre del comando (`parámetros inválidos para motor_speed: …`)
  y se muestran tal cual.
- **Estilo:** el de PicoCSS por defecto, como el resto de la UI *(propuesta de Claude)*.
- Vale para los comandos enviados desde los controles y desde el campo de texto libre.

## Qué rechazos entran

| Origen | Cuándo | Cómo llega hoy |
|---|---|---|
| Firmware | `error=<comando>:<motivo>` (ej. `barrido en curso`, `valor invalido`) | Muere en el driver (solo log) |
| Driver | Un comando que el firmware no anunció (`command_to_serial` devuelve `None`) | Se descarta en silencio (solo log) |
| Agente | Respuesta de error JSON-RPC al comando (`comando desconocido`, `parámetros inválidos`, `el robot todavía no anunció sus comandos`) | Llega a la UI y se descarta |
| API | Respuesta de error JSON-RPC mientras el robot reconecta (`robot no disponible`) | Llega a la UI y se descarta |

Los errores de `capabilities.get` no entran: la UI ya los maneja reintentando, y no son
comandos que el usuario envió.

## Cómo viaja *(propuesta de Claude)*

**Firmware y driver → un mensaje nuevo del contrato.**

- `packages/contract`: un `DriverMessage` nuevo, por ejemplo
  `CommandRejected(command: str, reason: str, message: Literal["command_rejected"])`, y una
  notificación nueva en `RobotMessage`, por ejemplo `command.rejected` con params
  `{command, reason}` (exportada a TS). `command` es texto y puede venir vacío (`""`), no
  `None` *(decisión de Claude tras la revisión)*. Es una notificación JSON-RPC: sin `id`, con
  `method`, como `status.update`. La API la deja pasar sin código nuevo porque
  `validate_robot_message` valida contra la unión `RobotMessage` del contrato
  (`adapter(RobotMessage)` en `services/Api/src/robot/adapters/robot_message.py`).
- Driver (`read_serial`): una línea `error=` se parsea separando por el **último** `:`, porque la
  línea cruda puede contener `:` (formato en la cabecera de `main.cpp`). `<comando>` puede venir
  vacío (`error=:linea vacia`) o ser texto arbitrario (`error=jump:comando desconocido`). Se publica
  `CommandRejected`. El parseo vive en `agent/domain/` (puro, testeable en el host). Resuelve el TODO
  de `read_serial`.
- Driver (`command_callback`): si `command_to_serial` devuelve `None`, además del log publica
  `CommandRejected(command=<nombre>, reason="el firmware no anunció este comando")`.
- Agente (`Ros2Controller._on_data`): un `case` propio **antes** del `case _`, que hoy trata como
  telemetría todo lo que no sea capabilities. Lo encola como un `RobotResponse` nuevo, y
  `to_jsonrpc` lo traduce a la notificación `command.rejected`.

**Agente y API → ya viajan.** Las respuestas de error JSON-RPC llegan a la UI con el `id` del
comando. La UI solo tiene que dejar de descartarlas.

**UI.**

- `useRobotSocket` expone el aviso actual. Lo fija ante **cualquier respuesta de error JSON-RPC
  salvo la de `capabilities.get`** (`id` distinto de `capabilitiesRequestId`), o ante una
  notificación `command.rejected`. No lleva un registro de los `id` enviados: así una respuesta
  de error que llega tras una reconexión, o el "robot no disponible" de la API, también se
  muestra *(decisión de Claude tras la revisión)*.
- Un rechazo nuevo reemplaza al anterior y reinicia los 10 s. El aviso se limpia al enviar el
  siguiente comando, a los 10 s y al desconectarse *(decisión de Claude tras la revisión)*.
- La lógica del aviso (extraer el texto de un mensaje y el temporizador de 10 s) vive fuera del
  componente, en un módulo testeable con Vitest, como `src/commands/controls.ts`
  *(propuesta de Claude)*.
- El aviso se muestra en `RobotCommandPanel.vue`, justo debajo de `CapabilityControls`.
- Se quita el TODO de `useRobotSocket.ts` sobre mostrar el resultado de los comandos.

## Fuera de alcance

- **Los acks de éxito (`ack=`):** el driver los sigue ignorando y la UI no muestra confirmaciones.
- **Asociar los rechazos del firmware con su request por `id`:** el firmware no envía el id, y el
  nombre del comando en el aviso alcanza para saber a qué se refiere. Un rechazo que llega tarde
  puede aparecer después de que se envió otro comando; el nombre lo distingue.
- **Avisar si un comando nunca recibe respuesta** (timeout por Arduino colgado o serial caído).
- **Simular rechazos del firmware en el modo demo:** el mock no tiene barrido. Los errores del
  agente igual llegan al aviso, así que la función se puede ver sin hardware.
- **Ocultar los campos vacíos de la telemetría en la UI:** queda para después.

## Restricciones

- **Despliegue conjunto de driver, agente, API y WebClient**, porque cambia el contrato. Una API con
  el contrato viejo descarta la notificación `command.rejected` (`validate_robot_message` la rechaza
  con un warning), y un agente viejo trataría `CommandRejected` como telemetría inválida.
- No editar `services/WebClient/src/contract/generated.ts` a mano: `make -C packages/contract contract.ts`.
- La documentación va en español; los README en inglés y español.

## Verificación esperada

- **Driver:** parseo de `error=` con comando, sin comando, con `:` en la línea cruda; `read_serial`
  publica `CommandRejected` y sigue sin tratar `error=` como telemetría; el descarte de
  `command_callback` publica `CommandRejected`.
- **Contrato:** ida y vuelta de `CommandRejected` dentro de `DriverMessage` y de la notificación
  dentro de `RobotMessage`; tipos TS regenerados.
- **Agente:** `_on_data` con `CommandRejected` produce la notificación y no toca la telemetría;
  `to_jsonrpc` la traduce.
- **WebClient (Vitest):** el texto sale de una respuesta de error a un comando y de `command.rejected`
  (con y sin nombre de comando); una respuesta de error a `capabilities.get` no genera aviso; un
  rechazo nuevo reemplaza al anterior y reinicia los 10 s; el aviso se limpia a los 10 s y al
  enviar otro comando.
- **End-to-end con el Arduino:** `motor_speed` durante un barrido muestra
  `motor_speed: barrido en curso` debajo de los controles; `motor_speed -1` muestra
  `parámetros inválidos para motor_speed: …`.

## Lo que queda al builder

- Los nombres finales de `CommandRejected`, de su `RobotResponse` y de la notificación.
- Cómo se ve exactamente el aviso dentro del estilo de PicoCSS.
- La estructura de los tests.
