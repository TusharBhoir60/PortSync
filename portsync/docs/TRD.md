# Technical requirements

## Stack

| Layer | Choice |
| --- | --- |
| Web | React, TypeScript, Vite, Tailwind CSS, SVG twin |
| Backend | Python, FastAPI, one worker process |
| Data access | SQLAlchemy, Alembic (A) |
| Database | PostgreSQL with `btree_gist` |
| Cache | Redis |
| Messaging | Mosquitto MQTT |
| Planning | EDF and OR-Tools CP-SAT |
| Simulation | SimPy |
| Tests | pytest, Vitest, Playwright (A) |
| Local environment | Docker Compose (A) |

Pin exact versions when the project is scaffolded.

## Performance

| Item | Target |
| --- | --- |
| CP-SAT search limit | 100 ms |
| `POST /api/plans` to saved plan, p95 (A) | 500 ms or less |
| What-if run | Under 2 s |
| Telemetry (A) | 44 messages/s sustained |
| Rolling planning window (A) | 32 jobs |

State the test machine with every latency result.

## Reliability

- Approval is one database transaction.
- Commands use an outbox, unique ID, expiry and acknowledgement.
- Duplicate telemetry and commands have no repeated effect.
- Workers resume queued tasks after restart. A task stuck in RUNNING is retried or failed.
- Redis loss must not lose authoritative data.
- Back up PostgreSQL and test restore before any physical pilot.

## Security

- Password hashing with a maintained library; expiring sessions.
- Server-side role checks on every write.
- MQTT TLS, per-device credentials and topic permissions.
- Secrets supplied by environment; `.env` is ignored by Git.

## Data retention (A)

Raw telemetry: 7 days. One-minute summaries: longer, period not yet set. Events: kept for the whole pilot.

## Observability

Log request ID, plan ID, command ID and task ID. Measure solver time, end-to-end planning time, message lag, stale devices and failed commands.
