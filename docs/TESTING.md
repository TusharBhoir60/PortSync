# Testing and acceptance

## Required tests

| Area | Cases |
| --- | --- |
| Database | Overlapping ACTIVE reservations fail; adjacent ones pass |
| Access | Each role is refused actions outside its permissions |
| Approval | Stale version, concurrent approvals, rollback on failure |
| Commands | Duplicate, expired, no acknowledgement, restart before publish |
| Telemetry | Invalid, duplicate, out of order, stale, synthetic in live mode |
| Planner | Every constraint; no feasible resource; solver timeout |
| Health | Zero and maximum stress, missing reading, 59, 60, 65 |
| Fuel | 19%, 20% |
| Simulation | Same seed repeats; live tables unchanged; no publish access |
| UI | Reconnect reloads state; stale and synthetic labels visible |

CP-SAT under a time limit may differ between runs. Test constraints and objective bounds, not one exact plan. For repeatable solver tests use one search worker and a deterministic limit (A).

## Reference scenarios

1. C2 health is 42%: it receives no new jobs, an alert appears and another compatible crane is considered.
2. T04 fuel is 14%: it receives no new jobs and another truck is considered.

## Benchmark

- 30 runs, seed list 42–71 (A).
- Compare CP-SAT, EDF and nearest-available on identical inputs.
- Report completion within 7 minutes, cycle time, idle share, dwell, empty travel, unassigned jobs and latency.
- Report mean, 95% confidence interval and run-level results.
- Publish the generator, distributions, configuration and machine.

## Gates

| Phase | Pass condition |
| --- | --- |
| 0 | A hand-checked plan matches agreed rules |
| 1 | Overlap and unauthorized-access tests pass |
| 2 | Vessel-to-completion run works; stale and duplicate tests pass |
| 3 | No invalid plans in 30 seeded runs; latency targets met |
| 4 | Reference scenarios pass; runs under 2 s; live state unchanged |
| 5 | Reconnect, duplicate and offline hardware tests pass |
| 6 | Written safety approval and a successful restore test |
