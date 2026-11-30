# CP-SAT optimization architecture, contract and readiness (M4.1/M4.2)

## Status and scope

M4.1/M4.2 established the solver architecture and design contract. M4.3 added the scheduling data tables and a read-only eligibility preflight, but did not implement a solver, resource assignment, or persisted plan. The JSON contract definitions in [`contracts/optimization.schema.json`](../../contracts/optimization.schema.json) remain design artifacts, not a runtime API contract. In particular, the contract and preflight must not imply that PortSync can currently produce an executable schedule.

The existing `POST /api/operations/scheduling/edf` remains unchanged: it creates a deterministic priority ordering for caller-supplied jobs, using the shared validator and a PostgreSQL repeatable-read snapshot. It does not assign resources, estimate durations, create reservations, or establish deadline feasibility.

## Proposed architecture

Keep database access, domain validation, solver construction, and API concerns separated:

1. **Snapshot adapter (backend/API or worker boundary):** read PostgreSQL in one read-only `REPEATABLE READ` transaction; collect the requested jobs and the operational rows needed to assess them; record `data_snapshot_at` and the versions available on mutable records. Run the M3.11.1 validator against this same transaction/snapshot. Return a plain, validated input object. The solver receives no SQLAlchemy session, Redis client, MQTT client, or write capability.
2. **Pure optimization service:** accept the normalized contract, build a CP-SAT model, use the existing EDF order as a hint only after the common eligibility/validation policy is agreed, apply explicitly configured deterministic parameters and a bounded solve budget, then return a structured result. Keep OR-Tools types inside this module; convert results to contract primitives before returning.
3. **Result validation:** run the shared operational validator on any candidate assignments against the captured snapshot. A candidate with invalid or indeterminate blocking checks is not an executable proposal. The approval path, when designed, must re-read and validate current state and versions transactionally; snapshot validation is not approval.
4. **Task/API integration (future):** authenticated API validates and bounds input, then calls the pure service directly only if the agreed runtime budget permits. Otherwise use the existing durable PostgreSQL task pattern. Return a proposal only; an authorized operator decision remains necessary before reservations or commands change.

The solver must be deterministic by configuration, including a reviewed worker count and seed policy, and must stop within a validated configured limit. The documented 100 ms CP-SAT target is a blueprint target, not a measured guarantee. Do not hold a database transaction while solving: finish the snapshot read before solver work. Preserve the source scope of four berths, four cranes, and sixteen trucks.

PostgreSQL remains authoritative. Redis is not a solver input authority, durable queue, or result store. The solver has no write access to operational tables, event history, reservations, or MQTT. No solver output is an approved plan.

## Problem definition

### Supported facts and constraints

| Item | Evidence in current model or approved project requirements | M4.1 treatment |
|---|---|---|
| Job identity and container reference | `Job.id`, `container_id`; one open job per container is enforced by a partial unique index. | Include in snapshot and validate reference. |
| Job lifecycle and times | `status`, `release_at`, `deadline_at`, nullable `ready_at`; database requires `deadline_at > release_at`. | Include verbatim. Do not infer processing or completion time. |
| Current EDF preview eligibility | M3.11.2 includes only requested `PENDING` jobs with `ready_at` set. | Preserve only for the existing EDF preview. Canonical CP-SAT eligibility still needs approval. |
| Resource identity/state | Resource ID, type, status, nullable health/fuel, JSON position, version. | Include identity, type, status and version. Nullable readings stay nullable; position is not interpreted as facility coordinates. |
| Reservation interval | Reservation is owned by exactly one job or visit; interval is finite, nonempty, half-open `[start,end)`. Only `ACTIVE` reservations participate in the database overlap exclusion constraint. | Existing active reservations are fixed occupancy inputs. Proposed intervals must use the same half-open convention if/when durations are defined. |
| Active reservation exclusivity | PostgreSQL GiST exclusion prevents overlapping ACTIVE intervals for the same resource. | Confirmed hard constraint for candidate intervals, subject to approval-time revalidation. |
| Existing validator | Checks references, selected resource availability (`AVAILABLE`), existing/proposed overlap, yard capacity and the supported RAIL bay type condition; reports unassessed rules. | Run as common preflight and candidate validator. Preserve `INDETERMINATE`; never convert it to valid. |
| Yard capacity | `capacity`, `occupied` with `0 <= occupied <= capacity`; container-to-slot reference exists. | Snapshot the persisted values. Do not infer item/size compatibility or future capacity release times. |
| Dispatch | Mode/status, optional bay, destination text and timestamps; API verifies a supplied RAIL bay is a `RAIL_BAY`. | Snapshot known records, but do not use dispatch to derive resource duration or compatibility. |
| Vessel visit | ETA, optional ATA/departure, status and version; departure cannot precede arrival. | Snapshot facts. No berth stay interval can be derived from ETA alone. |
| Operator approval | Project rule: solver/planner output is a recommendation; approval precedes live reservation changes or gate actions. | Any future result remains proposed and read-only. |

The current model does **not** support resource assignment to jobs directly. Resource usage is represented through plans and reservations. The database supports checking that known time intervals do not overlap; it does not provide durations needed to create those intervals.

### Decisions that remain unresolved

