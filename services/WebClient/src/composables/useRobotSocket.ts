import { readonly, ref } from 'vue'
import type { JsonRpcFailure, JsonRpcRequest, JsonRpcSuccess, KnownCapabilities, RobotMessage, RobotStatus } from '../contract/generated'
import { commandErrorFrom, createCommandErrorNotice } from '../commands/commandError'

const WS_BASE = import.meta.env.VITE_WS_BASE || ''

export type SocketStatus = 'disconnected' | 'connecting' | 'authenticating' | 'connected' | 'reconnecting' | 'error'
export type RobotAvailability = 'robot_disponible' | 'robot_desconectado_reconectando' | 'robot_no_disponible'

// TODO (auth, fuera de alcance): access_token/robot_id viajan en cada request y la Api los descarta.
type OutgoingRequest = JsonRpcRequest & { access_token: string | null; robot_id: string | null }

const CAPABILITIES_METHOD = 'capabilities.get'
const CAPABILITIES_RETRY_MS = 2000
const ROBOT_UNAVAILABLE = -32000

const isRobotMessage = (data: unknown): data is RobotMessage =>
  typeof data === 'object' && data !== null && (data as { jsonrpc?: unknown }).jsonrpc === '2.0'
const isSuccess = (m: RobotMessage): m is JsonRpcSuccess => 'result' in m
const isFailure = (m: RobotMessage): m is JsonRpcFailure => 'error' in m

const HEARTBEAT_WATCHDOG_INTERVAL_MS = 1000
const HEARTBEAT_TIMEOUT_MS = 25000
const MIN_RECONNECT_DELAY_MS = 1000
const MAX_RECONNECT_DELAY_MS = 30000
const ROBOT_STATUS_MAP: Record<string, RobotAvailability> = {
  robot_disconnected: 'robot_desconectado_reconectando',
  robot_reconnected: 'robot_disponible',
  robot_unavailable: 'robot_no_disponible',
}

