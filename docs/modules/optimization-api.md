# Optimization proposal API — M4.6.2 implementation

**Status:** Implemented as a synchronous, read-only proposal endpoint. This API does not approve, persist, or execute a schedule.

This contract is for a bounded CP-SAT proposal request over authoritative PostgreSQL records. It does not create or approve an operational plan. The wire schema is [optimization-api.schema.json](../../contracts/optimization-api.schema.json). The existing [optimization.schema.json](../../contracts/optimization.schema.json) remains the solver's internal normalized-snapshot design contract; clients must never submit that snapshot object.

## Endpoint and versioning

```http
POST /api/operations/scheduling/optimization
Authorization: Bearer <existing access token>
Content-Type: application/json
```

The route uses the existing `/api` namespace and declares `schema_version: "1.0"`; it does not introduce a parallel `/api/v1` namespace. FastAPI generates the runtime OpenAPI entry from the Pydantic models. An incompatible contract change requires a new schema version and coordinated API change.

The proposed request contains only:

- `schema_version`.
- `job_ids`: 1–32 unique positive persisted job IDs to consider.
- `horizon`: explicit offset-aware `starts_at` and `ends_at`, normalized to UTC and treated as half-open `[start, end)`. The span must not exceed seven days.
- `solver_configuration`: overall time limit (default 2 seconds, `0 < seconds <= 5`), `max_jobs` (default 32, range 1–32), `random_seed` (default 0, 0 through 2,147,483,647), and `num_search_workers` (default 1, range 1–8).
- `objective_configuration`: primary objective `MINIMIZE_UNASSIGNED_JOBS`, plus optional `minimize_resource_idle_time` (default false; if requested, the existing solver reports it as skipped).

Pydantic models use `extra="forbid"`, aware datetimes, strict integer configuration/IDs, positive unique job IDs, and request validators for horizon ordering/span and `len(job_ids) <= max_jobs`. Soft-deadline policy input is deliberately absent and is rejected as an extra field. The underlying solver still supports soft tardiness for trusted callers; this HTTP API cannot enable it until an authoritative approval source exists.

Apply the model ceilings before calling CP-SAT: 32 selected jobs, 32 resource options per job, 4,096 optional intervals, and 4,096 active reservations. A snapshot exceeding a solver-model ceiling returns `422 OPTIMIZATION_INPUT_LIMIT_EXCEEDED`; the API does not silently truncate data or turn an internal `MODEL_INVALID` into a proposal.

The request must not accept job state, resource state, capability links, duration values/profiles, availability windows, reservations, assignments, model variables, objective weights, or an `input_provenance` value. The IDs select rows only. The server obtains all facts and eligibility from one database snapshot. An ID that is absent or ineligible is returned as an exclusion under the selected snapshot; the client cannot alter its stored state by submitting payload fields.

The API’s 32-job selection limit follows the initial operational window. The CP-SAT service retains its broader technical limit of 100, but the endpoint does not expose it. The seven-day maximum is an API request bound, not a claim that seven days is an approved operating-planning policy.

## Authorization

Require an active user through the existing bearer-token dependency, then the exact `PORT_OPERATOR` role through `require_roles("PORT_OPERATOR")`. No administrator override or role hierarchy is applied. Missing, invalid, expired, or inactive sessions receive `401 UNAUTHENTICATED`; every other role, including `ADMIN`, receives `403 FORBIDDEN`.

This is narrower than existing scheduling-data read routes, which generally allow any active user. Current reads have no facility/resource ownership scope, so an authorized planner can request any selected job and the optimizer reads the resource candidates/reservations needed for those jobs. The endpoint does not imply row-level authorization.

## Snapshot and solver flow

```mermaid
flowchart LR
  C[Authenticated request] --> A[Validate selection, horizon and limits]
  A --> T[Read-only PostgreSQL REPEATABLE READ snapshot]
  T --> E[M4.3 eligibility and snapshot adapter]
  E --> X[Close transaction and session]
  X --> S[Pure CP-SAT service]
  S --> V[Independent proposal validation]
  V --> R[Structured proposal response]
```