These are not model constraints until product/operations owners settle their definitions and the supporting state exists:

- Job-to-crane/truck/berth/yard/dispatch compatibility, including the semantics and direction of rows in the `compatibility` table and its JSON `limits`.
- Job dependency/precedence representation and whether dependencies are hard constraints.
- Handling, load/set-down, travel, queue, repositioning, berth-stay and reservation durations, units, and whether values vary by resource/container.
- Planning horizon policy, candidate selection/window and the documented 32-job assumption. The EDF API's 100-ID request bound is only an API bound.
- Shift calendars, maintenance windows, resource working calendars, and whether AVAILABLE status alone means usable throughout a horizon.
- Required telemetry metrics, freshness windows, health/fuel thresholds and how readings are bound to a planning snapshot. Current resource snapshots have no per-reading timestamps; source thresholds are assumptions, not approved operating rules.
- Yard slot/container compatibility, capacity release timing, dispatch bay occupancy and whether RAIL requires a bay.
- Deadline feasibility objective, tardiness definition/weight, cycle-time measurement, idle-time denominator, empty travel cost and objective scaling. Source weights and the 14-minute scale are explicitly assumptions and conflict needs review against the 5–7 minute target.
- Lexicographic priority and fallback interpretation; acceptable statuses on timeout; exact deterministic parameters; solver time budget interpretation (wall vs deterministic time).
- Planning horizon timestamp precision, time zone normalization (UTC required), and interval discretization for CP-SAT integer time.

The existing 5–7 minute operational target is not a processing duration and must not be used to manufacture one. The PRD's measured threshold is at most seven minutes from approved job/container ready for pickup to set-down; the lower bound's meaning is still open.

### M4.1 initial model boundary

M4.1 does not define a feasible job-resource assignment model. Until duration, compatibility, dependency, calendar and objective decisions are made, a CP-SAT model that emits start/end times or crane/truck assignments would rely on invented assumptions. The initial contract can carry normalized snapshot context, validation outcomes, a caller-declared horizon, and the documented objective request, but implementation must return a non-executable/unsupported or not-run result when required constraint definitions are unresolved. It must not label a job ordering as a feasible schedule.

## Proposed request contract

See `optimizationRequest` in `contracts/optimization.schema.json`. It is strict (`additionalProperties: false`) and versioned so unknown input is rejected rather than silently ignored.

The request contains:

- `schema_version` and `data_snapshot_at`.
- A caller-selected job set with persisted IDs, container references, lifecycle status, release/deadline/readiness times, and versions; container records contain only existing model fields used by validation.
- Resource records with existing IDs, types, statuses, nullable health/fuel, and versions. No resource position is interpreted or converted.
- Existing reservations with owner IDs, resource IDs, status, and exact half-open period boundaries. Only active reservations block resource-time overlap.
- Visit, yard-slot and dispatch snapshot context using existing model fields. Context is not evidence for unsupported compatibility or timing rules.
- An explicit UTC `horizon` `[starts_at, ends_at)` supplied by the caller. The field shape is defined, but permitted horizon sizes and job-selection semantics require product decisions before a production API accepts it.
- `objective.primary = MINIMIZE_UNASSIGNED_JOBS`, reflecting the source's documented lexicographic preference. This does not make it executable without a modeled assignment domain. No unsupported secondary objective is accepted. Source terms `T`, `I`, `F`, weights and penalty are not part of this accepted configuration.

`PENDING` plus `ready_at` remains the current EDF preview policy; it is not silently adopted as canonical CP-SAT eligibility. A future planner contract must make eligibility explicit and include reasons for every omitted job.

## Proposed response contract

See `optimizationResponse` in `contracts/optimization.schema.json`.

It includes:

- `solver_status` (`OPTIMAL`, `FEASIBLE`, `INFEASIBLE`, `UNKNOWN`, `MODEL_INVALID`, or `NOT_RUN`) and a separate result classification; a solver status alone does not mean operational validity.
- The captured snapshot timestamp and record versions used to derive the proposal.
- Ordered job IDs with rank and deadline/tie-break explanation where an ordering is actually produced.
- Proposed assignments as explicit job/resource IDs and UTC start/end values only when the model can support them; otherwise the array is empty and the result states why. Empty assignments must not be misrepresented as successfully assigned work.
- Objective value and named metrics only when computed from defined objective terms; nullable/unavailable values remain absent or null, not zero.
- Shared-validator status and structured findings, plus per-job inclusion/exclusion explanations.
- Solver metadata (OR-Tools version, configured limit, measured elapsed time, deterministic parameters actually applied) and structured unresolved assumptions.

`execution_feasibility` must remain `NOT_EVALUATED` unless the required constraint set has been agreed, modeled, and passed through shared validation. `FEASIBLE` from CP-SAT refers only to the encoded model and must never be described as operationally feasible when open constraints remain.

## Dependency/deployment assessment

The backend declares `requires-python >=3.10`; the Docker image and Actions workflows use CPython 3.12.8 on Ubuntu 24.04. At review time the stable PyPI release is `ortools==9.15.6755`; its metadata declares Python `>=3.9` and includes CPython 3.12 classifiers, so the declared runtime is within the package's stated compatibility range. Recommend pinning exactly `ortools==9.15.6755` in a separately reviewed dependency change after a clean install/import and container build check. Do not use a prerelease for the first solver integration. No dependency is added in M4.1.

