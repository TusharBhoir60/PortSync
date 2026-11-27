# Data flow

## Authority map

| Data | Authoritative location | Cache/transport |
|---|---|---|
| Users, records, visits, jobs, resources, reservations, plans, events | PostgreSQL | Redis notifications only. |
| Task and command outbox lifecycle | PostgreSQL | `LISTEN/NOTIFY` is a proposed wake-up mechanism; queue rows remain durable. |
| Raw telemetry and simulation durable input/results | PostgreSQL | Redis latest-value cache and isolated, disposable simulation snapshot. |
| UI live updates | PostgreSQL-backed state | WebSocket notification, followed by REST reload as needed. |
| Device messages | Device/broker delivery | Mosquitto MQTT QoS 1; durable acceptance/dedup state is persisted by backend. |

## Planning path

```text
Browser --REST create--> API --transaction--> PostgreSQL task
                                      Worker claims task (SKIP LOCKED)
                                         | reads state/version snapshot
                                         v
                                EDF hint -> deterministic CP-SAT
                                         | both candidates
                                         v
                                   shared validator
                                         | proposal + reasons
                                         v
                                  PostgreSQL plan
                                         | notification
Browser <--WebSocket notification-- API/Redis
Browser --REST fetch--> API -> PostgreSQL
```

Planning must consider the 4/4/16 fleet scope, up to 32 ready jobs (assumption), active reservations, compatibility, time/travel/capacity, health/fuel and freshness. A candidate is a proposal, never a live state change.

## Approval and command path

```text
Operator --REST approve--> API
  -> PostgreSQL transaction: lock resources in ID order
  -> compare plan versions and revalidate
  -> activate reservations + append event + enqueue outbox
  -> commit
Worker claims outbox -> MQTT gate command -> device/simulator
Device/simulator -> MQTT acknowledgement -> worker validates/deduplicates
  -> PostgreSQL command/event update -> UI notification
```

Stale version, invalid state, or exclusion-constraint conflict rolls back the entire approval. Gate command delivery is at-least-once in effect (MQTT QoS 1); unique IDs, device duplicate rejection and acknowledgements prevent repeated action. Exact retry/publish lease behavior is unresolved.

## Telemetry path

```text
Synthetic publisher or device -> Mosquitto -> worker ingest
  -> credential/topic binding + JSON Schema + mode + time + dedup checks
  -> PostgreSQL telemetry write
  -> Redis latest value only when timestamp is newer
  -> health/fuel/freshness evaluation -> status/event/alert update in PostgreSQL
  -> WebSocket notification -> browser refreshes/display labels
```

Accepted late readings remain in history but do not overwrite a newer latest value. A stale or absent required reading blocks new assignments. Synthetic data must be visibly labelled in all applicable views and KPI reports.

## Simulation path

```text
Browser --REST request--> API persists simulation/task in PostgreSQL
Worker reads current state -> copies serializable snapshot
  -> optional temporary Redis isolated snapshot
  -> SimPy baseline and disrupted case, same seed/planner
  -> persist input/results/status in PostgreSQL -> notify UI
```

SimPy operates only on copied data. It cannot write live records or publish MQTT. Redis snapshot loss may require rerun from durable input. Simulation “approve” creates a new proposed plan using current live state; it does not commit simulated allocations.

## Notification and recovery

PostgreSQL state is committed before notifications are sent. Redis pub/sub or WebSocket delivery is best effort; clients reload through REST after reconnect. PostgreSQL task rows are the durable work queue. `LISTEN/NOTIFY` may wake a worker but is not itself the task record. Redis loss can drop notifications/cache and temporary snapshots but cannot lose records, plans, events, tasks, commands or saved simulation results.

