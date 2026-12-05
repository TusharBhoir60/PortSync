# Development roadmap

**Academic recovery status.** R1 delivered the isolated local environment and role accounts. R2 delivered the guarded rail staging dataset, explicit window renewal and browser verification of a persisted CP-SAT proposal. R3 verified the operator workflow and authorization, exposed validation status, and cleared stale results on eligibility rechecks. R4 added role-specific record management and verified a proposal for a job created through the interface. See the [demo runbook](academic-demo.md).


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

- M4.1 records the proposed CP-SAT service boundary and design-only snapshot/result contract in `docs/modules/cp-sat-optimization.md` and `contracts/optimization.schema.json`. This does not implement a solver; open operational data and policy decisions still block a safe executable assignment model.
- M4.2 assesses current jobs/resources/reservations/yard/dispatch/telemetry data, defines a proposed resource-time model and records missing inputs and blocking product decisions.
- M4.3 adds normalized capabilities, job role requirements, approved duration profiles, resource availability windows, audit-backed management APIs and a conservative read-only eligibility preflight. It does not add CP-SAT; capability/duration/clearance/calendar policies and production input data still need approval.
- M4.4.1 adds the pure OR-Tools CP-SAT single-role scheduling model and a read-only adapter that gates solver input through M4.3 eligibility. It emits proposals only and does not expose a scheduling API or write assignments/reservations. Operational input data, canonical eligibility, and an approved deadline-policy source remain open.
- M4.4.2 adds independent solution validation, status handling, whole-second interval hardening and objective/bound reporting. The next review should resolve policy/data blockers before any scheduling API integration; the 100 ms solve target remains unmeasured and requires an agreed workload and machine.
- M4.5.1 implements sequential lexicographic unassigned-job and explicitly requested tardiness stages, records per-stage status/value/bound, and reports when optimality is not established. Resource idle time remains skipped until its calendar and measurement semantics are defined.
- M4.5.2 adds bounded seed/worker controls, shared stage budgets, separate timing metadata and a repeatable labelled synthetic benchmark harness. Initial single-run small/medium cases reached OPTIMAL; the 60-job synthetic case returned FEASIBLE with 59 unassigned at its budget. This is not production performance evidence; benchmark workload approval remains open.
- M4.6.1 defines a design-only authenticated optimization proposal API at `/api/operations/scheduling/optimization`, with a separate client request schema that accepts job IDs, horizon and supported objective/solver configuration but no client-authored operational snapshot. The proposed route uses a read-only repeatable-read snapshot, closes it before pure CP-SAT, and returns only independently validated proposals. Role, horizon, request timeout/concurrency and the 32-vs-100 job-window policy remain open; no endpoint is implemented.
- M4.6.2 implements the synchronous read-only endpoint at `/api/operations/scheduling/optimization`. It enforces `PORT_OPERATOR`, 32 jobs, a seven-day horizon, a 2-second default/5-second maximum budget, one active solve per process, and disables client soft-deadline references. It closes a read-only repeatable-read snapshot before pure CP-SAT and returns only independently validated proposals. The concurrency guard is not distributed.
- M4.6.3 verifies the endpoint against an isolated PostgreSQL database, including concurrent state changes during snapshot extraction, read-only enforcement, transaction cleanup, HTTP failure mapping, admission rejection/release, and process-local lock behavior. The response now separates route-handler `request_elapsed_ms` from solver/search durations. Synchronous solver work is not promptly interruptible after client disconnect, and the solver budget does not guarantee the total HTTP response duration.
- M4.7.1 defines the frontend optimization proposal workflow. M4.7.2 adds `GET /api/auth/me` and verified identity/role state in `AuthContext`; future optimization UI visibility must require the exact verified `PORT_OPERATOR` role, while backend authorization remains authoritative. M4.7.3 implements the read-only optimization workspace gated by the verified `PORT_OPERATOR` role. Timeout reason and same-snapshot job summaries remain absent from the API contract.
- M4.8.1 records the account lifecycle design; M4.8.2 implements backend registration, status migration, ADMIN approval/rejection/deactivation/reactivation, normalized-email uniqueness, auth status enforcement, rate limits, and transition audit events. M4.8.3 adds public registration and verified-ADMIN account-management pages using those existing APIs. Pending users receive no operational token, and user lifecycle operations cannot remove the last active ADMIN. Remaining work: email verification/notification infrastructure, operational verification of production secret provisioning and trusted proxy/rate-limit configuration, audit-table immutability, and immediate revocation of already-open WebSockets (currently checked every 30 seconds).
- M4.8.4 verified the registration → pending → administrator approval/role assignment → authenticated login/verified identity journey in the local Compose PostgreSQL/Redis environment and current browser UI. Rejection, disablement, reactivation, duplicate registration, ADMIN-only UI access, Redis-backed rate limits, bootstrap, and the last-active-ADMIN safeguard were also verified (the latter via backend tests on a fresh disposable PostgreSQL database). Local disposable records were removed; production deployment and secret provisioning remain unverified.
- M4.9.1 fixes stale frontend readiness state by polling the existing dependency endpoint every 30 seconds with bounded requests. Local Redis failure and recovery were exercised through the real backend and frontend proxy: liveness stayed healthy, readiness accurately reported Redis unavailable, then recovered after Redis restarted. Full backend/frontend regression suites and Docker builds passed; see `docs/modules/service-health.md`.
- M4.9.2 rebuilt/recreated only the backend and frontend Compose containers, verified the browser readiness transition through a real Redis outage/recovery, and exercised local registration, role gating, account approval/rejection/deactivation/reactivation. The empty local job set prevented a real proposal run; operational write workflows were intentionally not performed. Fixed a shared pagination total defect and verified with a PostgreSQL regression test. Existing volumes/data were preserved; see `docs/modules/service-health.md` and the M4.9.2 progress entry.
- M4.9.3 hardens the Redis-backed login/registration limiter with a bounded shared process-local pool, fail-closed 503 behavior, sanitized failure diagnostics, recovery of counters without expirations after transient script failures, and regression coverage. Readiness `PING` alone does not verify Redis ACL permissions for `EVAL`, `INCR`, `TTL`, and `EXPIRE`; deployment ACL compatibility remains an operational check. No Redis service configuration or production data is changed.
- R5 (`academic_rail_v1`, academic-only): adds explicit `PORT_OPERATOR` approval of single-job synthetic proposals (`POST /api/academic/plans`, migration `0005_academic_proposal_key`), logical simulation clock execution (`step`/`start`/`complete`/`cancel` for `PLANNED` only), `protect_assignments` mutation guards, and `CUSTOMS_DISPATCH` simulated rail handoff releasing yard occupancy without issuing physical equipment or MQTT commands. Non-academic production multi-resource planning and telemetry/dependency gates remain outside R5 scope.
- Add objective, explanations, unassigned-job reasons and on-demand alternatives.
- Benchmark CP-SAT vs EDF and nearest-available on identical seeded inputs; report run-level results, uncertainty and machine/configuration.
- Preserve 4 berth / 4 crane / 16 truck scope and target job cycle.

**Exit:** canonical eligibility, resource requirement semantics, calibrated durations/capabilities, required calendars/dependencies/telemetry gates, objective and bounded horizon are approved and represented; no invalid plans in 30 seeded runs; latency target measured against agreed workload/machine; fallback is observable. This is a simulated benchmark, not real-world validation.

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

