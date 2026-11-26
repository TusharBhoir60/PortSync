# Decisions and open questions

## Design decisions

| ID | Decision | Reason |
| --- | --- | --- |
| D1 | Unit of work is one container move job (A) | Represents multi-container vessels |
| D2 | One API process and one worker | Less to build and operate |
| D3 | EDF first, CP-SAT improves it | A fallback is always ready |
| D4 | Database blocks overlaps | Protects against application errors and races |
| D5 | Operator approval before changes | Human control |
| D6 | Stale data blocks new assignments | Unknown equipment state is unsafe |
| D7 | Browser never uses MQTT | One place for access control |
| D8 | PostgreSQL task table and outbox | No extra queue service |
| D9 | SVG twin | Small resource count |
| D10 | Hardware, LoRa, integrations and Groq deferred | Keeps the MVP small |

## Assumed values

| Setting | Value (A) |
| --- | --- |
| Job cycle target | At most 7 min |
| Planning window | 32 jobs |
| Cycle-time scale | 14 min |
| Weights T, I, F | 0.45, 0.30, 0.25 (from blueprint) |
| Unassigned job penalty | 2 per job |
| Crane exclusion and return | Below 60%; return at 65% with confirmation |
| Minimum truck fuel | 20% |
| Stale reading | 10 s |
| Telemetry rate | 1 message/s per metric |
| Command expiry | 30 s |
| Gate safe state | Closed |
| Job deadlines | Soft; lateness is reported |

The 100 ms solver limit, 2 s simulation target, 60% health rule and 20% fuel rule come from the blueprint.

## Open questions

- [ ] What does GOES stand for?
- [ ] Does the 5–7 minute target apply to one container job?
- [ ] Is finishing under 5 minutes acceptable?
- [ ] What are the berth, crane and yard compatibility limits?
- [ ] What are the handling and truck travel times?
- [ ] What are normal and critical crane sensor values?
- [ ] How is truck fuel use estimated?
- [ ] What do the blueprint's RFID capacity and shift-block labels mean?
- [ ] What are the timeline, team, owners and budget?
- [ ] Who approves safety and confirms the gate safe state?
