# Roadmap

Dates and owners are not set. The MVP ends at Phase 4.

## Phase 0: Define
- [ ] Confirm the open questions in DECISIONS.md
- [ ] Create sample vessels, containers, 4 berths, 4 cranes, 16 trucks
- [ ] Set handling times, travel times and compatibility
- [ ] Work one plan through by hand

## Phase 1: Foundation
- [ ] Scaffold backend, frontend, simulator and local environment
- [ ] First migration from `contracts/schema.sql`
- [ ] Login, roles and event log
- [ ] Test pipeline

## Phase 2: Core loop
- [ ] Record APIs and screens
- [ ] Synthetic publisher and telemetry ingest
- [ ] Validator and EDF
- [ ] Approval and command outbox with a simulated gate
- [ ] Basic dashboard and WebSocket updates

## Phase 3: Optimize
- [ ] CP-SAT model and EDF hint
- [ ] Explanations and on-demand alternatives
- [ ] Benchmark

## Phase 4: Simulate and show
- [ ] Crane failure and low-fuel scenarios
- [ ] 2.5D twin

## Phase 5: Hardware
- [ ] ESP32 and RC522

## Phase 6: Pilot readiness
- [ ] Remaining sensors and LoRa
- [ ] Failover, restore and safety review

## Parallel workstreams (A)

Start these after Phase 1 merges and contracts are agreed.

| Stream | Owns | Main folders |
| --- | --- | --- |
| A. Platform | Records, access, approval | `routers`, `services`, `migrations` |
| B. Planning | Validator, EDF, CP-SAT, simulation | `planner`, `simulation` |
| C. Interface | Dashboard and twin | `frontend` |
| D. Devices | Simulator, ingest, commands, firmware | `worker`, `simulator`, `firmware` |

Owners: not yet assigned.
