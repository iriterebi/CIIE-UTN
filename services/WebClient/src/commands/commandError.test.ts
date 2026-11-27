import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import type { RobotMessage } from '../contract/generated'
import { COMMAND_ERROR_TIMEOUT_MS, commandErrorFrom, createCommandErrorNotice, rejectionText } from './commandError'

const rejected = (command: string, reason: string): RobotMessage => ({
  jsonrpc: '2.0',
  method: 'command.rejected',
  params: { command, reason, message: 'command_rejected' },
})

const failure = (id: number | null, message: string): RobotMessage => ({
  jsonrpc: '2.0',
  id,
  error: { code: -32602, message },
})

describe('rejectionText', () => {
  test('comando y motivo', () => {
    expect(rejectionText('motor_speed', 'barrido en curso')).toBe('motor_speed: barrido en curso')
  })
  test('sin nombre de comando, solo el motivo', () => {
    expect(rejectionText('', 'linea vacia')).toBe('linea vacia')
  })
})

describe('commandErrorFrom', () => {
  const CAPABILITIES_ID = 1

  test('notificación command.rejected', () => {
    expect(commandErrorFrom(rejected('motor_speed', 'barrido en curso'), CAPABILITIES_ID)).toBe(
      'motor_speed: barrido en curso',
    )
  })

  test('respuesta de error a un comando: el mensaje tal cual', () => {
    const message = 'parámetros inválidos para motor_speed: {"value": -1}'
    expect(commandErrorFrom(failure(7, message), CAPABILITIES_ID)).toBe(message)
  })

  test('respuesta de error sin id (errores de la API)', () => {
    expect(commandErrorFrom(failure(null, 'robot no disponible'), CAPABILITIES_ID)).toBe('robot no disponible')
  })

  test('el error de capabilities.get no genera aviso', () => {
    expect(commandErrorFrom(failure(CAPABILITIES_ID, 'robot no disponible'), CAPABILITIES_ID)).toBeNull()
  })

  test('status.update y respuestas exitosas no generan aviso', () => {
    const status: RobotMessage = {
      jsonrpc: '2.0',
      method: 'status.update',
      params: { status: 'online', mock: false, node: null, telemetry: null },
    }
    const success: RobotMessage = {
      jsonrpc: '2.0',
      id: 2,
      result: { method: 'stop', response: 'mensaje enviado', commands_count: null, status: 'ok' },
    }
    expect(commandErrorFrom(status, CAPABILITIES_ID)).toBeNull()
    expect(commandErrorFrom(success, CAPABILITIES_ID)).toBeNull()
  })
})

describe('notice', () => {
  let values: (string | null)[]
  const last = () => values[values.length - 1]

  beforeEach(() => {
    vi.useFakeTimers()
    values = []
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  test('se muestra y se limpia a los 10 s', () => {
    const notice = createCommandErrorNotice((text) => values.push(text))
    notice.show('a')
    expect(last()).toBe('a')
    vi.advanceTimersByTime(COMMAND_ERROR_TIMEOUT_MS - 1)
    expect(last()).toBe('a')
    vi.advanceTimersByTime(1)
    expect(last()).toBeNull()
  })

  test('un rechazo nuevo reinicia los 10 s', () => {
    const notice = createCommandErrorNotice((text) => values.push(text))
    notice.show('a')
    vi.advanceTimersByTime(6000)
    notice.show('b')
    vi.advanceTimersByTime(6000)
    expect(last()).toBe('b')
    vi.advanceTimersByTime(4000)
    expect(last()).toBeNull()
  })

  test('clear limpia de inmediato y no deja un temporizador vivo', () => {
    const notice = createCommandErrorNotice((text) => values.push(text))
    notice.show('a')
    notice.clear()
    expect(last()).toBeNull()
    const calls = values.length
    vi.advanceTimersByTime(COMMAND_ERROR_TIMEOUT_MS)
    expect(values.length).toBe(calls)
  })
})
