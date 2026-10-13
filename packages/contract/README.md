# contract

> Versión en español: [README.es.md](README.es.md)

Data contracts shared between `services/Api`, `services/PiSystemAgent` and
`services/PiRobotDriver`, declared as `pydantic.dataclasses`. Design:
`docs/superpowers/specs/2026-10-13-contratos-compartidos-design.md`.

| Module | Boundary |
|---|---|
| `telemetry` | Per-robot-type telemetry (`kind`) |
| `commands` | `RobotCommand`, descriptors and capabilities |
| `ros` | Driver↔Agent wire (JSON in `std_msgs/String`) |
| `jsonrpc`, `robot` | JSON-RPC 2.0 Pi → Api → Web |
| `control` | Ping/pong and Api-to-user notices |

## Capabilities flow

The driver is the source of truth: it parses the firmware's `commands=` announcement and
publishes it as `KnownCapabilities`. The agent requests it (`CapabilitiesRequest`) on
connect and when the front end calls `capabilities.get`; if the driver does not have it
yet, it answers `UnknownCapabilities`. The front end retries every 2 s until it gets `known`.

## Commands

    make test          # pytest
    make contract.ts   # regenerates services/WebClient/src/contract/generated.ts

**After touching any type marked with `export_ts`, run `make contract.ts`** and commit the
generated `.ts` (there is no automatic drift check).
