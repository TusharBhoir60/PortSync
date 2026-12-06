# Project progress

## Current status

**Milestone 2: Database and Core Backend complete.** All 16 baseline database entities, authenticated CRUD for shared resources and the remaining operational records, synthetic seed data and integration tests are implemented. Alembic remains at `0002_core_entities`; `alembic check` reports no drift. The complete backend suite passes against PostgreSQL. Optimization remains out of scope.

**Current M3.9.1 implementation:** telemetry validation, PostgreSQL persistence, the MQTT worker, and synthetic publisher are implemented. The PostgreSQL integration tests remain unverified in this environment because the local test database rejects authentication.

**Milestone 3, Phase 3.1: Centralized Frontend API Integration Foundation complete.** The shared typed client, auth handling, six operational service modules, request-state hook and tests are implemented. This does not complete Milestone 3.

**Milestone 3, Phase 3.2: Authentication UI and Protected Application Shell complete.** Login, auth state, restored-session validation, protected routes, local logout and frontend tests are implemented. No dashboard or CRUD screens were added.

**Milestone 3, Phase 3.3: Identity and Authorization Contract Audit complete.** The current profile gap, implemented role checks, differences from the assumed role table, frontend implications and product decisions are documented. No application or authorization behavior changed; role-specific navigation remains deferred pending policy approval.

**Milestone 3, Phase 3.4: Vessel Management Read Interface complete.** Authenticated vessel list and detail views use the existing service and backend contract. No vessel writes or other operational module screens were added.

**Milestone 3, Phase 3.5: Read-Only Vessel Visit Management complete.** Authenticated visit list/detail pages use the existing API services, confirmed filters and pagination. Visit timestamps display in browser local time; no write controls were added.

**PortSync digital-twin frontend M3.7 complete.** The terminal map now has bounded zoom, pan, reset, modified-wheel, and two-pointer viewport controls while retaining the existing schematic equipment selection and detail panel. Live resource binding remains unimplemented.

## Completed

### Digital-twin frontend M3.6 — equipment detail drawer

- Added a reusable non-modal complementary panel for selected schematic cranes and trucks, alongside the map at wide widths and below it at narrower widths.
- Derived crane berth ID and equipment layout origin from shared geometry records. Displayed only schematic identity/position plus explicit `Not connected` and `Not available` operational fields; no resource API requests or live values were added.
- Escape and the close control clear the shared selection. Focus moves to the drawer close control on open and returns to the invoking equipment control on close.
- Focused TerminalMap, drawer, and Operations Center tests: 32 passed. Full frontend suite: 188 passed across 17 files. `npx tsc -b`, `npm run build`, and `git diff --check` passed.
- Headless Chrome verified 320, 375, 430, 768, 1024, 1440, and 1920px widths with no document-level horizontal overflow. The panel appeared below the map below the wide-screen breakpoint and beside it at desktop widths. Escape, focus movement/restoration, keyboard selection, and mobile truck touch selection worked; the mobile picker target measured 51 by 44 CSS pixels in the 320px viewport.

### Digital-twin frontend M3.7 — viewport controls

- Added zoom from 1× through 3× in 0.25× button steps, with a fixed logical `0 0 1200 720` viewBox, clipped transformed layers, centered reset, pointer-anchored modified-wheel zoom, pointer drag panning, and two-pointer pinch calculations. Panning is clamped so the map remains within the view area.
- Preserved the single equipment selection state and detail drawer. Static map layers are memoized so viewport-only changes update the transform without rebuilding the geometry tree.
- Focused viewport, geometry, map, drawer and Operations Center tests: 44 passed. Full frontend suite: 200 passed across 19 files. `npx tsc -b`, `npm run build`, and `git diff --check` passed.
- Headless Chrome checked controls and drawer layout at 320, 375, 430, 768, 1024, 1440, and 1920px with no document-level horizontal overflow. Mouse selection, drag panning, modified-wheel zoom, Escape/focus return, and drawer/selection preservation passed. Pinch math is covered by pointer-event tests; physical touchscreen pinch was not available in the headless browser environment.

- Read the contributor guide and relevant architecture, database, API, data-flow, decision and test-plan documents before implementation.
- Added the frontend/backend monorepo structure, reusable React layout, React Router routes, Vite API proxy and Tailwind styling.
- Added FastAPI settings, SQLAlchemy engine/metadata base, Pydantic settings, Alembic baseline and live/readiness routes.
- Added actual PostgreSQL, Redis and MQTT connection probes; readiness reports `503` if any dependency is unavailable.
- Added Compose services for PostgreSQL, Redis, Mosquitto, backend and frontend. Host bindings are loopback-only and ports configurable.
- Added `.env.example`, local startup documentation and backend/frontend automated tests.
- Ran the stack in Docker Compose. PostgreSQL, Redis, Mosquitto and backend reported healthy; readiness returned all three dependency checks as `ok`, both directly and through the frontend API proxy.
- Applied `alembic upgrade head`; `alembic check` reports no new operations. Migration `0002_core_entities` creates all 16 baseline entity tables and PostgreSQL constraints.
- Backend tests: 23 passed in the container against PostgreSQL. Frontend tests: 2 passed in Milestone 1. Frontend TypeScript production build passed in Milestone 1.
- Audited frontend dependencies and updated Vite, React Router and Vitest to resolve the reported advisories. Final npm audit found 0 vulnerabilities.

## Milestone 3 — Phase 3.1 frontend API foundation

- Added a native Fetch API client with `/api` default base path, JSON and empty-response handling, query serialization, supported HTTP methods, caller abort signals, optional timeouts and normalized `ApiError` responses.
- Inspected and followed the backend login response, bearer header, pagination fields, Pydantic response types, error envelope, route paths and `If-Match` behavior.
- Added tab-scoped `sessionStorage` access-token handling, login and local-only logout. A backend `401` clears the token and emits `portsync:unauthorized`; `403` preserves the token. No refresh behavior was added because the backend has no refresh endpoint.
- Added typed services for vessels, visits, containers, yard slots, jobs and dispatches, preserving the backend cancellation/delete semantics and version headers.
- Refactored `ApiStatus` to use the centralized client and preserve dependency details from the backend's 503 error envelope. Existing layout, routes, styles and Vite proxy remain in place.
- Added `useApiQuery` for loading/data/error state, refetch and request cancellation. Added frontend API integration guidance in `portsync/frontend/README.md`.
- Frontend verification: 31 Vitest tests passed across 5 test files; `npm run build` completed successfully with TypeScript project build and Vite production build.
- Started Vite and requested `/api/health/ready` through its proxy; the backend returned `status: ok` for PostgreSQL, Redis and MQTT.
- Token storage trade-off: session-scoped storage supports reloads in a tab but remains accessible to same-origin JavaScript; passwords are never stored. Server-side logout and refresh remain unsupported by the backend contract.

## Milestone 3 — Phase 3.2 authentication UI and protected shell

- Added an accessible `/login` page with email validation, show/hide password, pending/duplicate-submit handling, credential errors and network failure feedback, using the Phase 3.1 auth service.
- Added `AuthProvider` and `useAuth()` state. Login establishes a session from the actual login response. A stored token is checked against the existing authenticated resource-list endpoint before protected content renders; the frontend never decodes tokens.
- Added protected routing with return-to-original-location behavior, public login routing and authenticated not-found handling. API `401` events clear frontend auth state; `403` keeps the token and does not sign the user out.
- Added local-only sign out and marked operational modules unavailable in the shared shell. Existing Overview/System pages, layout and API readiness component remain in place.
- Confirmed backend contract: login responds with `access_token`, `token_type` and `expires_in`; no current-user, refresh or logout endpoint exists. The frontend cannot display a verified user name or role. Backend role values are present, but role-to-feature mapping remains proposed and unresolved, so navigation is shared for authenticated users.
- Frontend verification: 41 Vitest tests passed across 6 files; `npm run build` passed. The running frontend served `/login` with HTTP 200, and `/api/health/ready` through the Vite proxy returned HTTP 200 with PostgreSQL, Redis and MQTT all `ok`. `git diff --check` passed.

## Milestone 3 — Phase 3.3 identity and authorization audit

- Confirmed login returns only `access_token`, `token_type`, and `expires_in`; no authenticated current-user/profile endpoint exists. The existing `/api/users/{id}` is ADMIN-only user management, not a self-profile route.
- Confirmed role codes in the user model/database constraint and Pydantic schema: `ADMIN`, `PORT_OPERATOR`, `EQUIPMENT_OPERATOR`, `YARD_OPERATOR`, `CUSTOMS_DISPATCH`.
- Audited all six operational routers: any active authenticated role can list/read records; mutations use exact role checks. `PORT_OPERATOR` writes vessels/visits/jobs; `YARD_OPERATOR` writes yard/container records; `CUSTOMS_DISPATCH` writes dispatches and clearance-only container patches. The complete matrix and qualifications are in [identity-authorization-audit.md](../architecture/identity-authorization-audit.md).
- Documented unresolved ADMIN override, global read scope, equipment assignment/resource status permissions, vessel ownership, clearance transitions, profile endpoint approval, and container patch authorization ordering.
- Proposed (not implemented) `GET /api/auth/me` reusing `UserRead`; no product requirement authorizes adding it yet. Frontend needs are limited to typed profile retrieval and role navigation only after identity and permission policy are approved.
- Audit-only change: no backend or frontend tests were run because runtime code was unchanged. `git diff --check` is the verification check for this documentation update.

