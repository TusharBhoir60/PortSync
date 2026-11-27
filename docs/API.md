# Interfaces

## REST

All routes except login require authentication. Role rules are in [safety and security](modules/safety-security.md).

| Method and path | Purpose |
| --- | --- |
| `POST /api/auth/login` | Sign in |
| `GET, POST /api/users`; `PATCH /api/users/{id}` | Administer users (A) |
| `GET, POST /api/visits`; `PATCH /api/visits/{id}` | Vessel calls |
| `GET /api/resources`; `PATCH /api/resources/{id}` | Resources and status |
| `GET, POST /api/containers`; `PATCH /api/containers/{id}` | Containers |
| `GET /api/yard` | Slots and occupancy |
| `GET, POST /api/jobs`; `PATCH /api/jobs/{id}` | Move jobs |
| `GET, POST /api/dispatches`; `PATCH /api/dispatches/{id}` | Dispatch |
| `POST /api/plans` | Queue planning; returns 202 and a task ID |
| `GET /api/tasks/{id}` | Task state and result ID |
| `GET /api/plans/{id}` | Plan and explanations |
| `POST /api/plans/{id}/approve` or `/reject` | Decision |
| `POST /api/commands`; `GET /api/commands/{id}` | Gate command |
| `POST /api/simulations`; `GET /api/simulations/{id}` | What-if run |
| `POST /api/simulations/{id}/approve` | Create a new live PROPOSED plan |
| `GET /api/kpis`, `/api/events`, `/api/telemetry` | Reporting |

## Errors

Body: `{"code": "...", "message": "...", "details": {}}`

| Status | Code examples |
| --- | --- |
| 401 / 403 | `UNAUTHENTICATED`, `FORBIDDEN` |
| 404 | `NOT_FOUND` |
| 409 | `PLAN_STALE`, `RESERVATION_CONFLICT`, `INVALID_STATE` |
| 422 | `VALIDATION_ERROR` |

Writes that create plans, commands or simulations accept an `Idempotency-Key` header (A).

## WebSocket `/ws`

Authenticated. Message: `{"type": "...", "ts": "...", "data": {}}`

Types: `resource.updated`, `job.updated`, `container.updated`, `yard.updated`, `plan.updated`, `command.updated`, `simulation.updated`, `alert.raised`, `alert.cleared`.

After reconnecting, the client reloads state through REST.

## MQTT

| Topic | Direction | Contract |
| --- | --- | --- |
| `portsync/v1/crane/{id}/{vibration,temperature,current}` | Device to backend | Telemetry |
| `portsync/v1/truck/{id}/{fuel,location}` | Device to backend | Telemetry |
| `portsync/v1/gate/{id}/rfid` | Device to backend | Telemetry |
| `portsync/v1/gate/{id}/command` | Backend to device | Command |
| `portsync/v1/gate/{id}/ack` | Device to backend | Acknowledgement |

The braces list alternatives; each message uses one metric. QoS 1. Never retain command messages.
