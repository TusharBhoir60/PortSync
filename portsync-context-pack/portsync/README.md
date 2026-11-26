# PortSync

A port resource platform that schedules container move jobs, shows them on a 2.5D twin and tests disruptions before they affect operations.

**Status:** design stage. No application code exists yet.

## Read in this order

| File | Use it for |
| --- | --- |
| [CLAUDE.md](CLAUDE.md) | Rules and context for people and coding agents |
| [docs/PRD.md](docs/PRD.md) | What to build and why |
| [docs/TRD.md](docs/TRD.md) | Stack, performance and engineering requirements |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, flows and folder layout |
| [docs/DATA_MODEL.md](docs/DATA_MODEL.md) | Tables, states and rules |
| [docs/API.md](docs/API.md) | REST, WebSocket and MQTT interfaces |
| [docs/TESTING.md](docs/TESTING.md) | Tests and acceptance gates |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Phases, tasks and parallel workstreams |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Decisions, assumptions and open questions |

## Module specs

- [Port records](docs/modules/records.md)
- [Allocation engine](docs/modules/allocation.md)
- [Simulation](docs/modules/simulation.md)
- [Telemetry and MQTT](docs/modules/telemetry.md)
- [Dashboard and alerts](docs/modules/dashboard.md)
- [Digital twin](docs/modules/digital-twin.md)
- [Safety and security](docs/modules/safety-security.md)
- [Hardware](docs/modules/hardware.md)

## Shared contracts

| File | Defines |
| --- | --- |
| [contracts/schema.sql](contracts/schema.sql) | PostgreSQL baseline schema |
| [contracts/telemetry.schema.json](contracts/telemetry.schema.json) | Sensor messages |
| [contracts/command.schema.json](contracts/command.schema.json) | Gate commands |
| [contracts/command-ack.schema.json](contracts/command-ack.schema.json) | Device acknowledgements |
| [.env.example](.env.example) | Configuration names and defaults |

**(A)** marks an assumption that still needs confirmation.
