# PortSync: agent and contributor context

## Product in one paragraph

PortSync schedules container move jobs across 4 berths, 4 cranes and 16 trucks. It proposes plans, an operator approves them, and a 2.5D twin shows the result. The MVP runs on synthetic data.

## Stack

React, TypeScript, Vite, Tailwind CSS. Python, FastAPI, OR-Tools CP-SAT, SimPy. PostgreSQL, Redis, Mosquitto. SQLAlchemy, Alembic and pytest are assumed choices (A).

## Non-negotiable rules

1. PostgreSQL is the source of truth. Redis must be safe to erase.
2. No live state change or command comes from the planner without operator approval.
3. Every plan, from EDF or CP-SAT, passes the same validator.
4. The database exclusion constraint on reservations is never disabled.
5. The browser uses REST and WebSocket only. It never connects to MQTT.
6. Only the backend publishes gate commands.
7. Live mode rejects synthetic telemetry.
8. Simulation code has no live write access and no MQTT publish credentials.
9. Stale or missing crane or truck readings block new assignments.
10. Secrets never enter the repository.

## Workflow

- Read the module spec in `docs/modules/` before changing that module.
- `contracts/` is shared. Change it first, in its own reviewed change, then update code and docs.
- Change the schema through migrations. `contracts/schema.sql` is the baseline for the first one.
- Add or update tests with every behaviour change.
- Record new decisions in `docs/DECISIONS.md`. Do not silently replace an (A) value.
- Thresholds and weights come from configuration, not literals in code.

## Conventions

- IDs: berths `B1`–`B4`, cranes `C1`–`C4`, trucks `T01`–`T16`. Use the same IDs in database, API, MQTT and UI.
- The older blueprint writes `T-04`; the stored ID is `T04`.
- Time: UTC in storage and APIs, ISO 8601. The UI converts to local time.
- Status values: upper case, as listed in `docs/DATA_MODEL.md`.
- Units belong in field names, for example `fuel_pct`.

## Definition of done

Tests pass, the validator covers any new constraint, docs match behaviour, and no secret is committed.

## Do not claim

The older figures (93%, 5.4 min and similar) are unverified. Never show them as measured results.
