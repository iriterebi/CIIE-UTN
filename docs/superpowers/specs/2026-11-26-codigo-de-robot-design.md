# Diseño: código de robot en lugar del anuncio de comandos

- **Fecha**: 2026-11-26
- **Repos y servicios**: `lab2/Arduino/rozamiento/` (firmware, otro repo), `services/PiRobotDriver/`
- **Estado**: aprobado en conversación, pendiente de plan de implementación. No se implementa todavía.

Las decisiones marcadas *(propuesta de Claude)* las propuso Claude y el usuario las aceptó
explícitamente en la conversación. El resto las tomó el usuario.

## Problema

Hoy el firmware describe sus propios comandos. Al arrancar, `setup()` envía por serial:

```
commands=restart,<toggle:start|stop>play,<type:ufloat>motor_speed
```

El driver (`SerialScraper`) parsea esa línea con un mini-lenguaje (`parse_commands` en
`agent/domain/mruv_protocol.py`) y la publica como `KnownCapabilities`. Hasta recibirla, publica
una lista por defecto escrita en el código (`DEFAULT_COMMANDS`).

El Arduino Uno tiene muy poca capacidad, y no vale la pena gastarla en describir comandos cuando
basta con un identificador. El ahorro concreto es chico: el anuncio está en flash (`F(...)`), así
que ocupa unos 66 bytes de 32 KB de flash y nada de RAM. Pero el cambio trae además otras
ventajas:

- La descripción de los comandos vive en un solo lugar, la Raspi.
- La Raspi puede describir más (rangos, unidades, etiquetas) sin costo para el Arduino.
- El firmware se simplifica: deja de contener el mini-lenguaje.

## Objetivo

El Arduino informa un **código de robot** y la Raspi lo traduce a los comandos soportados mediante
un map configurado en el driver. El código es opaco para la Raspi, aunque use siglas legibles.

El agente (`PiSystemAgent`), la API y la UI no cambian: siguen recibiendo las mismas
`KnownCapabilities` que hoy.

## Fuera de alcance

- **Elegir el parser de telemetría por código o por `kind`.** El driver sigue entendiendo solo la
  telemetría MRUV. Soportar otro tipo de robot es otro trabajo.
- **Cambios en el agente, la API, la UI o los tipos del contrato.**
- **Describir en el manual las respuestas `ack=`/`error=` o la telemetría.** Ya están en la
  cabecera de `main.cpp`.
- **Metadatos nuevos en el map (rangos, unidades, etiquetas).** El diseño lo habilita, pero no se
  hace ahora.
- **El despliegue.** Lo resuelve el usuario.

## Qué sería un fracaso aunque funcione

- Que la UI ofrezca comandos que el firmware no acepta, porque el map quedó desactualizado y nadie
  lo nota. La regla de versión del código existe para evitarlo.
- Que el driver arranque con un map mal escrito y exponga una lista incompleta sin avisar.
- Que la consulta del código interfiera con el experimento, por ejemplo abortando un barrido.

## Decisiones

### 1. Protocolo serial

**Anuncio al arrancar.** En `setup()`, el firmware envía `robot=<código>` en lugar de
`commands=...`. Las líneas de banner actuales (`MRUV motor controller ready`, etc.) no cambian.

**Formato del código** *(propuesta de Claude)*: opaco para la Raspi, sin espacios ni comas,
caracteres `[A-Za-z0-9_-]`, sensible a mayúsculas. Se usan siglas y un número de versión. El
código inicial del firmware de rozamiento es `MRUV1`.

**Regla de versión.** Si cambia el conjunto de comandos del firmware (uno nuevo, uno renombrado o
quitado, o un parámetro distinto), cambia el código: `MRUV1` pasa a `MRUV2`. Así, un firmware
nuevo con un map viejo da "código desconocido" y no comandos equivocados. La entrada vieja puede
quedar en el map para firmwares anteriores.

**Consulta del código** *(propuesta de Claude)*. El firmware suma un comando: la línea `robot`.
Lo responde respetando la regla actual de que toda línea recibe respuesta antes de ejecutarse:

```
robot            (Raspi → Arduino)
ack=robot        (Arduino → Raspi)
robot=MRUV1      (Arduino → Raspi)
```

- Se acepta **siempre, también durante el barrido**. No aborta el barrido ni responde
  `error=robot:barrido en curso`, porque no toca el motor y el driver podría reiniciarse a mitad
  de un barrido *(propuesta de Claude)*.