OR-Tools includes native components, so final deployment compatibility must also be verified against the exact container architecture, libc/base image and lock/build process. Pinning this package alone does not prove a deterministic solve or meet the 100 ms target. Benchmark later on a named machine and identical bounded fixtures; report measured runtime and configuration separately from targets.

## Product decisions required before solver implementation

1. Approve canonical job eligibility, horizon bounds, and the 32-job window behavior.
2. Define measured handling/travel/turnaround durations and compatible job/resource combinations, including how compatibility data is interpreted.
3. Define dependencies, resource/visit calendars, yard/dispatch constraints, and required telemetry/freshness policy.
4. Approve objective priorities, term definitions, normalization and relation to the cycle-time target.
5. Approve CP-SAT determinism and timeout policy, the meaning of the 100 ms target, and a benchmark environment.
6. Confirm role authorization for requesting proposals and retain approval-time current-state revalidation as a separate atomic workflow.

Until these decisions are recorded, M4.1 remains a contract proposal and the solver is not ready to implement safely.

## M4.2 full resource-time scheduling requirements and data readiness

### Data inspection and readiness

This assessment is based on the current SQLAlchemy models, operational validation and EDF services, `backend/app/seed.py`, test fixture usage, and the architecture/module documents. The seed file was inspected as code; this assessment does not claim a fresh query of a local or production database.

| Required input | Existing source and quality | Missing information / proposed source of truth | Schema change? | Register |
|---|---|---|---|---|
| Job identity and lifecycle | `jobs.id`, `container_id`, `status`, `version`; one open job per container. Referential integrity exists. | A canonical planner eligibility policy and lifecycle treatment for already proposed/active work. | No for current fields; likely add a job-to-plan/assignment lifecycle only if existing Plan/Reservation ownership cannot express policy. | MISSING policy |
| Earliest start | `release_at`, nullable `ready_at`, both timezone-aware database timestamps. `ready_at` has no database requirement or documented precedence against release. | Define whether ready_at is actual pickup readiness, forecast readiness, or another timestamp; define effective release as max of approved source fields. Source of truth should be the operational job/container readiness event. | No field necessarily; event/provenance may be needed if readiness must be audited. | MISSING semantics |
| Deadline and priority | Required `deadline_at`; check enforces deadline > release. No priority/weight field. EDF sorts by deadline then job ID. | Define deadline as hard or soft, overdue eligibility, lateness unit, and whether separate job priority is needed. Source should be the authorized job record / agreed service-level policy. | No for deadline; add priority only if product approves distinct priority semantics. | MISSING policy |
| Processing duration | M4.3 `duration_profiles` stores immutable versioned durations, units, effective periods, provenance and approval audit. No profiles are seeded. | Supply approved measured or approved-study values and confirm which operation/job/resource factors select a profile. | Data model implemented; operational profiles and matching policy still needed. | MODEL CONFIRMED; VALUES/POLICY MISSING |
| Resource identity/type/state | `resources.id/type/status/version`; types include BERTH, CRANE, TRUCK, RAIL_BAY, GATE. Seed creates B1–B4, C1–C4, T01–T16 plus RB1/RB2/G1. | Define which types fulfill each job operation and status policy across the planning horizon. Resource rows are authoritative for identity/current status, not future calendar availability. | Not for identity; capabilities and calendar likely require new relations. | CONFIRMED data, MISSING policy |
| Resource capabilities | M4.3 adds `capabilities`, `resource_capabilities`, and `job_resource_requirements`; the old resource-pair compatibility table remains separate and unused for job fit. No capability links or job requirements are seeded. | Approve capability vocabulary, mapping to reviewed equipment data, and any typed limits such as size/weight. | Normalized data model implemented; approved catalog and operational mappings still needed. | DATA MODEL CONFIRMED; VALUES/POLICY MISSING |
| Resource availability calendar | M4.3 `resource_availability_windows` stores finite UTC half-open AVAILABLE, MAINTENANCE and UNAVAILABLE periods with source and audit state. No operational windows are seeded. | Approve calendar source, recurring shift/DST policy and how resource status combines with windows. | Implemented data model; authoritative operational data and policy still needed. | DATA MODEL CONFIRMED; POLICY MISSING |
| Existing resource-time usage | `reservations` has job-or-visit owner, resource ID, finite half-open `tstzrange`, and PROPOSED/ACTIVE/COMPLETED/CANCELLED status. GiST exclusion prevents overlap only for ACTIVE rows on a resource. This is the strongest time-capacity input. | Define how PROPOSED plan reservations participate when generating a new proposal and how currently ACTIVE jobs are frozen. Confirm that all real bookings use this table. Source of truth is PostgreSQL reservations. | No for basic intervals; policy and possibly version/snapshot coverage are needed. | CONFIRMED constraint; MISSING replanning policy |
| Job dependencies | No dependency/precedence fields or table; M3.11 validation explicitly reports it as unassessed. | Decide whether move jobs can depend on other jobs and provide prerequisite relation and optional lag from an operational source. | Yes if dependencies exist; proposed `job_dependencies` relation. | MISSING; blocker unless operations confirms none for v1 |
| Vessel visits / berth use | Visit has vessel, ETA/ATA/departure, status and version; reservation can reference visit. No stay end estimate or berth compatibility. | Define berth assignment eligibility and stay/end/overrun window. Source should be approved visit/berth reservation policy. | Duration/window can reuse Reservation once known; compatibility/calendar likely need data extensions. | MISSING for berth scheduling |
| Container and yard | Container has type, size_ft, weight_kg, cargo category, clearance, status, optional visit and yard slot. Yard slot has capacity and occupied count. Seed values (e.g. container weights and slot capacity 10) are synthetic demo values, not operational capacity evidence. | Define container/slot compatibility, destination semantics, occupancy release/pickup transitions and whether capacity is count- or space/weight-based. Source should be yard configuration and container/yard operations. | Likely yes for compatibility/capacity dimensions not present. | CONFIRMED basic counter; MISSING operational rules |
| Dispatch | Dispatch links container, mode, optional bay, free-text destination, planned/actual time and status. API checks only that a supplied RAIL bay is a RAIL_BAY. Seed creates no dispatches. | Define whether dispatch consumes a resource interval, mandatory RAIL bay, ROAD/gate relationship and destination registry. Source should be dispatch/yard operating policy. | Maybe; current model can hold dispatch facts but not resource windows or destination catalog. | MISSING; defer from first model unless required |
| Equipment health/fuel and telemetry freshness | Resource health/fuel nullable numeric snapshots; Telemetry stores raw metric/value/unit/source/ts, partitioned. `Resource` has no per-field observed-at timestamp. Synthetic publisher is explicitly synthetic and cannot run in production. Seed health/fuel defaults are synthetic 100 values. | Define required metrics by resource type, latest-reading selection, maximum age, accepted source, health/fuel thresholds and missing/stale behavior. Readings should come from PostgreSQL telemetry and be evaluated at snapshot time; thresholds must be approved config. | Possibly add current-snapshot timestamps/materialized state only if deriving from raw telemetry is too costly; not needed to define truth. No arbitrary default. | MISSING; safety blocker |
| Planning horizon | M4.3 eligibility accepts an explicit UTC, timezone-aware `[starts_at, ends_at)` interval. No configured maximum span or production horizon policy exists. | Approve maximum span, candidate selection and treatment of work crossing the horizon. | Request representation exists; bounds and policy remain missing. | PARTIAL; POLICY MISSING |
| Job priority | No field; equal-deadline EDF tie uses stable job ID. | Decide whether deadline is the only job ranking signal or add an explicit priority with defined semantics. Source must be authorized job input, never inferred from IDs. | Only if separate priority is approved. | MISSING policy |

