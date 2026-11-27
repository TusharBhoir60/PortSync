# PortSync

PortSync is a port resource platform for planning container moves across berths, cranes, trucks, yard and dispatch. This repository is at **Milestone 1: Project Foundation**. The current application contains an infrastructure-aware health API and a reusable frontend shell; business workflows are not implemented yet.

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

## Start the stack

From this directory:

```bash
cp .env.example .env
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

Apply the empty foundation migration (it creates no business tables):

```bash
docker compose exec backend alembic upgrade head
```

Run the automated tests:

```bash
docker compose exec backend pytest
docker compose exec frontend npm test
docker compose exec frontend npm run build
```

Verify the API through the frontend proxy and check all three dependencies:

```bash
curl --fail http://localhost:15173/api/health/ready
```

Successful readiness returns `200` and `status: ok` for PostgreSQL, Redis and MQTT. If a dependency is down, readiness returns `503` and marks it `unavailable`; `/api/health/live` only indicates that the API process responds.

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

## Environment and local security

Copy `.env.example` to `.env`; do not commit `.env`. The Compose ports bind to `127.0.0.1`. Mosquitto allows anonymous connections for this isolated local demo only. The sample database password and auth secret are development placeholders. Use TLS, per-device MQTT credentials/topic ACLs, managed secrets and a reviewed deployment configuration outside local development.

## Milestone boundary

This foundation does not implement records, roles/authentication, planning, CP-SAT, simulation, telemetry ingestion, commands, or the digital twin. The SQLAlchemy metadata root and Alembic baseline intentionally create no domain schema. PostgreSQL remains the future system of record; Redis is not used as one.
