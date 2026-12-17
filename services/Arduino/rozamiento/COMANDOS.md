# Comandos del firmware de rozamiento

Manual de uso para el equipo: qué comandos acepta cada código de robot.

El firmware no describe sus comandos. Al arrancar se identifica con un código
(`robot=<código>`) y la Raspberry Pi lo traduce a los comandos aceptados con el archivo
[`services/PiRobotDriver/robots.toml`](../../PiRobotDriver/robots.toml). **Lo que manda es ese
archivo**; este manual es la referencia, y los dos tienen que coincidir.

## Regla de versión

Si cambia el conjunto de comandos del firmware (un comando nuevo, uno renombrado o
quitado, o un parámetro distinto), cambia el código: `MRUV1` pasa a `MRUV2`. Al hacerlo:

1. Cambiar `ROBOT_CODE` en `src/main.cpp`.
2. Agregar acá una sección con el código nuevo.
3. Agregar la entrada del código nuevo en `robots.toml`.

Así, un firmware nuevo con un `robots.toml` viejo da "código desconocido" en vez de
comandos equivocados. Las secciones de códigos anteriores pueden quedar para firmwares
viejos.

## `MRUV1`

| Comando | Parámetro | Descripción |
|---|---|---|
| `start` | — | Inicia el barrido: sube el PWM de 0 a 255 en unos 64 s |
| `stop` | — | Detiene el motor; si hay un barrido en curso, lo aborta |
| `restart` | — | Hace retroceder el motor un instante para destensar el hilo y reposicionar el bloque |
| `motor_speed` | número ≥ 0 | Fija la velocidad (0 a 10; los valores mayores se recortan a 10). Por serial se envía solo el valor, por ejemplo `7.5` |

En la UI, `start` y `stop` aparecen juntos como el par `play`.

## Consulta interna

| Comando | Respuesta | Uso |
|---|---|---|
| `robot` | `ack=robot` y `robot=<código>` | La usa el driver de la Raspberry Pi cuando no recibió el código al arrancar. No aparece en la UI y no se puede usar como nombre de otro comando |

Se responde siempre, también durante el barrido, porque no toca el motor.

Las respuestas a los comandos (`ack=`/`error=`) y las líneas de telemetría están
descritas en la cabecera de `src/main.cpp`.