### Existing development data is not solver-ready

`backend/app/seed.py` inserts synthetic resource IDs, three synthetic vessels/visits, four synthetic containers and four synthetic yard slots; it marks inserted records with `SYNTHETIC_SEED`. It does not create Job, Dispatch, Reservation, Compatibility, capability, calendar, dependency, or duration rows. Resource health/fuel values, yard capacity and vessel/container fields from that seed are demo scaffolding and must not be treated as calibrated operating inputs. Tests construct ad hoc jobs and resource/overlap cases for assertions; these are test fixtures, not a deterministic scheduling dataset. No approved duration/capability data set is currently available for an end-to-end solver benchmark.

### Proposed first model and mathematical meaning

The user's target says each eligible job is assigned one compatible resource. Use the following as the initial **mathematical abstraction for decision**, not as a claim that a container move physically consumes only one piece of equipment. Product/operations must confirm whether the scheduled unit is one resource or a synchronized crane/truck (and possibly berth/yard) bundle before model implementation.

Let:

- `J` be the explicitly selected candidate jobs that pass the approved eligibility and shared-validator policy.
- `R` be resources with approved capability and horizon availability for the operation.
- `A ⊆ J × R` be approved job-resource compatible pairs; it cannot be inferred from resource type alone.
- `H = [H0,H1)` be the bounded planning horizon represented as integer time ticks.
- `p[j,r] > 0` be the approved processing duration for job `j` on resource `r`, converted conservatively to integer ticks.
- `B[r]` be fixed active reservation and approved unavailability intervals for resource `r` intersecting `H`.

Decision variables:

- `x[j,r] ∈ {0,1}`: job `j` is assigned to resource `r`.
- `u[j] ∈ {0,1}`: job `j` is left unassigned in this proposal.
- `s[j,r]`, `e[j,r]`: integer start and finish ticks for the optional job/resource interval; present only when `x[j,r] = 1`.
- `L[j] ≥ 0`: deadline lateness for an assigned job, if soft-deadline semantics are approved.

Candidate constraints (each requires the corresponding policy/data above):

