# API specification

## Status

This is an interface inventory and behavioral contract synthesized from the supplied `portsync/docs/API.md`, JSON Schemas, and later implemented milestones. It is not a complete OpenAPI specification: some business-route request/response schemas, session mechanics and role policy remain unresolved. Registration and account lifecycle routes are implemented in M4.8.2; see [account lifecycle documentation](../modules/account-lifecycle.md).

The Milestone 3, Phase 3.3 audit of implemented identity and authorization behavior is documented in [identity-authorization-audit.md](identity-authorization-audit.md). The role scopes below remain implementation facts based on an assumed matrix, not owner-approved product policy.

## General rules

- REST prefix: `/api`. The login and public registration endpoints are unauthenticated; all other endpoints require authentication.
- Enforce role checks server-side on every write. Operational records currently follow the proposed role matrix from `portsync/docs/modules/safety-security.md`; owner confirmation is unresolved.
- Error body: `{"code":"...","message":"...","details":{}}`.
- Status families: `401/403` unauthenticated/forbidden, `404` not found, `409` stale/conflict/invalid state, `422` request validation.
- Creation of plans, commands and simulations accepts `Idempotency-Key` (source assumption). Scope, retention and replay response behavior need specification.
- Persist and exchange timestamps in UTC as ISO 8601.
- WebSocket is authenticated. On reconnect, reload authoritative state through REST.

## REST route inventory

