# Optimization workspace — frontend integration design

**Milestone:** M4.7.1 design, updated for M4.7.2 identity integration
**Backend endpoint:** `POST /api/operations/scheduling/optimization`
**Wire contract:** workspace requests schema version `1.1` in [`optimization-api.schema.json`](../../contracts/optimization-api.schema.json)

This document specifies a frontend workflow for requesting and inspecting a CP-SAT proposal. It does not define approval, dispatch, assignment persistence, or execution behavior. The backend endpoint is the only source of optimization results. The UI must not calculate eligibility or solver outcomes itself.

## Existing frontend conventions and integration constraints

- React 19, TypeScript, Vite, React Router 7 and Tailwind CSS 4. Authenticated operational routes are nested under `RequireAuth` and `AppLayout` in `frontend/src/App.tsx`.
- `apiRequest` uses the configured API base (`VITE_API_BASE_URL`, default `/api`), sends the existing bearer token from tab-scoped session storage, parses the standard error envelope into `ApiError`, and emits the shared unauthorized event on `401`.
- `useApiQuery` handles cancellable reads, loading/error state, and explicit refetch. Operational list pages use paginated `Page<T>` records and a manual Retry action. Mutations use explicit API service functions.
- Existing job records are available through `GET /api/jobs`; pagination supports up to 100 rows per page. The frontend already has `OperationalJob` and job status types.
- An authoritative eligibility preview exists at `POST /api/operations/scheduling/eligibility`. It accepts selected IDs and an offset-aware horizon, and returns per-job `ELIGIBLE`, `INELIGIBLE`, or `INDETERMINATE` status, reasons, role count, candidate resource IDs, and duration-profile ID/version. Its maximum is 100 IDs.
- The optimization request accepts at most 32 unique persisted job IDs, a positive offset-aware horizon of at most seven days, solver settings, and the fixed primary objective. The optimization service takes a new PostgreSQL snapshot and repeats eligibility. The preflight and optimization response therefore represent separate snapshots.

### Authoritative role gating

`GET /api/auth/me` now returns the active authenticated user's `{ id, name, role }` from the backend user record. The frontend obtains this identity after restoring a token and after successful login. It does not decode JWT claims. `AuthContext.hasRole('PORT_OPERATOR')` is true only after a successful identity response with that exact role; loading, unavailable, unauthenticated, malformed, or failed identity states grant no role permissions. A `401` clears the token through the shared API client's unauthorized behavior, while non-401 retrieval failures leave the session available for explicit retry but expose no identity or role.

The workspace route and navigation are gated by exact verified `PORT_OPERATOR` identity. Other roles receive an access-denied page; unresolved identity is blocked by the existing authenticated-route guard. Backend `require_roles("PORT_OPERATOR")` remains the security boundary; hiding a link is never authorization.

## Proposed operator workflow

1. **Open the workspace.** Implemented at `/optimization` within the authenticated application shell and shown in navigation only for verified `PORT_OPERATOR` users. A direct non-operator route shows access denied.
2. **Choose a horizon.** Require start and end values; do not invent an operational default horizon. Display local time with the selected timezone clear, submit ISO 8601 timestamps with explicit offsets, and show the normalized UTC horizon returned by the API. Enforce `start < end` and a span no greater than seven days in the form for usability; the backend remains authoritative.
3. **Find jobs.** Read job rows from `GET /api/jobs` using pagination (`page_size=100` maximum). Preserve selected IDs while paging. Never derive eligibility from `PENDING`, `ready_at`, container fields, or other client data.
4. **Check eligibility.** After the operator explicitly chooses **Check eligibility**, POST only selected `job_ids`, `starts_at`, and `ends_at` to `/api/operations/scheduling/eligibility`. Show the returned snapshot timestamp and per-job status/reasons. Only rows returned as `ELIGIBLE` are selectable for proposal submission; show `INELIGIBLE` and `INDETERMINATE` rows and reasons separately. This is a preflight only: do not imply its snapshot is the optimizer's snapshot.
5. **Configure and submit.** Allow at most 32 selected eligible IDs. Default solver settings to `max_time_seconds: 2`, `max_jobs: 32`, `random_seed: 0`, and `num_search_workers: 1`. Advanced settings may expose the supported ranges (runtime >0 to 5 seconds, max jobs 1–32 subject to selection size, seed 0–2,147,483,647, workers 1–8). Keep `MINIMIZE_UNASSIGNED_JOBS` fixed. Send `minimize_resource_idle_time: false`; the current solver skips that objective because its semantics are undefined. Do not expose a soft-deadline policy control: the API rejects it.
6. **Show an immutable result.** Display the exact returned proposal and status. Keep it in the current UI session only; do not write it to jobs, dispatches, resources, reservations, local storage, or a plan endpoint. Do not add approval, execute, dispatch, or reserve controls for standard/production proposals. When the isolated academic runtime (`academic_demo=true`) returns an `x-academic-proposal` signed header for a single synthetic rail-staging assignment, the workspace renders an explicit academic-only confirmation panel (`ApproveProposal`) allowing `PORT_OPERATOR` to invoke `POST /api/academic/plans` with simulation-only disclaimers.
7. **Recover explicitly.** Provide a user-initiated Retry for job/eligibility reads and a separate user-initiated new optimization request. Never automatically replay a solver POST after a timeout, network failure, `429`, or `503`; the operator must decide whether to submit again.