1. Exactly one assignment or an explicit unassigned result: `Σ(r:(j,r)∈A) x[j,r] + u[j] = 1` for each candidate job. If a job has no compatible candidate, `u[j]=1` with an exclusion explanation.
2. Duration: when `x[j,r]=1`, `e[j,r] = s[j,r] + p[j,r]`.
3. Release/readiness: when assigned, `s[j,r] ≥ max(approved release instant, approved ready instant)`; precedence and null behavior require the eligibility decision.
4. Horizon: proposed initial policy is `H0 ≤ s[j,r]` and `e[j,r] ≤ H1`. Requiring full completion in-horizon avoids silently truncating resource occupation, but jobs that do not fit must be explicitly excluded/unassigned. This is PROPOSED and needs approval.
5. Resource exclusivity: optional intervals for assignments to each resource do not overlap each other or any fixed interval in `B[r]`. Use existing half-open semantics; adjacent intervals may touch.
6. Availability: assigned interval must fit within an approved availability window and avoid maintenance/unavailability windows. No such windows currently exist.
7. Deadline: if deadlines are soft, `L[j] ≥ e[j,r] - deadline[j]` and `L[j] ≥ 0`; if hard, require `e[j,r] ≤ deadline[j]`. Product must choose; do not impose both.
8. Dependencies: if approved edge `k → j` with lag `g[k,j]` exists, `s[j] ≥ e[k] + g[k,j]` when both are assigned; representation and behavior for excluded prerequisite jobs must be specified.

For a first objective, propose lexicographic minimization of (1) unassigned eligible jobs, then (2) total lateness ticks for assigned jobs if deadlines are soft. This is easier to explain than the uncalibrated weighted `J` in source material and does not invent a priority weight. It still requires approval and a policy for whether an unassigned high-deadline job is worse than an assigned late job. Do not implement a weighted blend until weights, units and normalization have owners.

### Eligibility and existing assignments

Current EDF policy is narrower than a full planner contract: only caller-supplied `PENDING` jobs with `ready_at` set are ordered; others are excluded, while `ACTIVE` operational state remains unchanged. Do not copy this rule silently into CP-SAT.

Recommended starting policy for product review:

- **PENDING:** candidate only if the approved readiness/release rules and M3.11 validation permit it.
- **PLANNED:** exclude from new optimization while a non-cancelled proposal/reservation exists; otherwise require an explicit replan/replace action that identifies the old plan. Current state does not encode such a replacement contract.
- **ACTIVE:** fixed work; preserve its active reservations and do not reassign or reschedule it in the first solver.
- **HELD:** blocked; exclude with the persisted hold reason. There is no structured hold-reason field today, so the reason contract is missing.
- **COMPLETED/CANCELLED:** exclude as terminal.
- **Missing `ready_at`:** exclude as not ready only if product defines `ready_at` as required readiness evidence. Do not replace it with `release_at` without approval.
- **Container/visit state:** validate references and relevant status/clearance via the common validator. Required clearance, container-status, visit-status and vessel/berth rules need explicit policy; do not infer them from enum names.
- **Blocked/incomplete validation:** exclude jobs with blocking ERROR findings. Exclude INDETERMINATE jobs from automatic candidate assignments unless each unassessed rule is explicitly approved as non-blocking for the specific model version. Return per-job reasons.

An existing ACTIVE reservation for an active job is fixed occupancy. A PROPOSED reservation is not protected by the database exclusion constraint, but is an existing plan proposal; the recommended safe default is to exclude its job from a second proposal until replan semantics are approved. Resource status `AVAILABLE` is necessary under current validation, but does not by itself prove availability over the full horizon.

### Proposed minimal data-model extensions

M4.2 proposed normalizing these concepts rather than overloading the current resource-pair `compatibility` table. M4.3 has now implemented the catalog, effective resource links, job role requirements, duration profiles, and explicit availability windows. The design rationale remains:

1. **Operation requirement and capability catalog:** a small capability dictionary plus resource-to-capability and job-to-required-capability relations. Include a requirement role (to distinguish e.g. crane vs truck if a move consumes a bundle), optional bounded attributes with explicit units, and effective dates if capability can change. This avoids using arbitrary JSON pair direction to determine job compatibility. Product must confirm whether a simple capability code is enough or whether container size/weight constraints need typed numeric columns.
2. **Duration source:** a versioned, auditable processing-duration profile with an explicit matching scope (at minimum operation kind and approved job/container factors; optionally resource or capability class), duration in integer seconds, source/provenance, effective interval, and approving actor. The estimator must return the selected profile/version per job/resource candidate. Until the matching dimensions and calibration source are approved, keep durations absent and block executable scheduling. Do not seed made-up times.
3. **Availability calendar:** only if shift/maintenance windows affect the chosen horizon, add resource availability/unavailability intervals with resource FK, UTC half-open bounds, kind/status and source. Existing reservations remain the source for job/visit bookings; do not represent maintenance as a fake job reservation.
4. **Dependencies:** add a directed job prerequisite relation (predecessor, successor, optional approved minimum lag) only if operations confirms dependencies exist; enforce no self-edge and detect cycles. If operations confirms independence for v1, record that bounded policy and defer this table.

The M4.3 tables are present in Alembic revision `0003_scheduling_data`, but contain no operational seed records. Keep PostgreSQL authoritative; do not copy the development seed into production or label synthetic capability/duration values as operational. Job dependencies remain deferred pending an operations decision.

### Horizon, time resolution and deterministic execution recommendations

