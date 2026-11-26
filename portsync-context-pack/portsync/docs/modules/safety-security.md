# Safety and security

Hardware interlocks and people keep final control of equipment.

## Failure behaviour

| Event | Behaviour |
| --- | --- |
| Crane fault during a job | Alert, hold queued jobs, operator decides recovery, replan |
| Low fuel during a job | Alert; operator finishes or reassigns; no new jobs |
| Server or network loss | Gate goes to safe state (A: closed); manual override works |
| No CP-SAT result | Validated EDF plan, logged |
| No valid assignment | Unassigned job, alert |

The gate device must reach its safe state without the server.

## Roles (A)

| Role code | May change |
| --- | --- |
| `ADMIN` | Users, settings, resources |
| `PORT_OPERATOR` | Visits, jobs, planning, simulations, plan approval, gate commands |
| `EQUIPMENT_OPERATOR` | Status of assigned crane or truck resources |
| `YARD_OPERATOR` | Containers and yard slots |
| `CUSTOMS_DISPATCH` | Clearance and dispatch status |

Equipment ownership by user needs a mapping before enforcement. Add it in the first migration or restrict these changes to listed resource types.

## Controls

- Deny by default; check roles on the server.
- Log actor, action, target and time.
- MQTT TLS, per-device credentials, topic permissions and revocation.
- Only the backend publishes commands.
- Devices reject expired or repeated command IDs, including after restart. Device clocks must be synchronized.
- Never commit secrets. Rotate any exposed key immediately.
