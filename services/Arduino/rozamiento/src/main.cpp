#include <Arduino.h>

/**
 * mruv_motor_controller.ino
 *
 * Control de motor DC mediante H-bridge (L298N o compatible).
 * Recibe por Serial un valor de tensión/fuerza abstracta [0.0 – 10.0]
 * y lo convierte a PWM.
 *
 * Mejoras respecto a la versión original:
 * - Sin uso de String (evita fragmentación RAM)
 * - Lectura serial no bloqueante
 * - Deadzone compensation (PWM mínimo real)
 * - Código más robusto para experimentos largos
 * - Timeout serial configurable
 *
 * ── Serial protocol ────────────────────────────────────────────────────────
 * Baud rate : 9600
 * Format    : una línea ASCII por comando, terminada en '\n'
 * Comandos  : start | stop | restart | robot | <valor> (motor_speed, ej. "7.5")
 *             Manual de uso con la descripción de cada comando: ../COMANDOS.md
 *
 * Identificación: al arrancar el firmware envía "robot=<código>" (ROBOT_CODE). La
 * Raspi traduce ese código a los comandos aceptados con su robots.toml. Si cambia el
 * conjunto de comandos, cambia el código (MRUV1 → MRUV2) y se actualizan COMANDOS.md
 * y robots.toml. La consulta "robot" responde "ack=robot" y "robot=<código>"; se
 * acepta siempre, también durante el barrido (no toca el motor).
 *
 * Toda línea recibida obtiene una respuesta ANTES de ejecutar nada:
 *   ack=<comando>               comando válido; se ejecuta a continuación
 *                               (motor_speed: "ack=motor_speed:7.50", ya recortado)
 *   error=<comando>:<motivo>    no se ejecuta nada (<comando> es la línea cruda
 *                               si no se reconoció)
 * Durante el barrido sólo se aceptan stop y robot; el resto responde
 * "error=<comando>:barrido en curso".
 *
 * Telemetría (la tensión no la calcula el firmware):
 *   motor_speed: "t=<ms> in=<valor aplicado> pwm=<pwm>"
 *   start:       rampa lineal de PWM 0 a 255, de a 1 cada SWEEP_MS_PER_PWM (unos 64 s),
 *                con una línea "pwm=<pwm>" por cada cambio de PWM.
 *
 * Parada por sensor: si el sensor se activa con el motor girando, el firmware lo
 * frena y envía una sola vez "sensor_stop pwm=<pwm que tenía>". Vale también dentro
 * del barrido, que en ese caso termina sin "sweep_aborted". "sweep_aborted" queda
 * para el stop manual y para el bloque fuera de lugar al arrancar el barrido.
 *
 * ───────────────────────────────────────────────────────────────────────────
 */

#include <math.h>
#include <stdlib.h>

// ── Pines ──────────────────────────────────────────────────────────────────
static const uint8_t PIN_ENA = 10;  // PWM
static const uint8_t PIN_IN1 = 7;
static const uint8_t PIN_IN2 = 8;
static const uint8_t PIN_LASER = 2;
static const uint8_t PIN_IR= 6;
// ── Configuración ──────────────────────────────────────────────────────────
static const float INPUT_MIN = 0.0f;
static const float INPUT_MAX = 10.0f;

static const int PWM_MIN = 0;
static const int PWM_MAX = 255;

// PWM mínimo para que el motor realmente empiece a girar
static const int PWM_START = 70;

static const long BAUD_RATE = 9600;

// Código de robot: cambiarlo si cambia el conjunto de comandos (ver COMANDOS.md)
#define ROBOT_CODE "MRUV1"

// Barrido: rampa continua de PWM 0 a PWM_MAX
static const unsigned long SWEEP_MS_PER_PWM = 250;  // 4 PWM/s: 0 a 255 en unos 64 s
static const int SWEEP_POLL_MS = 20;
static const int SWEEP_HOLD_MS = 600;

// ── Buffer serial ──────────────────────────────────────────────────────────
static const uint8_t SERIAL_BUFFER_SIZE = 32;
char serialBuffer[SERIAL_BUFFER_SIZE];
uint8_t serialIndex = 0;
bool serialOverflow = false;   // la línea en curso no entró en el buffer
bool lastLineTooLong = false;  // la última línea entregada llegó truncada