## Milestone 3 — Phase 3.4 vessel read interface

- Added authenticated `/vessels` and `/vessels/:vesselId` pages using the existing typed vessel service and `Vessel { id, imo, name }` response.
- Implemented backend-supported `search` against vessel name/IMO and pagination using `page`, `page_size` (UI requests 20), and `total`. The backend list order is ascending ID. Search and page are in the URL; detail navigation returns to the prior list query when available.
- Added loading, empty, retryable error, 404, 403 and network-error states. `useApiQuery` aborts obsolete requests and ignores stale results. The interface exposes no create, edit, delete, or status controls.
- Updated frontend documentation with routes, fields, search semantics, pagination, order and error behavior.
- Frontend verification: 54 Vitest tests passed across 7 files; `npm run build` passed. The running Vite app served `/login` and `/vessels` with HTTP 200; `/api/health/ready` through the Vite proxy returned HTTP 200 with PostgreSQL, Redis and MQTT all `ok`. `git diff --check` passed.

## Milestone 3 — Phase 3.5 read-only vessel visit management

- Added authenticated `/visits` and `/visits/:visitId` pages using the existing visits and vessels services and the backend `VesselVisitRead` fields: `id`, `vessel_id`, `eta`, `ata`, `departed_at`, `cargo_type`, `status`, and `version`.
- Implemented `vessel_id` and `status` filters, using real vessel options loaded across the paginated vessel service, and 20-item visit pages using `page`, `page_size`, and `total`. The backend orders by ETA then visit ID ascending; the UI does not change sorting.
- Visit detail links its actual `vessel_id` to vessel detail. The response contains no nested vessel name/IMO. List filters and pagination are stored in the URL and restored after returning from detail.
- Added local-time rendering of API ISO date-time strings with null/invalid handling. The original timestamp value remains in the `<time datetime>` attribute; display uses the browser timezone.
- Added loading, empty, retry, not-found, forbidden, unauthorized-session, and network/API error behavior. Request cancellation and stale-response suppression use `useApiQuery`. No create, edit, cancel, or status controls were added.
- Frontend verification: 68 Vitest tests passed across 8 files; `npm run build` passed. The running app served `/login`, `/vessels`, and `/visits` with HTTP 200; `/api/health/ready` through the Vite proxy returned HTTP 200 with PostgreSQL, Redis and MQTT all `ok`. Existing login, protected-route, vessel navigation and visit navigation tests pass. `git diff --check` passed.

## Milestone 3 — Phase 3.6 read-only container management

- Added authenticated `/containers` and `/containers/:containerId` pages using the existing typed container service. The UI displays only the verified response fields: `id`, `visit_id`, `type`, `size_ft`, `weight_kg`, `cargo_category`, `origin`, `destination`, `yard_slot_id`, `status`, `clearance`, and `version`.
- Implemented the backend-supported `search`, `status`, `clearance`, `visit_id`, and `yard_slot_id` filters, with URL-backed filters/search/page state and 20-record pagination. Search is by container ID; results retain backend ID-ascending ordering.
- Visit references link to visit details. Container responses have no direct vessel field, and yard references remain IDs because the yard detail view is outside this phase. Clearance values display exactly as `PENDING`, `CLEARED`, or `HELD`; color only distinguishes the values, with no lifecycle claims or write controls.
- Added read-only detail display, preserving list URL context on list-to-detail navigation, nullable-field rendering, loading/empty/error/retry states, cancellation/stale-response protection, and centralized 401/403/404 handling.
- Added Vitest coverage for container fields, empty/loading/error/retry states, all supported filters, search, pagination, detail, not-found/forbidden/unauthorized responses, stale requests, list context restoration, visit links, and read-only clearance display.
- Frontend documentation now records the exact response, filter, ordering, pagination, relationship, clearance, and version behavior.
- Frontend verification: all 85 Vitest tests passed across 9 files; `npm run build` passed; `git diff --check` passed. The running app returned HTTP 200 for `/login`, vessel list/detail, visit list/detail, and container list/detail routes. `/api/health/ready` through the Vite proxy returned HTTP 200 with PostgreSQL, Redis, and MQTT all `ok`. Existing login, protected-route, vessel, visit, and API readiness tests passed in the complete suite.

## Milestone 3 — Phase 3.7 read-only yard-slot management

- Added authenticated `/yard` and `/yard/:slotId` read-only pages using the existing yard service. The verified slot fields are `id`, `block`, `position`, `capacity`, and `occupied`; nullable `position` is shown as JSON without assuming layout keys. No status, availability, or derived capacity value is introduced.
- Implemented exact-block and slot-ID partial-search filters, 20-item pagination, URL-backed list state, and backend ordering by block then slot ID ascending.
- The yard detail response does not include containers. The page uses the existing container list service's `yard_slot_id` filter to retrieve at most 20 related records per request, paginates using the returned metadata, and links real container IDs to container detail pages.
- Added explicit loading, empty, retry, API/network, `404`, `403`, and centralized `401` behavior, URL-context restoration, bounded related-container fetching, and stale-request cancellation. No slot or container operational controls were added.
- Added Vitest coverage for yard contract fields, pagination and filters, related-container fetching/pagination, missing/forbidden/unauthorized responses, retry, stale requests, and list-context restoration.
- Frontend documentation now records the actual yard and container relationship contracts.
- Frontend verification: all 99 Vitest tests passed across 10 files; `npm run build` passed; `git diff --check` passed. The running app returned HTTP 200 for `/login`, vessel list/detail, visit list/detail, container list/detail, and yard list/detail routes. `/api/health/ready` through the Vite proxy returned HTTP 200 with PostgreSQL, Redis, and MQTT all `ok`. Existing authentication, protected-route, vessel, visit, container, and API readiness tests passed in the complete suite.

## Milestone 3 — Phase 3.8 read-only jobs management

- Added authenticated `/jobs` and `/jobs/:jobId` read-only pages using the existing jobs service. The verified fields are `id`, `container_id`, `origin`, `destination`, `release_at`, `deadline_at`, nullable `ready_at`, nullable `completed_at`, `status`, and `version`. No job type is defined in the response contract.
- Implemented the supported status, exact container ID, inclusive release-time range filters, URL-backed query state, and 20-item pagination. Backend ordering remains release time then job ID ascending. Local date/time filter inputs are converted to UTC ISO 8601 for the API; displayed timestamps use browser-local time.
- The verified direct relationship is `container_id`, which links to container detail. The database model relates jobs through reservations to plan/resource records, but the backend has no registered plan or reservation routes and the `JobRead` response omits those relationships; the UI does not show assignments or infer visits/resources.
- Added loading, empty, retry/error, `404`, `403`, centralized `401`, list-context restoration, and stale-request handling. No job write, cancellation, assignment, scheduling, planning, approval, or status controls were added.
- Added Vitest coverage for job fields, filters, pagination, date conversion/rendering, details, container linking, error handling, unauthorized behavior, and stale responses.
- Frontend verification: all 113 Vitest tests passed across 11 files; `npm run build` passed; `git diff --check` passed. The running app returned HTTP 200 for `/login`, vessel list/detail, visit list/detail, container list/detail, yard list/detail, and job list/detail routes. `/api/health/ready` through the Vite proxy returned HTTP 200 with PostgreSQL, Redis, and MQTT all `ok`. Existing authentication, protected-route, vessel, visit, container, yard, and API readiness tests passed in the complete suite.

## Milestone 3 — Phase 3.9 read-only dispatch management

- Added authenticated `/dispatches` and `/dispatches/:dispatchId` read-only pages using the existing dispatch service. The displayed response fields are `id`, `container_id`, `mode`, nullable `bay_id`, `destination`, `planned_at`, nullable `actual_at`, and `status`.
- Implemented supported exact filters for `status`, `mode`, `container_id`, and `bay_id`, URL-backed filters/page state, and 20-item pagination. Lists retain backend ordering by planned time then ID ascending; no search parameter exists.
- Linked `container_id` to container detail. `bay_id` remains a raw optional resource reference because no resource detail UI exists. Destination text, mode, and status values are presented as returned. The frontend does not determine destination validity, require rail bays, or add lifecycle meaning.
- Added local-time display for API timestamps, loading/empty/retry/error states, cancellation and stale-response protection, detail `404`/`403` handling, centralized `401` session handling, and list-context restoration. No dispatch actions or gate controls were added.
- Added Vitest coverage for dispatch fields, supported filters, pagination, related-container navigation, date display, missing/forbidden/unauthorized responses, network retry, and stale requests.
- Frontend verification: all 127 Vitest tests passed across 12 files; `npm run build` passed; `git diff --check` passed. The running app returned HTTP 200 for `/login`, vessel list/detail, visit list/detail, container list/detail, yard list/detail, job list/detail, and dispatch list/detail routes. `/api/health/ready` through the Vite proxy returned HTTP 200 with PostgreSQL, Redis, and MQTT all `ok`. Existing authentication, protected-route, operational-page, and API readiness tests passed in the complete suite.

## Milestone 2 operational API completion

