# UI de comandos declarados (capabilities) — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que el panel de control del WebClient genere sus controles a partir de las capabilities que anuncia el robot (`KnownCapabilities`), en vez de los botones `start`/`stop`/`restart` hardcodeados.

**Architecture:** El dato ya llega a la Web (verificado 2026-10-23: driver → DDS → agente → Api → `useRobotSocket().capabilities`). Se agrega un módulo TS puro (`src/commands/controls.ts`) que traduce descriptores del contrato a un modelo de controles y valida el valor numérico; un componente fino (`CapabilityControls.vue`) lo renderiza; `RobotCommandPanel.vue` lo usa en lugar de los botones fijos y `RobotControlPage.vue` le pasa `capabilities`. El mock del agente gana un comando tipado para que el modo demo ejercite los tres tipos.

**Tech Stack:** Vue 3 (`<script setup lang="ts">`), TypeScript strict, PicoCSS, Vite 8, Vitest 5 (nuevo, solo dev), pytest (PiSystemAgent).

**Spec:** sin documento de spec; los requisitos salen de la conversación del 2026-10-23 y quedan en "Global Constraints".

## Global Constraints

- Solo se reconocen los descriptores que existen hoy en el contrato (`packages/contract/src/contract/commands.py`): `_type` `"literal"`, `"toggle"`, `"typed-literal"` con `type` `"uint"` o `"float"`. Cualquier otro descriptor se ignora sin romper.
- Envío idéntico a lo que valida el agente (`*.accepts`): literal y toggle → `sendCommand(nombre)` sin params; tipado → `sendCommand(command, { value })`.
- `uint`: entero ≥ 0 (`Number.isSafeInteger`). `float`: número finito. Un valor inválido no se envía.
- Toggle: `meta_name` (ej. `play`) es solo la etiqueta, **nunca** se envía. El robot no reporta en qué lado está el toggle, así que se renderizan dos botones (`true.command` / `false.command`), no un switch con estado.
- El input libre `nombre [valor]` de `RobotCommandPanel.vue` se conserva (sirve para comandos que la UI no reconozca).
- Controles deshabilitados si `status !== 'connected'`.
- No tocar `src/contract/generated.ts` a mano (se genera con `make contract.ts`).
- Modo demo: el proyecto debe funcionar sin hardware (`MOCK_ROBOT=1`).
- Textos de UI y comentarios en español.

## Review Focus

1. **Capabilities aún no recibidas (`null`)** → el panel muestra "Esperando comandos del robot…" y el input libre sigue funcionando. Test en Task 2 (`toControls(null)`).
2. **Descriptor de tipo desconocido (firmware/contrato más nuevo que la UI)** → se omite, el resto se renderiza. Test en Task 2.
3. **Valor numérico inválido para `uint`** (`""`, `"-1"`, `"1.5"`, `"abc"`, `"1e3"`, espacios) → no se envía y el input queda marcado `aria-invalid`. Tests en Task 2 (`parseValue`).
4. **`command.update` a mitad de sesión con otro set de comandos** → los controles se re-renderizan; el valor tipeado de un comando que desaparece no se envía a otro. Garantizado por `:key` = nombre del comando en Task 3; verificado manualmente en Task 5.
5. **Socket desconectado/reconectando** → todos los controles deshabilitados. Verificación manual en Task 5 (no hay test de componentes en este plan).

## File Structure

| Archivo | Acción | Responsabilidad |
|---|---|---|
| `services/WebClient/package.json` | Modificar | Agregar `vitest` (dev) y script `test` |
| `services/WebClient/Makefile` | Modificar | Target `test` |
| `services/WebClient/src/commands/controls.ts` | Crear | Descriptor → modelo de control; validación del valor numérico. Puro, sin Vue |
| `services/WebClient/src/commands/controls.test.ts` | Crear | Tests de lo anterior |
| `services/WebClient/src/components/CapabilityControls.vue` | Crear | Renderiza los controles y emite `send` |
| `services/WebClient/src/components/RobotCommandPanel.vue` | Modificar | Reemplaza los botones fijos por `CapabilityControls`; nueva prop `capabilities` |
| `services/WebClient/src/pages/RobotControlPage.vue` | Modificar | Pasa `capabilities` del composable al panel |
| `services/PiSystemAgent/controller/robot/robot_mock_controller.py` | Modificar | `MOCK_CAPABILITIES` incluye `motor_speed` (`uint`) |
| `services/PiSystemAgent/controller/tests/test_mock_controller.py` | Modificar | Ajustar el assert de tipos y testear el comando tipado |
| `services/WebClient/CLAUDE.md`, `README.md`, `README.es.md` | Modificar | Documentar `npm test` / `make test` y el panel dinámico |