- Es interna: la usa el driver y no aparece entre los comandos que ve la UI. `robot` queda
  reservado: no puede ser un comando del map.

### 2. Firmware (`lab2/Arduino/rozamiento/src/main.cpp`)

- Quitar el bloque `commands=` de `setup()` y su comentario sobre el mini-lenguaje.
- Agregar el código como cadena en flash (`F(...)` o `PROGMEM`) y enviarlo en `setup()` como
  `robot=<código>`.
- Agregar el comando `robot` al `enum Command`, a `parseCommand` y a `commandName`, y responderlo
  tanto en `loop()` como dentro de `delayWithLaserCheck()`, que es donde se atienden las líneas
  durante el barrido.
- Actualizar la cabecera del archivo: el anuncio `robot=` al arrancar, el comando `robot` y una
  referencia al manual de uso.

### 3. Driver (`services/PiRobotDriver`)

**Archivo de configuración** *(formato y lugar: propuesta de Claude)*

- Se llama `services/PiRobotDriver/robots.toml`, está en el repo y lo editamos nosotros. La
  variable de entorno `ROBOTS_FILE` permite apuntar a otro archivo, siguiendo el patrón actual
  del driver (`SERIAL_PORT`, etc.). El valor por defecto es `robots.toml`, relativo al directorio
  del servicio, que es desde donde arranca `start.sh`.
- El `Dockerfile` lo copia a la imagen, igual que `inorbit_configs/`. Cambiarlo exige reconstruir
  la imagen y redesplegar el driver, salvo que se monte desde la Pi.
- Formato TOML: Python 3.14 lo lee con `tomllib`, sin dependencias nuevas, y admite comentarios.
  Se descartó YAML porque en el driver solo está disponible dentro del contenedor, a través de los
  paquetes de ROS, y no en los tests del host.
- Los comandos se escriben con el mismo mini-lenguaje de hoy, que ya se parsea y tiene tests.
  Cada entrada lleva su `kind`, que hoy está fijo como `"mruv"` en `scraper.py`:

```toml
# Código que anuncia el firmware (robot=<código>) → comandos que acepta.
# Manual de uso: lab2/Arduino/rozamiento/COMANDOS.md
[robots.MRUV1]
kind = "mruv"
commands = ["restart", "<toggle:start|stop>play", "<type:ufloat>motor_speed"]
```

**Validación al arrancar** *(propuesta de Claude)*. Si el archivo tiene un error, el driver no
arranca, con un mensaje que nombre el código y el ítem con problemas. Hoy un descriptor inválido
del anuncio se descarta con un warning; acá conviene fallar, porque el archivo lo mantenemos
nosotros. Son errores:

- un TOML mal formado, o un archivo inexistente;
- una entrada sin `kind` o con `kind` vacío;
- una entrada sin `commands` o con la lista vacía;
- un ítem que no es válido en el mini-lenguaje;
- un comando llamado `robot`, que está reservado;
- un código con caracteres fuera de `[A-Za-z0-9_-]`.

**Comportamiento**

- **Al arrancar** no hay código, así que el driver publica `UnknownCapabilities` y responde así
  cada `CapabilitiesRequest`. Desaparece `DEFAULT_COMMANDS`. Mientras no haya código, el agente
  rechaza los comandos ("el robot todavía no anunció sus comandos") y la UI muestra "Esperando
  comandos del robot…" y reintenta cada 2 s, como ya hace hoy. Publicar `UnknownCapabilities` al
  arrancar invalida en el agente las capabilities que hubiera cacheado de un driver anterior
  *(propuesta de Claude)*.
- **Consulta** *(propuesta de Claude)*: si a los 3 s de abrir el puerto el driver no tiene código,
  escribe `robot`, y repite cada 5 s mientras no lo tenga. Los 3 s cubren el reinicio del Uno al
  abrir el puerto: el bootloader tarda 1 o 2 s.
- **Al recibir `robot=<código>`**, sea el anuncio de arranque o la respuesta a la consulta:
  - si el código está en el map, publica `KnownCapabilities(kind, commands)` de esa entrada;
  - si no está, registra un warning con el código y publica `UnknownCapabilities`;
  - en los dos casos deja de consultar. Si más tarde llega otro `robot=`, por ejemplo porque el
    Arduino se reinició, se repite el proceso.
