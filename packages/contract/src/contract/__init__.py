"""Contratos de datos compartidos entre los servicios de labs-remoto.

Un módulo por frontera: `telemetry`, `commands`, `ros` (Driver↔Agente), `jsonrpc`,
`robot` (Pi→Api→Web), `control` (mensajes de control no JSON-RPC). `wire` serializa,
`export` genera el JSON Schema para los tipos TS del WebClient.
"""