**Prerrequisito:** los cambios sin commitear en `services/PiRobotDriver` (`DEFAULT_COMMANDS` del scraper) son independientes de este plan. Commitearlos antes de empezar para no mezclarlos.

---

### Task 1: Vitest en el WebClient

**Files:**
- Modify: `services/WebClient/package.json`
- Modify: `services/WebClient/Makefile`
- Create: `services/WebClient/src/commands/controls.test.ts` (test de humo, se reemplaza en Task 2)

**Interfaces:**
- Produces: `npm test` (= `vitest run`) y `make test` en `services/WebClient`.

- [ ] **Step 1: Instalar vitest**

`vitest@5` declara peer `vite: ^6.4.0 || ^7.0.0 || ^8.0.0` (verificado con `npm view` el 2026-10-23); el proyecto usa vite 8.1.3.

```bash
cd services/WebClient && npm install -D vitest@5
```

Expected: sin errores `ERESOLVE`; `package.json` gana `"vitest": "^5.x.x"` en `devDependencies`.

- [ ] **Step 2: Script `test` en `package.json`**

En `"scripts"` agregar:

```json
    "test": "vitest run",
```

- [ ] **Step 3: Target `test` en el Makefile**

Después del target `dev`:

```makefile
.PHONY: test
test:				## Ejecuta los tests unitarios (Vitest).
	npm test
```

- [ ] **Step 4: Test de humo**

`services/WebClient/src/commands/controls.test.ts`:

```ts
import { expect, test } from 'vitest'

test('vitest corre', () => {
  expect(1 + 1).toBe(2)
})
```

- [ ] **Step 5: Correr tests y build**

Run: `cd services/WebClient && make test && npm run build`
Expected: `1 passed`; el build (`vue-tsc -b && vite build`) termina sin errores. `tsconfig.app.json` incluye `src/**/*.ts`, así que `vue-tsc` también type-checkea los tests: debe resolver `vitest` sin config extra.

- [ ] **Step 6: Commit**

```bash
git add services/WebClient/package.json services/WebClient/package-lock.json services/WebClient/Makefile services/WebClient/src/commands/controls.test.ts
git commit -m "build(webclient): agrega vitest y target make test"
```

---

### Task 2: Modelo de controles a partir de capabilities

**Files:**
- Create: `services/WebClient/src/commands/controls.ts`
- Modify (reemplazar contenido): `services/WebClient/src/commands/controls.test.ts`

**Interfaces:**
- Consumes: tipos `KnownCapabilities`, `CommandDescriptor` de `src/contract/generated.ts`.
- Produces:
  ```ts
  export type CommandControl =
    | { kind: 'button'; command: string }
    | { kind: 'toggle'; label: string; on: string; off: string }
    | { kind: 'value'; command: string; valueType: 'uint' | 'float' }
  export function toControls(caps: KnownCapabilities | null): CommandControl[]
  export function parseValue(raw: string, valueType: 'uint' | 'float'): number | null
  ```

- [ ] **Step 1: Escribir los tests (fallan)**

Reemplazar `services/WebClient/src/commands/controls.test.ts` por:

```ts
import { describe, expect, test } from 'vitest'
import type { CommandDescriptor, KnownCapabilities } from '../contract/generated'
import { parseValue, toControls } from './controls'

// Lo que manda hoy el serial_scraper (DEFAULT_COMMANDS), tal como llega por el WS.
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
})
```

- [ ] **Step 2: Correr y verificar que falla**

Run: `cd services/WebClient && npm test`
Expected: FAIL — `Failed to resolve import "./controls"`.

- [ ] **Step 3: Implementar `controls.ts`**

`services/WebClient/src/commands/controls.ts`:

```ts
import type { CommandDescriptor, KnownCapabilities } from '../contract/generated'

/** Control de UI derivado de un descriptor de comando del contrato. */
export type CommandControl =
  | { kind: 'button'; command: string }
  // `label` es el meta_name (ej. "play"): NO es un comando, nunca se envía.
  | { kind: 'toggle'; label: string; on: string; off: string }
  | { kind: 'value'; command: string; valueType: 'uint' | 'float' }

function toControl(d: CommandDescriptor): CommandControl | null {
  switch (d._type) {
    case 'literal':
      return { kind: 'button', command: d.command }
    case 'toggle':
      return { kind: 'toggle', label: d.meta_name, on: d.true.command, off: d.false.command }
    case 'typed-literal':
      // El firmware puede anunciar tipos que esta UI aún no conoce.
      return d.type === 'uint' || d.type === 'float'
        ? { kind: 'value', command: d.command, valueType: d.type }
        : null
    default:
      return null
  }
}

/** Controles para las capabilities anunciadas; los descriptores desconocidos se omiten. */
export function toControls(caps: KnownCapabilities | null): CommandControl[] {
  if (caps === null) return []
  return caps.commands.map(toControl).filter((c): c is CommandControl => c !== null)
}

const UINT_RE = /^\d+$/

/** Valor listo para `params.value`, o null si no cumple lo que valida el agente. */
export function parseValue(raw: string, valueType: 'uint' | 'float'): number | null {
  const text = raw.trim()
  if (text === '') return null
  if (valueType === 'uint') {
    if (!UINT_RE.test(text)) return null
    const value = Number(text)
    return Number.isSafeInteger(value) ? value : null
  }
  const value = Number(text)
  return Number.isFinite(value) ? value : null
}
```

- [ ] **Step 4: Correr tests y type-check**

Run: `cd services/WebClient && npm test && npx vue-tsc -b`
Expected: todos PASS; `vue-tsc` sin errores (si el `default` del switch marca `d` como `never`, está bien: es el caso runtime de descriptores fuera del contrato).

- [ ] **Step 5: Commit**

```bash
git add services/WebClient/src/commands/
git commit -m "feat(webclient): modelo de controles a partir de las capabilities del robot"
```

---

### Task 3: Componente `CapabilityControls` e integración en el panel

**Files:**
- Create: `services/WebClient/src/components/CapabilityControls.vue`
- Modify: `services/WebClient/src/components/RobotCommandPanel.vue` (props y bloque `<article>` con los botones fijos)
- Modify: `services/WebClient/src/pages/RobotControlPage.vue:13` y el uso de `<RobotCommandPanel>`

**Interfaces:**
- Consumes: `toControls`, `parseValue`, `CommandControl` (Task 2); `useRobotSocket().capabilities: Readonly<Ref<KnownCapabilities | null>>`.
- Produces: `<CapabilityControls :capabilities :disabled @send="(method, params?) => …" />`; `RobotCommandPanel` gana la prop `capabilities: KnownCapabilities | null`.

- [ ] **Step 1: Crear `CapabilityControls.vue`**

```vue
<script setup lang="ts">
import { computed, reactive } from 'vue'
import type { KnownCapabilities } from '../contract/generated'
import { parseValue, toControls } from '../commands/controls'

const props = defineProps<{
  capabilities: KnownCapabilities | null
  disabled: boolean
}>()

const emit = defineEmits<{ send: [method: string, params?: Record<string, unknown>] }>()

const controls = computed(() => toControls(props.capabilities))

// Indexado por nombre de comando: si llega otro anuncio, un valor no se cruza de comando.
const drafts = reactive<Record<string, string>>({})
const invalid = reactive<Record<string, boolean>>({})

function sendValue(command: string, valueType: 'uint' | 'float') {
  const value = parseValue(drafts[command] ?? '', valueType)
  if (value === null) {
    invalid[command] = true
    return
  }
  invalid[command] = false
  emit('send', command, { value })
}
</script>

<template>
  <article>
    <p v-if="capabilities === null" aria-busy="true">Esperando comandos del robot…</p>
    <p v-else-if="controls.length === 0"><small>El robot no anunció comandos reconocibles.</small></p>
    <template v-for="c in controls" :key="c.kind === 'toggle' ? c.label : c.command">
      <button v-if="c.kind === 'button'" type="button" :disabled="disabled" @click="emit('send', c.command)">
        {{ c.command }}
      </button>

      <fieldset v-else-if="c.kind === 'toggle'" role="group" :aria-label="c.label">
        <button type="button" :disabled="disabled" @click="emit('send', c.on)">{{ c.on }}</button>
        <button type="button" class="secondary" :disabled="disabled" @click="emit('send', c.off)">{{ c.off }}</button>
      </fieldset>

      <form v-else-if="c.kind === 'value'" @submit.prevent="sendValue(c.command, c.valueType)">
        <fieldset role="group">
          <input
            v-model="drafts[c.command]"
            type="text"
            :inputmode="c.valueType === 'uint' ? 'numeric' : 'decimal'"
            :placeholder="`${c.command} (${c.valueType === 'uint' ? 'entero ≥ 0' : 'número'})`"
            :aria-invalid="invalid[c.command] || undefined"
            :disabled="disabled"
          />
          <button type="submit" :disabled="disabled">{{ c.command }}</button>
        </fieldset>
      </form>
    </template>
  </article>
</template>
```