// ── Comandos ───────────────────────────────────────────────────────────────
enum Command : uint8_t {
  CMD_INVALID,
  CMD_START,
  CMD_RESTART,
  CMD_STOP,
  CMD_MOTOR_SPEED,
  CMD_ROBOT,
};


// PWM aplicado al motor; lo actualizan setMotorSpeed() y stopMotor()
int currentPwm = 0;

// Resultado de revisar el sensor (ver checkSensor)
enum SensorCheck : uint8_t {
  SENSOR_CLEAR,          // sensor sin activar
  SENSOR_STOPPED_MOTOR,  // estaba activado con el motor girando: frenó y envió sensor_stop
  SENSOR_BLOCKED,        // activado con el motor ya parado: no envía nada
};

// Por qué terminó delayWithLaserCheck
enum WaitResult : uint8_t {
  WAIT_DONE,
  WAIT_SENSOR_STOPPED_MOTOR,
  WAIT_SENSOR_BLOCKED,
  WAIT_STOP_COMMAND,
};

// ── Prototipos ─────────────────────────────────────────────────────────────
bool readSerialLine(char* out);
Command parseCommand(const char* line, float* value);
const __FlashStringHelper* commandName(Command cmd);
void sendAck(Command cmd, float value);
void sendError(Command cmd, const __FlashStringHelper* reason);
void sendErrorRaw(const char* line, const __FlashStringHelper* reason);
void sendRobotCode();
float clampInput(float value);
int mapToPWM(float value);

void setMotorSpeed(int pwm, bool forward = true);
void stopMotor();
void laserLogic();
SensorCheck checkSensor();
WaitResult delayWithLaserCheck(int ms);
void reportSweepPoint(int pwm);
void endSweepEarly(bool sensorStoppedMotor);
void runSweep();
void experimentRestart();

// ───────────────────────────────────────────────────────────────────────────
void setup() {
  Serial.begin(BAUD_RATE);

  pinMode(PIN_ENA, OUTPUT);
  pinMode(PIN_IN1, OUTPUT);
  pinMode(PIN_IN2, OUTPUT);
  pinMode(PIN_LASER, OUTPUT);
  pinMode(PIN_IR, INPUT_PULLUP);

  stopMotor();

  Serial.println(F("MRUV motor controller ready"));
  Serial.println(F("Send value [0-10] + newline"));
  digitalWrite(PIN_LASER, HIGH);

  sendRobotCode();
}

// ───────────────────────────────────────────────────────────────────────────
void loop() {
  laserLogic();
  char line[SERIAL_BUFFER_SIZE];

  if (!readSerialLine(line)) {
    return;
  }

  float value = 0.0f;
  Command cmd = parseCommand(line, &value);
  if (cmd == CMD_INVALID) {
    return;  // parseCommand ya respondió error=
  }
  sendAck(cmd, value);

  if (cmd == CMD_START) {
    runSweep();
  } else if (cmd == CMD_RESTART) {
    experimentRestart();
  } else if (cmd == CMD_STOP) {
    stopMotor();
    Serial.println(F("motor_stopped"));
  } else if (cmd == CMD_ROBOT) {
    sendRobotCode();
  } else {
    int pwm = mapToPWM(value);
    setMotorSpeed(pwm, true);

    // ── Telemetría ────────────────────────────────────────────────────────
    Serial.print(F("t="));
    Serial.print(millis());
    Serial.print(F(" in="));
    Serial.print(value, 2);
    Serial.print(F(" pwm="));
    Serial.println(pwm);
  }
}

// ───────────────────────────────────────────────────────────────────────────
bool readSerialLine(char* out) {

  while (Serial.available()) {

    char c = Serial.read();

    // Ignorar carriage return
    if (c == '\r') {
      continue;
    }

    // Línea completa
    if (c == '\n') {

      serialBuffer[serialIndex] = '\0';

      strcpy(out, serialBuffer);

      serialIndex = 0;
      lastLineTooLong = serialOverflow;
      serialOverflow = false;

      return true;
    }

    // Guardar caracter si hay espacio; si no, marcar la línea como truncada
    if (serialIndex < SERIAL_BUFFER_SIZE - 1) {
      serialBuffer[serialIndex++] = c;
    } else {
      serialOverflow = true;
    }
  }

  return false;
}

