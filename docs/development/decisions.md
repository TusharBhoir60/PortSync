# Architecture decisions and open questions

Decisions distinguish source commitments from owner constraints. Assumed details remain changeable only through an explicit, recorded decision.

## Recorded decisions

| ID | Decision | Basis |
|---|---|---|
| D-01 | Unit of work is one container move job. | Source decision D1; marked assumption. |
| D-02 | Use a modular monolith with one API process and one worker process. | Source architecture, simplicity. Solver/simulation process-pool boundary still needs concrete implementation choice. |
| D-03 | EDF provides an initial plan/hint and fallback; CP-SAT improves it. | Source decision; owner requires deterministic OR-Tools CP-SAT for scheduling. |
| D-04 | PostgreSQL is authoritative; active reservation overlap is blocked in the database. | Owner constraint and source decision. |
| D-05 | Operator approval precedes live reservation changes and gate actions. | Source safety/product rule. |
| D-06 | Missing or stale required equipment data blocks new assignments. | Source safety decision; 10-second freshness remains assumed. |
| D-07 | Browser uses REST/WebSocket and never connects to MQTT. | Source decision. |
| D-08 | PostgreSQL task table and command outbox avoid a separate durable queue service. | Source decision. Redis remains non-authoritative. |
| D-09 | SVG twin is adequate for the MVP's small resource count. | Source decision. |
| D-10 | Hardware, LoRa, external integrations and Groq were deferred in source MVP. | Source decision; owner now permits Groq as optional only, with no scheduling control. |
| D-11 | What-if runs use SimPy on copied input; no live DB write or MQTT publishing capability. | Source module specification and owner constraint. |
| D-12 | Solver scope stays 4 berths, 4 cranes and 16 trucks. | Explicit owner constraint. |
| D-13 | Operational target remains 5–7 minutes; source PRD's formal KPI is at most 7 minutes from ready-for-pickup to set-down. | Explicit owner constraint plus source PRD; lower threshold semantics unresolved. |
| D-14 | Public registration must not choose an account role; a new registration is non-operational until administrator approval. | M4.8.1 product/security requirement; implementation and lifecycle schema remain pending. |
| D-15 | Permit labelled synthetic scheduling assumptions only in the separately provisioned academic environment. R1 establishes runtime and database identity checks. R2 must define a demo-specific input contract and retain synthetic provenance through output. | Approved academic recovery scope. Production profile approval continues to require measured or approved-study provenance. |
| D-16 | The verified academic runtime may use the R2 synthetic rail staging draft for RB1 and RB2. The scenario assumes a 180-second interval and publishes the source category in version 1.1 proposals. Window renewal appends scheduling configuration and preserves operational rows. | Illustrative academic input. The duration is unmeasured and restricted to the R2 staging scenario. |
| D-17 | R4 management uses the existing record authorization, transitions and version rules. A stale response requires a deliberate reload. Clearance is a separate customs action, and the server maintains occupancy. | The browser can prepare records and request proposals through the current contracts. Execution requires a later milestone. |
| D-18 | The submitted frontend keeps its account API. Evaluator sessions use a separate marked academic database, Redis limiter and signing secret. The managed evaluator creates a disabled fixture author and permits browsing and validated proposals only. | Committee access needs immediate entry without creating operational accounts. The official evaluation build uses persisted synthetic records and a replayable planning window. |

## Implementation assumptions pending decision

