/* Generado desde packages/contract con 'make contract.ts'. NO EDITAR A MANO. */

/**
 * Estado del experimento MRUV (derivado de las líneas seriales del firmware).
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "Modo".
 */
export type Modo =
  | "listo"
  | "enOperacion"
  | "barridoEnCurso"
  | "barridoCompletado"
  | "barridoAbortado"
  | "reinicio"
  | "motorDetenido"
  | "detenidoPorSensor";
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "Servo".
 */
export type Servo = number;
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "Telemetry".
 */
export type Telemetry = MruvTelemetry | DummyTelemetry | ArmTelemetry;
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "CommandDescriptor".
 */
export type CommandDescriptor = LiteralCommandDescriptor | ToggleCommandDescriptor | TypedCommandDescriptor;
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "RobotCapabilities".
 */
export type RobotCapabilities = KnownCapabilities | UnknownCapabilities;
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "JsonValue".
 */
export type JsonValue = unknown;
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "CommandResult".
 */
export type CommandResult = DispatchResult | RobotCapabilities;
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "RobotMessage".
 */
export type RobotMessage =
  JsonRpcSuccess | JsonRpcFailure | StatusUpdate | CommandUpdate | CommandRejectedUpdate | RobotOutput;

export interface Contract {}
/**
 * Motor MRUV: PWM actual, velocidad aplicada con `motor_speed` y PWM de la última
 * parada por sensor.
 *
 * TODO: la tensión debe calcularse a partir del pwm en la Raspi o en la API, nunca en el
 * firmware. Falta definir cómo: hoy no hay ninguna fórmula válida.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "MruvTelemetry".
 */
export interface MruvTelemetry {
  modo: Modo;
  pwm: number;
  velocidad?: number | null;
  pwm_disparo?: number | null;
  kind: "mruv";
  message: "telemetry";
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "DummyTelemetry".
 */
export interface DummyTelemetry {
  valor: number;
  kind: "dummy";
  message: "telemetry";
}
/**
 * Brazo de 7 servos (lo emite el mock del agente).
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "ArmTelemetry".
 */
export interface ArmTelemetry {
  base: Servo;
  cuerpo: Servo;
  hombro: Servo;
  brazo: Servo;
  antebrazo_1: Servo;
  antebrazo_2: Servo;
  mano: Servo;
  kind: "arm";
  message: "telemetry";
}
/**
 * Comando sin parámetros. `accepts` exige además `params` vacío: es más estricto que
 * la spec, deliberadamente.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "LiteralCommandDescriptor".
 */
export interface LiteralCommandDescriptor {
  command: string;
  _type: "literal";
}
/**
 * Par de comandos (ej. start/stop). `meta_name` (ej. "play") NO es un comando.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "ToggleCommandDescriptor".
 */
export interface ToggleCommandDescriptor {
  meta_name: string;
  true: LiteralCommandDescriptor;
  false: LiteralCommandDescriptor;
  _type: "toggle";
}
/**
 * Comando con un valor: `RobotCommand(name=command, params={"value": v})`.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "TypedCommandDescriptor".
 */
export interface TypedCommandDescriptor {
  command: string;
  type: "uint" | "float" | "ufloat";
  _type: "typed-literal";
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "KnownCapabilities".
 */
export interface KnownCapabilities {
  kind: string;
  commands: CommandDescriptor[];
  status: "known";
  message: "capabilities";
}
/**
 * El driver todavía no recibió el anuncio del firmware.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "UnknownCapabilities".
 */
export interface UnknownCapabilities {
  status: "unknown";
  message: "capabilities";
}
/**
 * El robot rechazó un comando: lo respondió el firmware con `error=` o el driver no lo
 * pudo traducir. `command` puede venir vacío (ej. `error=:linea vacia`).
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "CommandRejected".
 */
export interface CommandRejected {
  command: string;
  reason: string;
  message: "command_rejected";
}
/**
 * Request con id obligatorio. Los campos extra (ej. `access_token`) se ignoran.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "JsonRpcRequest".
 */
export interface JsonRpcRequest {
  method: string;
  id: string | number;
  params?: {
    [k: string]: JsonValue;
  };
  jsonrpc: "2.0";
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "JsonRpcErrorBody".
 */
export interface JsonRpcErrorBody {
  code: number;
  message: string;
  data?: unknown;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "JsonRpcFailure".
 */
export interface JsonRpcFailure {
  error: JsonRpcErrorBody;
  id: string | number | null;
  jsonrpc: "2.0";
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "RobotStatus".
 */
export interface RobotStatus {
  status: "online" | "disconnected";
  mock: boolean;
  node: string | null;
  telemetry: Telemetry | null;
}
/**
 * El comando se validó y salió. NO afirma que el robot lo haya ejecutado.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "DispatchResult".
 */
export interface DispatchResult {
  method: string;
  response: string;
  commands_count: number | null;
  status: "ok";
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "JsonRpcSuccess".
 */
export interface JsonRpcSuccess {
  result: CommandResult;
  id: string | number;
  jsonrpc: "2.0";
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "StatusUpdate".
 */
export interface StatusUpdate {
  params: RobotStatus;
  method: "status.update";
  jsonrpc: "2.0";
}
/**
 * El agente recibió un anuncio de capabilities nuevo.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "CommandUpdate".
 */
export interface CommandUpdate {
  params: KnownCapabilities;
  method: "command.update";
  jsonrpc: "2.0";
}
/**
 * El robot rechazó un comando (firmware o driver). Sin `id`: el firmware no lo conoce.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "CommandRejectedUpdate".
 */
export interface CommandRejectedUpdate {
  params: CommandRejected;
  method: "command.rejected";
  jsonrpc: "2.0";
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "RobotOutputParams".
 */
export interface RobotOutputParams {
  data: string;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "RobotOutput".
 */
export interface RobotOutput {
  params: RobotOutputParams;
  method: "robot.output";
  jsonrpc: "2.0";
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "Ping".
 */
export interface Ping {
  type: "ping";
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "Pong".
 */
export interface Pong {
  type: "pong";
}
/**
 * Api → usuario. `message` se omite del wire cuando es None.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "RobotAvailability".
 */
export interface RobotAvailability {
  status: "robot_disconnected" | "robot_reconnected" | "robot_unavailable";
  message?: string | null;
}
/**
 * Api → usuario: payload/JSON inválido (y errores de auth, de forma intacta).
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "UserError".
 */
export interface UserError {
  message: string;
  status: "error";
}
