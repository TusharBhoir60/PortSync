# PortSync

PortSync tracks container moves across berths, cranes, trucks, yard slots and dispatch. It includes authenticated operational records, a terminal visualization, EDF ordering and read-only CP-SAT proposals. An isolated academic environment supports role-based demonstrations. Simulated execution and plan approval are pending.

## Monorepo

```text
backend/             FastAPI, Pydantic settings, SQLAlchemy, Alembic, pytest
frontend/            React, TypeScript, Vite, Tailwind CSS, React Router, Vitest
infra/mosquitto/     Local development broker configuration
contracts/            Shared database and MQTT contracts
docs/                 Source project specifications
docker-compose.yml    PostgreSQL, Redis, Mosquitto, backend, frontend
```

## Prerequisites

- Docker Engine with the Compose plugin
- Node.js 20.19+ and npm 10+ for local frontend development (Compose uses the pinned Node image)
- Python 3.10+ for local backend development (Compose uses Python 3.12)

## Academic demo

From the repository root, create local credentials once, then start and initialize the dedicated Compose project.

```sh
scripts/academic-demo secrets
scripts/academic-demo up
scripts/academic-demo accounts
```

Open the [academic login](http://127.0.0.1:25173/login). The backend is at [academic readiness](http://127.0.0.1:28000/api/health/ready). The four login names, corresponding local password keys, isolation checks and restart procedure are in the [academic demo runbook](docs/development/academic-demo.md).

## Start the standard local stack

From this directory:

```bash
test -f .env || cp .env.example .env
docker compose up --build -d
docker compose ps
```

The first start builds the API and frontend images and downloads the pinned infrastructure images. Services are published only on host loopback:

- Frontend: <http://localhost:15173>
- API liveness: <http://localhost:18000/api/health/live>
- API readiness and dependency checks: <http://localhost:18000/api/health/ready>
- API docs: <http://localhost:18000/docs>
- PostgreSQL: `localhost:15432`
- Redis: `localhost:16379`
- Mosquitto: `localhost:11883`

Apply all database migrations:

```bash
docker compose exec backend alembic upgrade head
```

Create the first administrator interactively (password is entered without echo):

```bash
docker compose exec backend python -m app.create_admin --name 'Port Admin' --email admin@example.test
```

Load the repeatable synthetic sample records:

```bash
docker compose exec backend python -m app.seed
```

The seed command creates 4 berths, 4 cranes, 16 trucks, 2 rail bays, one gate, sample vessels and visits, containers, and yard slots. Each inserted synthetic row has a `SYNTHETIC_SEED` event with `details.source = "synthetic"` and seed-set name `milestone2-foundation`.

Run frontend checks with the standard stack. Backend integration tests require a separately migrated disposable PostgreSQL database (see the test plan).

```bash
docker compose exec frontend npm test
docker compose exec frontend npm run build
```

Verify the API through the frontend proxy and check all three dependencies:

```bash
curl --fail http://localhost:15173/api/health/ready
```

Successful readiness returns `200` and `status: ok` for PostgreSQL, Redis and MQTT. If a dependency is down, readiness returns `503` and marks it `unavailable`; `/api/health/live` only indicates that the API process responds.

Operational resource routes require a bearer token from `POST /api/auth/login`. Resource writes require the `ADMIN` role; updates and deletes require an `If-Match` header containing the version from the resource ETag. `GET /api/resources` supports `page`, `page_size`, `type`, `status` and `search` filters. `GET /api/events` provides filtered, paginated history. `DELETE /api/resources/{id}` returns `409` while database rows reference that resource.

Stop services while retaining database contents:

```bash
docker compose down
```

Remove local database and broker data volumes only when intentionally resetting the local environment:

```bash
docker compose down --volumes
```

## Local development without Compose app containers

Keep PostgreSQL, Redis and Mosquitto running with `docker compose up -d postgres redis mosquitto`. Then:

```bash
cd backend
python -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

In another terminal:

```bash
cd frontend
npm ci
npm run dev
```

Vite proxies `/api` to `API_PROXY_TARGET` (default `http://localhost:8000`). `VITE_API_BASE_URL` controls the browser API prefix and defaults to `/api`.

## Environment ,local security

Copy `.env.example` to `.env`; do not commit `.env`. The Compose ports bind to `127.0.0.1`. Mosquitto allows anonymous connections for this isolated local demo only. The sample database password and auth secret are development placeholders. Use TLS, per-device MQTT credentials/topic ACLs, managed secrets and a reviewed deployment configuration outside local development.

## Milestone boundary

Telemetry ingestion now has a separately runnable MQTT worker (`python -m app.telemetry.worker`) and an explicitly synthetic demo publisher (`python -m app.telemetry.publisher --once --seed 42`), documented in `docs/modules/telemetry.md`. The publisher is not calibrated operational data and is rejected by the ingest service in production/live mode. Allocation/planning, CP-SAT, SimPy execution, WebSocket telemetry updates, alerts, gate command publishing, and hardware integration remain unimplemented. User authentication and roles exist, but the role-to-resource ownership mapping and business workflow engine remain incomplete. PostgreSQL is the source of truth; Redis is not used as one.
