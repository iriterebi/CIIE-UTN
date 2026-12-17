import type { RobotMessage } from '../contract/generated'

/** Cuánto queda visible el aviso de un comando rechazado (si no se envía otro antes). */
export const COMMAND_ERROR_TIMEOUT_MS = 10_000

/** `<comando>: <motivo>`; sin nombre de comando (ej. `error=:linea vacia`), solo el motivo. */
export function rejectionText(command: string, reason: string): string {
  return command ? `${command}: ${reason}` : reason
}

/**
 * Texto del aviso para un mensaje del robot, o null si no es un rechazo de comando.
 *
 * Entran la notificación `command.rejected` (firmware o driver) y toda respuesta de error
 * JSON-RPC salvo la de `capabilities.get`, que la UI ya maneja reintentando.
 */
export function commandErrorFrom(msg: RobotMessage, capabilitiesRequestId: number | null): string | null {
  if ('method' in msg) {
    return msg.method === 'command.rejected' ? rejectionText(msg.params.command, msg.params.reason) : null
  }
  if ('error' in msg && msg.id !== capabilitiesRequestId) {
    return msg.error.message
  }
  return null
}

/** Aviso con vencimiento: `show` reemplaza el texto y reinicia el plazo; `clear` lo borra. */
export function createCommandErrorNotice(
  onChange: (text: string | null) => void,
  timeoutMs: number = COMMAND_ERROR_TIMEOUT_MS,
): { show(text: string): void; clear(): void } {
  let timer: ReturnType<typeof setTimeout> | null = null

  function stopTimer() {
    if (timer !== null) {
      clearTimeout(timer)
      timer = null
    }
  }

  return {
    show(text) {
      stopTimer()
      onChange(text)
      timer = setTimeout(() => {
        timer = null
        onChange(null)
      }, timeoutMs)
    },
    clear() {
      stopTimer()
      onChange(null)
    },
  }
}