- Represent horizon and all job/reservation timestamps as timezone-aware UTC instants with half-open `[start,end)` semantics, aligned with the existing reservation range constraint.
- Require explicit `starts_at < ends_at`; do not select an implicit “next shift” until shifts exist.
- Use integer seconds as the initial CP-SAT time tick recommendation. This avoids minute rounding across the documented 5–7 minute cycle target; round any approved duration upward to the next tick so resource occupancy is not understated. Confirm source timestamp/duration precision before accepting this recommendation.
- Keep maximum horizon span and candidate-job count as validated configuration. The source's 32-job count is an assumption, while the EDF endpoint's 100 ID maximum is only an API request limit. No evidence currently supports a numeric maximum horizon; choose one after representative load tests rather than inventing a value.
- Proposed out-of-horizon behavior: require each assigned job to finish by `H1`; report too-late/no-fit jobs as unassigned with an explicit reason, never clip an interval. Confirm this policy, especially for work continuing across replanning windows.
- Configure one CP-SAT search worker for reproducibility as the initial recommendation and record all solver parameters, OR-Tools version, input snapshot and elapsed time. A seed alone does not guarantee the same solution under every time limit/platform. The documented 100 ms is a target; decide wall-clock versus deterministic-time budget, timeout status/fallback policy and benchmark machine before treating it as an acceptance limit.

### Decision register

| Requirement | Classification | Current conclusion / blocking decision |
|---|---|---|
| PostgreSQL authoritative operational records | CONFIRMED | Keep snapshots and approved duration/capability/calendar configuration in PostgreSQL. |
| One container move per job; 4 berths, 4 cranes, 16 trucks | CONFIRMED | Preserve scope. |
| Existing job IDs, lifecycle, release/deadline/readiness fields | CONFIRMED | Fields exist; eligibility and timestamp semantics are not confirmed. |
| Active reservation non-overlap and half-open intervals | CONFIRMED | Apply to all new candidate intervals; approval must still revalidate. |
| First solver handles one resource role per job | CONFIRMED (scope) | Approved architecture decision. M4.3 can represent multiple roles but excludes multi-role jobs from eligibility rather than partially scheduling them. Future synchronized-resource semantics remain open. |
| Canonical eligible statuses and readiness predicate | PROVISIONAL IMPLEMENTATION; PRODUCT APPROVAL MISSING | M4.3 preflight accepts only PENDING + `ready_at`, uses `max(release_at, ready_at)`, requires CLEARED/WAITING container state, and reports unresolved states conservatively. This rule is separate from EDF and is not yet approved as canonical solver eligibility. BLOCKER. |
| Existing ACTIVE work fixed during replanning | PROPOSED | Preserve active reservations; do not move active jobs in v1. Approve. |
| Handling/processing duration source | DATA MODEL IMPLEMENTED; OPERATIONAL VALUES MISSING | M4.3 supports approved measured/study profiles, but none exist and matching/calibration policy remains open. BLOCKER. |
| Job-resource capability/compatibility | DATA MODEL IMPLEMENTED; VOCABULARY/MAPPINGS MISSING | M4.3 normalized role/capability data is separate from resource-pair compatibility. Approve and populate reviewed capability data. BLOCKER. |
| Resource calendars and maintenance | DATA MODEL IMPLEMENTED; POLICY/DATA MISSING | M4.3 stores non-overlapping UTC windows, but none are populated and recurring shift/DST semantics remain undefined. BLOCKER for any horizon relying on calendars. |
| Dependencies | MISSING | No table/fields; confirm v1 jobs independent or model dependency data. BLOCKER unless explicitly waived. |
| Soft vs hard deadline and objective | PROPOSED | Lexicographic minimize unassigned, then total tardiness; approve deadline meaning and any job priority. BLOCKER. |
| Horizon as UTC half-open interval | PROPOSED | Explicit start/end recommended; approve bounds and selection/cross-horizon rules. BLOCKER. |
| One-second integer ticks and upward duration rounding | PROPOSED | Safer against understated occupancy, but confirm source precision and benchmark size. |
| Yard placement/capacity sequencing | DEFERRED | Existing current capacity can be validated, but future occupancy timing and compatibility are missing. Include only after policy/data exists. |
| Dispatch/gate execution timing | DEFERRED | No dispatch resource occupancy or destination contract; do not model in first solver absent decision. |
| Equipment health/fuel/freshness as assignment gates | MISSING | Source has thresholds as assumptions; define metrics, freshness, cutoffs and synthetic/live policy before gating. BLOCKER for safety-gated assignment. |
| Job priority field | DEFERRED | No priority field. Use deadline only if approved; add no inferred priority. |
| CP-SAT deterministic configuration | PROPOSED | One worker, pinned version, fully recorded params; approve timeout and cross-platform expectations. BLOCKER to benchmark sign-off. |
| 100 ms solve target | PROPOSED | Blueprint target only; define wall/deterministic time and machine/workload. Not a guarantee. |
| Operator approval before live reservations/actions | CONFIRMED | Optimizer remains proposal-only; approval path rechecks state/version atomically. |

### M4.4 CP-SAT implementation prerequisites and sequence

Before the first solver implementation, product/operations must resolve the blocking rows above and record decisions in `docs/development/decisions.md`. Then:

1. Review and adopt the input/output contract; approve canonical eligibility, single-resource-role semantics, horizon and deadline objective.
2. Approve capability vocabulary, duration provenance/matching, calendar and dependency policies; populate reviewed records through the M4.3 APIs. Do not add fake durations to the development seed.
3. Extend the common validator to assess the newly represented constraints and test it against PostgreSQL.
4. Build a deterministic snapshot adapter and verify repeatable-read/version coverage for jobs, resources, containers, visits, reservations, capabilities, duration profiles and calendars.
5. Implement the pure CP-SAT model with explicit optional intervals, fixed reservation intervals, bounded horizon/candidate size, EDF hint, and status/fallback explanations. Keep solver inputs plain and writes unavailable.
6. Test model constraints, infeasibility, unassigned reasons, concurrency/stale snapshots and deterministic configurations; only then connect a read-only proposal API/task.
7. Benchmark against identical documented fixtures and machine configuration. Synthetic datasets must be labelled and cannot substantiate real port performance. Operator approval/reservation workflow remains a separate milestone and safety boundary.

M4.2 was a readiness assessment; M4.3 implemented the data foundation without asserting that its provisional policies are approved. M4.4 solver implementation remains blocked on the listed product/operations decisions and actual approved scheduling inputs.

## M4.4.1 implemented pure solver boundary

`backend/app/scheduling/cp_sat.py` implements a pure single-resource-role CP-SAT service over UTC-normalized dataclasses. It has no database, API, Redis, MQTT, or operational write dependencies. `optimization_snapshot.py` is the separate read-only adapter: it runs the M4.3 eligibility assessment first in the caller's read-only `REPEATABLE READ` session, admits only `ELIGIBLE` jobs, and carries approved profile versions, candidate resource capability links, availability intervals, and ACTIVE reservations into the solver input. Ineligible and indeterminate jobs remain excluded with their M4.3 reasons.

The model gives each admitted job one start, finish, assignment, and unassigned Boolean. A job chooses exactly one resource/window optional interval or the explicit unassigned alternative. Per-resource `NoOverlap` includes those optional intervals and clipped ACTIVE reservations. Allowed windows are intersections of the requested horizon, approved resource-capability period, approved duration-profile period, and explicit AVAILABLE windows. Duration is rounded up to whole seconds; available starts round up, availability ends round down, and reservation bounds round outward so integer discretization does not understate occupancy. All intervals are half-open.

The initial M4.4 implementation used a bounded weighted sum to emulate the requested priority ordering. M4.5.1 replaces that with sequential lexicographic stages: default behavior minimizes only unassigned count, and deadlines have no influence unless an explicit `ApprovedSoftDeadlinePolicy` with a policy ID and approval reference is present. The current repository has no policy registry or approved soft-deadline policy record; the adapter is internal and must receive that object only from a trusted policy source. No such production source currently exists.

Solver settings are deterministic for the same OR-Tools build and input: one search worker and seed zero. The caller must supply a positive time limit; the normalized input ceiling defaults to 100 jobs to match the current eligibility request bound, not the unresolved 32-job planning-window assumption. Results report OR-Tools version, time limit, elapsed time, solver status, assigned/unassigned/excluded jobs, objective metrics, data snapshot timestamp, and `execution_feasibility: NOT_EVALUATED`. OPTIMAL or FEASIBLE is still only a proposal. The normal common validator and approval-time state/version checks remain required before any operational change.

The backend pins `ortools==9.15.6755` in `backend/pyproject.toml`. The project has no separate lock file. The pinned wheel and Docker build were verified with Python 3.12.8 on the existing Linux backend image. This milestone adds no production scheduling route, no assignment persistence, and no reservations.

## M4.4.2 independent validation and solver hardening

`validate_solution(problem, result)` independently checks a returned incumbent using only normalized Python inputs. It verifies job coverage and uniqueness, assigned/unassigned/excluded separation, single-role eligibility, capability identity, duration-profile ID/version and rounded duration, release/readiness, whole-second alignment, horizon and allowed effective/availability intervals, per-resource overlap, active reservation conflicts, objective metrics, bound consistency, and the fact that a caller-supplied soft-policy reference is not authenticated by this service. A failed validation changes `result_status` to `MODEL_UNSUPPORTED` while retaining the solver status and findings for review; the output remains non-actionable.

CP-SAT solution variables are read only for OPTIMAL or FEASIBLE. INFEASIBLE, UNKNOWN, and MODEL_INVALID return no assignments; MODEL_INVALID includes safe model-construction/validation failures. FEASIBLE remains FEASIBLE even if an incumbent exists at the configured time limit. Best objective bound is included when the solver exposes it; OPTIMAL validation requires equality with the objective.

Time tick conversion deliberately loses sub-second precision. Durations round up; earliest starts and allowed-window starts round up; allowed-window and horizon ends round down; reservation starts round down and ends round up. Soft-deadline due times round down, so reported tardiness may overstate sub-second lateness by less than one second. Intervals remain half-open: touching endpoints do not conflict. Repeated runs use one worker and seed zero, and tests check identical results for identical normalized inputs in this environment. This is not a claim that time-limited results are identical across machines, solver builds, or operating systems.