- Added SQLAlchemy mappings for all 16 baseline entities, relationships, constraints and indexes.
- Added migration `0002_core_entities` after the already-applied foundation revision, preserving the canonical reservation exclusion constraint.
- Added expiring signed bearer authentication, password hashing, ADMIN user management, resource CRUD, pagination/filtering, optimistic version checks and operational event history.
- Added repeatable synthetic seed data with per-record `SYNTHETIC_SEED` event markers; verified 4 berths, 4 cranes, 16 trucks, 2 rail bays, 1 gate, 3 vessels/visits, 4 containers and 4 yard slots (41 marked events).
- Added API/database tests for resource CRUD, access control, duplicate IDs, active reservation overlap and one-open-job integrity.
- Verified backend readiness against running PostgreSQL, Redis and Mosquitto: all reported `ok`.
- Added authenticated CRUD, list filters and pagination for vessels, visits, containers, yard slots, jobs and dispatches, with role checks following the source's proposed role table.
- Added row-locked yard occupancy accounting, foreign-key checks, soft-cancel behavior for records with status fields, optimistic version checks where the baseline has `version`, and append-only operation events.
- Added PostgreSQL API tests for role denial, foreign-key errors, filters/pagination, stale versions, invalid state changes, duplicate/full slot occupancy, rail bay typing and event persistence.
- Full backend test run: 23 passed. Final `alembic check`: no new operations; no migration was needed.

## Milestone 2 remaining decisions

- The baseline `jobs` entity has no direct resource ID. Job-resource assignment remains represented by plans/reservations and has no CRUD endpoint in this milestone.
- Full visit, job, container and dispatch state transition graphs remain unspecified; updates currently permit only the documented cancellation operations for visits/jobs/pending dispatches and reject other status progression with `409`.
- Dispatch destinations are free text in the baseline. The API validates a supplied rail bay's existence and type, while whether RAIL requires a bay and valid destination values remain unresolved.
- Yard occupancy counters are validated and updated atomically by these APIs. Reconciliation policy for pre-existing counter drift or writes outside the API remains unresolved; inconsistent counters produce `409`.
- No plan, approval, command, telemetry ingest, simulation, optimizer, or hardware workflow is implemented.

## Deferred to later milestones

- No planning, OR-Tools, simulation, telemetry ingestion, command publishing, digital twin, or hardware code was added.
- PostgreSQL is the source of truth; Redis is not used as an authoritative store.

## Current local run state

The Compose stack is running from `portsync/` with host ports: frontend `15173`, API `18000`, PostgreSQL `15432`, Redis `16379`, and Mosquitto `11883`. Local `.env` was copied from `.env.example` and is ignored by Git.

## Milestone 3 — M3.8 Resource API binding for the digital twin

- The schematic crane IDs `CRANE-01`–`CRANE-04` bind explicitly to backend IDs `C1`–`C4`; truck IDs `TRUCK-01`–`TRUCK-16` bind to `T01`–`T16`. Backend seed records confirm the IDs and resource types. Mapping is exact-ID plus expected-type, with separate duplicate, missing, type-mismatch and incomplete states.
- The Operations Center shares its existing page-one `/api/resources` response with the map. Its request size is 100, matching the API limit. A complete page permits a complete mapping statement; a larger total is labelled incomplete without unbounded pagination. Manual map refresh reuses the same query action; there is no polling.
- Resource API status, non-null health/fuel and version are shown on the selected equipment. Status colors have accessible text equivalents. The response has no source-provenance field; the fetched snapshot is explicitly not live telemetry, and a failed refresh retains the prior snapshot with a stale-data notice.
- The schematic map layout is unchanged. Backend `position` remains separate and is omitted because the generic JSON schema has no documented coordinate system; seed position data is synthetic. The drawer shows schematic layout coordinates as non-GPS.
- Verification: focused M3.8 tests passed (44/44); full frontend suite passed (212/212 across 21 files); `npx tsc -b`, `npm run build`, and `git diff --check` passed. One initial full-suite run hit a timing-sensitive cancellation assertion in the existing Yard pages tests; the immediate rerun passed. Chrome headless rendered the map with a test snapshot at 320, 375, 430, 768, 1024, 1440 and 1920 pixel window widths. This was a visual smoke check, not scripted overflow or interaction verification.

## Production administrator bootstrap (prepared, not executed)

- `app.create_admin` accepts `PORTSYNC_ADMIN_PASSWORD` for non-interactive use while retaining its hidden interactive prompts when the variable is absent. Password hashing, the active ADMIN role, the `ADMIN_BOOTSTRAPPED` event, the transaction, and unique-email protection remain in place.
- Added a manual GitHub Actions bootstrap workflow with explicit confirmation, production database URL/hostname validation, and an environment-only admin password secret. It does not run migrations or seed records; the workflow has not been executed and no production administrator was created.
- Focused backend bootstrap and workflow-safeguard tests passed (21 tests); workflow YAML validation and `git diff --check` passed.

## Milestone 3 — M3.9.1 telemetry ingestion foundation

- Added strict validation for the five-segment MQTT topic and existing telemetry JSON contract, including device-specific metric combinations, values/units, RFC3339 timezone timestamps, resource existence/type, future timestamps, and synthetic source rejection in production/live modes.
- Persisted valid messages to the existing PostgreSQL partitioned telemetry table. Transaction-scoped advisory deduplication guards device/sequence pairs despite the existing partitioned composite key; late readings remain history and cannot overwrite a newer fuel snapshot.
- Added a separately runnable Paho MQTT worker with QoS 1 telemetry subscriptions, configured credentials/TLS, per-message PostgreSQL transactions, reconnect handling, and safe outcome logs.
- Added a seeded synthetic publisher for C1–C4 and T01–T16 with one-shot mode. Synthetic values are illustrative, not calibrated; location is omitted because facility coordinates are not defined. The publisher refuses production/live mode.
- Added focused ingest, database, worker-subscription, and seeded-publisher tests. The available no-database telemetry tests passed (43); four PostgreSQL integration tests could not run because the configured local PostgreSQL service rejected authentication. Twenty-one existing non-database regression tests passed, and Python compilation succeeded. The complete backend suite awaits a working local PostgreSQL test target. No schema migration or frontend changes are included.
- Device identity-to-resource authorization remains dependent on MQTT credentials/topic ACLs; the current schema has no device registry or binding table. Alerting, telemetry-derived crane health, WebSocket fan-out, and assignment blocking remain out of scope.

### M3.9.1.1 reliable MQTT acknowledgements

- Enabled Paho manual acknowledgements and a persistent MQTT 3.1.1 session. Valid/duplicate messages are acknowledged after transaction commit; permanently rejected messages are logged then acknowledged. Database operation, commit, or ACK failures leave delivery unacknowledged and reconnect the worker for broker redelivery.
- Documented the broker persistence/session requirements. Unit tests verify acknowledgement ordering, rollback/no-ACK cases, and loop restart; no broker-level redelivery test was run.
- Verification: telemetry worker tests 9 passed; no-database ingestion/publisher tests 41 passed (4 PostgreSQL tests deselected); Python compilation and `git diff --check` passed.

### M3.10.1 backend real-time event foundation

- Added a versioned `resource.updated` event schema and transient Redis channel `portsync:resource-state:v1`; the MQTT worker publishes only a changed, accepted latest fuel snapshot, and ADMIN resource updates publish changed state fields after the PostgreSQL transaction commits. Redis notification errors do not roll back stored telemetry or prevent acknowledgement.
- Added authenticated `/api/ws/resource-state` subscriptions using the existing access token in the first WebSocket frame, shared token validation and the current resource-read policy for active defined roles. Redis subscriptions are per client, confirmed before readiness, cleaned up on disconnect and retried with bounded backoff after Redis failures.
- Verification: focused real-time tests 8 passed, telemetry worker tests 17 passed, PostgreSQL telemetry integration/validation tests 43 passed, and resource API tests 2 passed; the full backend suite passed (118 tests). Python compilation and `git diff --check` passed. Redis clients were mocked, so production Redis behavior and multi-process fan-out are not claimed. The event stream is transient, and PostgreSQL remains authoritative.

### M3.10.2 frontend live digital twin integration

- The Operations Center now shares its existing resource query with a single authenticated WebSocket integration. The frontend builds `ws:`/`wss:` from `API_BASE_URL`, sends the existing session token only in the first WebSocket frame, validates the versioned event, and merges partial fields only into an exactly mapped crane/truck resource.
- Duplicate event IDs, lower versions, stale equal-version timestamps, unsupported versions, malformed payloads, and unmapped/type-mismatched resources are ignored. Reconnect and manual refresh use the existing REST resource query as the synchronization source; events are buffered while resynchronizing. The detail drawer reads the same merged map state.
- Added Connecting/Live/Reconnecting/Disconnected stream status and accessible source language; connection loss or failed REST resynchronization is never labelled Live. No frontend polling or new state-management dependency was added.
- Verification: focused digital twin/WebSocket tests 51 passed; full frontend suite at the M3.10.2 implementation point had 223 passing tests across 22 files; `npx tsc -b`, `npm run build`, and `git diff --check` passed. M3.10.3 adds actual local Compose and browser verification below.

### M3.10.3 end-to-end real-time reliability