| Method | Path | Purpose | Notes |
|---|---|---|---|
| `POST` | `/api/auth/login` | Sign in. | Request/session/refresh/logout semantics unspecified. |
| `POST` | `/api/auth/register` | Submit a public registration request. | Accepts name/email/password/confirmation only; normalizes email; creates a PENDING account without a role or token; generic `202` response for new and duplicate addresses. |
| `GET` | `/api/auth/me` | Return the authenticated user's current identity. | Requires an active bearer-authenticated user; returns only `id`, `name`, and verified database `role`. Missing, invalid, expired, or inactive-user tokens return `401`. |
| `GET`, `POST` | `/api/users` | List/create users. | `ADMIN`; list is paginated/searchable and filterable by `account_status`; admin create remains active and role-bearing. |
| `PATCH` | `/api/users/{id}` | Update user profile, password, or role. | `ADMIN`; direct status/active fields are rejected; role change is restricted to active users and audited, with last-admin protection. |
| `POST` | `/api/users/{id}/approve` | Approve a pending registration and assign a role. | `ADMIN`; atomic activation, role assignment, and audit event. |
| `POST` | `/api/users/{id}/reject` | Reject a pending registration. | `ADMIN`; status transition and audit event are atomic. |
| `POST` | `/api/users/{id}/deactivate` | Disable an active account. | `ADMIN`; last active administrator cannot be disabled; status and audit event are atomic. |
| `POST` | `/api/users/{id}/reactivate` | Reactivate a disabled account. | `ADMIN`; retains its assigned role; status and audit event are atomic. |
| `GET`, `POST` | `/api/vessels` | List/register vessels. | Port operator write scope. |
| `GET`, `PATCH`, `DELETE` | `/api/vessels/{id}` | Read/update/delete unused vessel. | Delete returns `409` when visits exist. |
| `GET`, `POST` | `/api/visits` | List/register vessel visits. | ETA changes update berth proposal in a later planning workflow. |
| `GET`, `PATCH`, `DELETE` | `/api/visits/{id}` | Read/update/cancel visit. | `DELETE` cancels; requires current `If-Match`. |
| `GET` | `/api/resources` | List resource state. | Query filters unspecified. |
| `POST` | `/api/resources` | Create berth, crane, truck, rail-bay or gate. | `ADMIN`; duplicate IDs return `409`. |
| `GET` | `/api/resources/{id}` | Read one resource. | Authenticated; ETag carries the resource version. |
| `PATCH` | `/api/resources/{id}` | Update resource/status. | `ADMIN`; requires a matching `If-Match` version. |
| `DELETE` | `/api/resources/{id}` | Delete an unused resource. | `ADMIN`; requires matching `If-Match`; referenced resource returns `409`; deletion event remains. |
| `GET`, `POST` | `/api/containers` | List/register containers. | Yard operator; registration starts with `PENDING` clearance. |
| `GET`, `PATCH`, `DELETE` | `/api/containers/{id}` | Read/update/delete an unused container. | Patch requires matching `If-Match`; delete conflicts with job/dispatch references. |
| `GET`, `POST` | `/api/yard` | List/create yard slots. | Yard operator writes; includes persisted occupancy. |
| `GET`, `PATCH`, `DELETE` | `/api/yard/{id}` | Read/update/delete yard slot. | Cannot reduce capacity below occupancy or delete an occupied slot. |
| `GET`, `POST` | `/api/jobs` | List/create move jobs. | Port operator; one open job per container. |
| `GET`, `PATCH`, `DELETE` | `/api/jobs/{id}` | Read/update/cancel job. | Patch requires matching `If-Match`; delete cancels. |
| `GET`, `POST` | `/api/dispatches` | List/create dispatch records. | Customs dispatch; rail bay, when supplied for RAIL, must be a `RAIL_BAY`. |
| `GET`, `PATCH`, `DELETE` | `/api/dispatches/{id}` | Read/update/cancel dispatch. | Delete cancels; status progression remains unresolved. |
| `POST` | `/api/plans` | Queue planning request. | Return `202` and task ID. |
| `GET` | `/api/tasks/{id}` | Read task status/result ID. | Task state model in database design. |
| `GET` | `/api/plans/{id}` | Read plan/explanations. | Include method, status, objective, versions, assignments/reasons. Exact shape TBD. |
| `POST` | `/api/plans/{id}/approve` | Approve plan. | Transactional, revalidate versions/constraints. |
| `POST` | `/api/plans/{id}/reject` | Reject plan. | Actor/reason requirements TBD. |
| `POST` | `/api/commands` | Queue gate command. | Backend publishes from durable outbox. |
| `GET` | `/api/commands/{id}` | Read command state. | Acknowledgement may arrive asynchronously. |
| `POST` | `/api/simulations` | Queue what-if run. | Return task/run identifier; same seed for baseline/disruption. |
| `GET` | `/api/simulations/{id}` | Read run and comparison. | Must identify synthetic/simulated data. |
| `POST` | `/api/simulations/{id}/approve` | Convert scenario into proposed live plan. | Rebuild from current live state; normal approval still required. |
| `GET` | `/api/kpis` | Read aggregate KPIs. | Time range/sample count/source label required. |
| `GET` | `/api/events` | Read event history. | Authenticated; paginated and filterable by entity and event type. |
| `GET` | `/api/telemetry` | Read telemetry. | Filters/range/pagination unresolved. |
| `POST` | `/api/operations/validate` | Validate a bounded read-only set of operational references/proposed assignments. | Requires an active authenticated user; no records are created or changed. |
| `POST` | `/api/operations/scheduling/edf` | Return a bounded deterministic EDF priority ordering. | Active-user authenticated; read-only; does not persist a plan or assert execution feasibility. |
| `GET`, `POST`, `PATCH` | `/api/operations/scheduling/capabilities` | Manage role/capability catalog. | Authenticated read; `ADMIN` write. |
| `GET`, `POST`, `DELETE` | `/api/resources/{id}/capabilities` | Read, link or revoke resource capabilities with effective periods. | Authenticated read; `ADMIN` write. |
| `GET`, `POST`, `DELETE` | `/api/jobs/{id}/resource-requirements` | Read or manage job role/capability requirements. | `PORT_OPERATOR` write; requires current job `If-Match`; updates Job.version. Multi-role rows are representable but eligibility excludes them in M4.3. |
| `GET`, `POST` | `/api/operations/scheduling/duration-profiles` | Read approved profiles or create a draft profile version. | Authenticated reads expose approved only; `ADMIN` can inspect drafts and create. Approval/revocation uses explicit subroutes. |
| `GET`, `POST` | `/api/resources/{id}/availability-windows` | Read or declare resource available, maintenance or unavailable periods. | Authenticated read; `ADMIN` write; active windows cannot overlap. |
| `POST` | `/api/operations/scheduling/eligibility` | Classify bounded jobs and list individually viable resource options. | Authenticated, repeatable-read, read-only preflight; not a joint schedule or assignment. |
| `POST` | `/api/operations/scheduling/optimization` | Request a bounded CP-SAT proposal over selected persisted jobs. | Requires exact `PORT_OPERATOR`; 32 jobs, seven-day horizon, two-second default/five-second maximum; read-only repeatable-read snapshot; API schema in `contracts/optimization-api.schema.json`. Returns proposals only and always reports execution feasibility as `NOT_EVALUATED`. In `academic_demo=true`, returns an optional signed `x-academic-proposal` header for valid single-job synthetic proposals. |
| `GET` | `/api/academic/plans` | List `academic_rail_v1` plans with optional `job_id` and `container_id` filters. | Academic-only (`academic_demo=true` and verified `portsync_academic` DB identity, else `404`/`403`); active user read. |
| `POST` | `/api/academic/plans` | Approve a signed single-job synthetic proposal idempotently. | `PORT_OPERATOR` only; verifies HMAC-SHA256 token, TTL/horizon bound, and live DB snapshot; creates `APPROVED` plan, `ACTIVE` reservation, `PLANNED` job, `RESERVED` bay. |
| `POST` | `/api/academic/plans/{plan_id}/transition/{action}` | Advance logical clock (`step`) or transition job (`start`, `complete`, `cancel`). | `PORT_OPERATOR` only; `start` re-verifies cleared/waiting container and capability/profile/window; `complete` requires `clock == reserved_end`; `cancel` allows `PLANNED` only. |
| `POST` | `/api/academic/dispatches/{dispatch_id}/handoff/{plan_id}` | Confirm simulated rail handoff for a completed academic staging job. | `CUSTOMS_DISPATCH` only; transitions pending `RAIL` dispatch and cleared container to `DISPATCHED`, decrements yard occupancy, emits no commands. |

