# PortSync test plan

## Purpose and truthfulness

Verify safety, consistency, determinism, simulation isolation and user-visible behavior defined by the architecture. A passing test using synthetic inputs does not establish real port performance. Every benchmark must disclose whether data is synthetic or observed, and state the machine, software configuration, seed and workload.

Test framework proposals are pytest, Vitest and Playwright (assumptions). PostgreSQL-specific locking and exclusion behavior must be exercised against PostgreSQL-compatible infrastructure, not inferred from SQLite.

## Required test areas

| Area | Cases |
|---|---|
| Database integrity | Overlapping ACTIVE reservations fail; adjacent half-open ranges pass; proposed reservations do not block; one job-or-visit per reservation; one open job/container; yard capacity under concurrent update. |
| Access control | Each role denied actions outside its permissions; unauthenticated access; inactive user; denied action logged. |
| Approval | Stale version rejected; two concurrent approvals cannot double book; rollback if event/outbox/reservation step fails; revalidation at approval; stable lock order. |
| Events | State update and event are atomic; event append-only permissions; actor/action/target/time present. |
| Commands | Duplicate request/idempotency, expired command, no acknowledgement, duplicate ack, worker restart before/after publish, retry/lease behavior, device rejects replay after restart. |
| Telemetry | Invalid schema, topic/resource mismatch, unauthorized device, duplicate, out-of-order/late, >5s future timestamp, stale data, synthetic in live mode, real/synthetic display labels. |
| Planner | Every hard constraint; incompatible equipment; no capacity; no feasible assignment; stale/missing health/fuel; travel feasibility; solver timeout/no solution/invalid candidate; same validator for EDF and CP-SAT; explanations and deterministic tie-break. |
| Determinism | Fixed input/seed/configuration with deterministic CP-SAT settings; verify stable assignments/objective where solver contract promises stability. At time limit, test validity and bounds rather than assume one exact optimal plan unless configuration guarantees it. |
| Health/fuel | Health zero and maximum; missing input; 59%, 60%, 65%; fault return confirmation; fuel 19%, 20%; in-progress job behavior. |
| Simulation | Same seed repeats; baseline/disruption share seed/planner; C2 42% and T04 14% scenarios; zero baseline percentage shown unavailable; live PostgreSQL rows unchanged; no MQTT publish capability; Redis snapshot deletion/retry. |
| API/WebSocket | Error envelope/statuses, idempotency, stale-plan conflicts, role checks, reconnect reload via REST, WebSocket event envelope/auth/backpressure decision. |
| UI/twin | Resource selection detail, stale/synthetic labels, status not color-only, map coordinates centralized, disconnect last-update indication and reconnect refresh. |
| Recovery | Worker restart resumes queued tasks; stale RUNNING policy; Redis loss; PostgreSQL backup/restore before pilot; gate local safe state/manual override review. |

## Reference scenarios

1. C2 health is 42%: it gets no new jobs, alert appears, and another compatible crane is considered.
2. T04 fuel is 14%: it gets no new jobs and another eligible truck is considered.
3. A vessel ETA changes: berth proposal is recalculated without altering an already approved plan silently.
4. Stale plan: change a resource version after planning; approval returns conflict and leaves no partial reservations/command.
5. Simulation isolation: run both MVP scenarios and compare authoritative state before/after; no live mutation or command publish.

## Benchmarks

The source proposes 30 seeded runs (seeds 42–71) comparing CP-SAT, EDF and nearest-available on identical inputs. Report run-level results, mean and 95% confidence interval for completion within 7 minutes, cycle time, idle share, dwell, empty travel, unassigned jobs and latency. Publish generator, distributions, configuration and machine.

Benchmark targets to verify after workload/machine definition:

- CP-SAT search ≤100 ms.
- `POST /api/plans` to persisted plan p95 ≤500 ms.
- What-if execution <2 seconds.
- Telemetry sustained 44 messages/second.
- Planning window up to 32 jobs.

The 5–7-minute operational target is preserved. The source KPI's pass threshold is ≤7 minutes; tests should report the full cycle distribution and not silently impose a 5-minute lower bound until clarified.

## Phase acceptance gates

| Phase | Gate |
|---|---|
| 0 | Hand-checked plan matches confirmed rules. |
| 1 | Reservation exclusion and unauthorized access tests pass. |
| 2 | Vessel-to-completion flow works; stale and duplicate cases pass. |
| 3 | No invalid plans in 30 seeded runs; latency targets met and benchmark machine disclosed. |
| 4 | Reference scenarios pass; simulations meet target; live state unchanged. |
| 5 | Device reconnect, duplicate and offline tests pass. |
| 6 | Written safety approval and successful restore test. |

## Reporting rules

- Distinguish requirements from assumptions and measured values from targets.
- Mark synthetic data and simulation results in reports and UI.
- Never cite the legacy 93%, 5.4-minute or similar blueprint figures as verified results; source explicitly warns they are unverified.
- Record deterministic solver configuration, OR-Tools version and whether timeout occurred.
- Record skipped tests and reasons; do not claim acceptance gates passed without evidence.