The soft deadline policy ID and approval reference are caller-provided audit metadata only. This service cannot authenticate that reference, and no policy registry was added. Existing proposed-reservation handling, full operational validation, telemetry freshness/health gates, and approval-time version checks remain outside the solver and unresolved for an API integration.

## M4.5.1 lexicographic objective stages

Normalized input carries an `ObjectiveConfiguration`. The mandatory primary stage minimizes the eligible-job unassigned count. If a soft-deadline policy is explicitly supplied, a second stage minimizes total tardiness seconds while constraining unassigned count to the proven primary optimum. This is sequential lexicographic optimization; it no longer combines objectives with a weighted scalar. Disabled objectives do not affect the model.

The configured time limit is a shared total budget including model construction. Every stage records its own status, incumbent value, best bound and elapsed time. A secondary stage runs only after the primary stage is OPTIMAL. If the primary stage is FEASIBLE, lower-priority stages are skipped and the proposal remains FEASIBLE. If a requested secondary stage finds no incumbent within the remaining budget, the primary-optimal proposal is retained, the secondary stage status is reported, and overall lexicographic optimality is false. `objective_value` and the compatibility `objective_bound` identify the primary unassigned-job objective; detailed values and bounds are reported per stage.

Resource idle-time minimization is represented as an optional request, but is always skipped for now with `OPERATING_WINDOWS_AND_IDLE_TIME_SEMANTICS_UNDEFINED`. The existing available intervals do not define an approved operating-calendar denominator, idle-time measure, or treatment of reservations and maintenance. No idle-time values or resource-switching penalties are computed. A skipped requested idle objective prevents a claim of complete lexicographic optimality. Caller-supplied policy references remain unverified and are never described as authenticated approval.

## M4.5.2 deterministic controls and synthetic benchmark

`SolveConfig` exposes total runtime, normalized job bound, CP-SAT random seed, and worker count. The default is one worker and seed zero. Validation caps total runtime at 300 seconds, total solver plus excluded job records at 100, workers at 8, and seed at `2^31-1`. The normalized model is also bounded to 32 resource options per job, 4,096 optional intervals total, and 4,096 active reservation intervals. These are technical resource ceilings, not operational capacity or eligibility rules. The same validated seed and worker count are applied to every objective stage. Multi-worker runs are permitted but should not be treated as reproducible in the same way as the one-worker default.

The total CP-SAT budget begins at solver entry and is shared across normalized-input validation, model construction, and all CP-SAT objective stages. A later stage receives only the remaining time. Every stage reports status, incumbent, best bound, elapsed solver time, remaining budget and any skip reason. A lower-priority stage runs only after the higher stage is OPTIMAL. When the primary stage is FEASIBLE, the proposal and bound remain visible but no lower stage is run and lexicographic optimality is false. Independent post-solve proposal validation is separately timed and can add wall-clock time beyond the CP-SAT budget. The database snapshot adapter measures preparation separately; synthetic in-memory inputs have no snapshot preparation time.

Results record Python-independent solver settings, OR-Tools version, input provenance, normalized input/model dimensions through the benchmark report, model-build time, per-stage CP-SAT model-validation time, CP-SAT solve time, independent proposal-validation time, snapshot-preparation time when available, and per-stage budgets. Identical normalized inputs/configuration are covered by same-environment repeat tests. No guarantee is made across OR-Tools versions, platforms, architectures, or builds.

`backend/app/scheduling/benchmark.py` generates deterministic in-memory cases labelled `SYNTHETIC_ENGINEERING_BENCHMARK_NOT_OPERATIONAL_DATA`. The default suite varies jobs/resources/windows/reservation density: small 10/2/1/0%, medium 30/4/3/15%, and larger 60/8/4/30%. Durations are draft synthetic profiles accepted only when `input_provenance=SYNTHETIC_BENCHMARK`; an operational snapshot still rejects them. Run the smoke case with `python -m app.scheduling.benchmark --smoke` or the three default cases with `python -m app.scheduling.benchmark --repeats 1` from `backend/`.

One verification run on Python 3.12.8, OR-Tools 9.15.6755, Linux x86_64 (16 logical CPUs), one worker, seed zero, and a two-second per-request shared budget produced:

| Synthetic case | Solver status | CP-SAT time | Unassigned | Bound | Lexicographic optimality |
|---|---:|---:|---:|---:|---|
| Small: 10 jobs, 2 resources, 1 window, 0% reservation density | OPTIMAL | 4.8 ms | 0 | 0 | Established |
| Medium: 30 jobs, 4 resources, 3 windows, 15% density | OPTIMAL | 201.8 ms | 0 | 0 | Established |
| Larger: 60 jobs, 8 resources, 4 windows, 30% density | FEASIBLE | 1,983.2 ms | 59 | 0 | Not established |

The larger case demonstrates a time-limited incumbent with a weak bound; it is a harness observation, not evidence of acceptable planning performance. Timings and bounded-run incumbents are machine/build-specific observations. These fixtures have synthetic, uncalibrated durations and compatibility assumptions. They establish neither real-port throughput nor operational feasibility, and their case sizes are engineering probes rather than approved operational workloads.
