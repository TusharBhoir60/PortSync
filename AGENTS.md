# PortSync contributor and agent guide

## Project description

PortSync is a design-stage port resource platform for planning and tracking container moves across berths, cranes, trucks, yard slots and dispatch. The project scope includes 4 berths, 4 cranes and 16 trucks. Plans are recommendations: an authorized operator reviews and approves them before live reservations or gate actions are applied. A 2.5D twin presents persisted operational state. The MVP uses labelled synthetic data and simulated devices; simulator output is not evidence of real-world performance.

The target operational job cycle is 5–7 minutes. The existing PRD defines the measurable success threshold as a cycle of at most 7 minutes from approved job/container ready for pickup to set-down. Whether 5 minutes is a lower bound, a separate aspiration, or merely descriptive remains unresolved; do not change this target without a recorded decision.

## Technology stack

- Web: React, TypeScript, Vite, Tailwind CSS, SVG-based 2.5D twin.
- API and worker: Python, FastAPI, one API process and one worker process (modular monolith).
- Data access/migrations: SQLAlchemy and Alembic are proposed assumptions pending confirmation.
- Authoritative database: PostgreSQL with `btree_gist`; schema changes use migrations.
- Cache and isolated simulation snapshots: Redis. Redis is disposable and is never authoritative.
- Device messaging: Mosquitto MQTT; only backend services publish gate commands.
- Scheduling: deterministic OR-Tools CP-SAT. EDF provides an initial hint/fallback; all output passes the same validator.
- What-if simulation: SimPy operating only on copied input state. Simulation cannot access live write paths or MQTT publish credentials.
- Tests: pytest, Vitest and Playwright are proposed assumptions. Local environment: Docker Compose is a proposed assumption.
- Groq is optional. It must not decide, modify, approve or control scheduling. Any future use is advisory and must be kept outside the deterministic scheduling decision path.

Pin exact dependency versions when scaffolding. The actual authoritative documentation is under `docs/`; legacy/source materials are under `portsync/docs/` and `portsync/contracts/` until they are deliberately consolidated.

## Architectural rules

1. Keep a modular monolith: API and worker are separate processes with explicit module boundaries; do not introduce services or infrastructure without a decision.
2. PostgreSQL is the source of truth for operational state, plans, audit events, tasks, commands and durable simulation inputs/results.
3. Redis may hold latest-value cache entries, live notifications and disposable, isolated simulation snapshots only. Its loss must not lose authoritative data.
4. The planning scope remains exactly 4 berths, 4 cranes and 16 trucks unless a documented scope decision changes it.
5. Use deterministic OR-Tools CP-SAT with a bounded search budget. Use the same validator for EDF and CP-SAT results. Solver results must never bypass operator approval.
6. SimPy owns what-if execution. Simulation receives plain copied data and cannot mutate live tables or publish MQTT messages.
7. The browser communicates with the backend through REST and authenticated WebSocket only; it never connects directly to MQTT.
8. Only the backend publishes gate commands. Gate/device safety behavior must not depend on server availability.
9. Live mode rejects synthetic telemetry. Synthetic values and simulator-derived metrics must be visibly labelled.
10. Stale or missing required equipment readings block new assignments. Do not weaken this safety rule through defaults or fallback behavior.
11. Keep shared message and database contracts in `portsync/contracts/` authoritative until an explicit migration/consolidation updates references.

## Coding conventions

- Use IDs consistently across database, API, MQTT and UI: berths `B1`–`B4`, cranes `C1`–`C4`, trucks `T01`–`T16`. Normalize legacy `T-04` to `T04` at ingestion.
- Store and exchange timestamps in UTC using ISO 8601. Convert to local time only for display.
- Use the uppercase status enumerations in `docs/architecture/database-design.md` and the source schema. State transitions are explicit and validated server-side.
- Include units in field names where practical (for example `fuel_pct`) and preserve documented units in telemetry contracts.
- Keep thresholds, weights, solver limits and other operational tunables in validated configuration, not scattered literals. Defaults marked assumed must remain visible as assumptions.
- Keep business rules in backend domain/service modules, not UI handlers or database triggers unless the design is amended.
- Add structured logs with request, plan, command and task identifiers where relevant. Never log secrets or credentials.

## Database rules

