# Database design

## Authority and baseline

PostgreSQL is PortSync's authoritative source of truth. Redis is limited to cache, transient notifications and isolated/disposable simulation snapshots. Durable application state must survive Redis loss. The executable baseline currently supplied is `portsync/contracts/schema.sql`; schema changes use migrations (SQLAlchemy/Alembic are proposed assumptions).

The baseline enables `btree_gist` and uses PostgreSQL range exclusion for active reservations. Exact PostgreSQL version and the extension requirement for `gen_random_uuid()` are not specified and must be decided before the first migration.

## Entities in the supplied baseline

| Table | Purpose and key relationships |
|---|---|
| `users` | Identity, normalized unique email, password hash, nullable role for unapproved registrations, `account_status` lifecycle state, and constrained `active` compatibility flag. Revision `0004_user_account_lifecycle` backfills existing accounts without changing their roles. |
| `vessels` | Vessel identity (`imo`, name). |
| `vessel_visits` | Vessel call, ETA/ATA/departure, status, optimistic version. |
| `resources` | Berths, cranes, trucks, rail bays and gates; status, health/fuel, position and version. IDs are stable text IDs. |
| `compatibility` | Allowed resource pairs with JSON limits. Semantics/direction of pairs are not defined. |
| `yard_slots` | Block, position, capacity and occupancy. |
| `containers` | Cargo attributes, visit, location, clearance, status and version. |
| `jobs` | One container move with origin/destination, release/deadline, readiness/completion and state. Partial unique index permits one open job per container. |
| `plans` | EDF/CP-SAT method, objective, JSON details, resource versions, decision status and actor/time. |
| `reservations` | Plan/job-or-visit resource time ranges and status. Exactly one job or visit per row. |
| `dispatches` | Road/rail departure, bay, planned/actual time and status. |
| `commands` | Gate outbox row with UUID, target, action, creator, expiry and acknowledgement time. |
| `events` | Append-oriented entity history/audit with actor, type, timestamp and JSON detail. |
| `telemetry` | Time-partitioned readings keyed by device, sequence and timestamp; resource, metric, value, unit and source. |
| `tasks` | Durable plan/simulation task queue with payload, state, attempts, result and optional idempotency key. |
| `simulation_runs` | Scenario, seed, JSON input/results, status and creator. |
| `capabilities` | Normalized active/inactive catalog of resource capabilities used by scheduling requirements. |
| `resource_capabilities` | Effective-dated resource-to-capability links with source and audit state; active links for the same pair cannot overlap. |
| `job_resource_requirements` | Job operation requirements keyed by extensible role and capability; multiple roles are representable for future synchronized scheduling. |
| `duration_profiles` | Immutable, versioned operation/role/capability durations with effective period, provenance, approval and audit state. Only approved non-synthetic profiles may be scheduling inputs. |
| `resource_availability_windows` | Source-attributed UTC half-open available, maintenance or unavailable periods; active windows for a resource cannot overlap. |

## State enumerations in the source contract

| Entity | States |
|---|---|
| Visit | `APPROACHING`, `WAITING`, `DOCKED`, `OPERATING`, `COMPLETED`, `CANCELLED` |
| Resource | `AVAILABLE`, `RESERVED`, `OCCUPIED`, `OPERATING`, `RELEASED`, `FAULT`, `MAINTENANCE`, `OFFLINE` |
| Container | `WAITING`, `ALLOCATED`, `MOVING`, `STORED`, `DISPATCHED` |
| Clearance | `PENDING`, `CLEARED`, `HELD` |
| Job | `PENDING`, `PLANNED`, `ACTIVE`, `HELD`, `COMPLETED`, `CANCELLED` |
| Plan | `PROPOSED`, `APPROVED`, `REJECTED`, `STALE` |
| Reservation | `PROPOSED`, `ACTIVE`, `COMPLETED`, `CANCELLED` |
| Command | `PENDING`, `SENT`, `ACKED`, `FAILED`, `EXPIRED` |
| Task / simulation run | `QUEUED`, `RUNNING`, `DONE`, `FAILED` |
| Dispatch | `PENDING`, `DISPATCHED`, `CANCELLED` |

## Integrity and transaction rules

- Reservation periods are non-empty, finite, half-open `[start,end)` ranges. Adjacent jobs may share an endpoint.
- A PostgreSQL GiST exclusion constraint prevents overlapping `ACTIVE` reservations for one resource. Never disable it.
- Only `ACTIVE` reservations block resource time; `PROPOSED` plans do not consume live capacity.
- A reservation refers to exactly one job or one vessel visit.
- Approval is atomic: version checks, locking, current validation, reservation activation, audit event and outbox enqueue commit or roll back together.
- Lock resources in stable ID order to reduce deadlocks. Claim queue/outbox work with `FOR UPDATE SKIP LOCKED`.
- `resources.version` changes on booking, status or compatibility changes, not routine readings. Plans store versions for optimistic stale detection.
- Events are append-only; app role receives no UPDATE/DELETE permissions. State change and corresponding event share a transaction.
- Yard occupancy changes must be checked under a row lock and remain within slot capacity.
- The operational API locks yard slots before assigning/moving/removing a container and adjusts `yard_slots.occupied` in the same transaction. Direct database writers must preserve this counter invariant; the baseline has no trigger or constraint relating the counter to container rows.
- History-bearing records are cancelled rather than deleted. Current assignments are derived from active reservations.
- Enforce idempotency and uniqueness in PostgreSQL; application checks alone are insufficient.

