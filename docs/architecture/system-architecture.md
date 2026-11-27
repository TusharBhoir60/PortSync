# System architecture

## Status and principles

PortSync is design-stage. This is the proposed architecture captured in the source documents, with owner constraints made explicit. It is a modular monolith: one FastAPI API process and one worker process, with long CPU-bound work isolated from telemetry ingest as implementation details are finalized.

Architecture invariants:

- PostgreSQL is the authoritative operational store.
- Redis is disposable cache/notification storage and isolated simulation snapshot storage.
- Scheduling is deterministic OR-Tools CP-SAT, bounded by a time limit, and all generated plans pass a shared validator.
- SimPy is responsible for what-if simulation on copied state.
- Plans are proposals; an operator explicitly approves before live reservations are activated.
- Groq is optional and cannot control scheduling.
- MVP uses synthetic telemetry and a simulated gate. No real-world performance claim follows from simulated output.
- Solver scope remains 4 berths, 4 cranes and 16 trucks; operational job cycle target remains 5–7 minutes (source acceptance KPI: ≤7 minutes).

## Logical components

| Component | Responsibilities | Connections |
|---|---|---|
| React/TypeScript dashboard | Records screens, planning review, alerts, analytics and SVG 2.5D twin. | REST + WebSocket to API only. |
| FastAPI API | Authentication, role checks, request validation, CRUD, planning/simulation task creation, approval/rejection, query APIs and WebSocket fan-out. | PostgreSQL, Redis. |
| Worker | Claims durable tasks and command outbox rows; telemetry ingest; planning, simulation and command publishing. | PostgreSQL, Redis, Mosquitto. |
| PostgreSQL | Authoritative records, state, versions, reservations, plans, events, telemetry, tasks, commands and durable simulation runs. | API/worker. |
| Redis | Latest telemetry cache, transient notifications, disposable isolated simulation snapshots. | API/worker. Never source of truth. |
| Mosquitto | MQTT broker for device/simulator telemetry and gate command/ack. | Worker and devices/simulator. |
| Synthetic publisher | Seeded synthetic telemetry and simulated devices for MVP. | MQTT broker. Clearly labels synthetic data. |
| SimPy simulation module | Baseline/disrupted what-if execution from plain copied data. | Worker input snapshot; durable results written by worker to PostgreSQL. No live write path/MQTT. |
| OR-Tools CP-SAT planner | Deterministic bounded scheduling. EDF generates hint and fallback. | Receives normalized planning problem; returns candidate for common validator. |
| Optional Groq adapter | Future advisory-only assistant, if approved. | No scheduling write/control path; detailed interface is unresolved. |

## Trust and authority boundaries

- Browser clients never access PostgreSQL, Redis or MQTT directly.
- API and worker authenticate/authorize users and validate all operational writes.
- Broker enforces TLS, per-device credentials and topic permissions for non-synthetic deployments.
- Only backend worker publishes gate commands; devices validate expiry and duplicate IDs and enforce their safe state locally.
- Simulation receives serializable input snapshots only. It does not receive a database session, live mutation capability or MQTT publish credentials.
- Redis entries can be dropped and rebuilt from PostgreSQL or fresh telemetry; no business decision may rely on a cache value without freshness/authority checks.
- PostgreSQL transaction plus exclusion constraint is the final defense against conflicting active reservations.

## Main workflows

### Plan generation

1. API validates the request and creates an idempotent `PLAN` task in PostgreSQL; return `202 Accepted` with task ID.
2. Worker claims queued task using `FOR UPDATE SKIP LOCKED` and obtains a consistent current-state snapshot and versions.
3. Keep active jobs fixed; select up to the configured 32 ready jobs (assumption).
4. EDF creates deterministic initial assignment; deterministic CP-SAT receives it as a hint and runs within the configured limit (source target 100 ms).
5. Shared validator checks both candidate plans against compatibility, availability, travel, health/fuel freshness, capacity and hard constraints.
6. Choose fewer unassigned jobs, then lower objective. If CP-SAT is absent/invalid, use validated EDF and log fallback.
7. Persist a `PROPOSED` plan, objective/explanations/timings and resource versions in PostgreSQL. Publish transient UI notification through Redis/WebSocket path.

### Plan approval

1. Authorized operator submits approval.
2. API begins a transaction, locks affected rows/resources in stable ID order, checks plan state and recorded versions, and revalidates current rules.
3. A stale or invalid plan fails with conflict; no partial activation occurs.
4. In one transaction, activate reservations, update related state as required, append audit event and enqueue command/outbox entries as applicable.
5. Commit, then notify UI. Device command is published by worker from durable outbox; acknowledgement updates durable command state and event history.

### Telemetry

1. Device or synthetic publisher sends MQTT message.
2. Broker authenticates client and checks topic ACL.
3. Worker validates schema, identity/topic/resource relationship, source-mode, timestamp and deduplication key.
4. Persist accepted reading in PostgreSQL. A newer reading may update Redis latest-value cache.
5. Recompute health/fuel/status and freshness; increment resource version only for status/compatibility-relevant changes, not routine readings.
6. Create/clear alerts and append event as needed; notify connected clients.

### What-if simulation

1. API persists a simulation run/task and requested scenario/seed.
2. Worker copies authoritative state into a versioned input; Redis may hold the temporary isolated snapshot, while PostgreSQL persists durable input/results.
3. SimPy executes baseline and disrupted case with the same seed and planner; simulation code receives only plain data.
4. Save comparison/results to PostgreSQL; notify UI. No live reservations or equipment state are changed.
5. If user requests approval, create a new `PROPOSED` live plan from then-current live data and use ordinary approval flow; do not apply the simulation snapshot directly.

### Recovery and safety

- PostgreSQL task/outbox rows are durable; worker resumes queued work after restart. Stuck RUNNING tasks need a defined retry/failure lease policy.
- Redis loss causes cache/notification/snapshot loss only; durable state is reconstructed or run retried from persisted input.
- Server/network loss must not compromise local gate safe state; safe state is assumed CLOSED in source and needs safety confirmation. Manual override remains available.
- Crane fault during active job alerts and holds queued jobs; operator decides recovery and replan. Low fuel alerts; operator chooses finish or reassign; no new jobs assigned.

## Deployment shape

Proposed local MVP: Docker Compose (assumption) with frontend, API, worker, PostgreSQL, Redis, Mosquitto and synthetic publisher. Production deployment topology, HA, scaling, backup policy, TLS termination and network zones are not specified. Preserve separation between simulated/dev credentials and live device credentials.

## Suggested module layout

The source layout proposal is retained under the project folder:

```text
portsync/
  backend/app/{core,models,schemas,routers,services,planner,simulation,worker}/
  backend/migrations/
  backend/tests/
  frontend/src/{pages,components,twin,services,types}/
  simulator/
  firmware/       # later hardware phase
  contracts/
```

