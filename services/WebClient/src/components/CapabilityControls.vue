<script setup lang="ts">
import { computed, reactive, type DeepReadonly } from 'vue'
import type { KnownCapabilities } from '../contract/generated'
import { parseValue, toControls, type ValueType } from '../commands/controls'

const props = defineProps<{
  capabilities: DeepReadonly<KnownCapabilities> | null
  disabled: boolean
}>()

const emit = defineEmits<{ send: [method: string, params?: Record<string, unknown>] }>()

const controls = computed(() => toControls(props.capabilities))

const VALUE_HINTS: Record<ValueType, string> = { uint: 'entero ≥ 0', float: 'número', ufloat: 'número ≥ 0' }

// Indexado por nombre de comando: si llega otro anuncio, un valor no se cruza de comando.
const drafts = reactive<Record<string, string>>({})
const invalid = reactive<Record<string, boolean>>({})

function sendValue(command: string, valueType: ValueType) {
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
            :placeholder="`${c.command} (${VALUE_HINTS[c.valueType]})`"
            :aria-invalid="invalid[c.command] || undefined"
            :disabled="disabled"
          />
          <button type="submit" :disabled="disabled">{{ c.command }}</button>
        </fieldset>
      </form>
    </template>
  </article>
</template>
