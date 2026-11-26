# PortSync requirements

## Source basis and confidence

This document consolidates the available project materials in `portsync/docs/`, `portsync/contracts/`, `portsync/README.md` and `portsync/CLAUDE.md`, together with the explicit constraints in the project-owner request. No `docs/source/` directory, presentation, project summary, or other supplied files were present at review time. The materials describe a design-stage project with no application code.

Labels used below:

- **Documented**: explicitly stated in supplied project materials.
- **Owner constraint**: explicitly required in the current project request.
- **Assumption**: source marks it `(A)` or leaves it unconfirmed.
- **Open**: insufficient detail to implement or verify without a decision.

## Product and scope

- **Documented:** PortSync centrally plans and tracks container moves across berths, cranes, trucks, yard and dispatch to reduce waiting, conflicts, idle resources and delay propagation.
- **Documented:** MVP uses synthetic data; gate commands run against a simulated device. Physical sensors, external integrations and automatic equipment control are out of MVP scope.
- **Owner constraint:** solver scope is 4 berths (`B1`–`B4`), 4 cranes (`C1`–`C4`) and 16 trucks (`T01`–`T16`).
- **Owner constraint:** preserve the operational target of 5–7 minutes. The source PRD formalizes the metric as “at most 7 minutes” from an approved job's container being ready for pickup to set-down. The lower edge and treatment of cycles under 5 minutes are open; this document does not reinterpret them.
- **Documented:** only an operator-approved plan changes live reservations; gate actions require authorized operator action.
- **Owner constraint:** PostgreSQL is authoritative; Redis is cache and isolated simulation snapshot storage; OR-Tools CP-SAT is deterministic; SimPy runs what-if simulations; Groq is optional and cannot control scheduling.

## Functional requirements

| ID | Requirement | Evidence / acceptance |
|---|---|---|
| FR-01 | Authenticate users and enforce roles server-side. | Forbidden action is refused and logged. Role-to-resource ownership mapping is unresolved. |
| FR-02 | Register vessels and visits; update ETA, arrival and departure. | ETA changes update berth proposal; visit state follows documented states. |
| FR-03 | Maintain resources, compatibility, containers, yard slots and dispatch records. | Persistent records, validated state changes and event history. |
| FR-04 | Represent one container move as a job with release/deadline and lifecycle. | At most one open job per container per source schema. |
| FR-05 | Propose berth allocation for a visit and reserve one berth for its stay. | Re-evaluate on ETA change. Duration/end-of-stay rules are incomplete. |
| FR-06 | Generate an EDF plan and a bounded OR-Tools CP-SAT optimized plan. | Same validator checks both; explain assignments and unassigned jobs. |
| FR-07 | Keep active jobs fixed; plan up to the next 32 ready jobs. | 32-job window is an assumption and needs validation. |
| FR-08 | Require operator approval or rejection. | Stale plan cannot be approved; approval is transactional and revalidates current state. |
| FR-09 | Show operational state, alerts, KPIs and event history. | API/WebSocket updates; reconnect reloads through REST. |
| FR-10 | Provide an SVG 2.5D twin with selectable visits/resources/containers. | Uses API state and stable database IDs; displays stale and synthetic labels. |
| FR-11 | Ingest synthetic MQTT telemetry for 4 cranes and 16 trucks; allow injected faults, gaps, duplicates and delay. | Synthetic readings labelled; live mode rejects synthetic source. |
| FR-12 | Raise/clear alerts for safety and operational conditions. | One alert per active condition; clear when condition ends. Threshold values include assumptions. |
| FR-13 | Run crane-failure and low-fuel what-if scenarios. | Baseline and disruption use same seed and planner; results saved; live state unchanged. |
| FR-14 | On simulation approval, create a new PROPOSED plan from current live state. | It goes through normal validation and approval. |
| FR-15 | Publish gate commands through backend outbox and process acknowledgements. | Unique command ID, expiry, duplicate/expiry protections, simulated gate in MVP. |
| FR-16 | Provide explanations for unassigned jobs and on-demand alternatives. | Specific rejecting rules where determinable; `NO_FREE_SLOT` for time contention only. |
| FR-17 | Optionally integrate Groq for advisory assistance. | Owner constraint: cannot control scheduling. Exact feature, data access and safeguards are unspecified; not an MVP requirement in the source PRD. |

## Hard planning constraints and business logic