| Area | Current bounded behavior | Decision still needed |
|---|---|---|
| EDF ordering preview | M3.11.2 orders only requested `PENDING` jobs with `ready_at` set; ties use stable `job_id` because `Job` has no creation timestamp or priority. It produces an ordering only. | Confirm canonical planner eligibility/readiness semantics and the planning window; the source's 32-job window is an assumption. |
| CP-SAT contract proposal | M4.1 defines a design-only snapshot request/response in `contracts/optimization.schema.json`; no solver or route consumes it. | Approve canonical eligibility/horizon, operational durations and compatibility, dependency and telemetry rules, objective semantics, deterministic parameters and timeout policy before solver implementation. |
| Full resource-time model | M4.2 defines a one-resource-per-job mathematical abstraction and proposes lexicographic unassigned-job then tardiness objectives, UTC half-open horizon, second ticks, fixed ACTIVE reservations and no-fit exclusion. | The first solver is approved for one resource role per job; future synchronized crane/truck semantics remain open. Also decide eligibility and assignment states; durations/capabilities; calendars/dependencies; deadlines/priority; horizon bound; telemetry gates; solver timeout/determinism. See decision register in `docs/modules/cp-sat-optimization.md`. |
| M4.3 initial scheduling data policy | Single-resource jobs are the first solver scope. M4.3 stores arbitrary role/capability requirements, approved versioned durations and explicit resource windows; it rejects jobs with more than one role in eligibility. Its explicit preflight policy is PENDING + `ready_at`, CLEARED/WAITING container, current AVAILABLE resource, and approved duration/effective capability/window coverage. | Confirm readiness, clearance, container/visit status, proposed-reservation, telemetry gate and role approval policies before treating the preflight as production scheduling eligibility. Full rules are recorded in `docs/modules/scheduling-data.md`. |
| M4.4.1 solver baseline | Pure CP-SAT minimizes unassigned eligible jobs; integer-second tardiness is an optional secondary objective only when an explicit policy ID and approval reference is supplied. One worker and seed 0 are fixed; the caller supplies the time limit. | No policy registry currently verifies deadline-policy approval references. Establish the trusted policy source before exposing soft tardiness to production callers. Solver output remains an unapproved proposal and requires common validation plus approval-time checks. |
| M4.6.2 optimization API | `POST /api/operations/scheduling/optimization` uses bearer auth and exact `PORT_OPERATOR`, a read-only repeatable-read snapshot, and proposal-only output. The API contract caps selection at 32 jobs and horizon at 7 days, defaults solver budget to 2 seconds (5-second max), defaults to one worker, and admits one active request per process. Soft deadlines are unavailable through this API. | The process-local lock is not global across replicas. There is no repository-configured proxy/request timeout; verify deployed infrastructure limits if they change. Soft deadline remains unavailable until an authoritative policy approval mechanism exists. |
| M4.8.2 account lifecycle | `users.account_status` now distinguishes PENDING/ACTIVE/REJECTED/DISABLED; active is a constrained compatibility field. Registration accepts no role and only ACTIVE authenticates. A normalized-email collision preflight fails the migration closed. | Initial implemented password bounds (12–128 characters) and Redis auth limits are tunable security defaults. Verify production signing-secret provisioning, proxy/IP rate-limit behavior, event immutability, and deployment rollout. ADMIN approval supports existing roles; last active ADMIN protection is enforced. |

## Assumptions currently recorded by source

| Setting | Current source value | Decision needed |
|---|---:|---|
| Planning window | 32 jobs | Confirm load/window behavior. |
| CP-SAT search | 100 ms | Confirm exact deterministic parameters and interpretation (wall time vs deterministic time). |
| End-to-end planning | p95 ≤500 ms | Confirm test machine and measured endpoint boundary. |
| Simulation | <2 s | Confirm workload and timer boundary. |
| Telemetry | 44 messages/s sustained | Confirm burst size, duration and message mix. |
| Objective weights | T 0.45, I 0.30, F 0.25; unassigned penalty 2 | Confirm values, units, normalization and priority. |
| Cycle scale | 14 minutes | Review mismatch with 5–7 minute target. |
| Health | Reject new crane work below 60%; return at 65% with confirmation | Define confirmation actor and hysteresis transitions. |
| Fuel | Minimum 20% | Define behavior during existing assignment and reserve margin. |
| Stale sensor | 10 seconds | Define which metrics are required for each resource and clock handling. |
| Future timestamp | Reject >5 seconds ahead | Confirm source clock tolerance. |
| Command expiry | 30 seconds | Confirm command-specific policy and retry. |
| Gate safe state | Closed | Requires safety owner confirmation. |
| Retention | Raw telemetry 7 days; summaries longer; events for pilot | Choose summary retention and applicable privacy rules. |
| Tools | SQLAlchemy, Alembic, pytest/Vitest/Playwright, Docker Compose | Confirm on scaffold; exact versions to pin. |

## Open decisions requiring input

### Product and operations

1. What does GOES mean? What are RFID capacity and shift-block labels in the source blueprint?
2. Does the 5–7-minute target mean an acceptable interval, a ≤7-minute service level with a 5-minute aspiration, or another definition? Is under-5-minute performance acceptable?
3. Which events define container-ready-for-pickup and set-down, and how is the timestamp captured?
4. What are berth visit duration/overrun rules, vessel compatibility, crane/berth compatibility, size/weight limits and destination capacity?
5. What are handling/travel/return times and whether they are fixed, resource-specific or distributions?
6. Which role can confirm crane return to service and decide recovery of active work?

### Planning and simulation

7. What is the planning horizon and idle-share denominator? Define “available time” and “idle” around shifts, maintenance and reservations.
8. Are objective weights and 14-minute scale correct? Does lexicographic minimizing of unassigned jobs precede `J` (as source says)?
9. Which exact CP-SAT determinism settings and status are acceptable at timeout? Source recommends one worker for repeatable tests; production config needs decision.
10. What distributions/seed interfaces define simulation inputs? Which KPIs are meaningful when no jobs/resources are assigned?
11. Is the target <2 seconds for one simulation case, baseline plus disruption, or whole request-to-persisted-result?

### Data, security, integrations

