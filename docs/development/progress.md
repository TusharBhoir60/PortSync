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