## Telemetry retention and partitions

Telemetry is partitioned by `ts` range. A scheduled process must create daily partitions before readings arrive; default partition is a safety net. Source assumption: raw readings retained 7 days; one-minute summaries retained longer, period TBD. Events retained for the whole pilot. Late replay may be stored but must not replace a newer latest value. Deduplication in ingest uses device ID, sequence and timestamp; the source table primary key matches these values.

## Redis data classes

- Latest reading/cache values, with source and timestamp/freshness metadata.
- Transient WebSocket notification/fan-out state.
- Isolated temporary simulation snapshots keyed by run/version, safe to expire or delete.

Redis must not be used to approve plans, arbitrate reservations, keep the only copy of simulation input/results, or represent the sole current operational state.

## Gaps before schema implementation

1. Declare PostgreSQL version and `gen_random_uuid()` provider (`pgcrypto`/version support).
2. Define device registry and credentials/resource bindings, or explain how topic identity is securely mapped without one.
3. Define alerts persistence and dedup/clear history; current schema has no alert table.
4. Define task leases/heartbeat, completion timestamps, error representation, retry policy and max attempts.
5. Define command publish lease/attempt count, serialized payload, SENT transition timing and ack correlation; source contract only has minimal fields.
6. Define telemetry summaries, partition creation/retention jobs and migration strategy for default partition.
7. Define detailed compatibility shape and whether pairs are directional; add data constraints for resource type.
8. Define whether `resources.position` and slot positions are JSON or typed coordinates, plus validation.
9. Define job-resource assignment representation in `plans.details` and reservation rows, and shape/version of plan explanations.
10. Define dispatch/clearance transitions and how `bay_id` must reference a `RAIL_BAY` resource.
11. Define idempotency key scope, expiry/retention and response replay; task table currently has one global unique key.
12. Define audit actor for system/worker events, since `actor_id` is nullable.
13. Define hard deletion/retention/anonymization policy for user and cargo records.

### M4.3 scheduling data extension

Alembic revision `0003_scheduling_data` implements the five scheduling tables listed above. It adds no operational seed rows and does not alter the existing resource-pair `compatibility` table. The extension records capability eligibility, one or more role requirements, approved duration profiles and explicit availability periods; see [`scheduling-data.md`](../modules/scheduling-data.md) for API and policy details.

The extension does not resolve canonical job eligibility, duration calibration, capability vocabulary, telemetry freshness/health thresholds, proposed-reservation replanning semantics, or operating-calendar policy. The read-only M4.3 eligibility API is a conservative preflight under explicit provisional rules, not a CP-SAT feasibility result. These unresolved decisions remain blockers for solver implementation.

## Milestone 2 operational API enforcement

- Vessel visits reference `vessels`; containers reference existing visits and yard slots; jobs reference existing containers; dispatches reference existing containers and any supplied bay resource. These relationships use the existing foreign keys; no migration was added.
- Container slot assignment checks and updates the existing occupancy counter under PostgreSQL row locks. A counter below capacity is required for a new assignment; moves decrement the previous slot and increment the next slot atomically.
- A RAIL dispatch with a non-null bay must reference a resource of type `RAIL_BAY`. The schema permits a null bay and the API does not presume it is mandatory. ROAD bay requirements remain undefined.
- The jobs table has no direct resource reference. Resource assignments are represented by reservation rows/plans; no job resource assignment endpoint exists in this milestone.
- The source enumerates states but does not define full transition graphs. The API permits cancellation for visits, jobs and pending dispatches; it rejects other status changes with `409` pending an approved transition contract. Container status progression is likewise rejected on update. Create accepts a valid enumerated initial status. This intentionally leaves state progression unresolved rather than inferring an operational graph.

## R5 academic execution extension

- Alembic revision `0005_academic_proposal_key` adds partial unique index `uq_academic_proposal` on `plans ((details->>'proposal_id')) WHERE details->>'kind' = 'academic_rail_v1'` to enforce idempotent academic plan approval at the database level.
- Academic approvals store `APPROVED` `plans` rows with `method = 'CP_SAT'`, `state_versions` snapshot fingerprints, and `details` containing `kind: "academic_rail_v1"`, `proposal_id` (sha256 of signed token), `assignment`, `horizon`, logical simulation `clock`, `started_at` (when started), and `dispatch_id` (when handed off).
- Each approved academic plan creates one half-open `[starts_at, ends_at)` `reservations` row (`ACTIVE`, then `COMPLETED` or `CANCELLED`) guarded by the existing `reservations_no_overlap` GiST exclusion constraint.
- In `academic_demo=true`, SQLAlchemy `before_flush` hook `protect_assignments` blocks generic CRUD/config mutations against `academic_rail_v1` jobs, completed simulated dispatches, or records guarded by an `ACTIVE` academic reservation (`409 Conflict`). All R5 routes serialize mutations via `pg_try_advisory_xact_lock(741932805)` and `FOR UPDATE` row locks.

