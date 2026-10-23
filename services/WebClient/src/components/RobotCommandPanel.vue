<script setup lang="ts">
import { computed, ref, type DeepReadonly } from 'vue';
import type { SocketStatus } from '../composables/useRobotSocket';
import type { KnownCapabilities } from '../contract/generated';
import CapabilityControls from './CapabilityControls.vue';

const props = defineProps<{
  status: SocketStatus
  capabilities: DeepReadonly<KnownCapabilities> | null
  messages: Record<string, unknown>[] | Readonly<Record<string, unknown>[]>,
}>()

const emit = defineEmits<{ send: [method: string, params?: Record<string, unknown>], clear: [] }>()

const method = ref('')

const invalidInput = ref(false)

// Formato: `nombre [valor]`. Con valor numérico se envía `params: { value }`.
function send() {
  const [name, rawValue, ...rest] = method.value.trim().split(/\s+/)
  if (!name) return
  if (rawValue === undefined) {
    emit('send', name)
  } else {
    const value = Number(rawValue)
    if (rest.length > 0 || !Number.isFinite(value)) {
      invalidInput.value = true
      return
    }
    emit('send', name, { value })
  }
  invalidInput.value = false
  method.value = ''
}

const reversed = computed(() => Array.from(props.messages).reverse().slice(0, 5))



</script>

<template>
  <section>
    <CapabilityControls
      :capabilities="capabilities"
      :disabled="status !== 'connected'"
      @send="(method, params) => emit('send', method, params)"
    />

    <form @submit.prevent="send">
      <fieldset role="group">
        <input v-model="method" placeholder="Comando [valor] (ej: motor_speed 5)" :aria-invalid="invalidInput || undefined" :disabled="status !== 'connected'" />
        <button type="submit" :disabled="status !== 'connected'">Enviar</button>
      </fieldset>
      <small v-if="invalidInput">Formato: nombre [valor numérico]</small>
    </form>

    <div>
      <h4>Respuestas</h4>
      <button type="button" @click="emit('clear')">Limpiar</button>
    </div>
    <div v-if="messages.length === 0">
      <p><small>Sin respuestas aún.</small></p>
    </div>
    <pre v-for="(msg, i) in reversed" :key="i"><code>{{ JSON.stringify(msg, null, 2) }}</code></pre>
  </section>
</template>
