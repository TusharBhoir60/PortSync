# Dashboard and alerts

## Screens

Dashboard, Twin, Visits, Resources, Containers, Yard, Dispatch, Planning, Simulation, Telemetry, Analytics.

## Dashboard content

Active and approaching ships, occupied berths, available cranes, active trucks, containers in transit, yard occupancy, pending dispatches, alerts, recent plans, simulation status and the twin.

## KPIs

Calculate from stored data. Show the time range, sample count and whether data is synthetic.

| KPI | Definition |
| --- | --- |
| On-time jobs | Completed jobs with cycle ≤ 7 min / completed jobs |
| Job cycle | Release-ready to set-down |
| Vessel turnaround | Arrival to departure (A) |
| Idle share | Unbooked available time / available time |
| Yard dwell | Entry to exit of a slot |

## Alerts

| Alert | Trigger |
| --- | --- |
| Crane fault | Health below 60% |
| Low fuel | Below 20% |
| Berth conflict | Overlap attempt |
| Yard congestion | Above 85% occupancy (A) |
| Sensor offline | No reading for 10 s (A) |
| Delayed ship | Past ETA by 15 min without arrival (A) |
| Solver fallback | No usable CP-SAT result |
| Dispatch delay | Planned time passed |

An alert is raised once per condition and cleared when it ends.