## Operational validation preview

`POST /api/operations/validate` accepts at most 100 total items across resource, visit, container and job references, proposed yard-slot assignments, reservation intervals, and dispatch bay selections. Reservation intervals are timezone-aware, finite by construction, and half-open `[starts_at, ends_at)`. The response contains `valid` (`true`, `false`, or `null`), status (`VALID`, `INVALID`, `INDETERMINATE`), structured findings, assessed rule identifiers, and constraints explicitly not assessed. `INDETERMINATE` means no known violation was found but at least one applicable rule lacks an approved representation; it must not be treated as an approval or reservation.

The service checks resource existence/status, visit and container/job references, canceled/completed reservation owners, persisted active-reservation overlap, overlap among proposed reservations, current yard occupancy/capacity, and the existing RAIL-to-RAIL_BAY constraint. It does not write operational records or events. Authentication follows the existing global read policy for active users; no new role mapping is introduced.

Known unsupported checks are reported rather than guessed: job dependencies/sequencing, job/resource type compatibility and full release/deadline feasibility; container/yard-slot size/type compatibility; resource-pair compatibility (pair direction and JSON limits are undefined); visit/resource type compatibility, berth timing, reservation duration and ETA/departure window semantics; ROAD bay requirements and dispatch resource time occupancy; equipment freshness thresholds and health/fuel cutoffs. These require contract or product decisions before they can be enforced.