- **`ack=robot`** no se trata como telemetría. Hoy `next_telemetry` ya devuelve `None` para las
  líneas `ack=`.
- **Se retira el soporte de `commands=`**: el driver deja de reconocer esa línea.
- **Sin cambios:** la traducción de comandos a serial (`command_to_serial`), la telemetría y el
  modo `dummy`, que usa sus propias `DUMMY_CAPABILITIES`.

### 4. Manual de uso (`lab2/Arduino/rozamiento/COMANDOS.md`)

*(Nombre y lugar: propuesta de Claude.)*

- Está en español y es para el equipo: sirve para saber qué comandos acepta cada código. El map
  del driver es lo que manda; el manual es la referencia.
- Tiene una sección por código, hoy solo `MRUV1`, con una tabla de comando, parámetro y
  descripción:

| Comando | Parámetro | Descripción |
|---|---|---|
| `start` | — | Inicia el barrido: sube el PWM de 0 a 255 en unos 64 s |
| `stop` | — | Detiene el motor; si hay un barrido en curso, lo aborta |
| `restart` | — | Hace retroceder el motor un instante para reiniciar el experimento |
| `motor_speed` | número ≥ 0 | Fija la velocidad (0 a 10; los valores mayores se recortan a 10). Por serial se envía solo el valor, por ejemplo `7.5` |

- La consulta `robot` va aparte, marcada como interna *(propuesta de Claude)*.
- Al cambiar el conjunto de comandos se agrega una sección con el código nuevo y se actualiza el
  map de la Raspi.

### 5. Documentación a actualizar

Donde hoy se menciona `commands=` o `DEFAULT_COMMANDS`:

- `services/PiRobotDriver/agent/serial_scraper/README.md`
- `packages/contract/README.md` y `README.es.md` ("parsea el anuncio `commands=` del firmware")
- el docstring de `packages/contract/src/contract/commands.py`
- los docstrings de `agent/domain/mruv_protocol.py` y `agent/serial_scraper/scraper.py`
- la cabecera de `main.cpp` (sección 2)

## Restricciones

- **Firmware y driver se despliegan juntos.** Con el driver nuevo y el firmware anterior no se
  acepta ningún comando, porque nunca llega un código. Además, en firmwares anteriores al ack
  (`2bb1679`), una línea desconocida como `robot` se interpreta como `motor_speed 0` y detiene el
  motor, así que la consulta periódica lo pararía cada 5 s. Con `2bb1679` la consulta solo
  recibe `error=robot:comando desconocido`.
- No hay toolchain de AVR en la máquina de desarrollo. El firmware se verifica en el host con el
  arnés de `labs-remoto/tmp/firmware-harness/`, que está ignorado por git, y después con
  `pio run` y el Arduino real.
- La documentación va en español. En `labs-remoto` los README tienen versión en inglés y en
  español.

## Verificación esperada

- **Driver (pytest en el host):** carga del archivo válido; cada error de validación de la
  sección 3; `robot=` con código conocido y desconocido; consulta a los 3 s y repetición cada
  5 s mientras no haya código, y nada después; `ack=robot` ignorado; reemplazo de los tests de
  `DEFAULT_COMMANDS` y del anuncio `commands=`.
- **Firmware (arnés en el host):** `robot=MRUV1` al arrancar y sin `commands=`; `robot` responde
  `ack=robot` y `robot=MRUV1`; `robot` durante el barrido responde sin abortarlo; los escenarios
  actuales siguen pasando.
- **Con el robot real:** el driver obtiene el código tanto por el anuncio de arranque como por la
  consulta (por ejemplo, reiniciando el driver sin reiniciar el Arduino), y la UI muestra los
  comandos de `MRUV1`.

## Limitaciones conocidas

- Si con el driver en marcha el código pasa de conocido a desconocido (por ejemplo, se flashea un
  firmware con un código nuevo), el agente invalida sus capabilities pero no avisa a la UI, que
  sigue mostrando los controles anteriores. Sus comandos se rechazan con "el robot todavía no
  anunció sus comandos". Es el comportamiento actual ante `UnknownCapabilities` y no cambia acá.

## Lo que queda al builder

- Cómo organizar el código: dónde vive el cargador del archivo, si se separa del parser y cómo se
  integra el temporizador de la consulta en el nodo de rclpy.
- Qué hacer con comandos duplicados dentro de una entrada.
- El texto de los logs y la estructura de los tests.
