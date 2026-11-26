# Port records

**Scope:** vessels, visits, berths, cranes, trucks, containers, yard and dispatch.

| Area | Functions |
| --- | --- |
| Vessels | Register ship (IMO), record ETA, ATA, departure, turnaround |
| Berths | Occupancy, assigned visit, compatibility |
| Cranes | Position, health, workload, readings |
| Trucks | Location, fuel, status, current job |
| Containers | Size, weight, category, origin, destination, history |
| Yard | Blocks, slots, capacity, dwell time, congestion alert |
| Dispatch | Rail or road mode, bay, planned and actual time |

## Rules

- Writes check role, current state and version.
- Every state change adds an event in the same transaction.
- Container history is read from events.
- Records with history are cancelled, not deleted.
- Current assignments are derived from ACTIVE reservations.

## Example lifecycle

Container `CNT-9012`: registered (waiting) → job planned on B3 and C3 → job active → set down → dispatched to Rail Bay 2.

## Accept when

Each record can be created, updated and listed; invalid transitions return 409; history shows actor and time.
