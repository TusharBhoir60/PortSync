# Scheduling data foundation (M4.3)

## Scope

This milestone adds authoritative configuration data and a read-only eligibility preflight. It does not install OR-Tools, create a CP-SAT model, reserve resources, approve a plan, change job lifecycle state, or change the existing EDF endpoint. The eligibility response is per-job input readiness; individually listed resource candidates do not prove that multiple jobs can be scheduled together.

## Data model

- **Capability** is an administrator-managed, active/inactive catalog entry. The code is a stable uppercase identifier, not a hardcoded resource type. Capability names do not imply a job fit by themselves.
- **ResourceCapability** links a resource to a capability over a finite UTC `tstzrange` using `[start,end)` bounds. Links are source-attributed and append/revoke auditable. The database prevents overlapping active periods for the same resource/capability. The existing resource-to-resource `compatibility` table is unchanged and is not used as job-resource compatibility.
- **JobResourceRequirement** links a job's extensible `role_code` and `operation_code` to a capability. The table and API can represent multiple distinct roles per job for later synchronized operations. Current eligibility rejects jobs with more than one role instead of partially using them. Requirement changes require `If-Match`, are limited to PENDING jobs, increment the job version and append an event.
- **DurationProfile** is keyed by operation, role and capability, has a monotonically assigned version, numeric duration and explicit SECOND/MINUTE unit, finite effective interval, provenance/source, creator and approval/revocation audit. Profiles are immutable after creation; corrections create another version. The database prevents overlapping APPROVED profile periods for one key. Only approved profiles are visible to ordinary authenticated readers and usable by eligibility. Only `MEASURED` and `APPROVED_STUDY` provenance can be approved; `SYNTHETIC` and unverified `OTHER` provenance cannot.
- **ResourceAvailabilityWindow** records explicit AVAILABLE, MAINTENANCE or UNAVAILABLE periods and source/audit fields. Every period is finite, timezone-aware and half-open. Active windows for one resource cannot overlap, including across kinds; operators represent available segments around maintenance/outage intervals. Absence of an AVAILABLE window means the resource is not certified available for the requested interval. Cancelled windows remain auditable.

The migration adds these tables and indexes only. It does not seed capabilities, requirements, durations, calendars or synthetic “operational” values. Existing operational records are not backfilled or rewritten.

The R2 fixture can supply a synthetic draft duration to eligibility in the verified academic environment. The exception is limited to its documented rail staging profile and two bays. The approval API continues to require measured or approved-study provenance. See the [academic demo runbook](../development/academic-demo.md).

## Eligibility preflight

`POST /api/operations/scheduling/eligibility` accepts unique job IDs (maximum 100) and an aware start/end horizon. It reads one PostgreSQL repeatable-read, read-only snapshot and reports per job `ELIGIBLE`, `INELIGIBLE`, or `INDETERMINATE`, reason codes, role count, candidate resource IDs, and the applicable approved profile ID/version when found.

The explicit M4.3 policy is separate from EDF and is intentionally conservative:

1. Only `PENDING` jobs are candidates; other statuses are excluded. `ready_at` is required, and the earliest possible start is `max(release_at, ready_at)`. A job whose earliest start is outside the requested horizon is excluded.
2. The referenced container must exist. `HELD` clearance excludes the job. `PENDING` clearance is INDETERMINATE because clearance requirements by move type are not approved. Only `CLEARED` proceeds.
3. The container must be in `WAITING`; other container statuses are INDETERMINATE because their relationship to job eligibility is not yet specified. A container linked to a completed/cancelled visit is INDETERMINATE; berth/visit dependency semantics remain open.
4. The job must have exactly one resource-role requirement. None is INELIGIBLE; more than one is INELIGIBLE for this solver generation, with `MULTI_RESOURCE_ROLE_UNSUPPORTED`. No role is partially scheduled.
5. The capability must be active and exactly one matching APPROVED duration profile must cover the entire requested horizon. No profile, draft-only profile, inactive capability, or ambiguous profile is not schedulable input.
6. Candidate resources must currently have status AVAILABLE, an active capability link overlapping a possible job interval, and an explicit AVAILABLE window. A duration-sized free interval must fit after release/readiness and within the horizon, capability validity, profile validity and availability window.
7. ACTIVE reservation intervals block a candidate slot. A conflicting PROPOSED reservation yields INDETERMINATE if no other clear slot is found; its policy as a replan hold remains unresolved. All intervals are half-open. Durations are rounded up to whole seconds for this preflight.
8. A job with no individually feasible resource option is INELIGIBLE. This check does not model competition among jobs; CP-SAT must still solve the joint no-overlap problem.

