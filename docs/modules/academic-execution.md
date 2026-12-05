# Academic rail staging and handoff

R5 implements a bounded academic-only simulated operational lifecycle layered on top of read-only CP-SAT optimization:

`Operational job -> validated proposal -> approved plan -> resource reservation -> simulated start -> simulated completion -> eligible dispatch completion`

## Scope and isolation

- R5 supports proposals containing **exactly one** assigned synthetic rail staging job (`SYNTHETIC` duration profile provenance on `RB1` or `RB2`). Multi-resource jobs, unapproved production workflows, and physical equipment control remain out of scope.
- Every endpoint under `/api/academic` fails closed via `check_identity(db)`:
  - Returns HTTP `404` (`"Academic execution unavailable"`) when `settings.academic_demo` is `false` (default in standard and production configurations).
  - Returns HTTP `403` (`"Academic database identity mismatch"`) unless `pg_database` confirms database `portsync_academic`, role `academic_app`, and database comment `portsync-academic:<demo_instance_id>`.
- No records are written to `commands` or `tasks`, no SimPy run mutates live state, and no MQTT gate or device commands are issued. All synthetic assignments, plans, and handoffs remain explicitly labelled (`SYNTHETIC` / `Simulation only`).

## Signed proposal snapshot and approval idempotency

- Normal read-only `POST /api/operations/scheduling/optimization` emits an optional `x-academic-proposal` HTTP response header (via `academic_execution.seal`) only when the runtime is in academic demo mode, the result is valid, and it contains one synthetic assignment with zero excluded jobs.
- The proposal token is HMAC-SHA256 signed with a derived subkey (`hmac(auth_secret, "portsync-academic-plan-v1-key")`, domain separator `portsync-academic-plan-v1`), bound to `demo_instance_id`, and carries the validated request (`job_ids`, `horizon`), `snapshot_at`, `solver_status`, assigned interval (`starts_at`, `ends_at`, `resource_id`, profile ID/version/provenance), and a state fingerprint (`job_version`, `container_version`, `container_id`, `visit_id`, `visit_version`, `capability_id`, capability grants, availability windows, bay versions, active reservations). Raw `auth_secret` bytes are never exposed or directly used as the proposal HMAC key.
- Generating a proposal remains completely free of execution side effects (`plans = 0`, `reservations = 0`).
- `POST /api/academic/plans` (exact `PORT_OPERATOR`) validates:
  1. Tampering or signature mismatch (`409` `"Invalid proposal signature"`), malformed payload (`409` `"Invalid proposal payload"`), or cross-instance token (`409` `"Proposal belongs to another academic instance"`).
  2. Idempotent retry via `sha256(proposal_token)` against partial unique index `uq_academic_proposal` (`details->>'proposal_id'` where `details->>'kind' = 'academic_rail_v1'`): retries of an already approved token return the existing `200` plan view without duplicating rows or side effects, even after the approval TTL window elapses.
  3. Freshness window (for new, unapproved tokens): rejects with `409` (`"Proposal expired. Generate a new proposal."`) when `now >= min(horizon.ends_at, snapshot_at + academic_proposal_ttl_seconds)` (default TTL `600` seconds). Requesting a fresh optimization proposal produces a new signed token.
  4. Authoritative revalidation against current PostgreSQL records via `build_validated_optimization_problem(db, interval)` and `snapshot(db, problem)`: rejects mutated jobs, containers, visits, resources, capabilities, profiles, availability windows, or new overlapping reservations with `409` (`"Proposal is stale. Recheck eligibility and generate a new proposal."` or `"Current records do not support this exact assignment"`).
- On success, `approve()` atomically creates one `APPROVED` `Plan`, one `ACTIVE` half-open `[starts_at, ends_at)` `Reservation` (enforced by PostgreSQL exclusion constraint `reservations_no_overlap`), transitions the job to `PLANNED` (`version += 1`) and bay to `RESERVED` (`version += 1`), sets `plans.details["clock"] = horizon.starts_at`, writes four actor-attributed audit events (`PLAN`, `JOB`, `RESOURCE`, `RESERVATION`), commits, and publishes the bay state delta to `/api/ws/resource-state`.

## State transitions and simulation clock

All state changes occur inside single PostgreSQL transactions guarded by `check_identity`, advisory write lock `pg_try_advisory_xact_lock(741932805)`, and row locks (`FOR UPDATE`).