1. Authenticate and authorize using existing dependencies. Authentication's user lookup is separate from the optimization-data snapshot and is not an operational input.
2. Open one PostgreSQL transaction at `REPEATABLE READ` and `READ ONLY` before the first scheduling-data query. Use that same transaction for M4.3 eligibility, job/container/visit reads, resource/capability/window reads, approved duration-profile selection, and active reservation extraction. Use its transaction timestamp as `data_snapshot_at`.
3. Reject snapshot/model sizes above the API/solver ceilings. Convert selected rows into immutable normalized input. Do not use frontend-supplied state or the internal snapshot JSON as request data.
4. Close the session, transaction, and connection before invoking CP-SAT. `read_only_repeatable_read_session` owns this lifecycle; the route’s service exits its context before calling the solver.
5. Call `solve_cp_sat(problem, config)` with normalized values only. Keep database, Redis, MQTT, filesystem, and network access outside `cp_sat.py`.
6. Preserve the solver's independent `validate_solution` result. Return candidate assignments only when validation is `VALID`; invalid solver output is an internal failure and must not be emitted as a usable proposal.

The snapshot is internally consistent at its timestamp. It can become stale while the solver runs or after the response. The response is not an approval-time check. No database rows are written; no `Job`, `Resource`, `Reservation`, `Dispatch`, audit event, or command is created or changed. Any future approval flow must reload current state, compare captured versions, rerun the common operational validator, and atomically reserve resources only after operator approval. Persisted proposal/version/approval semantics are outside this milestone.

## Response

The response uses `schema_version: "1.0"` and exposes:

- `outcome`, `result_status`, and the unmodified solver status for returned solver results (`OPTIMAL`, `FEASIBLE`, `INFEASIBLE`, or `UNKNOWN`). An API-level `NO_ELIGIBLE_JOBS` outcome uses `solver_status: "NOT_RUN"`, empty assignment/stage arrays, zero eligible/assigned/unassigned counts, and explicit exclusions. This avoids describing an empty problem as an optimal solver result. `MODEL_INVALID` and `MODEL_UNSUPPORTED` are internal failure outcomes mapped to the shared `500` error envelope, not successful proposal responses.
- `execution_feasibility: "NOT_EVALUATED"` in every case.
- The UTC snapshot timestamp and requested half-open horizon.
- Proposed single-resource assignments with start/end and duration-profile ID/version, plus unassigned and excluded jobs with reasons.
- Effective objective configuration, per-stage requested flag/status/value/best bound/solver elapsed/model-validation elapsed/remaining budget/skip reason, lexicographic optimality flag, objective metrics, and effective solver settings.
- Solver metadata: OR-Tools version, configured overall limit, route-handler `request_elapsed_ms`, solver-service `elapsed_ms`, CP-SAT elapsed, model-build and model-validation time, independent result-validation time, snapshot-preparation time, worker count, random seed, max-job limit, and `OPERATIONAL_SNAPSHOT` provenance. `request_elapsed_ms` starts after authentication and request validation and ends after service/response-model construction; it excludes response serialization, network delivery, and authentication dependency time.
- Independent validation status/findings and unresolved constraints.

The API adapter maps the existing `OptimizationResult` dataclass to the wire contract. `assignments` are candidate intervals ordered by start time; they are not an EDF ranking. Responses always set `deadline_policy_approval_verified` to false and return a null deadline policy because this endpoint rejects soft-deadline references. Idle-time optimization remains explicitly skipped because approved operating calendars and idle semantics are absent.

## Status and error mapping

| Condition | HTTP / result | Required behavior |
|---|---|---|
| Malformed JSON, unknown fields, duplicate/non-positive IDs, invalid timestamps/horizon, or out-of-range config | `422`, shared `VALIDATION_ERROR` envelope | Reject before snapshot/solver work. |
| Request or expanded snapshot exceeds a hard size limit | `422 OPTIMIZATION_INPUT_LIMIT_EXCEEDED` | Do not silently truncate jobs, windows, options, or reservations. |
| Missing/invalid/expired token or inactive user | `401 UNAUTHENTICATED` | Reuse existing bearer auth. |
| Authenticated but role is not `PORT_OPERATOR` | `403 FORBIDDEN` | No inferred role hierarchy or administrator override. |
| No selected jobs pass M4.3 eligibility | `200`, `outcome=NO_ELIGIBLE_JOBS`, `solver_status=NOT_RUN` | Include per-ID exclusions and snapshot timestamp; do not invoke CP-SAT or claim optimality. |
| Valid optimal or incumbent solution | `200`, `PROPOSAL` | A `FEASIBLE` result stays `FEASIBLE`; never upgrade it to `OPTIMAL`. Return only if independent validation passes. |
| CP-SAT proves infeasible | `200`, `NO_SOLUTION` / `INFEASIBLE` | Return stage status/bounds and no extracted assignments. |
| Time limit with incumbent | `200`, `PROPOSAL` / `FEASIBLE` | Preserve incumbent, bounds, remaining budget and non-optimal stage status. |
| Time limit/unknown without incumbent | `200`, `NO_SOLUTION` / `UNKNOWN` | No variable extraction; report timeout/unknown stage and skipped lower objectives. |
| Snapshot database unavailable or read failure | `503`, shared service-unavailable envelope | Roll back/close snapshot resources; do not invoke solver on partial data. |
| Invalid CP-SAT model after validated normalized input, unexpected solver exception, or failed independent validation | `500`, `OPTIMIZATION_FAILED` or `SOLVER_OUTPUT_INVALID` envelope | Do not return assignments as a proposal. Log a request/correlation identifier and safe status/type only, not the full database snapshot. |