## M4.7.3 implementation status

The `/optimization` workspace pages through authoritative `GET /api/jobs`, collects candidate IDs, calls the server-side eligibility preview, and lets the operator choose only returned `ELIGIBLE` jobs (maximum 32). It submits only selected IDs, the explicit horizon, supported bounded solver settings, and the fixed unassigned-job objective. Soft-deadline controls are absent.

The workspace renders solver statuses, assignments, unassigned/excluded reasons, objective values and bounds, stage outcomes, validation findings, unresolved constraints, snapshot provenance, returned horizon, and solver/request timing. The proposal-only warning and `execution_feasibility: NOT_EVALUATED` remain visible with the result. Requests are manually retried only; the optimization POST is disabled while pending. No approval, assignment, reservation, execution, or dispatch action is available.

Date-time controls interpret input in the browser's reported local timezone and serialize it to UTC ISO 8601; there is no explicit resolution UI for ambiguous local times during daylight-saving transitions. The backend remains authoritative for horizon and solver validation. Existing API limitations remain: no explicit timeout cause, no same-snapshot job summaries, no request idempotency key, and no browser end-to-end timing field.

## API-to-UI field mapping

| API field | UI presentation | Notes and safe interpretation |
|---|---|---|
| `schema_version` | Internal contract compatibility check; not a prominent operator metric | Reject/handle an unsupported version visibly. |
| `outcome` | Distinguish `SOLVER_RESULT` from `NO_ELIGIBLE_JOBS` | The latter means no selected jobs passed backend eligibility and CP-SAT was not run. |
| `result_status` | Proposal / no solution / no eligible jobs state | Never turn `NO_SOLUTION` or `NO_ELIGIBLE_JOBS` into an empty successful plan. |
| `solver_status` | Explicit solver badge: `OPTIMAL`, `FEASIBLE`, `INFEASIBLE`, `UNKNOWN`, or `NOT_RUN` | “Optimal” qualifies only the configured solver objectives; it is not operational approval or execution feasibility. `FEASIBLE` must say “feasible incumbent; not proven optimal.” |
| `execution_feasibility` | Persistent prominent status | Show exactly `NOT_EVALUATED`; never infer feasibility from an assignment or an `OPTIMAL` solver status. |
| `data_snapshot_at` | “Operational data snapshot at …” | This is a fetched snapshot timestamp, not live telemetry. Display UTC and optionally localized time with UTC available. |
| `horizon.starts_at`, `horizon.ends_at` | Result horizon summary | Display the backend-returned normalized horizon and half-open boundary convention if detailed view is provided. |
| `assignments[]` | Read-only table: job ID, resource ID, start, finish, duration-profile ID/version | These are proposed intervals. No assignment action. API does not include container/job descriptions in this array. |
| `unassigned_jobs[].job_id`, `reason` | Unassigned section with backend reason | Do not invent a reason or attempt client-side reassignment. |
| `excluded_jobs[].job_id`, `reasons[]`, `validation_status` | Excluded section; show every reason and status | `INELIGIBLE`, `INDETERMINATE`, and `UNSUPPORTED` are different outcomes. Do not assign severity levels absent from the API. |
| `objective_value` | Primary objective result when non-null | Pair with stage status and metrics; null means unavailable, not zero. |
| `objective_configuration.primary` | Objective summary | Current supported primary is `MINIMIZE_UNASSIGNED_JOBS`. |
| `objective_configuration.soft_deadline_policy` | No control; if present, show unavailable/null in technical details only | HTTP requests cannot enable unverified soft-deadline optimization. |
| `objective_configuration.minimize_resource_idle_time` | State requested setting | If true in a response, explain that the stage is skipped because approved operating-window and idle-time semantics are absent; never imply it was optimized. Recommended UI request is false. |
| `objective_stages[]` | Expandable stage table: name, requested, status, value, bound, elapsed, remaining budget, skipped reason | Null values remain unavailable. A skipped stage is not a successful zero-value objective. |
| `lexicographic_optimality_established` | Separate “objective hierarchy fully optimized” indicator | Do not substitute this field with `solver_status`. |
| `objective_metrics.*` | KPI/detail values only when non-null | Show counts/tardiness/bounds as returned. `resource_idle_time_value` and deadline fields may be null. Approval verification is always false. |
| `solver_configuration.*` | Advanced diagnostics | Show effective configuration returned by backend, not merely requested values. |
| `solver_metadata.ortools_version` | Technical details | Optional collapsed diagnostics. |
| `solver_metadata.configured_limit_ms` | “Configured solver budget” | Not a total HTTP deadline. |
| `solver_metadata.request_elapsed_ms` | “Request handler time” | Starts after authentication and request validation; excludes serialization and network delivery. Do not label it end-to-end browser latency. |
| `solver_metadata.elapsed_ms`, `solver_elapsed_ms` | Separate solver-service and CP-SAT search timings | Show distinct labels; do not conflate model preparation, result validation, or search time. |
| `solver_metadata.model_build_elapsed_ms`, `model_validation_elapsed_ms`, `validation_elapsed_ms`, `snapshot_preparation_ms` | Optional technical timing details | A null snapshot duration is unavailable, not zero. |
| `solver_metadata.random_seed`, `num_search_workers`, `max_jobs` | Effective solver configuration detail | No UI claim of cross-platform deterministic output. |
| `solver_metadata.input_provenance` | Source label from the backend | Academic proposals show `ACADEMIC_SNAPSHOT`. Assignment duration provenance appears in each row. |
| `unresolved_constraints[]` | Expandable assumptions/limitations list | Preserve backend text. These are not inferred warnings or validation failures. |
| `validation.status`, `findings[]` | Independent validation section | `NOT_RUN` occurs on the no-eligible short circuit. Findings expose code/message/job/resource only; no severity is supplied. |

