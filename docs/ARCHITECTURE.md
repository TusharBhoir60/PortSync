# Architecture

A modular monolith: one codebase, one API process and one worker process.

## Components

| Component | Responsibility | Talks to |
| --- | --- | --- |
| React dashboard | Screens and 2.5D twin | API |
| FastAPI | Login, rules, records, approval, WebSocket | PostgreSQL, Redis |
| Worker | MQTT ingest, planning, simulation, command publishing | PostgreSQL, Redis, Mosquitto |
| PostgreSQL | State, events, tasks, command outbox | |
| Redis | Latest readings, temporary snapshots, live notifications | |
| Mosquitto | Device and simulator messages | Worker |

## Main flows

**Planning:** API saves a task → worker claims it → EDF → CP-SAT → validator → plan saved → API notifies the UI.

**Approval:** lock affected resources → compare versions → validate → activate reservations → log event → queue command → commit.

**Telemetry:** device → broker → worker validates → stores reading → updates Redis → raises status change if a threshold is crossed → UI.

**Simulation:** API saves a run → worker copies state → runs SimPy on the copy → saves results.

## Boundaries

- Use PostgreSQL `FOR UPDATE SKIP LOCKED` to claim tasks and commands.
- Use `LISTEN/NOTIFY` to wake the worker (A).
- Lock resources in ID order to avoid deadlocks.
- Long solver or simulation work must not block MQTT ingest; run it in a separate process pool (A).
- Simulation receives plain data objects, with no database session or MQTT client.

## Folder layout

```text
portsync/
  backend/
    app/
      core/          config, database, security
      models/
      schemas/
      routers/
      services/      approval, state, alerts
      planner/       edf, cp_sat, validator, explain
      simulation/    environment, scenarios
      worker/        tasks, mqtt, commands
    migrations/
    tests/
  frontend/
    src/             pages, components, twin, services, types
  simulator/         synthetic MQTT publisher
  firmware/          ESP32, from Phase 5
  contracts/
  docs/
```
