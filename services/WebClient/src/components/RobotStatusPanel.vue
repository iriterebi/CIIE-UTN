<script setup lang="ts">
import { computed } from 'vue'
import type { SocketStatus } from "../composables/useRobotSocket";
import type { RobotStatus } from "../contract/generated";
import KeyValueMap from './KeyValueMap.vue'

defineOptions({
  inheritAttrs: true
})


export interface RobotStatusProps {
    state: RobotStatus | null;
    status: SocketStatus;
}

const props = defineProps<RobotStatusProps>();

const robotState = computed(() => {
  if (props.state === null) return { telemetry: {}, rest: {} }
  const { telemetry, ...rest } = props.state
  return { telemetry: (telemetry ?? {}) as Record<string, unknown>, rest: rest as Record<string, unknown> }
})

</script>
<template>
    <div class="container">
        <article style="display: flex">
            <span style="margin-right: auto">Estado</span>
            <span :data-state="status" class="status">
              <kbd v-if="status === 'connected'">Conectado</kbd>
              <kbd v-else-if="status === 'connecting'" aria-busy="true">Conectando...</kbd>
              <kbd v-else-if="status === 'authenticating'" aria-busy="true">Autenticando...</kbd>
              <kbd v-else-if="status === 'reconnecting'" aria-busy="true">Reconectando...</kbd>
              <kbd v-else-if="status === 'error'">Error</kbd>
              <kbd v-else>Desconectado</kbd>
            </span>
        </article>
        <article>
            <KeyValueMap :map="robotState.rest" />
        </article>
        <article>
            <h4>Telemetría</h4>
            <KeyValueMap id="telemetry" :map="robotState.telemetry" />
        </article>
    </div>
</template>

<style>
#telemetry {
    font-family: monospace;
    background-color: #111827;
    padding: 0.5rem 1rem;
    border-radius: 0.5rem;

    .key {
        color:#4ADE80;
        font-weight: 400;
    }
}

.status {
    &[data-state=connected] {
        --pico-code-kbd-background-color: #DCFCE7;
        --pico-code-kbd-color: #1A7A3C
    }
}
</style>
