# Data model

The executable definition is [`contracts/schema.sql`](../contracts/schema.sql).

## Entities

| Table | Purpose |
| --- | --- |
| `users` | Login and role |
| `vessels`, `vessel_visits` | Ship identity and each call |
| `resources` | Berths, cranes, trucks, rail bays and gates |
| `compatibility` | Allowed resource pairs and limits |
| `yard_slots` | Storage positions and capacity |
| `containers` | Cargo and current location |
| `jobs` | One container move |
| `plans` | One planning recommendation |
| `reservations` | Time booking of a resource |
| `dispatches` | Rail or road exit |
| `commands` | Gate command outbox |
| `events` | Container history, faults and audit |
| `telemetry` | Sensor readings |
| `tasks` | Worker queue |
| `simulation_runs` | Inputs and results of what-ifs |

## States

| Entity | Values |
| --- | --- |
| Visit | APPROACHING, WAITING, DOCKED, OPERATING, COMPLETED, CANCELLED |
| Resource | AVAILABLE, RESERVED, OCCUPIED, OPERATING, RELEASED, FAULT, MAINTENANCE, OFFLINE |
| Job | PENDING, PLANNED, ACTIVE, HELD, COMPLETED, CANCELLED |
| Plan | PROPOSED, APPROVED, REJECTED, STALE |
| Reservation | PROPOSED, ACTIVE, COMPLETED, CANCELLED |
| Command | PENDING, SENT, ACKED, FAILED, EXPIRED |
| Task | QUEUED, RUNNING, DONE, FAILED |

Berths follow AVAILABLE → RESERVED → OCCUPIED → OPERATING → RELEASED → AVAILABLE. Cranes and trucks use AVAILABLE, RESERVED, OPERATING and the fault states.

## Rules

- Only ACTIVE reservations block time. Overlap for one resource is rejected by the database.
- Time ranges include the start and exclude the end.
- A reservation belongs to a job or a vessel visit, never both.
- `resources.version` increases on booking, status or compatibility changes, not routine readings.
- A plan stores the versions of the resources it uses.
- `events` is append-only; the application role gets no update or delete right.
- Telemetry is partitioned by time. A scheduled job must create daily partitions before data arrives; the default partition is a safety net.

## Enforced by application code

- State transitions.
- Yard slot occupancy within capacity, checked under a row lock.
- Resource type matches its use, for example a berth for a visit.
- Compatibility, health, fuel and freshness.