- Verified the local Docker Compose path using the actual Mosquitto broker, PostgreSQL database, Redis Pub/Sub, FastAPI WebSocket, Vite `/api` WebSocket proxy, and Chrome-rendered Operations Center. The temporary worker subscribed to all six required QoS 1 filters; test telemetry was tagged synthetic and its database rows were removed after verification.
- Two independent WebSocket clients received the same resource-state event; closing one did not affect the other. Missing authentication and an expired signed session were rejected. The first-frame authentication handshake succeeded through Vite, REST returned the committed resource snapshot, and MQTT updates appeared in the selected equipment drawer.
- Real Redis and API container stop/restart checks verified both recovery paths. Redis interruption exposed two frontend reliability defects: the live label remained during an unavailable Redis subscription, and the frontend did not restore its socket-ready flag on a repeated `connection.ready`. Added a versioned `connection.reconnecting` control frame and fixed the frontend resync transition. The UI showed Reconnecting, REST resynchronized committed state, and the UI returned to Live. Stopping the API also closed the WebSocket; after restart the existing session reconnected and REST restored the selected resource. A late fuel reading remained historical and did not overwrite the newer snapshot.
- Also made WebSocket send/close races during client disconnect safe to prevent ASGI tracebacks. Redis publication timeout did not undo PostgreSQL commits. All local test users, telemetry rows and resource snapshot changes were cleaned up; the original T16 fuel value was restored.
- Verification: backend real-time tests 10 passed; telemetry ingestion/worker tests 60 passed; full backend suite 120 passed after supplying the workflow test fixture at the expected repository-root path inside the temporary Compose test container (the first run had 119 pass and 1 fixture-path failure because the image omits `.github`). Full frontend suite 225 passed across 22 files; `npx tsc -b`, `npm run build`, Python compilation and `git diff --check` passed.
- Browser console contained the expected development StrictMode warning for its initial aborted WebSocket attempt and a 401 generated when the temporary test account was removed; no event-stream or application errors remained. Backend logs showed expected Redis-unavailable retry warnings during the deliberate outage and no ASGI exception after the disconnect-race fix. Production Render/Vercel, multiple API processes and Redis Pub/Sub durability remain unverified/out of scope.

### M3.11.1 operational validation foundation

- Added authenticated, read-only `POST /api/operations/validate` with a bounded request and structured `VALID` / `INVALID` / `INDETERMINATE` results. It validates resource status and references, visit/container/job references, active and proposed reservation overlaps, yard occupancy/capacity, and the existing RAIL dispatch bay type rule.
- Reused the existing dispatch bay and yard-capacity predicates. Validation does not write records, reservations, occupancy counters or events. Active authenticated users follow the existing operational read policy; no role matrix change was introduced.
- Undefined job dependencies/sequencing, compatibility semantics, yard-slot compatibility, full visit timing, dispatch occupancy, and telemetry freshness remain explicitly unassessed pending decisions. Validation results are preflight findings only and are not approval.
- Verification: focused validation plus operational CRUD/resource and real-time regressions passed (39 tests); the complete backend suite passed (130 tests) against the local PostgreSQL-backed Compose test environment. Python compilation and `git diff --check` passed. Pytest emitted one existing Starlette/AnyIO deprecation warning. The test container omits `.github`; the existing workflow fixture was copied into its expected container path for the full-suite run and removed afterward.

### M3.11.2 EDF scheduling foundation

- Added a deterministic EDF ordering preview at `POST /api/operations/scheduling/edf`. It calls the shared operational validator, excludes invalid jobs and indeterminate jobs with blocking unresolved rules, and returns ordered/excluded reasons, validation findings, algorithm version, deadline/tie-break data and explicit `execution_feasibility=NOT_EVALUATED`.
- Only requested `PENDING` jobs with `ready_at` set are ordered. This is an explicit narrow endpoint assumption; the complete eligibility contract and source 32-job window remain unresolved. Ties use ascending stable job ID because the Job model has no creation timestamp or priority field. Job dependency absence is non-blocking only for a priority ordering and remains blocking for any executable plan.
- No job status, plan, dispatch, reservation or resource assignment is changed or persisted. Missing deadlines are defensively excluded by the pure ordering helper, although the current database schema requires `deadline_at`.
- Verification: focused EDF, operational validation, operational/resource CRUD and realtime regression tests passed (49 tests); the complete backend suite passed (140 tests) against local Compose PostgreSQL. Python compilation and `git diff --check` passed. One existing Starlette/AnyIO deprecation warning was emitted. As with M3.11.1, the test container omits `.github`; the existing workflow fixture was copied temporarily to its expected container path for the full-suite run and removed afterward.

### M3.11.3 scheduling explanations and feasibility hardening

- Added per-job inclusion/exclusion explanations from persisted eligibility and shared validation results, including deadline rank and tie explanation. The result separately classifies generated priority ordering, validation pass/failure/completeness, and execution feasibility; execution remains explicitly `NOT_EVALUATED`.
- Added structured unresolved constraints for dependencies, processing durations, resource compatibility, reservation windows, equipment freshness/health thresholds, and the source 32-job window versus endpoint's 100-ID bound.
- Scheduling reads now run in a dedicated read-only PostgreSQL `REPEATABLE READ` transaction and report its timestamp. Concurrent writes after snapshot start are consistently invisible to this response; approval-time validation remains required.
- Verification: focused EDF, operational validation, operational/resource CRUD and realtime regression tests passed (51 tests); the complete backend suite passed (142 tests) against local Compose PostgreSQL. Python compilation and `git diff --check` passed. One existing Starlette/AnyIO deprecation warning was emitted. The test container omits `.github`; the existing workflow fixture was copied temporarily to its expected container path for the full-suite run and removed afterward. A PostgreSQL concurrency test verified that a committed job status change after the EDF snapshot starts does not alter the ordering response, while the newer state is visible to a separate connection.

### M4.1 CP-SAT optimization architecture and data contract

- Documented a proposed solver boundary: PostgreSQL repeatable-read snapshot adapter and shared validation outside the pure CP-SAT service; solver receives plain input and cannot mutate operational state. Any future candidate is revalidated against the captured snapshot and remains a proposal requiring current-state approval checks.
- Added a design-only versioned request/response schema covering job/resource/reservation and related operational snapshots, explicit caller horizon, the source-documented primary unassigned-job objective, solver status/metadata, validation findings, ordering/assignments, exclusions and unresolved constraints. It is not consumed by an endpoint or solver.
- Confirmed current data supports IDs, lifecycle/deadline/release/readiness, resource status/version and nullable health/fuel, yard capacity/occupancy, active reservation intervals and existing references. It does not support a safe executable resource-time assignment model because durations, compatibility semantics, dependencies, calendars and several operational freshness rules remain unresolved.
- Recommended evaluating a separate exact pin to stable `ortools==9.15.6755`; PyPI metadata lists Python >=3.9 and CPython 3.12, compatible with the repository's Python 3.12.8 runtime. No package was installed or dependency changed. Native wheel/container compatibility and performance still need verification during implementation.
- Solver implementation, route, resource assignment and dependency changes remained out of scope for M4.1. M4.2 subsequently assessed the listed product/operations decisions; M4.3 adds the data foundation, while those unresolved decisions still block solver implementation.

### M4.2 full resource scheduling requirements and data readiness

- Inspected ORM models, validation/EDF services, seed script, test fixtures and operating documents. The development seed creates synthetic resources, vessels/visits, containers and yard slots; it creates no jobs, dispatches, reservations, compatibility rows, durations or calendars. Test-created rows are not operational seed data.
- Defined a proposed optional-interval CP-SAT abstraction: choose at most one compatible resource per job, explicit unassigned indicator, integer start/end, fixed ACTIVE reservation intervals, per-resource no-overlap, horizon bounds, approved duration and release/readiness constraints. This is a mathematical proposal only; product must confirm if each move actually needs synchronized crane/truck resources.
- Recorded data gaps and smallest proposed extensions for job/resource capabilities, calibrated duration profiles, resource calendars where needed, and dependencies only if operations confirms they exist. Existing compatibility JSON is not enough to establish job/resource fit.
- Added a decision register covering eligibility/readiness, current plans/active work, durations, compatibility, calendar/dependencies, telemetry gates, horizon/ticks/no-fit behavior, deadline semantics/objective and deterministic timeout configuration. These decisions still block CP-SAT solver coding.
- No ORM, API, migration, dependency, seed or frontend changes. Verification: focused EDF/operational validation tests 22 passed; full backend suite 141 passed with one unrelated existing workflow-file test failing because the test container omits `.github/workflows/production-admin-bootstrap.yml`; rerun excluding only that workflow fixture test passed (141). Python compilation, optimization JSON syntax/structure check, and `git diff --check` passed. The environment failure is not a solver failure; no solver was implemented or evaluated.

### M4.3 scheduling data foundation and operational rules

- Added normalized capability catalog, resource-capability effective links, job role/capability requirements, immutable versioned duration profiles with draft/approved/revoked lifecycle, and explicit resource availability/maintenance windows. Added Alembic revision `0003_scheduling_data`; no existing operational rows are backfilled.
- Added authenticated management/read APIs with ADMIN or PORT_OPERATOR writes, append-only events, job `If-Match`/version checks on requirement changes, approved-only duration-profile reads, and rejection of synthetic profile approval. Multiple role rows can be represented; the current eligibility policy excludes multi-role jobs rather than partially considering them.
- Added a repeatable-read eligibility preflight for PENDING + `ready_at` jobs, approved requirement/profile, clearance/container/visit checks, resource capability/status/calendar fit, and reservation conflicts. It is not a joint schedule and creates no assignment or reservation. Clearance, status, proposed-reservation and future availability semantics that lack approved rules remain INDETERMINATE or explicitly documented as open.
- No OR-Tools, CP-SAT, frontend changes, synthetic operational durations or production records added. See `docs/modules/scheduling-data.md` and the M4 decision register for unresolved policy.