// ───────────────────────────────────────────────────────────────────────────
// Valida la línea. Si es inválida responde error= y devuelve CMD_INVALID; si es
// válida no emite nada: el ack lo emite quien la ejecuta, justo antes de hacerlo.
Command parseCommand(const char* line, float* value) {

  if (lastLineTooLong) {
    sendErrorRaw(line, F("linea demasiado larga"));
    return CMD_INVALID;
  }

  if (line[0] == '\0') {
    sendErrorRaw(line, F("linea vacia"));
    return CMD_INVALID;
  }

  if (strcmp(line, "start") == 0) {
    return CMD_START;
  }
  if (strcmp(line, "restart") == 0) {
    return CMD_RESTART;
  }
  if (strcmp(line, "stop") == 0) {
    return CMD_STOP;
  }
  if (strcmp(line, "robot") == 0) {
    return CMD_ROBOT;
  }

  // motor_speed: la línea entera debe ser un número finito y >= 0
  char* end;
  double parsed = strtod(line, &end);

  if (end == line) {
    sendErrorRaw(line, F("comando desconocido"));
    return CMD_INVALID;
  }
  if (*end != '\0' || isnan(parsed) || isinf(parsed)) {
    sendError(CMD_MOTOR_SPEED, F("valor invalido"));
    return CMD_INVALID;
  }
  if (parsed < 0) {
    sendError(CMD_MOTOR_SPEED, F("valor negativo no admitido"));
    return CMD_INVALID;
  }

  *value = clampInput((float)parsed);
  return CMD_MOTOR_SPEED;
}

// ───────────────────────────────────────────────────────────────────────────
const __FlashStringHelper* commandName(Command cmd) {
  switch (cmd) {
    case CMD_START:       return F("start");
    case CMD_RESTART:     return F("restart");
    case CMD_STOP:        return F("stop");
    case CMD_MOTOR_SPEED: return F("motor_speed");
    case CMD_ROBOT:       return F("robot");
    default:              return F("");
  }
}

void sendAck(Command cmd, float value) {
  Serial.print(F("ack="));
  Serial.print(commandName(cmd));
  if (cmd == CMD_MOTOR_SPEED) {
    Serial.print(':');
    Serial.print(value, 2);
  }
  Serial.println();
}

void sendError(Command cmd, const __FlashStringHelper* reason) {
  Serial.print(F("error="));
  Serial.print(commandName(cmd));
  Serial.print(':');
  Serial.println(reason);
}

void sendErrorRaw(const char* line, const __FlashStringHelper* reason) {
  Serial.print(F("error="));
  Serial.print(line);
  Serial.print(':');
  Serial.println(reason);
}

void sendRobotCode() {
  Serial.println(F("robot=" ROBOT_CODE));
}

// ───────────────────────────────────────────────────────────────────────────
float clampInput(float value) {

  if (value < INPUT_MIN) {
    value = INPUT_MIN;
  }

  if (value > INPUT_MAX) {
    value = INPUT_MAX;
  }

  return value;
}

// ───────────────────────────────────────────────────────────────────────────
int mapToPWM(float value) {

  // Stop real
  if (value <= 0.0f) {
    return 0;
  }

  // Mapping con compensación de deadzone
  float normalized = value / INPUT_MAX;

  int pwm = PWM_START +
            (int)(normalized * (PWM_MAX - PWM_START));

  // Clamp seguridad
  if (pwm > PWM_MAX) {
    pwm = PWM_MAX;
  }

  return pwm;
}

// ───────────────────────────────────────────────────────────────────────────
void setMotorSpeed(int pwm, bool forward) {

  if (pwm <= 0) {
    stopMotor();
    return;
  }

  if (forward) {
    digitalWrite(PIN_IN1, HIGH) ;
    digitalWrite(PIN_IN2, LOW);
  } else {
    digitalWrite(PIN_IN1, LOW);
    digitalWrite(PIN_IN2, HIGH);
  }

  analogWrite(PIN_ENA, pwm);
  currentPwm = pwm;
}

// ───────────────────────────────────────────────────────────────────────────
void stopMotor() {

  analogWrite(PIN_ENA, 0);
  currentPwm = 0;

  // Freewheel/coast stop
  digitalWrite(PIN_IN1, LOW);
  digitalWrite(PIN_IN2, LOW);
}