12. What authentication/session strategy, password policy, user lifecycle and role-to-resource ownership map apply?
13. What telemetry readings are required per assignment, and how are real device IDs bound/revoked?
14. What exact PostgreSQL version/extensions, Redis topology/TTL policy and deployment environment apply?
15. What is the complete command outbox retry/lease and acknowledgement timeout policy?
16. What gate safe state, hardware interlocks and manual override behavior are approved by safety owner?
17. What data may optional Groq receive, what advisory use case is wanted, and how is output kept outside scheduling control? No Groq feature is currently required.
18. What are team, schedule, owners, budget, backup RPO/RTO and pilot acceptance authority?
19. Confirm the proposed role-to-record write matrix for vessels, visits, containers, clearance, yard, jobs and dispatch.
20. Define complete visit, container, job and dispatch state transition graphs, including which nonterminal records can be cancelled and how completion timestamps are set.
21. Define how jobs reference assigned resources. The current `jobs` table has only a container reference; resource usage is represented through plans/reservations, and no assignment API exists in this milestone.
22. Define the valid dispatch destination registry and whether a RAIL dispatch must specify a bay. The API currently treats destination as non-empty free text and validates a supplied RAIL bay's resource type.
23. Define yard occupancy as either a maintained counter or a derived count and specify reconciliation/repair behavior for legacy drift or writes outside the API.
24. For first CP-SAT resource-time planning, decide whether a container move consumes one resource or synchronized resource roles; define eligible job statuses/readiness and treatment of existing PROPOSED reservations.
25. Approve the calibrated source and matching scope for per-job/resource durations and equipment capabilities; confirm whether resource calendars, job dependencies, yard placement, dispatch timing and telemetry gates are required in v1.
26. Set horizon maximum after representative workload testing; approve time tick precision, full-completion-within-horizon policy, soft/hard deadline semantics, lexicographic objective and any independent job priority.
27. Confirm one-worker deterministic CP-SAT configuration, solver version/pinning, 100 ms wall-time versus deterministic-time interpretation, timeout/fallback behavior, and benchmark machine/workload.
28. M4.6.2 implementation uses exact `PORT_OPERATOR`, 32 selected jobs, a seven-day horizon, a 2-second default/5-second maximum solver budget, and one active solve per process. No repository-configured proxy/request timeout was found; verify external deployment timeout compatibility if that infrastructure changes. Soft deadlines remain unavailable through HTTP until an authoritative policy approval source exists.
29. **R5 academic-only execution scope (`academic_rail_v1`):** Academic execution is gated off by default (`academic_demo=false` returns `404`), checks live PostgreSQL identity (`portsync_academic` / `academic_app` / `portsync-academic:<demo_instance_id>`, else `403`), and is restricted to single-job synthetic rail staging (`RB1`/`RB2`, `SYNTHETIC` duration profile). Production/multi-resource execution requires separate contract and physical calibration decisions.
30. **Signed proposal snapshot & idempotency:** Rather than writing `PROPOSED` plan rows during solver optimization, `POST /api/operations/scheduling/optimization` keeps optimization side-effect free and optionally emits an HMAC-SHA256 signed `x-academic-proposal` header bound to `demo_instance_id`, capped by `academic_proposal_ttl_seconds` (600 s default) and `horizon.ends_at`. `POST /api/academic/plans` revalidates live PostgreSQL state and deduplicates retries via partial unique index `uq_academic_proposal` (`0005_academic_proposal_key`).
31. **Per-plan logical clock & explicit cancellation boundary:** Academic execution advances a persisted per-plan `details.clock` cleanly between `horizon.starts_at`, `reserved_start`, and `reserved_end` rather than depending on sleeping wall-clock timers. Cancelling a `PLANNED` academic job restores the bay (`AVAILABLE`) and sets the reservation `CANCELLED`; `ACTIVE` job cancellation is explicitly rejected (`409`). Simulated `RAIL` handoff (`CUSTOMS_DISPATCH`) releases yard slot occupancy (`CONTAINER` -> `DISPATCHED`) strictly inside PostgreSQL and emits zero `commands`, `tasks`, or MQTT messages.
32. **Write-protection boundary:** Unconditional registration of SQLAlchemy `protect_assignments` (`before_flush`) paired with an immediate `academic_demo` check keeps generic CRUD routes decoupled while ensuring active academic reservations, academic jobs, and completed simulated dispatches cannot be modified out-of-band (`409`), leaving standard mode unaffected.

## Conflicts and incomplete specifications

- Expected `docs/source/` materials are absent; consolidated source files reside under `portsync/`. A presentation and project summary were not found.
- 5–7 minute owner target vs source PRD's only explicit pass threshold (≤7 minutes); lower bound and under-5 behavior are undefined.
- 14-minute objective normalization is unexplained relative to job cycle target.
- “One worker process” and long-task process-pool isolation both appear in architecture, without final runtime topology.
- The API route list lacks full wire schemas; roles and many state transitions lack complete matrix.
- SQL baseline calls `gen_random_uuid()` without declaring extension/version and has no alert/device registry tables.
- Hardware bill of materials and measurement calibration are incomplete; named prototype parts do not establish production suitability.
- Performance targets mix assumptions and blueprint figures; no benchmark machine/load profile is set.

