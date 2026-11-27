# Simulation

## Flow

Copy state → save input with the run → temporary Redis snapshot → baseline and disrupted cases in SimPy with the same seed and planner → save comparison.

## Scenarios

| Scenario | Change | Release |
| --- | --- | --- |
| Crane failure | C2 health 42% | MVP |
| Low fuel | T04 fuel 14% | MVP |
| Arrival surge | Several visits close together | Later |
| Yard congestion | Reduced free slots | Later |
| Sensor failure | Readings stop | Later |

## Outputs

Run ID, description, seed, initial and changed state, allocations, vessel turnaround, job cycle, idle share, yard dwell, fuel term, failed constraints, alternative allocation, percentage change and run time.

Show "not available" for percentage change when the baseline value is zero.

## Rules

- No live database session or MQTT client in simulation code.
- Approval creates a new PROPOSED plan from current live state, then normal approval applies.
- Target: under 2 seconds from snapshot to results.