### M4.4.1 CP-SAT solver integration and initial scheduling model

- Added exact backend dependency `ortools==9.15.6755`. The existing backend dependency manifest is `backend/pyproject.toml`; no separate lock file exists. Python 3.12.8/Linux wheel compatibility and the backend Docker image build were verified.
- Added pure CP-SAT scheduling logic over normalized dataclasses, separate from API and database access. A read-only snapshot adapter runs the M4.3 eligibility service first, admits only eligible single-role jobs, and supplies approved duration profiles, capability/window intervals and active reservations.
- The model uses assignment/unassigned Booleans, optional intervals, per-resource `NoOverlap`, UTC whole-second ticks and fixed active reservations. M4.4 initially represented opt-in tardiness with a bounded coefficient; M4.5.1 replaces that with sequential objective stages and an explicit primary-optimum constraint.
- Results include assignments, explicit unassigned and excluded reasons, objective metrics, solver status/runtime/configuration, snapshot time and `execution_feasibility: NOT_EVALUATED`. No schedule is persisted and no reservations or dispatches are created.
- Remaining limitations at M4.4.1 completion: there is no repository policy registry to verify a soft-deadline approval reference; production capability/duration/calendar data is absent; canonical eligibility and the 32-job planning-window decision remain open; common validator/approval-time checks were outside that initial solver milestone.

### M4.4.2 CP-SAT solution validation and model hardening

- Added a pure independent proposal validator that checks assignment coverage, single-role capability eligibility, profile/version and duration, release/readiness, UTC tick/horizon/window bounds, resource overlap, active reservations, objective metrics and solver-bound consistency. Invalid proposals are marked `MODEL_UNSUPPORTED`; no variables are extracted for solver statuses without a valid incumbent.
- Added coverage for all five solver statuses, empty/no-resource/unassignable/infeasible inputs, model-construction errors, whole-second rounding, half-open adjacency, DST/UTC normalization, opt-in tardiness, unverified caller policy references, deterministic repeated runs and objective/runtime/bound reporting.
- Documented sub-second precision behavior and clarified that time-limited repeatability is verified only for identical inputs in this environment, not across machines or builds. No policy registry, API, operational writes or multi-resource solver was added.

### M4.5.1 multi-objective CP-SAT scheduling

- Added normalized `ObjectiveConfiguration` and sequential lexicographic stages: minimize eligible unassigned jobs first; run total tardiness only when an explicit policy reference is supplied and the primary stage is OPTIMAL.
- Each stage reports status, incumbent, best bound and elapsed time under one shared solve-time budget. A non-optimal higher-priority stage prevents lower-priority optimization; result metadata reports whether the requested lexicographic hierarchy was fully optimized.
- Resource idle-time minimization is explicitly requestable but skipped because operating-calendar and idle-time semantics are not defined. Its value is never fabricated. Policy approval references remain unverified caller metadata.
- Extended independent result validation and the design schema for objective configuration, stage values/bounds, skip reasons and lexicographic status. No resource switching, API, operational writes, frontend changes or multi-resource solver were added.
- Verification: focused CP-SAT, M4.3 scheduling-data and EDF regressions passed (59 tests); the complete backend suite passed (189 tests) with one existing Starlette/AnyIO deprecation warning. Python compilation, backend Docker build, optimization JSON parse and `git diff --check` passed.

### M4.5.2 CP-SAT determinism, performance controls, and benchmarking

- Added explicit seed/worker settings (default seed zero, one worker) and applied them to every stage. Validated runtime/job/worker/seed limits and model-size ceilings; all stages continue sharing one overall solver-entry time budget.
- Added per-stage remaining-budget reporting and separate elapsed measurements for model construction, CP-SAT model validation/calls, independent proposal validation and snapshot preparation when the read-only adapter supplies it. The result schema records effective settings and input provenance.
- Added deterministic synthetic benchmark generation and CLI output for small/medium/larger workloads varying jobs, resources, availability windows and reservation density. Synthetic draft durations are accepted only for explicitly marked benchmark input and remain rejected for operational snapshots.
- Verification benchmark (Python 3.12.8, OR-Tools 9.15.6755, Linux x86_64, one worker, seed zero, two-second overall budget): 10-job case OPTIMAL / 4.8 ms / 0 unassigned; 30-job case OPTIMAL / 201.8 ms / 0 unassigned; 60-job case FEASIBLE / 1,983.2 ms / 59 unassigned / bound 0. These are single-run synthetic measurements, not production performance or operational feasibility claims; timings and bounded-run incumbents may vary by machine/build.

### M4.6.1 Optimization API contract and integration design

- Added a separate public API contract design at `contracts/optimization-api.schema.json`; it accepts selected persisted job IDs, a horizon, and bounded solver/objective settings only. Client-authored job/resource/duration/reservation state and the internal snapshot contract are excluded.
- Proposed `POST /api/operations/scheduling/optimization` in the existing `/api` namespace with `schema_version: 1.0`, exact `PORT_OPERATOR` authorization through existing dependencies, and explicit `401`/`403` behavior. The allowlist remains subject to product confirmation because role policy is documented as assumed.
- Documented the read-only PostgreSQL `REPEATABLE READ` snapshot/eligibility/adapter flow, explicit transaction closure before solver execution, pure CP-SAT boundary, independent result validation, status/error mapping, and synchronous request limitations.
- No endpoint, Pydantic API model, database or solver behavior was implemented. Open decisions include role approval, the planning window's 32-vs-100 discrepancy, a maximum horizon, API-specific runtime and concurrency limits, request/proxy timeout alignment, and treatment of caller-provided soft-deadline policy references.

### M4.6.2 Read-only CP-SAT Optimization API Integration

- Implemented `POST /api/operations/scheduling/optimization` with schema version 1.0, existing bearer authentication, exact `PORT_OPERATOR` authorization, and the shared error envelope. Requests select persisted job IDs and provide only bounded horizon, solver and supported objective configuration; client operational snapshots and soft-deadline policy references are rejected.
- The API loads eligibility and normalized solver input through one read-only PostgreSQL `REPEATABLE READ` transaction using the same session, records the transaction timestamp/provenance, then closes the session and connection before invoking CP-SAT. Solver semantics, shared sequential-stage budget, statuses and independent proposal validation remain intact. Invalid solver output maps to 500; no assignments, reservations, dispatches, jobs or resource state are written.
- Enforced API limits: 32 selected jobs, seven-day horizon, 2-second default/5-second maximum solver budget, signed 32-bit nonnegative seed, and 1–8 workers (default one), plus existing model-size ceilings. A process-local non-blocking admission lock permits one request at a time per API process and returns 429 with `Retry-After: 1`; it is not global across replicas. No repository-configured proxy/request timeout was found. Synchronous execution occupies a framework worker and is not durable or cancellable through a task API.
- Soft-deadline optimization remains available only to trusted internal solver callers; the HTTP API disables it until an authoritative approval mechanism exists. Idle-time optimization remains reported as skipped because approved operating calendars/semantics are absent. Every result reports `execution_feasibility: NOT_EVALUATED`.
- Verification: focused endpoint, CP-SAT, and scheduling-data tests passed (82); full backend suite passed (228) with one existing Starlette/AnyIO deprecation warning. Python compilation, Draft 2020-12 schema validation and representative Pydantic request/no-eligible response conformance passed. Backend Docker image build passed. `git diff --check` passed.

### M4.6.3 Optimization API Integration Hardening

- Added PostgreSQL integration coverage on a fresh disposable database for repeatable-read snapshot consistency under a concurrent committed `ready_at` change, transaction identity across eligibility/extraction, solver invocation after connection closure, read-only write rejection, and connection cleanup after success, database exceptions and cancellation.
- Exercised real endpoint admission: one request held inside CP-SAT while a second received `429 OPTIMIZATION_BUSY`, `Retry-After: 1`, and the standard error envelope. Verified slot release after success, PostgreSQL snapshot failure, solver exception and cancellation. Two independent processes each acquired their own module lock, confirming admission is process-local and not global.
- Added `request_elapsed_ms` separately from CP-SAT service and search durations. It covers the route handler after auth/request validation through response-model creation, not serialization/network time. A bounded solver budget does not bound total HTTP response time; a client disconnect cannot promptly interrupt synchronous CP-SAT, so the worker and lock remain occupied until it returns.
- Real PostgreSQL endpoint checks confirmed no-eligible short-circuit, `FEASIBLE` incumbent and `UNKNOWN` without an incumbent are preserved; invalid proposal output maps to 500. A real PostgreSQL query failure and a refused connection to a deliberately unavailable local port both map to the documented 503 response without leaking connection details. Existing malformed/oversized request, authorization, soft-policy rejection, and snapshot-data rejection checks remain in the suite.
- Verification on Python 3.12.8/Linux with an isolated migrated PostgreSQL database: focused optimization API tests 36 passed; full backend suite 241 passed with one existing Starlette/AnyIO deprecation warning. All JSON contracts parsed, Draft 2020-12 schema and representative request/response validation passed, generated OpenAPI route/body/response/bearer-security check passed, Python compilation passed, backend Docker build passed, and `git diff --check` passed. The temporary database was dropped after testing.

### M4.7.1 Frontend Optimization Integration Design

