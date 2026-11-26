-- PortSync baseline schema (PostgreSQL)
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE users (
  id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name           TEXT NOT NULL,
  email          TEXT NOT NULL UNIQUE,
  password_hash  TEXT NOT NULL,
  role           TEXT NOT NULL CHECK (role IN ('ADMIN','PORT_OPERATOR','EQUIPMENT_OPERATOR','YARD_OPERATOR','CUSTOMS_DISPATCH')),
  active         BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE vessels (
  id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  imo   TEXT NOT NULL UNIQUE,
  name  TEXT NOT NULL
);

CREATE TABLE vessel_visits (
  id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  vessel_id   BIGINT NOT NULL REFERENCES vessels,
  eta         TIMESTAMPTZ NOT NULL,
  ata         TIMESTAMPTZ,
  departed_at TIMESTAMPTZ,
  cargo_type  TEXT,
  status      TEXT NOT NULL DEFAULT 'APPROACHING' CHECK (status IN ('APPROACHING','WAITING','DOCKED','OPERATING','COMPLETED','CANCELLED')),
  version     INTEGER NOT NULL DEFAULT 1,
  CHECK (departed_at IS NULL OR (ata IS NOT NULL AND departed_at >= ata))
);

CREATE TABLE resources (
  id          TEXT PRIMARY KEY,
  type        TEXT NOT NULL CHECK (type IN ('BERTH','CRANE','TRUCK','RAIL_BAY','GATE')),
  status      TEXT NOT NULL DEFAULT 'AVAILABLE' CHECK (status IN ('AVAILABLE','RESERVED','OCCUPIED','OPERATING','RELEASED','FAULT','MAINTENANCE','OFFLINE')),
  health_pct  NUMERIC CHECK (health_pct BETWEEN 0 AND 100),
  fuel_pct    NUMERIC CHECK (fuel_pct BETWEEN 0 AND 100),
  position    JSONB,
  version     INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE compatibility (
  resource_a  TEXT NOT NULL REFERENCES resources,
  resource_b  TEXT NOT NULL REFERENCES resources,
  limits      JSONB NOT NULL DEFAULT '{}',
  PRIMARY KEY (resource_a, resource_b),
  CHECK (resource_a <> resource_b)
);

CREATE TABLE yard_slots (
  id        TEXT PRIMARY KEY,
  block     TEXT NOT NULL,
  position  JSONB,
  capacity  INTEGER NOT NULL DEFAULT 1 CHECK (capacity > 0),
  occupied  INTEGER NOT NULL DEFAULT 0 CHECK (occupied >= 0 AND occupied <= capacity)
);

CREATE TABLE containers (
  id              TEXT PRIMARY KEY,
  visit_id        BIGINT REFERENCES vessel_visits,
  type            TEXT NOT NULL,
  size_ft         INTEGER NOT NULL CHECK (size_ft > 0),
  weight_kg       NUMERIC NOT NULL CHECK (weight_kg >= 0),
  cargo_category  TEXT,
  origin          TEXT,
  destination     TEXT,
  yard_slot_id    TEXT REFERENCES yard_slots,
  status          TEXT NOT NULL DEFAULT 'WAITING' CHECK (status IN ('WAITING','ALLOCATED','MOVING','STORED','DISPATCHED')),
  clearance       TEXT NOT NULL DEFAULT 'PENDING' CHECK (clearance IN ('PENDING','CLEARED','HELD')),
  version         INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE jobs (
  id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  container_id  TEXT NOT NULL REFERENCES containers,
  origin        TEXT NOT NULL,
  destination   TEXT NOT NULL,
  release_at    TIMESTAMPTZ NOT NULL,
  deadline_at   TIMESTAMPTZ NOT NULL,
  ready_at      TIMESTAMPTZ,
  completed_at  TIMESTAMPTZ,
  status        TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','PLANNED','ACTIVE','HELD','COMPLETED','CANCELLED')),
  version       INTEGER NOT NULL DEFAULT 1,
  CHECK (deadline_at > release_at)
);
-- One open job per container
CREATE UNIQUE INDEX jobs_one_open ON jobs (container_id) WHERE status IN ('PENDING','PLANNED','ACTIVE','HELD');

CREATE TABLE plans (
  id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  method          TEXT NOT NULL CHECK (method IN ('EDF','CP_SAT')),
  objective       NUMERIC,
  details         JSONB NOT NULL DEFAULT '{}',
  state_versions  JSONB NOT NULL,
  status          TEXT NOT NULL DEFAULT 'PROPOSED' CHECK (status IN ('PROPOSED','APPROVED','REJECTED','STALE')),
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  decided_by      BIGINT REFERENCES users,
  decided_at      TIMESTAMPTZ
);

CREATE TABLE reservations (
  id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  plan_id      BIGINT NOT NULL REFERENCES plans,
  job_id       BIGINT REFERENCES jobs,
  visit_id     BIGINT REFERENCES vessel_visits,
  resource_id  TEXT NOT NULL REFERENCES resources,
  period       TSTZRANGE NOT NULL CHECK (NOT isempty(period) AND NOT lower_inf(period) AND NOT upper_inf(period) AND lower_inc(period) AND NOT upper_inc(period)),
  status       TEXT NOT NULL DEFAULT 'PROPOSED' CHECK (status IN ('PROPOSED','ACTIVE','COMPLETED','CANCELLED')),
  CHECK (num_nonnulls(job_id, visit_id) = 1),
  UNIQUE NULLS NOT DISTINCT (plan_id, job_id, visit_id, resource_id),
  CONSTRAINT no_overlap EXCLUDE USING gist (resource_id WITH =, period WITH &&) WHERE (status = 'ACTIVE')
);

CREATE TABLE dispatches (
  id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  container_id  TEXT NOT NULL REFERENCES containers,
  mode          TEXT NOT NULL CHECK (mode IN ('RAIL','ROAD')),
  bay_id        TEXT REFERENCES resources,
  destination   TEXT NOT NULL,
  planned_at    TIMESTAMPTZ NOT NULL,
  actual_at     TIMESTAMPTZ,
  status        TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','DISPATCHED','CANCELLED'))
);

CREATE TABLE commands (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  target_id   TEXT NOT NULL REFERENCES resources,
  action      TEXT NOT NULL CHECK (action IN ('OPEN','CLOSE')),
  status      TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','SENT','ACKED','FAILED','EXPIRED')),
  created_by  BIGINT NOT NULL REFERENCES users,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at  TIMESTAMPTZ NOT NULL,
  acked_at    TIMESTAMPTZ,
  CHECK (expires_at > created_at)
);

CREATE TABLE events (
  id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  entity_type  TEXT NOT NULL,
  entity_id    TEXT NOT NULL,
  type         TEXT NOT NULL,
  actor_id     BIGINT REFERENCES users,
  occurred_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  details      JSONB NOT NULL DEFAULT '{}'
);
CREATE INDEX events_entity ON events (entity_type, entity_id, occurred_at);

CREATE TABLE telemetry (
  device_id    TEXT NOT NULL,
  seq          BIGINT NOT NULL,
  ts           TIMESTAMPTZ NOT NULL,
  resource_id  TEXT NOT NULL REFERENCES resources,
  metric       TEXT NOT NULL,
  value        JSONB NOT NULL,
  unit         TEXT NOT NULL,
  source       TEXT NOT NULL CHECK (source IN ('real','synthetic')),
  PRIMARY KEY (device_id, seq, ts)
) PARTITION BY RANGE (ts);
CREATE TABLE telemetry_default PARTITION OF telemetry DEFAULT;
CREATE INDEX telemetry_latest ON telemetry (resource_id, metric, ts DESC);

CREATE TABLE tasks (
  id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  type         TEXT NOT NULL CHECK (type IN ('PLAN','SIMULATION')),
  payload      JSONB NOT NULL,
  status       TEXT NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED','RUNNING','DONE','FAILED')),
  attempts     INTEGER NOT NULL DEFAULT 0,
  result       JSONB,
  idempotency_key TEXT UNIQUE,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  started_at   TIMESTAMPTZ
);

CREATE TABLE simulation_runs (
  id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  scenario    TEXT NOT NULL,
  seed        INTEGER NOT NULL,
  input       JSONB NOT NULL,
  results     JSONB,
  status      TEXT NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED','RUNNING','DONE','FAILED')),
  created_by  BIGINT NOT NULL REFERENCES users,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