- A resource cannot serve overlapping active reservations; berth holds at most one visit, crane/truck handles one job at a time.
- Job starts no earlier than release. Truck must have enough travel time from previous set-down to next pickup.
- Crane, berth, container size/weight and compatibility must match; destination slot or bay has capacity.
- A crane must have health at least 60% and fresh readings to receive new jobs. Returning from fault requires health at least 65% and confirmation.
- A truck requires fuel at least 20% and a fresh reading.
- Stale/missing required equipment telemetry blocks new assignments. Source assumes 10 seconds freshness.
- `portsync/.env.example` also configures yard congestion above 85% occupancy, ship delay 15 minutes past ETA without arrival, and command expiry after 30 seconds. These are defaults/assumptions, not validated operating limits.
- Active jobs remain fixed during replanning. Only `ACTIVE` reservations block overlap and time ranges are half-open `[start, end)`.
- Every candidate from EDF or CP-SAT passes the same validator. On solver no-solution/invalid result, validated EDF is used and fallback logged. Jobs that neither can place stay unassigned and raise an alert.
- Approval compares resource versions used by the plan and atomically activates reservations, records the event, queues any command, then commits.

## Optimization requirements

- **Owner constraint:** deterministic OR-Tools CP-SAT is the scheduling optimizer. Configure deterministic search (source test notes suggest one search worker); set a bounded search limit. Source specifies 100 ms.
- EDF creates a feasible-priority hint and deterministic fallback: earliest deadline, then compatible crane/truck pair with earliest finish, tie-break by lowest ID.
- Candidate ordering: fewer unassigned jobs first, then lower objective `J`.
- Proposed objective: `J = 0.45*T + 0.30*I + 0.25*F + 2*U`, with `T=min(1, mean assigned cycle / 14 min)`, `I=idle share`, `F=empty truck travel / summed longest possible empty travel`, and `U=unassigned count`. Weights/normalization are source assumptions; the 14-minute scale appears inconsistent with the 5–7 minute goal and needs review. Scale to integers. Zero-denominator terms are defined as 0.
- CP-SAT time limit: 100 ms (**documented blueprint-derived target**). End-to-end planning request to saved plan: p95 ≤500 ms (**assumption**). Benchmark on named hardware.
- Planning horizon/window length, idle-share denominator, travel-time model, integer scaling and optimality/feasibility acceptance are open.
- No utilization or KPI improvement is guaranteed by the design. Benchmark outputs are simulated unless measured in a real pilot.

## Simulation requirements

- SimPy runs baseline and disruption cases from copied input, using the same seed and planner for fair comparison.
- MVP scenarios: C2 health at 42%, T04 fuel at 14%.
- Results include run ID, description, seed, initial/changed state, allocations, turnaround, job cycle, idle share, yard dwell, fuel term, failed constraints, alternative allocation, percentage change and run time. Percentage change is unavailable if baseline is zero.
- Target is under 2 seconds from snapshot to results (**target; benchmark evidence absent**).
- Simulation cannot access a live database session, mutate authoritative live state, or have MQTT publish credentials. Redis snapshots are isolated/disposable; durable inputs/results belong in PostgreSQL.
- Arrival surge, yard congestion and sensor-failure scenarios are later-release items, not MVP requirements.

## IoT and hardware requirements

- MVP: Mosquitto MQTT plus seeded synthetic publisher, 4 cranes and 16 trucks, with optional simulated gate. No physical sensors in MVP.
- Telemetry topics: crane vibration/temperature/current; truck fuel/location; gate RFID; gate command and ack topics are in `docs/architecture/api-specification.md`.
- Schema fields: device ID, resource ID, sequence, UTC timestamp, metric, value, unit and source. Validate schema and topic/resource binding. Reject timestamps >5 seconds in the future (assumption); retain late replay without replacing latest value; deduplicate by device/sequence/timestamp.
- Candidate hardware (later): ESP32, RC522, JSN-SR04T, MPU6050, DS18B20, ACS712, NEO-6M and SX1262 LoRa fallback. Electrical suitability, calibration, enclosures, power, relay and bill of materials are not established.
- Firmware expectations: persist sequence/recent command IDs as needed, synchronize time, reconnect with backoff, report offline state, keep credentials out of source control.
- Real telemetry requires MQTT TLS, per-device credentials, topic ACLs and revocation. Gate must reach safe state without server; “closed” is an assumption and needs safety confirmation.

## Non-functional requirements