- Added `docs/modules/optimization-ui.md` describing an operator workflow based on the existing paginated job API, server-side eligibility preview, and read-only optimization proposal endpoint. The design includes API-to-UI mapping for request/response fields, solver states, errors, loading/empty states, accessibility, and responsive behavior.
- Recorded the exact `PORT_OPERATOR` UI-gating blocker: frontend `AuthContext` has no user/role value and the backend has no current-user endpoint; the browser must not infer role by decoding the token or call the solver endpoint as a role probe. Also documented the lack of explicit timeout reason, same-snapshot job summaries, idempotency/request identifier, and end-to-end browser latency in the current contract.
- Design-only verification: API fields checked against `backend/app/schemas/optimization_api.py` and `contracts/optimization-api.schema.json`; job and eligibility sources checked against frontend services/types and existing backend routes. JSON schemas parsed and `git diff --check` passed. No frontend/backend implementation or API behavior changed.


### M4.7.2 Authoritative current-user identity and frontend auth integration

- Added authenticated `GET /api/auth/me`, reusing the existing bearer-token dependency and active database user. The endpoint returns only stable user `id`, display `name`, and the database-verified `role`; it does not accept client-supplied identity or expose sensitive account/token fields.
- Frontend auth restoration and post-login verification now use `/api/auth/me`. `AuthContext` exposes explicit `checking`, `authenticated`, `unauthenticated`, and `unavailable` states plus `hasRole`, which grants only an exact role from a successfully verified identity. It does not decode JWT claims. Shared `401` handling and local logout clear identity; non-401 verification failures grant no permissions and support explicit retry.
- Added backend and frontend tests for identity contract/security, authentication failures, role checks, unavailable states, logout/401 clearing, and StrictMode request deduplication. The optimization workspace and navigation remain unimplemented.

### M4.7.3 PortSync frontend optimization workspace

- Added `/optimization` as a role-restricted route inside the existing shell. Navigation and route access require the exact backend-verified `PORT_OPERATOR` role; unresolved identity stays behind the existing auth gate, and other authenticated roles receive access denied.
- Added typed frontend eligibility and optimization contracts/services. The workspace pages through real job API records, submits candidate IDs and horizon to server-side eligibility, permits proposal selection only from returned `ELIGIBLE` items, and enforces the 32-job request ceiling.
- Added bounded horizon/solver configuration, with two-second default, five-second maximum, seed 0, one worker, fixed primary objective, and no soft-deadline option. Proposal POST is explicit, not automatically retried, and disabled while in flight.
- Added read-only result presentation for solver statuses, assignments, unassigned/excluded reasons, objective metrics/bounds/stages, snapshot provenance, timing, validation findings, and unresolved constraints. The proposal-only banner and `execution_feasibility: NOT_EVALUATED` are persistent in proposal details. No approval, assignment, reservation, dispatch, or execution actions were added.
- Known UI limitations follow the existing API contract: timeout reason, same-snapshot job summaries, request idempotency, and end-to-end browser duration are absent. Local datetime controls convert to UTC but do not offer explicit disambiguation for DST-ambiguous local times.

### M4.8.1 Registration and account management design

- Audited the current user model/migration, Argon2 hashing, signed bearer-token validation, login, `/api/auth/me`, exact role dependencies, ADMIN user routes, administrator bootstrap, Event writes, frontend AuthContext/login, and environment examples.
- Added design-only account lifecycle documentation for public registration, administrator approval/rejection/deactivation, the PENDING/ACTIVE/REJECTED/DISABLED status model, migration/backfill and compatibility concerns, generic responses, audit events, API proposals, frontend flow, and implementation sequence.
- Confirmed no public registration or email delivery integration exists. Current user creation remains ADMIN-only and creates active users with assigned roles; the existing bootstrap remains the controlled first-admin path.
- No runtime code, database, users, secrets, or deployment settings were changed. No schema/OpenAPI contract was published as implemented. Verification: inspected current source/contracts, validated all five existing contract JSON files with Python 3, and ran `git diff --check`.
- Open decisions before implementation: normalized-email duplicate/collision handling; email validation policy/dependency; password strength/maximum size; role grant including ADMIN; self/last-admin and reactivation rules; registration/login throttling; established WebSocket revocation; production signing-secret enforcement, and database enforcement that security audit events are append-only.

### M4.8.2 Secure User Registration and Account Approval

- Added migration `0004_user_account_lifecycle`: existing active accounts remain ACTIVE with roles; inactive accounts backfill to DISABLED; pending registrations may have no role. Constraints keep the legacy `active` field aligned with lifecycle status, enforce allowed roles/statuses, and enforce case/whitespace-normalized email uniqueness. Migration preflight aborts on normalized-email collisions without rewriting accounts.
- Added public `POST /api/auth/register`, which validates normalized email and password confirmation, hashes with existing Argon2, creates only PENDING accounts, returns a generic pending response, and issues no token. Redis-backed configurable rate limits protect login and registration and fail closed if Redis is unavailable.
- Extended ADMIN-only user management with pending filtering and explicit approval/role assignment, rejection, deactivation, and reactivation. Audit events share the account transaction; transition checks prevent self-approval/rejection and removal or demotion of the last active administrator. Existing admin creation/bootstrap remains available.
- Login, bearer validation, `/api/auth/me`, and periodic WebSocket revalidation require ACTIVE accounts. Existing token format and active accounts remain compatible. Production-mode settings reject known local signing secrets and values shorter than 32 characters.
- Verification on a fresh disposable local PostgreSQL database: migration upgrade passed; focused account/auth/bootstrap/WebSocket tests **32 passed**; full backend suite **259 passed**. Redis rate-limit behavior uses mocks. Python compilation, OpenAPI checks, Docker build and diff checks are tracked for final verification; no production services were accessed.
- Frontend registration, pending approval messaging, and administrator user-management pages are not implemented here. No email verification or delivery infrastructure exists; established WebSocket revocation is periodic (up to 30 seconds), and database-level audit immutability and deployment secret provisioning remain operational limitations.

### M4.8.3 PortSync registration and account management frontend

- Added public `/register` using the existing registration endpoint and exact payload. It validates fields, displays safe server validation errors, shows pending approval after the generic 202 response, links back to sign in, and never creates a session.
- Updated login guidance while preserving the backend's non-enumerating 401 response and existing `/api/auth/me` identity verification. Pending, rejected, and disabled accounts are not identified individually.
- Added `/accounts`, gated by the exact verified `ADMIN` role in navigation and route content. It filters account records by backend status and supports approval with an explicitly selected existing role, rejection, disablement, and reactivation using existing APIs, with confirmation, duplicate-submission protection, API errors, and list refresh.
- Added frontend service, registration, role-gating, lifecycle-action, and API-failure tests. The existing `PORT_OPERATOR` optimization role gating is unchanged. No backend contract changed.
- Verification: focused frontend tests passed (58); final complete frontend suite passed (**279 tests in 28 files**), `npx tsc -b` passed, production build passed, and `git diff --check` passed. No Playwright runner/configuration is declared, and the browser MCP connection to Chrome at `127.0.0.1:9222` was refused, so browser E2E was not completed.

### M4.8.4 Registration-to-login end-to-end verification

- Started a separate isolated headless Chrome profile because no process was listening on the browser MCP's expected `127.0.0.1:9222` debug port. Used the current frontend source on Vite port 15174 and current backend source on port 18001, with the existing local Compose PostgreSQL and Redis services. Existing Compose containers and volumes were left running and intact.
- Applied checked-in migrations 0003 and 0004 to the existing local development database (previous revision 0002) without resetting volumes. A preflight found two existing active ADMIN accounts and no normalized-email collisions. A disposable first administrator was created using the existing bootstrap command; its `ADMIN_BOOTSTRAPPED` event and subsequent account transitions were verified.
- Browser-verified registration to persisted PENDING/active=false/role=NULL; the registration completion screen did not sign the user in, and unauthenticated `/api/auth/me` returned 401. Duplicate registration returned the same generic pending response and left one account row. The administrator-only page approved the user as `PORT_OPERATOR`; `/api/auth/me` returned the backend-verified identity and role, with Optimization visible and Account management absent. The non-admin `/accounts` route showed access denied.
- Browser-verified a second account was rejected and could not log in; the approved operator was disabled and could not log in, then reactivated with its role intact and could log in again. The account-management UI performed approval, rejection, disablement, and reactivation with its confirmation dialogs. Exact-role injection and last-active-ADMIN safeguards are covered by backend tests; the latter was run against an isolated database so existing local administrators could not affect the test.
- Exercised actual Redis-backed registration and login limits through same-origin frontend requests: registration requests returned 202 three times and 429 on the fourth with `Retry-After: 3600`; login returned 401 ten times and 429 on the eleventh. PostgreSQL `SELECT 1`, Redis `PING`, and backend liveness/readiness returned healthy results. Production signing-secret validation passed in the backend tests; no production secret or service was accessed.
- Browser network entries contained only same-origin API paths without query credentials. Registration produced no bearer session; identity checks used the existing bearer flow. Expected 401/422/429 responses appeared as browser console network errors; the only unrelated browser resource error was a missing `/favicon.ico` (404). Form snapshots generated during the test were scrubbed of disposable test passwords. Screenshot/snapshot artifacts remain under `.playwright-mcp/`.
- Verification: focused backend account/auth/rate-limit/bootstrap tests passed (**21 passed**) on an isolated migrated PostgreSQL database; the full backend suite passed (**259 passed**); frontend suite passed (**279 tests in 28 files**); `npx tsc -b` and production frontend build passed. The first focused run against the existing local database failed only because the last-admin test assumed no pre-existing admins; rerunning against a fresh temporary PostgreSQL database passed. The temporary database and four disposable accounts plus their account-lifecycle audit data were removed after verification; existing users and operational records were preserved. Test-specific Redis email counters were removed, while shared IP counters were allowed to expire naturally.
- Remaining limitations: no email delivery/verification exists; this local run does not validate production secret provisioning, deployment rate-limit configuration, or production browser behavior. The current bootstrap workflow was verified only in the local Compose-backed environment. Existing unrelated Vite/API console traffic and the favicon 404 were not changed.