Errors use the existing `{"code":"...","message":"...","details":{...}}` envelope. The route maps snapshot database failures to `503`, unexpected solver/service failures to `500`, invalid model output to `SOLVER_OUTPUT_INVALID`, and busy admission to `429` with `Retry-After`. Logs record a safe failure type without SQL details, stack traces, solver model text, or operational records.

## Execution model and limits

The current domain target is 4 berths, 4 cranes, and 16 trucks. The API bounds selected jobs to 32, solver time to five seconds (default two), resource options to 32 per job, optional intervals to 4,096, and active reservations to 4,096. The repo has no configured request/proxy timeout that conflicts with a five-second solver budget. CP-SAT is synchronous CPU work; the route is a synchronous FastAPI handler, so it runs in the framework worker pool rather than blocking the event loop.

The route allows one active optimization request per backend process using a non-blocking lock. A concurrent request receives `429 OPTIMIZATION_BUSY` and `Retry-After: 1`; the lock releases in a `finally` block. This is not a distributed lock: multiple replicas can each run one solve. The handler remains synchronous and holds a framework worker while processing. A five-second solver budget does not guarantee a five-second HTTP response: authentication, PostgreSQL snapshot preparation, model construction, independent validation, response serialization, and network delivery add time outside CP-SAT's search budget. If a client disconnects while synchronous CP-SAT is running, the solver is not promptly interruptible by the request; the worker and admission slot remain occupied until the synchronous handler returns. There is no durable task/status handle, queue, background worker, Redis job state, or cross-replica coordination. The existing 100 ms solver target remains an assumption, not a measured acceptance threshold.

## Implementation alignment and remaining limits

- `read_only_repeatable_read_session` configures and closes a read-only `REPEATABLE READ` transaction; M4.3 eligibility and `build_validated_optimization_problem` consume that session. The service closes it before solve.
- `OptimizationProblem` is immutable normalized input. `cp_sat.py` has no database/network dependencies and calls `validate_solution` before returning a proposal.
- `SolveConfig` retains its engine limits (300 seconds and 100 jobs); the API narrows these to five seconds and 32 jobs. Worker count remains 1–8 with default one; seed remains nonnegative signed 32-bit.
- `contracts/optimization.schema.json` remains an internal solver/snapshot design artifact, not the HTTP request body. `contracts/optimization-api.schema.json` is the API contract and excludes client operational snapshot data and soft-deadline policy references.
- The one-solve admission bound is process-local, not global. Deployment-level scaling must account for one solve per replica; this endpoint does not provide durable queuing or cancellation of an in-progress solver call.

## Verification

The endpoint is represented in generated FastAPI OpenAPI through its Pydantic request/response models. The JSON Schema is Draft 2020-12 validated and checked against representative request/response examples. Backend tests cover the wire models, authorization, snapshot lifecycle, solver status mapping, read-only behavior, and per-process admission. No distributed concurrency behavior is claimed.

### M4.6.3 integration verification

PostgreSQL integration tests use an isolated disposable database migrated from the repository's Alembic history. A concurrent writer commits a change to `ready_at` after eligibility reads the job but before snapshot extraction; the adapter still observes the original value and transaction ID, and the solver runs only after the captured connection is closed. A write attempted in the read-only snapshot fails and the persisted resource status remains unchanged. Success, SQL exception, and cancellation paths close their PostgreSQL connections. A real PostgreSQL query failure and a real refused database connection both map to the documented 503 response without returning connection details; each failure releases the admission lock.

The admission integration test holds one HTTP request inside the solver and verifies a second request receives 429, `Retry-After: 1`, and the standard error envelope. Success, solver exception, database snapshot failure, and raised cancellation all release the process-local slot. A two-process lock test confirms each backend process has an independent lock; it does not claim global admission control. `request_elapsed_ms` is measured separately from CP-SAT elapsed time. Client disconnect does not interrupt synchronous solver work promptly; request duration can exceed the configured solver budget.
