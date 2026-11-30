# Development roadmap

Dates, owners, budget and team assignments are not set in the source material. Phase order follows the supplied roadmap; MVP ends at Phase 4.

## Phase 0 — resolve requirements and prove rules

- Confirm open decisions listed in `docs/architecture/requirements.md` and `docs/development/decisions.md`.
- Define sample vessels, containers, compatibility and travel/handling times; seed exactly 4 berths, 4 cranes and 16 trucks.
- Hand-work at least one end-to-end plan and agree the 5–7-minute KPI interpretation while preserving source PRD's ≤7-minute measure.
- Specify deterministic solver configuration, objective normalization/window and benchmark machine.
- Specify API payload contracts and role matrix before implementation.

**Exit:** reviewed data/contract set; a hand-checked schedule matches agreed constraints; unresolved safety-critical choices have owners and no implementation depends on silent assumptions.

## Phase 1 — foundation

- Scaffold React/TypeScript/Vite/Tailwind, FastAPI, worker and local environment; Docker Compose is an assumption to confirm.
- Pin versions; implement first database migration from `portsync/contracts/schema.sql` after PostgreSQL/extension decisions.
- Implement authentication, roles, append-only event log and migration pipeline.
- Establish pytest/Vitest/Playwright pipeline (test tooling is assumed).
- Add contract validation and basic local synthetic environment.

**Exit:** migrations apply cleanly; roles and audit behavior pass tests; PostgreSQL exclusion constraint is verified.

## Phase 2 — core operational loop

- Implement records APIs/screens for vessels, visits, resources, containers, yard, jobs and dispatch.
- M3.9.1 implements MQTT telemetry ingestion, contract validation, PostgreSQL persistence, duplicate/late handling, and a labelled seeded publisher. Freshness alerts and downstream planning enforcement remain pending.
- Implement shared validator and deterministic EDF fallback.
- M3.11.1 adds a read-only operational validation foundation; EDF and any enforcement of currently undefined timing/compatibility rules remain pending review and contract decisions.
- M3.11.2 adds a read-only EDF priority ordering over requested pending, ready jobs; this is not an execution-feasible plan, and eligibility/window assumptions remain open.
- M3.11.3 adds per-job explanations, structured unresolved constraints, separate ordering/validation/feasibility states, and a read-only repeatable-read database snapshot. No executable schedule is claimed.
- Implement plan proposal, versioning, approval transaction and command outbox with simulated gate.
- Implement authenticated WebSocket notifications and basic dashboard.
- M3.10.1 adds the backend resource-state event contract, best-effort Redis Pub/Sub and authenticated resource-state WebSocket foundation. M3.10.2 connects the digital twin, resynchronizes from REST after reconnect, and exposes stream connection status. M3.10.3 verifies the local Compose path and recovery behavior; implementation is awaiting review, with production deployment verification still pending.

**Exit:** vessel-to-container-completion flow works with labelled synthetic messages; stale, duplicate, forbidden and concurrent approval cases are handled safely.

## Phase 3 — optimize

- Add deterministic OR-Tools CP-SAT with EDF hint, 100 ms bounded search target and shared validator.
- Add objective, explanations, unassigned-job reasons and on-demand alternatives.
- Benchmark CP-SAT vs EDF and nearest-available on identical seeded inputs; report run-level results, uncertainty and machine/configuration.
- Preserve 4 berth / 4 crane / 16 truck scope and target job cycle.

**Exit:** no invalid plans in 30 seeded runs; latency target measured against agreed workload/machine; fallback is observable. This is a simulated benchmark, not real-world validation.

## Phase 4 — simulate and show (MVP completion)

- Implement isolated SimPy what-if runs for C2 at 42% health and T04 at 14% fuel.
- Persist baseline/disrupted inputs and results; guarantee same-seed comparisons and no live state mutation.
- Build SVG 2.5D twin and dashboard display for data source, freshness and alerts.
- The frontend schematic foundation includes infrastructure, vessel/berths, cranes, yard capacity slots, trucks, a schematic equipment detail panel, and bounded SVG zoom/pan without changing the logical viewBox.
- M3.8 binds crane and truck overlays to the existing Resource API snapshot using explicit ID/type mappings and distinguishes incomplete or stale snapshots. M3.10.2 adds persisted resource-state event consumption; WebSocket freshness alerts remain pending.
- Allow conversion of simulation to a new proposed plan from current state, then normal approval.

**Exit:** scenario tests pass, runs meet under-2-second target on documented hardware, authoritative live state remains unchanged, twin renders current API/WebSocket state. Synthetic/simulated data stays clearly labelled.

## Phase 5 — hardware (later release)

- ESP32 plus RC522 prototype, then other sensors and LoRa fallback only after electrical, calibration and regulatory checks.
- Verify duplicate RFID suppression, sequence persistence, time sync, reconnect/backoff, offline reporting and command replay protection.

**Exit:** device reconnect/duplicate/offline tests pass and hardware suitability is reviewed. Prototype parts are not production approval.

## Phase 6 — pilot readiness (later release)

- Add remaining sensors/LoRa, failover and restore procedures, backup verification and written safety review.
- Confirm safe gate behavior without server and manual override; complete operational training and access review.

**Exit:** written safety approval and successful restore test before any physical pilot.

## Dependencies and sequencing

Contract and safety decisions precede database/API implementation. Database foundation and auth precede operational records. Shared validator and telemetry quality precede optimization. Approval/outbox precedes any live device integration. Simulation isolation precedes scenario UI. Physical hardware remains outside MVP and requires a separate safety gate.