Nota: `type="text"` + `inputmode` en vez de `type="number"` para que `parseValue` sea la única validación (un `<input type="number">` entrega `""` ante `1e3`/`-` y oculta el error).

- [ ] **Step 2: Integrar en `RobotCommandPanel.vue`**

En `<script setup>`:

```ts
import { computed, ref } from 'vue';
import type { SocketStatus } from '../composables/useRobotSocket';
import type { KnownCapabilities } from '../contract/generated';
import CapabilityControls from './CapabilityControls.vue';

const props = defineProps<{
  status: SocketStatus
  capabilities: KnownCapabilities | null
  messages: Record<string, unknown>[] | Readonly<Record<string, unknown>[]>,
}>()
```

Borrar la función `sendCommand` (queda sin uso) y reemplazar el bloque:

```vue
      <article>
          <button @click="sendCommand('start')">Iniciar</button>
          <button @click="sendCommand('stop')">Parar</button>
          <button @click="sendCommand('restart')">Reiniciar</button>
      </article>
```

por:

```vue
    <CapabilityControls
      :capabilities="capabilities"
      :disabled="status !== 'connected'"
      @send="(method, params) => emit('send', method, params)"
    />
```

- [ ] **Step 3: Pasar `capabilities` desde la página**

En `RobotControlPage.vue`, línea 13, agregar `capabilities` al destructuring:

```ts
const { status, robotStatus, messages, error, connect, sendCommand, disconnect, clearMessagesHistory, robotState, capabilities } = useRobotSocket()
```

Y en `<RobotCommandPanel>` agregar la prop:

```vue
    <RobotCommandPanel
    id="robot-command-pallete"
        :status="status"
        :capabilities="capabilities"
        :messages="messages"
        @send="(method, params) => sendCommand(method, params)"
        @clear="clearMessagesHistory"
    />
```

`capabilities` es `Readonly<Ref<DeepReadonly<KnownCapabilities> | null>>` (viene de `readonly()`). Si `vue-tsc` rechaza pasarlo a una prop `KnownCapabilities | null` por el `DeepReadonly`, tipar la prop en ambos componentes como `DeepReadonly<KnownCapabilities> | null` (`import type { DeepReadonly } from 'vue'`) y la firma de `toControls` como `(caps: DeepReadonly<KnownCapabilities> | null)`. **No** castear.

- [ ] **Step 4: Type-check, tests y build**

Run: `cd services/WebClient && npm test && npm run build`
Expected: tests PASS; build sin errores.

- [ ] **Step 5: Commit**

```bash
git add services/WebClient/src/components/CapabilityControls.vue services/WebClient/src/components/RobotCommandPanel.vue services/WebClient/src/pages/RobotControlPage.vue services/WebClient/src/commands/controls.ts
git commit -m "feat(webclient): el panel de control se arma con los comandos que anuncia el robot"
```

---

### Task 4: Mock del agente con comando tipado (modo demo)

**Files:**
- Modify: `services/PiSystemAgent/controller/robot/robot_mock_controller.py:5-24`
- Test: `services/PiSystemAgent/controller/tests/test_mock_controller.py:14-20`

**Interfaces:**
- Produces: `MOCK_CAPABILITIES.commands` = `[toggle play(start|stop), literal restart, typed-literal motor_speed uint]`.

- [ ] **Step 1: Ajustar los tests (fallan)**

En `test_announces_capabilities_on_connect`, cambiar el último assert:

```python
    assert [d._type for d in MOCK_CAPABILITIES.commands] == ["toggle", "literal", "typed-literal"]
```

Y agregar al final del archivo:

```python
def test_mock_accepts_typed_motor_speed():
    ctrl = RobotMockController()
    ctrl.connect()
    _ = ctrl.read_response()  # anuncio de capabilities
    ctrl.send_command(RobotCommand(name="motor_speed", params={"value": 5}))
    assert isinstance(ctrl.read_response(), StrRobotResponse)
    with pytest.raises(InvalidCommandError):
        ctrl.send_command(RobotCommand(name="motor_speed", params={"value": -1}))
```

