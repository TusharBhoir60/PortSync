# Allocation engine

## Inputs

Ready jobs with release time and deadline, active reservations, resources, compatibility, yard capacity, handling and travel times.

## Run

1. Propose a berth when a visit's ETA is registered or changes. A visit reserves one berth for its stay.
2. Select the next 32 ready jobs (A). Keep active jobs fixed.
3. Build an EDF plan: earliest deadline first, then the compatible crane and truck pair that finishes earliest (A). Ties: lowest ID.
4. Give CP-SAT the EDF plan as a hint, with a 100 ms limit.
5. Validate both. Prefer fewer unassigned jobs, then lower J.
6. Save method, objective terms, solver status, timings, versions and reasons.

## Hard constraints

- A crane or truck handles one job at a time; a berth holds one visit.
- Job starts no earlier than release.
- A truck must have time to travel from its previous set-down to the next pickup.
- Crane, berth, size and weight are compatible.
- Crane health at least 60% with fresh readings; fault return needs 65% and confirmation.
- Truck fuel at least 20% with a fresh reading.
- Destination slot or bay has capacity.

## Objective

`J = 0.45·T + 0.30·I + 0.25·F + P·U`

| Term | Definition (A) |
| --- | --- |
| T | min(1, mean assigned job cycle / 14 min) |
| I | Idle share of available crane and truck time in the window |
| F | Empty truck travel / sum of the longest possible empty travel per job |
| U | Count of unassigned jobs |
| P | 2 |

If a denominator or assigned count is zero, set that term to 0. Scale to integers. Define the planning window length before coding I.

## Explanations

For each unassigned job, list rejecting rules per resource, such as `CRANE_HEALTH_LOW` or `TRUCK_FUEL_LOW`. A job rejected only by time contention reports `NO_FREE_SLOT`. Alternatives run on request by excluding the chosen resource.

## Failure handling

CP-SAT with no solution, or an invalid one: use EDF and log it. Neither can place a job: leave it unassigned and alert.