export function useRobotSocket() {
  const status = ref<SocketStatus>('disconnected')
  const robotStatus = ref<RobotAvailability>('robot_disponible')
  const error = ref<string | null>(null)
  const robotState = ref<RobotStatus | null>(null)
  const capabilities = ref<KnownCapabilities | null>(null)
  // Aviso del último comando rechazado (firmware, driver, agente o API).
  const commandError = ref<string | null>(null)
  const commandErrorNotice = createCommandErrorNotice((text) => { commandError.value = text })

  let ws: WebSocket | null = null
  let robotId: string | null = null
  let robotAccessToken: string | null = null
  let manualDisconnect = false
  let authFailed = false
  let reconnectDelayMs = MIN_RECONNECT_DELAY_MS
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null
  let heartbeatWatchdogTimer: ReturnType<typeof setInterval> | null = null
  let lastPingAt = Date.now()
  let nextRequestId = 1
  let capabilitiesRequestId: number | null = null
  let capabilitiesRetryTimer: ReturnType<typeof setTimeout> | null = null

  function sendRequest(method: string, params: JsonRpcRequest['params'] = {}): number | null {
    if (!ws || status.value !== 'connected') return null
    const id = nextRequestId++
    const request: OutgoingRequest = { jsonrpc: '2.0', method, params, id, access_token: robotAccessToken, robot_id: robotId }
    ws.send(JSON.stringify(request))
    return id
  }

  function requestCapabilities() {
    capabilitiesRetryTimer = null
    capabilitiesRequestId = sendRequest(CAPABILITIES_METHOD)
  }

  function scheduleCapabilitiesRetry() {
    if (capabilitiesRetryTimer === null) capabilitiesRetryTimer = setTimeout(requestCapabilities, CAPABILITIES_RETRY_MS)
  }

  function clearTimers() {
    if (capabilitiesRetryTimer !== null) {
      clearTimeout(capabilitiesRetryTimer)
      capabilitiesRetryTimer = null
    }
    if (reconnectTimer !== null) {
      clearTimeout(reconnectTimer)
      reconnectTimer = null
    }
    if (heartbeatWatchdogTimer !== null) {
      clearInterval(heartbeatWatchdogTimer)
      heartbeatWatchdogTimer = null
    }
  }

  function scheduleReconnect() {
    if (manualDisconnect || authFailed || reconnectTimer !== null) return
    status.value = 'reconnecting'
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null
      if (robotId && robotAccessToken) connect(robotId, robotAccessToken)
    }, reconnectDelayMs)
    reconnectDelayMs = Math.min(reconnectDelayMs * 2, MAX_RECONNECT_DELAY_MS)
  }

  function startHeartbeatWatchdog() {
    if (heartbeatWatchdogTimer !== null) {
      clearInterval(heartbeatWatchdogTimer)
    }
    lastPingAt = Date.now()
    heartbeatWatchdogTimer = setInterval(() => {
      if (Date.now() - lastPingAt > HEARTBEAT_TIMEOUT_MS) {
        ws?.close()
      }
    }, HEARTBEAT_WATCHDOG_INTERVAL_MS)
  }

  function connect(_robotId: string, _robotAccessToken: string) {
    manualDisconnect = false
    authFailed = false
    robotId = _robotId
    robotAccessToken = _robotAccessToken
    status.value = 'connecting'
    error.value = null

    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
    const wsUrl = `${protocol}//${location.host}${WS_BASE}/user/robot/send_command`

    ws = new WebSocket(wsUrl)

    ws.onopen = () => {
      status.value = 'authenticating'
      ws!.send(JSON.stringify({ token: robotAccessToken, robot_id: robotId }))
    }

    ws.onmessage = async (event: MessageEvent) => {
      const data = JSON.parse(
        event.data instanceof Blob
        ? await event.data.text()
        : event.data
      )

      if (data && data.type === 'ping') {
        lastPingAt = Date.now()
        ws?.send(JSON.stringify({ type: 'pong' }))
        return
      }

      if (status.value === 'authenticating') {
        if (data.message === 'success auth') {
          status.value = 'connected'
          robotStatus.value = 'robot_disponible'
          reconnectDelayMs = MIN_RECONNECT_DELAY_MS
          startHeartbeatWatchdog()
          requestCapabilities()
        } else {
          status.value = 'error'
          error.value = data.message || 'Error de autenticación'
          authFailed = true
        }
        return
      }

      if (data && typeof data.status === 'string' && data.status in ROBOT_STATUS_MAP) {
        robotStatus.value = ROBOT_STATUS_MAP[data.status]
        return
      }

      if (!isRobotMessage(data)) return
      const rejection = commandErrorFrom(data, capabilitiesRequestId)
      if (rejection !== null) commandErrorNotice.show(rejection)
      if ('method' in data) {
        if (data.method === 'status.update') robotState.value = data.params
        else if (data.method === 'command.update') capabilities.value = data.params
        return
      }
      if (data.id !== capabilitiesRequestId) return
      if (isSuccess(data) && 'message' in data.result && data.result.message === 'capabilities') {
        if (data.result.status === 'known') capabilities.value = data.result
        else scheduleCapabilitiesRetry()
      } else if (isFailure(data) && data.error.code === ROBOT_UNAVAILABLE) {
        scheduleCapabilitiesRetry()
      }
    }

    ws.onerror = () => {
      status.value = 'error'
      error.value = 'Error de conexión WebSocket'
    }

    ws.onclose = () => {
      clearTimers()
      commandErrorNotice.clear()
      if (manualDisconnect) {
        status.value = 'disconnected'
        return
      }
      if (authFailed) {
        status.value = 'error'
        return
      }
      scheduleReconnect()
    }
  }

  function sendCommand(method: string, params: JsonRpcRequest['params'] = {}) {
    commandErrorNotice.clear()
    sendRequest(method, params)
  }

  function disconnect() {
    manualDisconnect = true
    clearTimers()
    commandErrorNotice.clear()
    if (ws) {
      ws.close()
      ws = null
    }
    status.value = 'disconnected'
  }

  return {
    status: readonly(status),
    robotStatus: readonly(robotStatus),
    robotState: readonly(robotState),
    capabilities: readonly(capabilities),
    commandError: readonly(commandError),
    error,
    connect,
    sendCommand,
    disconnect
  }
}
