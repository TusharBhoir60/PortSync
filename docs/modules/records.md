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

## R4 management

The existing record pages expose create and edit actions for the roles listed in the R4 matrix. Visits, jobs and pending dispatches can be cancelled. The cancelled records and their audit events remain available. The server checks reference and occupancy restrictions before deleting a vessel, yard slot or resource.

Container yard changes are saved through the container API, which updates the slots in the same transaction. Customs clearance uses its own versioned update. Job readiness and resource requirements supply inputs to eligibility. Open Optimization to check eligibility and request a proposal.

See the [role and API matrix and academic walkthrough](../development/operational-management.md).

## Example lifecycle

Container `CNT-9012`: registered (waiting) → job planned on B3 and C3 → job active → set down → dispatched to Rail Bay 2.

## Accept when

Each record can be created, updated and listed; invalid transitions return 409; history shows actor and time.