| Category | Requirement / target | Status |
|---|---|---|
| Authority/durability | PostgreSQL authoritative; Redis loss does not lose state. | Owner constraint + documented. |
| Determinism | Scheduling uses deterministic CP-SAT configuration. | Owner constraint; exact OR-Tools version/configuration open. |
| Performance | Solver ≤100 ms; plan request p95 ≤500 ms; simulation <2 s; telemetry 44 msg/s sustained; window 32 jobs. | Mixed documented targets and assumptions; machine and full workload unspecified. |
| Reliability | Approval in one transaction; outbox, unique ID, expiry/ack; duplicate effects suppressed; workers resume queued tasks; stuck RUNNING tasks retried or failed. | Documented. Retry policy/open. |
| Security | Expiring sessions, password hash, server-side roles, MQTT TLS/ACLs, secrets external, least privilege. | Documented; concrete session/auth policy open. |
| Safety | Device safe state independent of server; manual override; no automatic crane/truck control. | Documented; gate safe state assumption needs confirmation. |
| Auditability | Append-only events; actor/action/target/time; logs include request/plan/command/task IDs. | Documented. |
| Retention | Raw telemetry 7 days; summaries longer (period TBD); events retained for pilot. | Assumptions/incomplete. |
| Availability/recovery | PostgreSQL backup and restore test before physical pilot. | Documented; RPO/RTO and HA target not set. |
| Maintainability | Modular monolith; migrations; contract-first updates; exact dependency versions pinned on scaffold. | Documented. |
| Usability | Stale/synthetic display labels, resource status text/icon not color alone, reconnect behavior. | Documented. |

## Unresolved specifications

1. Meaning of GOES and blueprint labels (RFID capacity, shift blocks).
2. Exact 5–7-minute acceptance interpretation; PRD only sets ≤7-minute KPI.
3. Resource/yard/berth compatibility matrices and size/weight limits.
4. Handling, berth occupancy, crane operation, truck travel and return times; time distributions and units.
5. Objective `I` window and denominator; objective weight/source validity and the 14-minute scale.
6. Normal/critical crane sensor values, calibration, MPU6050 conversion to mm/s, sample/filter procedure.
7. Fuel consumption model and whether reserve/safety margin is needed.
8. Required telemetry metrics per resource and stale/freshness semantics across metrics.
9. Fault recovery confirmation actor and transitions, including in-progress work recovery.
10. Yard capacity semantics for multiple containers, destination bay capacity and dispatch lifecycle.
11. Role ownership mapping, user provisioning and session/authentication specifics.
12. Gate identity/action authorization, safe-state confirmation, physical interlocks and manual override details.
13. API request/response schemas, pagination/filtering, WebSocket auth/replay limits, idempotency scope/retention.
14. Database support/version, partition scheduler/retention implementation, backup/RPO/RTO and deployment topology.
15. Schedule/team/owners/budget and acceptance machine for performance targets.
16. Optional Groq capability, model/provider, data boundaries, user disclosure and failure behavior; it must remain outside scheduling control.
17. Hardware BOM, power, wiring, calibration, enclosures, gate relay and local radio regulatory confirmation.
18. Confirm the configured yard congestion and delayed-ship alert thresholds and command expiry against operating policy.

## Conflicts and incomplete source specifications

- The request points to `docs/source/`, but that directory is absent. The available source set is `portsync/docs/` and `portsync/contracts/`; no presentation or summary file was found.
- Source PRD says “at most 7 minutes”; owner request says preserve “5–7 minute operational target.” The 5-minute side has no acceptance definition. Keep both statements visible pending decision.
- Objective cycle scale of 14 minutes is not aligned transparently with the 5–7-minute target. It is an assumed scale, not a validated requirement.
- Source has Mosquitto in the stack and LoRa only as a later hardware fallback; exact bridge/topology is not defined.
- `schema.sql` uses `gen_random_uuid()` but does not declare the required PostgreSQL extension/version assumptions; it creates `btree_gist` only.
- `schema.sql` does not contain task completion timestamps, task error field, telemetry one-minute summaries, alert entity, device registry, resource compatibility semantics, or explicit command-payload/outbox publishing lease. Some may be represented in JSON/events but are not specified.
- Endpoint list exists, but schemas, query behavior, pagination, WebSocket replay, auth flow and role matrix are incomplete.
- “One worker process” conflicts slightly with the plan to isolate long solver/simulation work in a process pool; the worker deployment/process model needs definition.
- Performance values (100 ms, 500 ms, 2 s, 44 msg/s, 32 jobs) mix blueprint targets and assumptions without a single benchmark machine/workload definition.

