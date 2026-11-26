# Product requirements

## Problem

Separate coordination of berths, cranes, trucks, yard and dispatch causes waiting, conflicts, idle equipment and cascading delays.

## Goal

Plan and track container moves centrally, with a job cycle of at most 7 minutes (A). The cycle starts when an approved job's container is ready for pickup and ends at set-down.

## Users

| User | Needs |
| --- | --- |
| Administrator | Manage users, settings and resources |
| Port operator | Manage visits, review plans, approve gate actions |
| Crane or fleet operator | See assignments and report equipment status |
| Yard operator | Track containers and slots |
| Customs and dispatch | Update clearance and dispatch status |

## MVP requirements

| ID | Requirement | Accepted when |
| --- | --- | --- |
| P1 | Sign in with roles | A forbidden action is refused and logged |
| P2 | Register vessel visits | ETA change updates the berth proposal |
| P3 | Manage resources, containers, yard and dispatch | Records persist with event history |
| P4 | Generate a job plan | No hard constraint is broken |
| P5 | Explain a plan | Unassigned jobs and rejected resources show reasons |
| P6 | Approve or reject | A stale plan cannot be approved |
| P7 | Show live state and alerts | A status change appears without reload |
| P8 | Show the 2.5D twin | Selecting a resource shows its stored data |
| P9 | Simulate crane failure and low fuel | Results compare cases and leave live state unchanged |
| P10 | Run on synthetic MQTT data | Synthetic readings are labelled |

## Out of scope for MVP

- Physical sensors, LoRa and high availability.
- AIS, JNPA, PCS 1x and NLP-Marine integration.
- The Groq assistant.
- Arrival surge, yard congestion and sensor failure scenarios.
- Automatic control of cranes or trucks.

Gate commands are exercised against a simulated device in the MVP.

## Success measures

- Share of jobs completed in 7 minutes or less; target set after the first baseline.
- Zero double-booked resources.
- Planning request at most 500 ms at the 95th percentile (A).
- What-if run under 2 seconds.

Vessel turnaround, idle share and yard dwell are reported separately.

## Later release goals

Hardware integration, further scenarios, external data and a supervised pilot.
