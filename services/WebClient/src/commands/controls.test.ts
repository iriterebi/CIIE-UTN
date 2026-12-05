import { describe, expect, test } from 'vitest'
import type { CommandDescriptor, KnownCapabilities } from '../contract/generated'
import { parseValue, toControls } from './controls'

// Anuncio tipo MRUV tal como llega por el WS (con motor_speed uint para cubrir ese caso;
// el firmware real lo anuncia como ufloat).
const MRUV: KnownCapabilities = {
  kind: 'mruv',
  status: 'known',
  message: 'capabilities',
  commands: [
    { command: 'restart', _type: 'literal' },
    {
      meta_name: 'play',
      true: { command: 'start', _type: 'literal' },
      false: { command: 'stop', _type: 'literal' },
      _type: 'toggle',
    },
    { command: 'motor_speed', type: 'uint', _type: 'typed-literal' },
  ],
}

describe('toControls', () => {
  test('sin capabilities no hay controles', () => {
    expect(toControls(null)).toEqual([])
  })

  test('traduce los tres tipos conocidos en orden', () => {
    expect(toControls(MRUV)).toEqual([
      { kind: 'button', command: 'restart' },
      { kind: 'toggle', label: 'play', on: 'start', off: 'stop' },
      { kind: 'value', command: 'motor_speed', valueType: 'uint' },
    ])
  })

  test('float se traduce a control de valor float', () => {
    const caps: KnownCapabilities = {
      ...MRUV,
      commands: [{ command: 'gain', type: 'float', _type: 'typed-literal' }],
    }
    expect(toControls(caps)).toEqual([{ kind: 'value', command: 'gain', valueType: 'float' }])
  })

  test('ufloat se traduce a control de valor ufloat', () => {
    const caps: KnownCapabilities = {
      ...MRUV,
      commands: [{ command: 'motor_speed', type: 'ufloat', _type: 'typed-literal' }],
    }
    expect(toControls(caps)).toEqual([{ kind: 'value', command: 'motor_speed', valueType: 'ufloat' }])
  })

  test('ignora descriptores desconocidos sin romper', () => {
    const unknown = { command: 'x', _type: 'macro' } as unknown as CommandDescriptor
    const badTyped = { command: 'y', type: 'int', _type: 'typed-literal' } as unknown as CommandDescriptor
    const caps: KnownCapabilities = { ...MRUV, commands: [unknown, badTyped, MRUV.commands[0]] }
    expect(toControls(caps)).toEqual([{ kind: 'button', command: 'restart' }])
  })
})

describe('parseValue', () => {
  test.each([
    ['0', 0],
    ['5', 5],
    [' 12 ', 12],
  ])('uint acepta %j', (raw, expected) => {
    expect(parseValue(raw, 'uint')).toBe(expected)
  })

  test.each(['', '   ', '-1', '1.5', 'abc', '1e3', '0x10', '9007199254740993'])('uint rechaza %j', (raw) => {
    expect(parseValue(raw, 'uint')).toBeNull()
  })

  test.each([
    ['1.5', 1.5],
    ['-2', -2],
    ['0', 0],
  ])('float acepta %j', (raw, expected) => {
    expect(parseValue(raw, 'float')).toBe(expected)
  })

  test.each(['', 'abc', 'Infinity', 'NaN'])('float rechaza %j', (raw) => {
    expect(parseValue(raw, 'float')).toBeNull()
  })

  test.each([
    ['7.5', 7.5],
    ['0', 0],
    [' 10 ', 10],
  ])('ufloat acepta %j', (raw, expected) => {
    expect(parseValue(raw, 'ufloat')).toBe(expected)
  })

  test.each(['', 'abc', '-0.5', '-1', 'Infinity', 'NaN'])('ufloat rechaza %j', (raw) => {
    expect(parseValue(raw, 'ufloat')).toBeNull()
  })
})