The API never modifies the job, container, resource, reservation, dispatch, or plan. Configuration writes are separately authorized and append audit events.

## APIs and authorization

All reads require the existing active-user bearer authentication and paged collections use the shared `Page` envelope (default page size 20, maximum 100). Writes use the established existing roles:

| API | Authorization and behavior |
|---|---|
| `GET/POST/PATCH /api/operations/scheduling/capabilities` | Authenticated read; ADMIN create and active/description update. Capabilities are deactivated, not deleted. |
| `GET/POST/DELETE /api/resources/{id}/capabilities` | Authenticated read; ADMIN link/revoke with effective period and source. |
| `GET/POST/DELETE /api/jobs/{id}/resource-requirements` | Authenticated read; PORT_OPERATOR add/remove. Mutations require current `If-Match`, are limited to PENDING jobs and increment Job.version. Multiple distinct role rows are representable. |
| `GET/POST /api/operations/scheduling/duration-profiles`; `POST /{id}/approve`, `POST /{id}/revoke` | Authenticated users see APPROVED profiles. ADMIN may inspect drafts, create new immutable versions, approve non-synthetic drafts, and revoke approved profiles. Overlap conflicts return 409. |
| `GET/POST /api/resources/{id}/availability-windows`; `POST /{id}/cancel` | Authenticated read; ADMIN create/cancel source-attributed windows. Overlap conflicts return 409. |
| `POST /api/operations/scheduling/eligibility` | Authenticated, bounded, read-only preflight. No assignment or reservation is persisted. |

Resource IDs, capability IDs, job IDs and references are validated. Profile/window effective periods must be finite, nonempty, timezone-aware `[start,end)` intervals. Database constraints provide race-safe overlap and version uniqueness protection. Event records are committed atomically with each configuration change.

## Future synchronized multi-resource work

Represent a move's coordinated resources as multiple `JobResourceRequirement` rows with distinct roles, such as future role identifiers approved by operations. A future solver must create one optional interval per role, link intervals to the same job-level operation start/finish according to approved synchronization semantics, and require every role to be present for a valid assignment. It must never accept the current M4.3 `MULTI_RESOURCE_ROLE_UNSUPPORTED` item as a partial crane-only or truck-only assignment. Role names, role count, synchronization offsets, and whether durations are shared or role-specific still need product decisions.

## Remaining decisions

- Whether the initial PENDING + `ready_at` predicate and `max(release_at, ready_at)` are the canonical policy, and how PLANNED/ACTIVE/HELD jobs are treated in replanning.
- Whether clearance must be CLEARED for every operation or can be waived for specified move classes; how container status and vessel-visit state affect eligibility.
- Meaning of proposed reservations during replanning and exact behavior for a job already represented by an active/proposed reservation.
- Approved capability vocabulary, container weight/size limits, job classification dimensions and duration measurement/calibration authority.
- Whether current resource status AVAILABLE is sufficient for future windows; telemetry metrics, source requirements, freshness bounds and health/fuel thresholds remain unimplemented gates.
- Whether operating windows recur by shift, how DST/local calendars are converted to UTC, and how cancellations affect already proposed plans.
- Which users may approve duration profiles and whether approval requires a second person.

No production capability, duration or availability records should be created until these policies and their source data are approved. Synthetic test fixtures are not operational inputs.