### M4.9.1 Backend health diagnosis and integration repair

- Diagnosed the reported sticky `Backend API: Degraded` state. Frontend response parsing and `/api` proxy routing were correct; the readiness hook issued only one request on mount and had no refresh path, so a transient dependency 503 could remain displayed after recovery.
- Added sequential readiness refresh after each completed request (30-second interval) and a five-second request timeout. The effect aborts an in-flight check and clears its scheduled timer on unmount. Real unhealthy dependency responses remain Degraded; transport failures remain Unreachable; unrecognized payloads remain Unknown.
- Verified local Compose PostgreSQL, Redis, and Mosquitto health. During a temporary Redis stop, liveness remained HTTP 200 and readiness returned HTTP 503 with Redis `unavailable` while PostgreSQL and MQTT stayed `ok`; the frontend `/api` proxy returned the same response. Starting the same Redis container restored HTTP 200 readiness with all services `ok`. No volumes were reset.
- Added a frontend regression test proving the rendered shell transitions from Degraded to Ready after a subsequent successful check. Full frontend suite passed **280 tests in 28 files** on rerun; one unrelated dispatch cancellation test failed in the first full run but passed in its focused rerun and the full-suite rerun. Backend suite passed **259 tests** on an isolated PostgreSQL database. TypeScript, frontend production build, backend and frontend Docker builds, and `git diff --check` passed.
- Current direct and proxied readiness checks are healthy. An authenticated visual browser session was unavailable, so the status transition was verified through the rendered React/Vitest integration test and actual direct/proxied HTTP failure-and-recovery responses rather than an authenticated browser session. Existing registration/account/optimization behavior was covered by the backend and frontend regression suites.

### M4.9.2 Local Compose deployment and application verification

- Rebuilt and applied the current backend and frontend images, recreating only those two application containers. PostgreSQL, Redis, and Mosquitto containers and existing data were preserved. The final running backend image is `sha256:b5213cf1bedeaaa15d4be3e30e79c62164fada55a67094e31c8cb8962f82e8cc`; frontend is `sha256:be697ae958ca687e48849609b662909d8b10fb1a2a40416b439381c2ed66e102`.
- A live dashboard check found operational lists reporting `total=1` for tables containing multiple rows and zero-job data. Fixed the shared operational paginator to use the ORM query count, retaining source and filters, and added a multi-page, filtered, empty-result API regression test.
- Verified the local account journey in the browser: registration reached the pending-approval screen and a fresh isolated browser context received `401 UNAUTHENTICATED` from `/api/auth/me`; an administrator approved a disposable account as `PORT_OPERATOR`; its verified role exposed Optimization but not Account management, and direct account-route access showed Access denied. A second registration was rejected; the account-management UI disabled and reactivated the operator, denying login while disabled and allowing it after reactivation. A non-admin account was also rejected at login. Account changes appeared after refreshed list reads.
- Verified the current real data in the UI: Vessels 3, Visits 3, Containers 4, Yard slots 4, Jobs 0, Dispatches 0. No operational job or dispatch was created. Because there are no jobs, the UI correctly has no job candidate to submit; therefore a real CP-SAT proposal/result could not be exercised in this environment. Existing solver/API tests remain the evidence for proposal behavior.
- During an actual Redis stop, backend liveness remained HTTP 200, readiness returned HTTP 503 (`postgresql=ok`, `redis=unavailable`, `mqtt=ok`), and the browser header transitioned to Degraded. After starting the same Redis container, the header returned to Ready through its polling cycle; readiness and all service health checks recovered. No dependency was left stopped.
- Final local health: backend liveness 200; direct and frontend-proxied readiness 200 with PostgreSQL, Redis, and MQTT `ok`; frontend 200; PostgreSQL, Redis, Mosquitto healthy and backend healthy. The Postgres migration head is `0004_user_account_lifecycle`.
- Verification: focused pagination regression **1 passed**; full backend suite **260 passed** with one existing Starlette/AnyIO deprecation warning; full frontend suite **280 passed in 28 files**; TypeScript build/typecheck passed; Vite production build passed; backend and frontend Docker builds passed. The first backend suite run lacked the repository `.github` fixture in the container and had 259 passes plus that fixture error; rerunning with `.github` mounted read-only passed. Python compilation and `git diff --check` passed.
- Cleanup removed three disposable registered-user rows. Their append-only audit events were preserved. The temporary bootstrap administrator was disabled through the account-management flow; it remains as a disabled row because its audit events reference it. Two other active administrators remain. Existing operational rows were preserved (resources 27, vessels 3, visits 3, containers 4, yard slots 4, jobs 0, dispatches 0). The temporary browser credential file is removed after artifact scrubbing. No deployment or commits were made.
- Limitations: no real optimization input exists; representative operational write workflows were not attempted because job/dispatch cancellation and other operational mutations would alter the local record set. Account lifecycle writes were exercised. A missing `/favicon.ico` still appears as an unrelated browser 404; expected unauthenticated and disabled-login 401s appear in console network errors.

### M4.9.3 Redis authentication rate-limiter reliability

- Review confirmed the limiter used a new unbounded connection pool per request and logged only the Redis exception class. The fixed-window Lua script set expiry only when `INCR` returned one, so a transient failure after increment but before `EXPIRE` could leave a persistent counter after Redis recovered.
- Reused one bounded, reconnecting Redis connection pool per backend process. `AUTH_RATE_LIMIT_REDIS_MAX_CONNECTIONS` defaults to 32 and is validated from 1 to 256; exhaustion returns the existing fail-closed 503. The Lua script now repairs keys with no expiry. Invalid script results are rejected as unavailable rather than treated as an allowed request.
- Failure logs include operation, bounded action name, exception class, sanitized error category, and best-effort Redis reachability. Redis exception strings, URLs, credentials, identifiers and key material are never logged or returned to clients. The public error envelope is unchanged.
- Readiness only probes `PING`; it does not test `EVAL` or script-command ACLs. Compose Redis has no ACL configuration, and the local Redis 7.4.2 service accepted the limiter script. Production ACL compatibility is not verified. No Redis configuration, existing keys, or operational records were changed.
- Verification: focused limiter tests **13 passed**; full backend suite **270 passed** on a fresh disposable PostgreSQL database (one pre-existing Starlette/AnyIO deprecation warning); Python compilation passed; backend Docker image build passed as `portsync-backend:m4-9-3-verify`; `git diff --check` passed. A live Redis Lua smoke test against Redis 7.4.2 used a unique temporary key without expiry, confirmed the script repaired its TTL and preserved the counter on the next call, then deleted only that key. The first smoke invocation used the pre-existing backend container image and therefore exercised old source; it was rerun successfully in a one-off container with the current source mounted. No running application containers were recreated.
- Remaining limit: Redis was locally unauthenticated and had no ACL configuration, so denied `EVAL`/script-command permissions could not be exercised against Redis itself. Mock-based ACL-denial tests verify the 503 and sanitized diagnostic behavior. Production Redis ACL, network and pool sizing remain deployment-specific and unverified.

### R1 academic recovery foundation

Created the isolated local Compose project and verified its guarded migrations and four active role accounts after container recreation. The new database reached `0004_user_account_lifecycle` with seven account audit events and empty operational tables. All four accounts authenticated through the regular API. The demo frontend proxy accepted demo sessions and the standard proxy rejected them. The standard database data-dump digest matched before and after verification.

The backend suite passed 280 tests on disposable PostgreSQL 16.6, including ten new configuration/target checks. The frontend passed 280 tests and its TypeScript/Vite production build. The R0 logout assertion passed on the first R1 run. A backend rerun without the project-scoped PYTHONPATH stopped before collection because the host ROS plugin could not import lark. The isolated command uses PYTHONPATH=. and the existing venv. The first internal-only Compose network prevented host access to published ports. The verified configuration keeps data services internal and attaches the two web services to a second project bridge.

### R2 academic scheduling dataset

Seeded the isolated academic database with 27 resources, 3 vessels, 3 visits, 12 cleared containers, 8 yard slots, 8 pending jobs and 3 pending rail dispatches. The dataset links the jobs to one rail staging capability, two bay grants, one synthetic draft profile and two availability windows. A repeat invocation preserves operational edits, and expiry renewal appends a new window and profile version. See the [demo runbook](academic-demo.md).

On December 5, 2026 the rebuilt demo returned eight eligible jobs with RB1 and RB2 as candidates. The browser requested a version 1.1 proposal for the 11:05–12:05 UTC horizon. CP-SAT returned `OPTIMAL` with eight assigned, zero unassigned and zero excluded. The independent validator returned `VALID`. A second check verified the 180-second durations, horizon bounds and lack of resource overlap. The browser displayed synthetic provenance on all eight rows.

The backend passed 288 tests on disposable PostgreSQL 16.6. The frontend passed 280 tests on rerun, and the TypeScript/Vite production build passed. The first frontend run failed a dispatch request cancellation assertion in an unedited test. The standard database data-only digest matched before and after R2.