- PostgreSQL is authoritative. Redis data is reconstructible or disposable.
- Evolve schema through Alembic migrations; do not edit an already-applied migration. Treat `portsync/contracts/schema.sql` as the current baseline for the first migration unless replaced by a reviewed contract.
- Never disable or bypass the ACTIVE reservation exclusion constraint. Reservation periods are half-open `[start, end)`; adjacent reservations may touch.
- Approval, version checking, reservation activation, audit event creation and command enqueueing must be atomic in one PostgreSQL transaction.
- Use row locks for mutable capacity/approval paths. Lock multiple resources in stable ID order. Claim tasks/outbox rows with `FOR UPDATE SKIP LOCKED`.
- Events are append-only; application credentials must not update or delete them. Every state change and actor decision writes its event in the same transaction.
- Enforce uniqueness/idempotency in the database as well as application logic. Keep telemetry partition creation ahead of data arrival; default partition is only a safety net.
- Do not keep long solver or simulation work inside a database transaction. Redis loss must not invalidate durable results.

## API rules

- All routes except login require authentication. Enforce role authorization on the server for every write; deny by default.
- Use REST for commands/queries and authenticated WebSocket for notifications. A reconnecting UI reloads current state through REST.
- Follow the shared error envelope `{"code":"...","message":"...","details":{}}` and documented HTTP semantics. Use `409` for stale/conflict/invalid state and `422` for request validation.
- Add idempotency keys to plan, command and simulation creation where specified. Repeated requests must not repeat side effects.
- Do not expose MQTT or device credentials to the browser. Validate payload schema, device/resource/topic binding, timestamps, sequence and source on ingest.
- API handlers should validate input and delegate domain operations; never treat a submitted plan or UI-computed state as trusted.
- Approval always rechecks versions and constraints against current authoritative state.

## Testing requirements

Follow `docs/testing/test-plan.md`. Add or update tests for each behavior change; do not claim simulated tests or benchmark results are real-world results. Exercise database constraints using PostgreSQL-compatible test infrastructure rather than an in-memory substitute when verifying exclusion/locking behavior.

Required coverage includes authorization, state transitions, audit atomicity, reservation overlap and adjacency, stale-plan/concurrent approval behavior, idempotency/outbox restart behavior, telemetry validation/freshness/source handling, planner hard constraints and timeout fallback, deterministic solver configuration, simulation repeatability/isolation, and UI reconnect/source labels. Report latency with machine/configuration and distinguish measured implementation results from design targets.

## Security requirements

- Hash passwords with a maintained password-hashing library and use expiring sessions.
- Keep secrets out of source control. Supply runtime secrets via environment/secret management; `.env` is ignored.
- Use MQTT TLS, per-device credentials, topic-level authorization and a revocation process.
- Apply least privilege to database/application roles. The application role cannot rewrite audit history.
- Protect against replay, duplicate and expired commands. Devices reject repeated/expired command IDs even after restart and have synchronized clocks.
- Keep simulation credentials and interfaces incapable of live writes or command publishing.
- Log denied actions and security-relevant decisions without logging secret material.

## Development workflow

1. Read the relevant architecture document and source module specification before changing a module.
2. Resolve conflicting/missing contract details in `docs/architecture/decisions.md` before relying on a guess. Preserve explicit assumptions and ask for a decision where needed.
3. Change shared contracts first in a separately reviewable change, then update implementation and documentation consistently.
4. Implement schema changes with migrations; update API/data-flow documentation when behavior changes.
5. Add tests alongside the behavior change and run the relevant test suite plus required acceptance checks.
6. Record meaningful decisions and update `docs/development/progress.md` and roadmap status as work advances.
7. Review generated plans, logs, UI labels and benchmark reports for truthful distinction between synthetic, simulated and live data.

## Prohibited shortcuts

- Do not create application code before requirements and contracts are resolved enough to implement safely.
- Do not invent domain rules, compatibility values, sensor calibration, timing distributions, role mappings or operational measurements.
- Do not present generated/simulated results as observed port performance.
- Do not replace PostgreSQL authority with Redis or disable the reservation exclusion constraint.
- Do not allow an optimizer, optional Groq integration, simulator, UI or device to approve a plan or initiate uncontrolled live scheduling.
- Do not use nondeterministic solver settings for the required deterministic CP-SAT scheduling path.
- Do not bypass the common plan validator, stale-state/version checks, operator approval, audit logging, idempotency, or safety interlocks.
- Do not let simulation open live database sessions, mutate live state or publish MQTT commands.
- Do not allow the browser to connect directly to MQTT or embed credentials in frontend code.
- Do not commit secrets, silently change a documented assumption, or hide missing/stale/synthetic data behind fabricated defaults.