Job summary fields (container, status, release, deadline) come from separately fetched `OperationalJob` records, not the optimization response snapshot. If shown beside a result, label them as current job-list details and do not imply that their timestamps match `data_snapshot_at`. The safest result table uses the returned job ID without joining unversioned details.

## Result and request states

| State | UI behavior |
|---|---|
| Authentication/role checking | Show a busy status while the existing session is checked and, once a role source exists, role is resolved. Do not show the workspace until role is exactly `PORT_OPERATOR`. |
| Job list loading | Accessible `role="status"`; no selectable placeholder or fabricated job row. |
| No jobs | Distinguish an empty job result from an empty current page using `Page.total`, as existing job views do. |
| Eligibility preview pending | Keep selected jobs visible and clear previously returned eligibility and proposal. Wait for the new response before allowing proposal submission. |
| Eligibility preview error | Preserve selected jobs and keep proposal submission unavailable. Show the API error and a manual **Retry eligibility check**. |
| No eligible selection | Explain from returned eligibility results; disable proposal submission until one or more returned `ELIGIBLE` IDs are selected. |
| Optimization pending | One explicit POST; disable submit and announce “Optimization proposal requested.” No automatic retries or duplicate clicks. Solver may run longer than its configured budget at the HTTP layer. |
| `OPTIMAL` | “Solver status: OPTIMAL” with objective hierarchy details; always retain proposal-only and `NOT_EVALUATED` warnings. Never say “optimal schedule” without qualification. |
| `FEASIBLE` | “Feasible incumbent; not proven optimal.” Show assignments and unassigned jobs only after normal response validation. Do not call this an optimal result. |
| `INFEASIBLE` | “No solver solution found for this model.” Show no assignment rows; retain stage/bound details if present. Do not call the selected jobs operationally infeasible outside the model. |
| `UNKNOWN` | “Solver returned no solution (`UNKNOWN`).” Do not show assignments. Do not assert a timeout unless the API identifies termination reason. |
| `NO_ELIGIBLE_JOBS` / `NOT_RUN` | Show returned exclusions/reasons; clearly state CP-SAT did not run. |
| Timeout with incumbent / without incumbent | The current schema has no explicit `timed_out` or termination-reason field. Render the truthful `FEASIBLE` or `UNKNOWN` status and stage/budget timings; do not claim a timeout solely from an exhausted-looking duration. See contract gaps. |
| `429 OPTIMIZATION_BUSY` | “Another optimization is running on this backend process. Try again later.” Honor `Retry-After`; manual retry only. |
| `401 UNAUTHENTICATED` | Existing client clears token and emits unauthorized event; existing auth flow moves user to login. |
| `403 FORBIDDEN` | Show access denied; do not retry or clear a valid token. Treat as role/session mismatch and retain backend authorization as authoritative. |
| `422 VALIDATION_ERROR` | Use `ApiError.details.errors` through `getValidationIssues` to associate request issues with horizon/config fields; show safe backend message. |
| `422 OPTIMIZATION_INPUT_LIMIT_EXCEEDED` | Explain that backend snapshot/model limits were exceeded; preserve the request and let operator adjust selected jobs. Do not silently truncate. |
| `503 OPTIMIZATION_SNAPSHOT_UNAVAILABLE` | State authoritative scheduling data could not be read; no proposal was produced. Manual retry only after service recovery. |
| `500 SOLVER_OUTPUT_INVALID` / `OPTIMIZATION_FAILED` | Show a generic failure with a support/reference mechanism if one exists. Do not expose stack/database details or present a partial proposal. |
| Network error / browser timeout | Keep prior displayed result clearly marked as the previous response; indicate current request did not return a confirmed result. Do not automatically resubmit because the server may still be solving. |

