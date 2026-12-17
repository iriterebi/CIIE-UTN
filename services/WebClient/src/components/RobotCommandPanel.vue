<script setup lang="ts">
import { ref, type DeepReadonly } from 'vue';
import type { SocketStatus } from '../composables/useRobotSocket';
import type { KnownCapabilities } from '../contract/generated';
import CapabilityControls from './CapabilityControls.vue';

defineProps<{
  status: SocketStatus
  capabilities: DeepReadonly<KnownCapabilities> | null
  commandError: string | null
}>()

const emit = defineEmits<{ send: [method: string, params?: Record<string, unknown>] }>()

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
</script>

<template>
  <section>
    <CapabilityControls
      :capabilities="capabilities"
      :disabled="status !== 'connected'"
      @send="(method, params) => emit('send', method, params)"
    />
    <p v-if="commandError" role="alert">{{ commandError }}</p>

    <form @submit.prevent="send">
      <fieldset role="group">
        <input v-model="method" placeholder="Comando [valor] (ej: motor_speed 5)" :aria-invalid="invalidInput || undefined" :disabled="status !== 'connected'" />
        <button type="submit" :disabled="status !== 'connected'">Enviar</button>
      </fieldset>
      <small v-if="invalidInput">Formato: nombre [valor numérico]</small>
    </form>
  </section>
</template>
