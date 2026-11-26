# API specification

## Status

This is an interface inventory and behavioral contract synthesized from the supplied `portsync/docs/API.md` and JSON Schemas. It is not yet a complete OpenAPI specification: most request/response schemas, pagination rules, filters, session mechanics and role matrix are unresolved. Do not invent them in endpoint implementations.

## General rules

- REST prefix: `/api`. Every endpoint except login requires authentication.
- Enforce role checks server-side on every write. See the unresolved ownership mapping in the safety/security requirements.
- Error body: `{"code":"...","message":"...","details":{}}`.
- Status families: `401/403` unauthenticated/forbidden, `404` not found, `409` stale/conflict/invalid state, `422` request validation.
- Creation of plans, commands and simulations accepts `Idempotency-Key` (source assumption). Scope, retention and replay response behavior need specification.
- Persist and exchange timestamps in UTC as ISO 8601.
- WebSocket is authenticated. On reconnect, reload authoritative state through REST.

## REST route inventory

| Method | Path | Purpose | Notes |
|---|---|---|---|
| `POST` | `/api/auth/login` | Sign in. | Request/session/refresh/logout semantics unspecified. |
| `GET`, `POST` | `/api/users` | List/create users. | Admin scope assumed in source. |
| `PATCH` | `/api/users/{id}` | Update user. | Admin scope assumed. |
| `GET`, `POST` | `/api/visits` | List/register vessel visits. | ETA changes update berth proposal. |
| `PATCH` | `/api/visits/{id}` | Update visit. | Allowed transitions/fields unresolved. |
| `GET` | `/api/resources` | List resource state. | Query filters unspecified. |
| `PATCH` | `/api/resources/{id}` | Update resource/status. | Role and transition validation required. |
| `GET`, `POST` | `/api/containers` | List/register containers. | Schema unresolved. |
| `PATCH` | `/api/containers/{id}` | Update container. | History-bearing records are not deleted. |
| `GET` | `/api/yard` | Read slots and occupancy. | Slot mutation route not listed. |
| `GET`, `POST` | `/api/jobs` | List/create move jobs. | One open job per container. |
| `PATCH` | `/api/jobs/{id}` | Update job. | State machine required. |
| `GET`, `POST` | `/api/dispatches` | List/create dispatch records. | Road/rail, bay and status rules. |
| `PATCH` | `/api/dispatches/{id}` | Update dispatch. | Clearance requirements unspecified. |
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
| `GET` | `/api/events` | Read event history. | Filters/pagination unresolved. |
| `GET` | `/api/telemetry` | Read telemetry. | Filters/range/pagination unresolved. |

## WebSocket `/ws`

Authenticated messages use envelope `{"type":"...","ts":"...","data":{}}`.

Documented event types: `resource.updated`, `job.updated`, `container.updated`, `yard.updated`, `plan.updated`, `command.updated`, `simulation.updated`, `alert.raised`, `alert.cleared`.

Messages are notifications, not the authority for current state. Reconnect behavior is REST reload. Ordering guarantees, replay cursor, heartbeat, backpressure and per-role filtering are unspecified.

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

## Missing contract details

OpenAPI document/version, request/response schemas, auth/session mechanism, role-per-route matrix, CRUD filters/pagination/sorting, conflict details, plan explanation schema, task polling cadence, idempotency behavior, WebSocket reconnection/auth and MQTT identity provisioning must be settled before API implementation.