## Visual, responsive, and accessibility guidance

- Reuse the existing dark industrial `AppLayout`, typography, panel borders, focus rings, error panels, and loading language. Do not create a second dashboard shell.
- Keep the safety banner visible above the request result and while scrolling its detail sections: **PROPOSAL ONLY — NOT APPROVED FOR EXECUTION**. Display `execution_feasibility: NOT_EVALUATED` as a separate persistent label.
- Use semantic headings, labelled form controls, visible field-level validation, keyboard-accessible checkboxes, and table captions/column headers. Announce submission, status, and error changes using a restrained `role="status"`/`aria-live="polite"`; use `role="alert"` for blocking errors.
- Do not use color alone for solver states. Include status text and icon/shape if one is used. FEASIBLE and OPTIMAL require different copy as specified above.
- On narrow screens, stack horizon and solver controls; use a selectable job list with comfortable row targets; put wide assignment/stage tables in keyboard-focusable horizontal scroll regions consistent with existing table pages. Keep the proposal banner and status visible without horizontal document overflow.
- Use UTC as the stored/submitted time standard and show the operator's local time only as a formatted view with an explicit timezone cue. Never silently convert an ambiguous local timestamp.

## API/UI contract gaps to resolve before implementation

1. **Role source and workspace gating are implemented.** AuthContext uses `/api/auth/me`; the route and navigation require exact `hasRole('PORT_OPERATOR')`. Backend authorization remains authoritative.
2. **Timeout reason is not explicit.** `solver_status`, stage timing, remaining budget and configured limit are present, but no `timed_out`/termination-reason field distinguishes a budget stop from other `FEASIBLE`/`UNKNOWN` exits. The UI must not claim “timed out” without such evidence.
3. **Optimization response contains IDs, not job summaries.** Assignment/exclusion rows do not include container, origin/destination, job status, release/deadline, or job version. Showing those requires separate job reads with potentially newer state; this design avoids implying they share the optimization snapshot. If matched summary context becomes a requirement, add an explicitly snapshotted response contract in a later backend decision.
4. **Eligibility preflight and proposal use different snapshots.** The eligibility API timestamp cannot be used as the optimizer's input timestamp. The optimization response timestamp is authoritative for that proposal only. The backend must continue rechecking eligibility, as it currently does.
5. **No idempotency/request identifier.** The POST has no client idempotency key or request ID. Prevent duplicate clicks in the UI and never auto-retry, but a browser/network failure can leave the operator unsure whether the server completed work. Do not add client-generated idempotency semantics without backend support.
6. **No total browser latency field.** `request_elapsed_ms` is server handler time after authentication and request validation, not full browser-to-browser duration. A future UX performance requirement needs frontend measurement and carefully defined timing boundaries.

M4.7.1 remains the design baseline. M4.7.2 adds authoritative identity and M4.7.3 implements the role-restricted, read-only workspace.