### R3 academic browser acceptance

Authenticated as `PORT_OPERATOR` in Chromium and traced job 1 through container `ACA-C01`, visit 1 and vessel 1. The dashboard showed four available cranes, zero operating trucks, zero equipment faults, three active visits and eight pending jobs. A future horizon of December 5, 2026, 18:00–19:00 UTC used the active fixture window and all eight ready jobs. CP-SAT returned `OPTIMAL` and the independent validator returned `VALID` with eight assigned and zero unassigned or excluded. Each assignment displayed profile 1 version 1 and `SYNTHETIC`. The intervals fit the requested horizon, lasted 180 seconds and did not overlap on either bay.

The result now shows independent validation status even when there are no findings. A failed eligibility recheck preserves the selected jobs and clears the earlier preview, proposal selection and result. Browser checks covered role denials, invalid input, ineligibility, controlled API errors, manual retry and reload. Academic counts remained 8 jobs, 0 plans, 0 reservations, 0 commands, 86 events and 0 simulation runs. The academic and standard database digests matched their respective baselines.

The focused backend and frontend suites passed 113 and 133 tests respectively. Full backend and frontend suites passed 288 and 281 tests, and the TypeScript/Vite build passed. The previously observed logout and dispatch cancellation assertions passed in R3. At 390 pixels, both tables scroll within the page. For R6, review direct links to job details, a less repetitive selection flow and compact assignment rows for narrow screens. See the [browser walkthrough](academic-demo.md#browser-walkthrough).

### R4 functional operational management

Added role-specific create, edit and cancel actions to the existing record pages, plus administrator resource management. The forms preserve API version checks, keep customs clearance separate, and use persisted yard occupancy. Jobs expose readiness and configuration of one scheduling requirement. Optimization still determines eligibility and returns proposals only. See the [operational workflow and API matrix](operational-management.md).

The disposable Chromium walkthrough exercised all four roles, a 390-pixel yard form, a guarded vessel delete, a full slot, an invalid visit reference, direct unauthorized writes, a stale job version and recovery, pending dispatch cancellation, and the ADMIN resource reference guard. Reloaded records and the dashboard reflected the persisted writes. Job 9 returned an `OPTIMAL`, independently `VALID` proposal on RB1 with synthetic provenance. PostgreSQL retained the cancelled records and their actor-attributed audit events. See the [verification identifiers](operational-management.md#r4-acceptance-evidence).

The final full suites passed 288 backend and 286 frontend tests. TypeScript and the Vite production build passed. The first frontend run failed four tests that assumed read-only controls or lacked the job requirement fixture. The next run had one incomplete service mock. Both were updated for the supported management flow and passed on rerun. The previously intermittent logout and dispatch cancellation cases passed in the final full run and a separate targeted run. The final academic frontend was rebuilt and passed readiness through its API proxy. Both persistent database digests and the standard container IDs matched their pre-R4 values.

### R5 plan approval and simulated operational execution

- Added isolated academic-only plan approval, logical simulation-clock job transitions, and customs rail handoff (`backend/app/academic_execution.py`, `backend/app/api/academic_execution.py`, `frontend/src/components/AcademicExecution.tsx`). Every `/api/academic` endpoint returns `404` when `academic_demo=false` and `403` on database/instance identity mismatch; the normal optimization endpoint emits an HMAC-SHA256 signed `x-academic-proposal` header only for valid single-job synthetic proposals and remains side-effect free.
- Added Alembic migration `0005_academic_proposal_key` adding partial unique index `uq_academic_proposal` on `plans ((details->>'proposal_id'))` where `details->>'kind' = 'academic_rail_v1'` for idempotent approval retries, aligned `User.__table_args__` with the existing `0004` `uq_users_normalized_email` expression index (`alembic check` clean), and derived the academic proposal HMAC signing key via HMAC-SHA256 key separation (`portsync-academic-plan-v1-key`). Serialized academic writes with `pg_try_advisory_xact_lock(741932805)` and `FOR UPDATE` row locks, backed by PostgreSQL's `reservations_no_overlap` GiST index and SQLAlchemy `before_flush` guard `protect_assignments` (suppressing conflicting generic CRUD mutations with `409` and hiding generic movement controls on `PLANNED`/`ACTIVE` jobs in `MovementActions.tsx`).
- Verified in isolated Chromium (disposable academic Compose stack on `http://127.0.0.1:45173`, `0005_academic_proposal_key` head):
  - Full connected lifecycle: `YARD_OPERATOR` created slot `ACA-R5-Y1` (`0/1`), registered `ACA-R5-C01` and assigned it (`1/1`); `CUSTOMS_DISPATCH` saw `403`/Access denied at `/optimization` and cleared `ACA-R5-C01`; `PORT_OPERATOR` created Job `9` with `ACADEMIC_RAIL_STAGE` requirement, generated an `OPTIMAL`/`VALID` proposal on `RB1` (`19:30:00Z–19:33:00Z`, zero plans/reservations/commands written), approved `Plan 1` (`Reservation 1`, `Job 9` `PLANNED`, `RB1` `RESERVED`), drove `Start` (`ACTIVE`/`OPERATING`), `Step` (`19:33:00Z`), and `Complete` (`COMPLETED`/`AVAILABLE`); `CUSTOMS_DISPATCH` verified read-only `/jobs/9`, created pending `RAIL` Dispatch `4` (`planned_at 19:32:00Z`), and confirmed handoff (`DISPATCHED`, `ACA-R5-C01` `DISPATCHED`, `ACA-R5-Y1` released to `0/1`, `actual_at 19:33:00Z`).
  - Edge & guard paths on `ACA-R5-C02` / Job `10`: concurrent readiness bump triggered live `409` stale rejection (`"Proposal is stale. Recheck eligibility and generate a new proposal."`); re-optimized `Plan 2` (`19:46:00Z–19:49:00Z`, initial clock `19:40:00Z`), verified pre-start `Step` (`19:46:00Z`), and executed `Cancel planned job` (`Job 10` `CANCELLED`, `Reservation 2` `CANCELLED`, `RB1` `AVAILABLE`). Hard browser reloads and Operations Center audit feeds (`events` `87–127`, `commands = 0`, `tasks = 0`) matched PostgreSQL; standing academic (`27|3|3|12|8|8|3|0|0`) and standard (`27|3|3|4|4|0|0|0|0`) databases stayed untouched, and standard `:18000/api/academic/plans` returned `404`.
- See [academic rail staging and handoff](../modules/academic-execution.md). Final verification suites passed **307 backend tests** (`portsync-r5-regression`, PostgreSQL 16.6) and **290 frontend tests across 30 files**, plus `npx tsc -b`, Vite production build (`dist/`), `alembic check`, and `0003`↔`0005` migration round-trip.

### R5.2 evaluator access

Implemented a separate academic evaluator session with read-only browsing, rate-limited planning and no execution routes. In a disposable Compose stack, Chromium verified all fixture counts, an independently valid synthetic proposal, session restoration and sign-out. The ordinary account flow also passed locally through registration, pending sign-in rejection, administrator approval and approved operator sign-in. The hosted readiness probe reported PostgreSQL and Redis healthy and MQTT unavailable. The submitted Vercel project still needs its isolated academic HTTPS origin and verified preview promotion. See the [hosted evaluator runbook](hosted-evaluator.md).

The Render configuration pins private Postgres and Key Value hosts and requires authenticated MQTT over TLS. The one-time owner script rejected a wrong database and refused to restamp an initialized one. The API verified its actual database marker and non-owner login in a TLS rehearsal. A fresh evaluator fixture had one disabled author, eight pending jobs and three pending dispatches. The viewer API uses read-only transactions, and regular accounts can connect directly to the backend over authenticated WSS.

Chromium tested the production bundle against separate local HTTPS origins, with the evaluator container limited to 0.5 CPU and 512 MiB. All six operational lists and the terminal drawer loaded. Jobs 1–8 on RB1/RB2 returned `OPTIMAL` and independent `VALID` with `SYNTHETIC` durations for 2026-12-06 11:51–12:51 UTC. Reload, logout and the ordinary registration/approval workflow passed. Early walkthrough assertions raced list navigation and targeted the SVG group instead of the truck hit area. The final run waited for each list API response and clicked the visible hit area. Full regression passed 314 backend and 293 frontend tests, TypeScript and the production build. The standard database digest and stopped standing academic volume digest matched before and after.

Fresh Chromium at the public committee URL found the existing sign-in and registration pages. The live bundle still lacks evaluator entry. Direct Render and rewritten Vercel readiness returned 503 with MQTT unavailable. The Render WSS handshake upgraded, while the Vercel rewrite returned 404. Authenticated hosted WebSocket delivery and a public evaluator walkthrough still require authorized hosting access and a released preview.

The evaluator now supports a zero-cost deployment using Render Free, direct Neon PostgreSQL, native Upstash Redis TLS, and EMQX Serverless with a zero spend limit. The new mode requires pinned provider hosts, verified TLS, and the original database UUID guard. Render liveness checks and the removal of periodic evaluator readiness polling let idle dependencies sleep. The runbook includes a separate Neon Free migration for the account database before Render expiration. A disposable TLS rehearsal reached Alembic head, passed Redis Lua rate limiting, and returned eight independently valid synthetic assignments. Vendor dashboards and a hosted preview remain pending. [Zero-cost runbook](hosted-evaluator.md)