- [ ] **Step 2: Correr y verificar que falla**

Run: `cd services/PiSystemAgent && uv run pytest controller/tests/test_mock_controller.py -q`
Expected: 2 FAIL (lista de tipos sin `typed-literal`; `motor_speed` → `InvalidCommandError`).

- [ ] **Step 3: Agregar el descriptor al mock**

```python
from contract.commands import (
    KnownCapabilities, LiteralCommandDescriptor, RobotCapabilities, RobotCommand,
    ToggleCommandDescriptor, TypedCommandDescriptor,
)
```

```python
MOCK_CAPABILITIES = KnownCapabilities(
    kind="arm",
    commands=[
        ToggleCommandDescriptor(
            meta_name="play",
            true=LiteralCommandDescriptor(command="start"),
            false=LiteralCommandDescriptor(command="stop"),
        ),
        LiteralCommandDescriptor(command="restart"),
        TypedCommandDescriptor(command="motor_speed", type="uint"),
    ],
)
```

- [ ] **Step 4: Correr toda la suite del agente**

Run: `cd services/PiSystemAgent && uv run pytest -q`
Expected: todo PASS (incluye `test_json_rpc.py` y `test_outbox_strategy.py`, que también usan el mock).

- [ ] **Step 5: Commit**

```bash
git add services/PiSystemAgent/controller/robot/robot_mock_controller.py services/PiSystemAgent/controller/tests/test_mock_controller.py
git commit -m "feat(pi): el mock anuncia motor_speed (uint) para ejercitar comandos tipados en demo"
```

---

### Task 5: Verificación end-to-end en modo demo + docs

**Files:**
- Modify: `services/WebClient/CLAUDE.md` (sección "Ejecución" y árbol de "Estructura del Código")
- Modify: `services/WebClient/README.md`, `services/WebClient/README.es.md` (comando de tests)

- [ ] **Step 1: Levantar el stack en modo demo**

```bash
cd services/Db && make up_db.dev.detached && make migrate_db && make seed_apply
cd services/Api && make up_dev                          # otra terminal
cd services/PiSystemAgent && MOCK_ROBOT=1 uv run python -m controller   # otra terminal; aprobar el robot desde /admin/robots si es nuevo
cd services/WebClient && npm run dev                   # otra terminal
```

- [ ] **Step 2: Checklist manual en `/robot/:id`** (abrir DevTools → Network → WS para ver los frames)

1. Antes de conectar / reconectando: todos los controles deshabilitados (Review Focus 5).
2. Al conectar: aparecen `restart`, el grupo `play` con `start`/`stop`, y el input de `motor_speed`. No hay botón que envíe `play`.
3. Click `start` → frame saliente `{"method":"start","params":{}}`; respuesta `result.response = "mensaje enviado"` y luego notification `robot.output` `OK`.
4. `motor_speed` con `5` → frame `{"method":"motor_speed","params":{"value":5}}`, aceptado.
5. `motor_speed` con `-1`, `1.5`, `abc`, vacío → **no** sale frame; el input queda en rojo (`aria-invalid`) (Review Focus 3).
6. Input libre `restart` sigue funcionando.
7. Reiniciar el agente (Ctrl+C y relanzar): al volver, los controles se re-pueblan (Review Focus 4: `command.update` / `capabilities.get`).

Anotar cualquier desvío como bug antes de seguir.

- [ ] **Step 3: Docs**

En `services/WebClient/CLAUDE.md`, sección "Ejecución", agregar:

```bash
npm test          # Tests unitarios (Vitest) — también: make test
```

y en el árbol de "Estructura del Código" agregar:

```
├── commands/
│   └── controls.ts          # Capabilities del robot → controles de UI (+ controls.test.ts)
```

y bajo `components/`: `CapabilityControls.vue` (controles generados desde las capabilities). Reflejar lo mismo, en su idioma, en la sección de comandos de `README.md` y `README.es.md` (leer ambos primero y seguir su formato).

- [ ] **Step 4: Commit**

```bash
git add services/WebClient/CLAUDE.md services/WebClient/README.md services/WebClient/README.es.md
git commit -m "docs(webclient): tests con vitest y panel de comandos generado por capabilities"
```
