# Project progress

## Current status

**Milestone 1: Project Foundation implemented and verified.** The application remains a foundation shell; no PortSync business modules have been implemented.

## Completed

- Read the contributor guide and relevant architecture, database, API, data-flow, decision and test-plan documents before implementation.
- Added the frontend/backend monorepo structure, reusable React layout, React Router routes, Vite API proxy and Tailwind styling.
- Added FastAPI settings, SQLAlchemy engine/metadata base, Pydantic settings, Alembic baseline and live/readiness routes.
- Added actual PostgreSQL, Redis and MQTT connection probes; readiness reports `503` if any dependency is unavailable.
- Added Compose services for PostgreSQL, Redis, Mosquitto, backend and frontend. Host bindings are loopback-only and ports configurable.
- Added `.env.example`, local startup documentation and backend/frontend automated tests.
- Ran the stack in Docker Compose. PostgreSQL, Redis, Mosquitto and backend reported healthy; readiness returned all three dependency checks as `ok`, both directly and through the frontend API proxy.
- Applied `alembic upgrade head`. Foundation migration intentionally creates no business tables.
- Backend tests: 3 passed in the container. Frontend tests: 2 passed. Frontend TypeScript production build passed.
- Audited frontend dependencies and updated Vite, React Router and Vitest to resolve the reported advisories. Final npm audit found 0 vulnerabilities.

## Deferred to later milestones

- Authentication, role enforcement, event logging, domain records and the source SQL schema are not part of this foundation milestone.
- No planning, OR-Tools, simulation, telemetry ingestion, command publishing, digital twin, or hardware code was added.
- PostgreSQL remains intended as the future system of record; Redis is not used as an authoritative store.

## Current local run state

The Compose stack is running from `portsync/` with host ports: frontend `15173`, API `18000`, PostgreSQL `15432`, Redis `16379`, and Mosquitto `11883`. Local `.env` was copied from `.env.example` and is ignored by Git.

