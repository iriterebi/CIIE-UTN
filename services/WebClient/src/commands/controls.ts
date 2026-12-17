import type { DeepReadonly } from 'vue'
import type { CommandDescriptor, KnownCapabilities } from '../contract/generated'

/** Tipos de valor que esta UI sabe validar (ver `TypedCommandDescriptor.accepts`). */
export type ValueType = 'uint' | 'float' | 'ufloat'
const VALUE_TYPES: readonly string[] = ['uint', 'float', 'ufloat'] satisfies ValueType[]

/** Control de UI derivado de un descriptor de comando del contrato. */
export type CommandControl =
  | { kind: 'button'; command: string }
  // `label` es el meta_name (ej. "play"): NO es un comando, nunca se envía.
  | { kind: 'toggle'; label: string; on: string; off: string }
  | { kind: 'value'; command: string; valueType: ValueType }

function toControl(d: CommandDescriptor): CommandControl | null {
  switch (d._type) {
    case 'literal':
      return { kind: 'button', command: d.command }
    case 'toggle':
      return { kind: 'toggle', label: d.meta_name, on: d.true.command, off: d.false.command }
    case 'typed-literal':
      // El firmware puede anunciar tipos que esta UI aún no conoce.
      return VALUE_TYPES.includes(d.type)
        ? { kind: 'value', command: d.command, valueType: d.type }
        : null
    default:
      return null
  }
}

/** Controles para las capabilities anunciadas; los descriptores desconocidos se omiten. */
export function toControls(caps: DeepReadonly<KnownCapabilities> | null): CommandControl[] {
  if (caps === null) return []
  return caps.commands.map(toControl).filter((c): c is CommandControl => c !== null)
}

const UINT_RE = /^\d+$/

/** Valor listo para `params.value`, o null si no cumple lo que valida el agente. */
export function parseValue(raw: string, valueType: ValueType): number | null {
  const text = raw.trim()
  if (text === '') return null
  if (valueType === 'uint') {
    if (!UINT_RE.test(text)) return null
    const value = Number(text)
    return Number.isSafeInteger(value) ? value : null
  }
  const value = Number(text)
  if (!Number.isFinite(value)) return null
  return valueType === 'ufloat' && value < 0 ? null : value
}