void laserLogic() {
  if (checkSensor() != SENSOR_CLEAR) {
    digitalWrite(PIN_LASER, LOW);
  }
}

// Revisa el sensor. Si está activado frena el motor; si el motor estaba girando,
// avisa una sola vez con el PWM que tenía (después del freno currentPwm ya es 0,
// así que las vueltas siguientes con el sensor activado no repiten el aviso).
SensorCheck checkSensor() {
  if (digitalRead(PIN_IR) != HIGH) {
    return SENSOR_CLEAR;
  }
  int pwmAtTrigger = currentPwm;
  stopMotor();
  if (pwmAtTrigger <= 0) {
    return SENSOR_BLOCKED;
  }
  Serial.print(F("sensor_stop pwm="));
  Serial.println(pwmAtTrigger);
  return SENSOR_STOPPED_MOTOR;
}

// Espera ms milisegundos revisando el sensor y el serial cada 20 ms.
WaitResult delayWithLaserCheck(int ms) {
  for (int elapsed = 0; elapsed < ms; elapsed += 20) {
    switch (checkSensor()) {
      case SENSOR_STOPPED_MOTOR: return WAIT_SENSOR_STOPPED_MOTOR;
      case SENSOR_BLOCKED:       return WAIT_SENSOR_BLOCKED;
      case SENSOR_CLEAR:         break;
    }
    char line[SERIAL_BUFFER_SIZE];
    if (readSerialLine(line)) {
      float value = 0.0f;
      Command cmd = parseCommand(line, &value);
      if (cmd == CMD_STOP) {
        sendAck(cmd, value);
        stopMotor();
        Serial.println(F("motor_stopped"));
        return WAIT_STOP_COMMAND;
      }
      if (cmd == CMD_ROBOT) {
        // La consulta del código no toca el motor: se responde y el barrido sigue
        sendAck(cmd, value);
        sendRobotCode();
      } else if (cmd != CMD_INVALID) {
        // Durante el barrido el resto se rechaza (los inválidos ya respondieron error=)
        sendError(cmd, F("barrido en curso"));
      }
    }
    delay(20);
  }
  return WAIT_DONE;
}

void reportSweepPoint(int pwm) {
  Serial.print(F("pwm="));
  Serial.println(pwm);
}

// Fin del barrido por el sensor o por stop. Con el motor girando, checkSensor ya
// envió sensor_stop y ese es el motivo: no se agrega sweep_aborted.
void endSweepEarly(bool sensorStoppedMotor) {
  if (!sensorStoppedMotor) {
    Serial.println(F("sweep_aborted"));
  }
}

// Rampa lineal: el PWM sale del tiempo transcurrido, así la pendiente no depende
// de lo que tarde cada vuelta. Se emite telemetría sólo cuando el PWM cambia.
void runSweep() {
  Serial.println(F("sweep_start"));
  const unsigned long startedAt = millis();
  int lastPwm = -1;
  while (lastPwm < PWM_MAX) {
    SensorCheck sensor = checkSensor();
    if (sensor != SENSOR_CLEAR) {
      endSweepEarly(sensor == SENSOR_STOPPED_MOTOR);
      return;
    }
    unsigned long target = (millis() - startedAt) / SWEEP_MS_PER_PWM;
    int pwm = (target >= (unsigned long)PWM_MAX) ? PWM_MAX : (int)target;
    if (pwm != lastPwm) {
      setMotorSpeed(pwm, true);
      reportSweepPoint(pwm);
      lastPwm = pwm;
    }
    WaitResult wait = delayWithLaserCheck(SWEEP_POLL_MS);
    if (wait != WAIT_DONE) {
      endSweepEarly(wait == WAIT_SENSOR_STOPPED_MOTOR);
      return;
    }
  }
  WaitResult hold = delayWithLaserCheck(SWEEP_HOLD_MS);
  if (hold != WAIT_DONE) {
    endSweepEarly(hold == WAIT_SENSOR_STOPPED_MOTOR);
    return;
  }
  stopMotor();
  Serial.println(F("sweep_end"));
}

void experimentRestart()
{
  digitalWrite(PIN_LASER, LOW);
  setMotorSpeed(200, false);
  delay(200);
  stopMotor();
  Serial.println(F("experiment_restart"));
}