| Action / Endpoint | Actor | Preconditions | Persisted state effects | Audit event(s) & WS |
|---|---|---|---|---|
| `GET /api/academic/plans` | Any active user (`academic_demo=true`) | Valid DB identity; optional `job_id`, `container_id` filters | Read-only list of `academic_rail_v1` plans | None |
| `POST /api/academic/plans` | `PORT_OPERATOR` | Valid sealed token, TTL valid, snapshot matches live DB, `PENDING` job, `AVAILABLE` bay, `SYNTHETIC` profile | `Plan` `APPROVED`, `Reservation` `ACTIVE`, `Job` `PLANNED`, `Resource` `RESERVED`, `clock = horizon.starts_at` | `ACADEMIC_PLAN_APPROVED` (`PLAN`, `JOB`, `RESOURCE`, `RESERVATION`) + WS |
| `POST /api/academic/plans/{plan_id}/transition/step` | `PORT_OPERATOR` | Active reservation; `PLANNED` (`clock < reserved_start`) or `ACTIVE` (`clock < reserved_end`) | Advances per-plan `details.clock` to `reserved_start` (if `PLANNED`) or `reserved_end` (if `ACTIVE`) | `ACADEMIC_CLOCK_STEPPED` (`PLAN`, no WS) |
| `POST /api/academic/plans/{plan_id}/transition/start` | `PORT_OPERATOR` | Active reservation, `Job` `PLANNED`, `clock == reserved_start`; `verify_start()` passes (`CLEARED`, `WAITING`, unchanged container version, valid profile/link/window, active capability/visit) | `Job` `ACTIVE` (`version += 1`), `Resource` `OPERATING` (`version += 1`), `details.started_at = clock` | `ACADEMIC_JOB_ACTIVE` (`PLAN`, `JOB`, `RESOURCE`, `RESERVATION`) + WS |
| `POST /api/academic/plans/{plan_id}/transition/complete` | `PORT_OPERATOR` | Active reservation, `Job` `ACTIVE`, `Resource` `OPERATING`, `clock == reserved_end` | `Job` `COMPLETED` (`completed_at = clock`, `version += 1`), `Resource` `AVAILABLE` (`version += 1`), `Reservation` `COMPLETED` | `ACADEMIC_JOB_COMPLETED` (`PLAN`, `JOB`, `RESOURCE`, `RESERVATION`) + WS |
| `POST /api/academic/plans/{plan_id}/transition/cancel` | `PORT_OPERATOR` | Active reservation, `Job` `PLANNED` (`ACTIVE` cancellation is rejected with `409`) | `Job` `CANCELLED` (`version += 1`), `Resource` `AVAILABLE` (`version += 1`), `Reservation` `CANCELLED` | `ACADEMIC_JOB_CANCELLED` (`PLAN`, `JOB`, `RESOURCE`, `RESERVATION`) + WS |
| `POST /api/academic/dispatches/{dispatch_id}/handoff/{plan_id}` | `CUSTOMS_DISPATCH` | Pending `RAIL` dispatch with matching container & bay, `CLEARED` `WAITING` container at approved `container_version`, `COMPLETED` latest job & reservation, not yet handed off | `clock = max(job.completed_at, dispatch.planned_at)`, `Dispatch` `DISPATCHED` (`actual_at = clock`), `Container` `DISPATCHED` (`version += 1`), yard slot `occupied` decremented (`-1`) & `yard_slot_id = NULL` | `ACADEMIC_HANDOFF_CONFIRMED` (`PLAN`, `DISPATCH`), `ACADEMIC_CONTAINER_DISPATCHED` (`CONTAINER`), `YARD_SLOT_OCCUPANCY_CHANGED` (`YARD_SLOT` if slotted) |

Every academic audit event stores `{"plan_id": ..., "simulated_at": ..., "source": "SYNTHETIC"}` alongside PostgreSQL `occurred_at` (UTC wall clock).

## Concurrency and mutation protection

- **Session flush guard (`protect_assignments`):** Attached unconditionally in `get_session_factory()` (`before_flush`), immediately returning outside `academic_demo` or inside marked academic routes (`db.info["academic_rail_v1"]`). While an academic reservation is `ACTIVE`, generic CRUD/config routes attempting to flush mutations to that job, container, resource, vessel visit, capability, duration profile, resource capability, availability window, or job requirement acquire the advisory lock and fail with `409` (`"Manage this approved job through its academic plan."` / `"An active academic reservation protects this record."`). Generic mutations to a job or completed simulated dispatch tied to any `academic_rail_v1` plan are likewise blocked.
- **Serialization:** Concurrent academic approvals or transitions serialize via `pg_try_advisory_xact_lock(741932805)` (`409` `"Another academic write is in progress. Retry after it finishes."`) plus `FOR UPDATE` row locks on the `Plan`, `Reservation`, `Job`, `Resource`, `Container`, and `Dispatch`, with PostgreSQL's `reservations_no_overlap` GiST index as the final authority.

## UI integration

- `/optimization` (`OptimizationWorkspace`) renders `ApproveProposal` only when both `x-academic-proposal` is returned and `PORT_OPERATOR` owns the view.
- `/jobs/:jobId`, `/dispatches/:dispatchId`, and `/` (`OperationsCenter`) render `AcademicPlans` showing wall-clock approval metadata, the logical simulation clock (`(logical simulation clock)`), simulation-only notices, and role-gated transition/handoff controls.
- For `PLANNED` and `ACTIVE` jobs linked to an active academic execution, `MovementActions` disables generic `Edit job`, `Set readiness`, and `Cancel job` controls and directs operators to the simulation controls.