The EDF preview accepts up to 100 requested job IDs and sorts eligible records by `deadline_at` ascending, then stable numeric `job_id` ascending. The current `Job` schema has no creation timestamp or priority field. For this ordering-only endpoint, only `PENDING` jobs with `ready_at` set are included; other statuses remain unchanged and are returned with per-job exclusion reasons and related validation findings. The shared operational validator runs first. Its known note that job dependencies are not represented is explicitly non-blocking only for producing a deadline priority order; any assignment or approval workflow must resolve applicable validation rules separately. The response classifies ordering and validation completeness independently, exposes unresolved constraints, and always says execution feasibility is `NOT_EVALUATED`. Scheduling data is read in one read-only PostgreSQL `REPEATABLE READ` snapshot and includes `data_snapshot_at`; later commits are not reflected, so this endpoint is not an approval-time check.

## WebSocket `/api/ws/resource-state`

The current resource-state endpoint authenticates using the existing bearer token in the first JSON frame (`{"type":"authenticate","access_token":"..."}`), never as a URL parameter. It applies the REST resource-read policy: any active user with one of the five defined roles may subscribe; unknown roles are denied. After Redis confirms the subscription, the server sends `{"type":"connection.ready","schema_version":1}`.

Resource state notifications use `{"type":"resource.updated","schema_version":1,"event_id":"UUID","ts":"UTC ISO 8601","data":{"resource_id":"...","resource_type":"...","version":1,"state":{...}}}`. The supported state delta fields are status, health percentage, fuel percentage and position; only changed fields are included. The publisher emits accepted telemetry fuel snapshot changes and changed ADMIN resource updates after PostgreSQL commit. Redis Pub/Sub is transient and best effort; clients reload authoritative state through REST after reconnect. There is no replay cursor, ordering guarantee, heartbeat, backpressure policy or per-resource filtering.

## MQTT contracts

QoS 1. Never retain gate command messages. The listed braces represent alternatives: one metric per topic message.

| Topic | Direction | Message |
|---|---|---|
| `portsync/v1/crane/{id}/vibration` | Device → backend | Telemetry metric `vibration`, unit `mm/s` (assumption). |
| `portsync/v1/crane/{id}/temperature` | Device → backend | `temperature`, `degC`. |
| `portsync/v1/crane/{id}/current` | Device → backend | `current`, `A`. |
| `portsync/v1/truck/{id}/fuel` | Device → backend | `fuel`, percent 0–100. |
| `portsync/v1/truck/{id}/location` | Device → backend | WGS84 `{lat,lon}`. |
| `portsync/v1/gate/{id}/rfid` | Device → backend | RFID `tag` text. |
| `portsync/v1/gate/{id}/command` | Backend → device | Command schema below. |
| `portsync/v1/gate/{id}/ack` | Device → backend | Ack schema below. |

Telemetry JSON Schema is `portsync/contracts/telemetry.schema.json`. Required keys: `device_id`, `resource_id`, `seq`, `ts`, `metric`, `value`, `unit`, `source`. `source` is `real` or `synthetic`; live mode rejects synthetic. Validate topic/device/resource relationship, reject timestamps more than 5 seconds in the future (assumption), ignore duplicates by device/sequence/timestamp, store late replay without replacing a newer latest value.

Command JSON Schema is `portsync/contracts/command.schema.json`: `command_id` UUID, `target_id`, `action` (`OPEN`/`CLOSE`), `issued_at`, `expires_at`. Ack schema is `portsync/contracts/command-ack.schema.json`: command ID, target, result (`DONE`, `REJECTED_EXPIRED`, `FAILED`), optional gate state (`OPEN`, `CLOSED`, `UNKNOWN`), timestamp. Devices reject expired and repeated IDs, including after restart.

## Required planning semantics

- Planner creates a proposal only. No endpoint or service may directly convert solver output into live assignments without operator approval.
- Approval checks stored resource versions and current hard constraints, then atomically activates reservations and writes the decision event/outbox command where needed.
- `POST /api/plans` queues work and returns promptly; source p95 target to saved plan is ≤500 ms (assumption). CP-SAT search target is ≤100 ms.
- Scheduling scope: 4 berths, 4 cranes, 16 trucks. Deterministic OR-Tools CP-SAT with common validator; EDF is hint/fallback.
- Any endpoint fields supporting optional Groq are not specified. Groq must remain advisory and cannot change schedules, approve, or publish commands.

