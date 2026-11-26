# contract

> English version: [README.md](README.md)

Contratos de datos compartidos entre `services/Api`, `services/PiSystemAgent` y
`services/PiRobotDriver`, declarados como `pydantic.dataclasses`. Diseño:
`docs/superpowers/specs/2026-10-13-contratos-compartidos-design.md`.

| Módulo | Frontera |
|---|---|
| `telemetry` | Telemetría por tipo de robot (`kind`) |
| `commands` | `RobotCommand`, descriptores y capabilities |
| `ros` | Wire Driver↔Agente (JSON en `std_msgs/String`) |
| `jsonrpc`, `robot` | JSON-RPC 2.0 Pi → Api → Web |
| `control` | Ping/pong y avisos de la Api al usuario |

## Flujo de capabilities

El driver es la fuente de verdad: el firmware se identifica con un código de robot
(`robot=<código>`) y el driver publica como `KnownCapabilities` los comandos que su
`robots.toml` define para ese código. El agente lo pide (`CapabilitiesRequest`) al conectar y cuando
el front llama `capabilities.get`; si el driver todavía no lo tiene, responde
`UnknownCapabilities`. El front reintenta cada 2 s hasta obtener `known`.

## Comandos

    make test          # pytest
    make contract.ts   # regenera services/WebClient/src/contract/generated.ts

**Después de tocar un tipo marcado con `export_ts`, correr `make contract.ts`** y commitear
el `.ts` generado (no hay chequeo automático de desalineación).