## Implemented Milestone 2 foundation routes

- `POST /api/auth/login` issues a signed, expiring bearer token. The first administrator is provisioned with `python -m app.create_admin`; there is no default credential.
- `GET /api/auth/me` derives identity from the validated bearer token and active database user. Its response is exactly `{ "id": integer, "name": string, "role": UserRole }`; it does not expose email, active state, password hash, token claims, or credentials. Missing, invalid, expired, or inactive-user authentication returns the shared `401 UNAUTHENTICATED` envelope. The frontend uses this response as its only identity and role source; the endpoint does not create a new permission system.
- M4.8.2 implements public registration and admin account lifecycle APIs. `users.account_status` is authoritative with `active` retained as a constrained compatibility projection. Login, `/me`, REST token resolution and periodic WebSocket revalidation require ACTIVE. Registration returns a generic pending response, does not issue a token, and cannot accept roles/status. See [account lifecycle implementation and limits](../modules/account-lifecycle.md).
- `GET /api/resources` accepts `page` (default 1), `page_size` (default 20, max 100), `type`, `status`, and `search`. Its response includes `items`, `page`, `page_size`, and `total`.
- Resource writes require `ADMIN`; resource reads require an authenticated active user. Update/delete use `If-Match` with the resource version; detail reads return that version in ETag.
- `GET /api/events` accepts `page`, `page_size`, `entity_type`, `entity_id`, and `type`. Events have no update/delete endpoint.
- Operational records use authenticated REST and `Page` responses with `items`, `page`, `page_size`, and `total`; page size is capped at 100. Lists support documented module filters (vessel name/IMO, visit vessel/status, container status/clearance/visit/slot, yard block, job status/container/release time, dispatch status/mode/container/bay).
- Write role mapping follows the source module's assumed role table: `PORT_OPERATOR` for vessels, visits and jobs; `YARD_OPERATOR` for yard slots and container records; `CUSTOMS_DISPATCH` for dispatch and standalone clearance changes. Resource writes remain `ADMIN` only. Reads require any active authenticated user.
- Visit, container and job reads return ETags and their updates/cancellations require matching `If-Match`. Vessel, yard-slot and dispatch rows have no version column in the existing schema; their updates use PostgreSQL row locks and do not claim stale-client detection.
- Vessel visit and job `DELETE` requests cancel their record and append an event. Dispatch `DELETE` cancels it. Vessel, container and yard-slot deletes are physical only when no protected operational references/occupancy exist; audit events remain append-only.
- Container yard-slot assignment changes lock the involved slots in sorted ID order and update each slot's `occupied` counter in the same PostgreSQL transaction. Capacity is checked before assignment; full slots return `409`.
- Container and yard-slot writes verify the stored `occupied` count against container references and return `409` if pre-existing data is inconsistent. Customs dispatch changes clearance through a standalone container patch.
- `RAIL` dispatches validate a supplied `bay_id` as an existing `RAIL_BAY` resource. The schema permits null bay IDs; this API does not assume one is mandatory.
- Errors follow the shared error envelope for authorization, validation, missing rows and conflicts.

## Missing contract details

OpenAPI document/version, refresh/logout/session lifecycle, confirmation of the source's assumed role matrix, full visit/job/container/dispatch transition graphs, status transitions beyond cancellation, clearance rules, job-to-resource assignment representation, valid destination registry/semantics, whether RAIL requires a bay, and how persisted yard occupancy should be reconciled with existing container rows remain unresolved. Job models contain no direct resource IDs; resource assignments continue to be represented by reservations/plans, whose APIs are outside this milestone. Plan explanation schema, task polling cadence, idempotency behavior, WebSocket reconnection/auth and MQTT identity provisioning are also unresolved.

