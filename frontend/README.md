# Frontend API integration

The frontend uses the native Fetch API through `src/api/client.ts`. Module service files in `src/api/services/` provide typed operations for the FastAPI routes. Pages should call these services instead of calling `fetch` directly.

## API base URL and proxy

The client reads `VITE_API_BASE_URL` and defaults to `/api`. Keep this relative path for local development: Vite's existing `/api` proxy forwards requests to `API_PROXY_TARGET` (default `http://localhost:8000`; Compose sets it to the backend container). For a separately hosted API, configure an absolute `VITE_API_BASE_URL` and backend CORS appropriately. This variable is public frontend configuration; never put secrets in `VITE_*` variables.

## Authentication

`POST /api/auth/login` accepts `{ "email": string, "password": string }` and returns `{ "access_token": string, "token_type": "bearer", "expires_in": number }`. The auth service sends that response without an existing token, then stores only `access_token` in `sessionStorage`. This survives a reload in the same tab and is cleared when that tab's session ends. Browser JavaScript can read session storage, so an XSS vulnerability could expose the token; keep dependencies and rendered content controlled and do not store passwords.

Protected API requests attach `Authorization: Bearer <access_token>`. A `401` clears the local token and emits the `portsync:unauthorized` window event so a future auth provider can react. A `403` reports the denial without clearing a valid session. `logout()` only clears local storage: the backend currently has no logout or refresh-token endpoint, so no server session is revoked and no refresh behavior is implemented.

Use `auth: false` only for public backend endpoints, such as `/auth/login` and `/health/ready`. Authenticated requests fail locally with an `UNAUTHENTICATED` `ApiError` if no token is available.

## Services and types

| Service | Backend path | Notes |
|---|---|---|
| `services/auth.ts` | `/auth/login` | Login, local logout, session presence. |
| `services/vessels.ts` | `/vessels` | CRUD; backend prevents deleting vessels with visits. |
| `services/visits.ts` | `/visits` | CRUD and cancellation; updates/cancellation use `If-Match`. |
| `services/containers.ts` | `/containers` | CRUD; updates/deletes use `If-Match`; protected clearance fields remain backend-authorized. |
| `services/yard.ts` | `/yard` | CRUD; occupied or referenced slots cannot be deleted. |
| `services/jobs.ts` | `/jobs` | CRUD and cancellation; updates/cancellation use `If-Match`. |
| `services/dispatches.ts` | `/dispatches` | CRUD and cancellation. |

Shared response/request types live in `src/types/api.ts`. Page responses use the backend's snake-case shape: `{ items, page, page_size, total }`. Pydantic `Decimal` values such as response `weight_kg` serialize as JSON strings and are typed as `DecimalString`. Date/time values are ISO 8601 strings.

The service function names reflect backend semantics: visit/job/dispatch delete routes cancel records, while vessel/container/yard delete routes physically delete only when backend constraints permit it. Do not predict success in the UI; handle the server response.

For versioned visit, container and job records, pass the numeric `version` returned by the API to the service update/cancel function. The service sends it as a quoted `If-Match` header; it is not added to the JSON body. Vessel, yard-slot and dispatch records have no version column in the current backend contract.

## Errors, cancellation and query state

Non-success responses become `ApiError` instances containing `status`, `code`, `message` and `details`, matching the backend envelope. `getValidationIssues(error)` extracts Pydantic field paths/messages from `422` details without returning raw input values. Network errors use `NETWORK_ERROR`; optional `timeoutMs` requests can produce `TIMEOUT`. Caller cancellation remains an `AbortError` and is not converted into an API failure. The client does not log request headers, tokens, or request bodies.

Pass `signal` through a service's options to cancel work. `useApiQuery` manages loading, data, error, cancellation on unmount/dependency changes and refetching. Keep its loader stable with `useCallback`:

```tsx
const loadVessels = useCallback(
  (signal: AbortSignal) => listVessels({ page: 1, page_size: 20 }, { signal }),
  [],
)
const { data, loading, error, refetch } = useApiQuery(loadVessels)
```

Do not bypass server authorization, state validation, occupancy checks or version conflicts. The service layer is transport glue, not a place to duplicate backend business rules.

## Contract boundaries

The backend has no refresh or server logout endpoint. Its full operational status transition graph is unresolved, and most status progressions currently return `409`; only the cancellation operations documented by the backend are wired as cancel functions. The jobs response has no assigned-resource field, destination strings are not backed by a registry, and the backend's proposed role mapping still needs owner confirmation. Future pages should display these server errors and must not infer assignments or successful transitions locally.

## Authentication UI and protected shell

`src/auth/AuthContext.tsx` is the single frontend auth state. It uses the existing `auth` service and tab-scoped `sessionStorage` token; it does not decode the backend's signed token. A successful `POST /api/auth/login` is accepted as an authenticated session for the current page. On a page reload, a stored token is checked with the existing authenticated `GET /api/resources?page=1&page_size=1` endpoint before protected pages render. A `401` clears the local token through the API client and redirects protected routes to `/login`. A `403` does not clear the token; if it occurs during restored-session verification, the shell reports that verification could not complete and provides a retry action. Network failure during verification is treated as unavailable rather than proof of authentication.

`/login` remains public. Protected routes preserve their requested path, query and fragment in router state and return there after successful sign in. Unknown paths render the authenticated not-found page. The shared shell exposes Overview and System, marks operational pages as not yet available, and offers a local sign out action. Sign out removes this tab's token and redirects to login; the backend has no logout or token-revocation endpoint, so this does not revoke a server-side token.

The login response contains only `access_token`, `token_type` and `expires_in`. The frontend fetches `GET /api/auth/me` after login and on session restoration; it uses only that backend-verified `{ id, name, role }` response for identity and role-gated presentation. The token is not decoded for authorization. Existing roles are `ADMIN`, `PORT_OPERATOR`, `EQUIPMENT_OPERATOR`, `YARD_OPERATOR` and `CUSTOMS_DISPATCH`; backend authorization remains the security boundary. `/register` posts the existing registration contract and leaves the visitor unauthenticated while approval is pending. `/accounts` is available only to a verified ADMIN and uses the existing user list and lifecycle routes. Login intentionally uses a generic credential error because the backend does not reveal whether an account is pending, rejected, disabled, or has incorrect credentials.

See the [identity and authorization audit](../docs/architecture/identity-authorization-audit.md) for historical per-module role findings and the [account lifecycle documentation](../docs/modules/account-lifecycle.md) for registration and approval behavior and remaining limitations.

Future pages should use `useAuth()` for session state and call typed service functions from `src/api/services/`; they should not read or write the token directly. Use server responses for authorization decisions and show `ApiError` messages for request failures. No credentials, tokens or backend secrets are displayed or logged by this UI.

## Vessel read interface

The authenticated `/vessels` route calls `listVessels()` from the existing service. It displays only the backend `VesselRead` fields: numeric `id`, `imo`, and `name`. The list uses the backend page shape `{ items, page, page_size, total }`, requests 20 records per page, and uses Previous/Next controls. The only supported list filter is `search`, which the backend applies as a case-insensitive partial match against vessel name or IMO. Backend ordering is ascending vessel ID; the UI does not add sorting.

List page and search values are stored in the route query string (`page` and `search`). Selecting an ID opens `/vessels/:vesselId`, which calls `getVessel(id)`. The detail page shows the same three fields and uses router state to return to the list's prior query when navigated from the list; direct detail visits return to `/vessels`.

Both pages use `useApiQuery` for local loading/data/error state, cancellation on route/query changes, stale-response suppression and retry. The list distinguishes loading, empty and API error states. Detail distinguishes loading, `404` not-found, `403` access-denied and other API/network errors. A `401` continues through the centralized client unauthorized event and protected-route handling. These pages are read-only; vessel write methods remain in the service layer but are not exposed by this interface.

## Vessel visit read interface

The authenticated `/visits` route calls `listVisits()` from the existing service. The response contract is `{ id, vessel_id, eta, ata, departed_at, cargo_type, status, version }`. The list displays visit ID, vessel reference, status, cargo type, ETA, ATA, and departure time. `/visits/:visitId` calls `getVisit(id)` and displays all response fields; `vessel_id` links to the existing `/vessels/:vesselId` detail route. The visit response does not embed vessel name or IMO.

The list uses `{ items, page, page_size, total }`, requests 20 records per page, and implements the backend filters `vessel_id` and `status`. The vessel selector loads real vessel records through the vessel service, across all its pages (100 records per request). Visit status options use the backend enum values. No text search or client-side sort is added. The backend orders by ETA, then visit ID, ascending.

Visit `page`, `vessel_id`, and `status` filters are stored in the URL. Opening a visit and returning restores the list query when navigation originated from the list. Invalid/non-positive filter IDs are not sent to the list API. A nonexistent `vessel_id` list filter returns an empty page; visit creation/update with an unregistered `vessel_id` is rejected by the backend with `409 INVALID_REFERENCE`. Missing visit detail returns `404`.

Visit timestamps are typed as ISO date-time strings; backend visit timestamp inputs require timezone-aware values, and project storage/API convention is UTC ISO 8601. The UI parses without altering the original value and formats with `Intl.DateTimeFormat` using the browser's local timezone. Null timestamps render as “Not recorded”; unparsable values render as “Invalid date/time”.

List and detail queries use `useApiQuery` for loading, retry, cancellation and stale-response suppression. Detail handles `404`, `403`, `401` through centralized session handling, and network/API errors. The interface exposes no visit create, edit, cancel, or status-transition controls.

## Container read interface

The authenticated `/containers` and `/containers/:containerId` routes use the existing container service. The verified `ContainerRead` fields are `id`, `visit_id`, `type`, `size_ft`, `weight_kg`, `cargo_category`, `origin`, `destination`, `yard_slot_id`, `status`, `clearance`, and `version`. Nullable fields render as “Not linked”, “Not assigned”, or “Not recorded” according to their relationship or content. Decimal `weight_kg` is rendered as supplied with its documented kilogram unit; no derived statistics are calculated.

The list uses `{ items, page, page_size, total }`, requests 20 records, and follows backend ordering by container ID ascending. Supported filters are `search` (case-insensitive partial match on the container ID), `status`, `clearance`, `visit_id`, and `yard_slot_id`; the UI adds no sort behavior. Search, filters, and page are stored in the URL. The API validates positive page and visit values, allows at most 100 items per page, and limits search and yard-slot filter strings to 64 characters. Detail navigation preserves the list URL in router state; direct detail visits return to `/containers`.

The UI shows the backend clearance codes exactly (`PENDING`, `CLEARED`, `HELD`) with distinct visual colors only. It does not describe approval/rejection meaning or provide clearance controls. The actual `visit_id` links to the existing visit detail page. There is no direct vessel identifier in the container response; `yard_slot_id` is shown as a reference because this phase has no yard detail page. The numeric `version` returned by the API is displayed as record metadata; the read-only page does not send `If-Match` or invoke write methods.

List and detail queries use `useApiQuery` for loading, cancellation, stale-response suppression, and retry. Empty lists, `404`, `403`, `401` session expiry, network errors, and other API errors have explicit UI behavior. No container create, edit, delete, clearance, or status-transition controls are exposed. Backend authorization and validation remain authoritative.

## Yard-slot read interface

Authenticated `/yard` and `/yard/:slotId` routes use the existing yard service. The exact `YardSlotRead` fields are `id`, `block`, nullable JSON `position`, `capacity`, and `occupied`. Position is displayed as JSON because the backend schema permits arbitrary object keys; no row, bay, tier, zone, or other layout convention is assumed. Occupied and capacity are shown as separate backend values. The response has no status, availability, computed free-capacity, or version field.

The list uses `{ items, page, page_size, total }`, requests 20 records per page, and follows backend ordering by block then slot ID ascending. Supported filters are exact `block` and case-insensitive partial `search` against slot ID. Filter and page values are stored in the URL. There is no client-side sort or inferred block selector.

The yard-slot response does not embed container relationships. The detail page retrieves related records through the existing container list service using its supported exact `yard_slot_id` filter. It requests at most 20 containers at a time, displays the API total, and provides separate pagination; each returned container ID links to the existing container detail route. Container results retain the container API's ordering and are not combined with or substituted for the slot's `occupied` value.

List and detail queries use `useApiQuery` for loading, retry, cancellation and stale-response suppression. The detail page keeps the yard-list URL when returning from list navigation. It handles missing slots, forbidden access, centralized 401 session expiry, network/API errors, empty related-container results, and related-container retry independently. The interface adds no slot creation, editing, deletion, container assignment/movement, or other operational actions.

## Job read interface

Authenticated `/jobs` and `/jobs/:jobId` routes use the existing jobs service. The backend `JobRead` response fields are numeric `id`, `container_id`, `origin`, `destination`, `release_at`, `deadline_at`, nullable `ready_at`, nullable `completed_at`, `status`, and `version`. The backend defines no job-type field. Job status values are displayed as the exact uppercase codes from the contract: `PENDING`, `PLANNED`, `ACTIVE`, `HELD`, `COMPLETED`, and `CANCELLED`; the UI does not assign additional lifecycle meanings.

The list uses `{ items, page, page_size, total }`, requests 20 jobs per page, and preserves backend ordering by `release_at` then job ID ascending. Supported filters are exact `status`, exact `container_id`, inclusive `release_from`, and inclusive `release_to`. Filter and page values are stored in the URL. Date controls accept browser-local date/time and convert the selected instant to UTC ISO 8601 for the URL and API query; response timestamps are displayed in local time while their original values remain in `<time datetime>` attributes.

`container_id` is the job's direct foreign-key relationship and links to `/containers/:containerId`. The `JobRead` response does not include resource assignments, visits, plans, or reservations. The SQLAlchemy model does relate jobs to reservation rows, and reservations can relate jobs to plans and resources, but the backend registers no plans or reservations routes; the frontend therefore cannot retrieve those records. There is no direct job-to-resource field or assignment API, so the interface displays no assigned resource or inferred visit relationship. The `version` field is shown as record metadata; no update or cancellation call is made.

List and detail queries use `useApiQuery` for loading, retry, cancellation, and stale-response suppression. Detail handles `404`, `403`, centralized `401` session expiry, and other API/network errors. List query context is preserved on return from detail. No job create, edit, cancel, assignment, scheduling, planning, approval, or status-transition controls are exposed.

## Dispatch read interface

Authenticated `/dispatches` and `/dispatches/:dispatchId` routes use the existing dispatch service. The actual `DispatchRead` response fields are numeric `id`, `container_id`, `mode`, nullable `bay_id`, free-text `destination`, `planned_at`, nullable `actual_at`, and `status`. Modes are `RAIL` and `ROAD`; status codes are `PENDING`, `DISPATCHED`, and `CANCELLED`. Values are shown as returned without adding dispatch lifecycle or destination-validity meaning.

The list uses `{ items, page, page_size, total }`, requests 20 records per page, and follows backend ordering by `planned_at` then dispatch ID ascending. Supported filters are exact `status`, `mode`, `container_id`, and `bay_id`; there is no search parameter. Filters and page are stored in the URL. Planned and actual API date-times are displayed in browser-local time, with the original value retained in `<time datetime>`.

`container_id` is a direct foreign key and links to container detail. `bay_id` is an optional foreign key to a resource and is displayed as its raw ID because no resource detail view is available. The API accepts a null bay ID; when a bay ID is supplied for a RAIL write, backend validation requires a `RAIL_BAY`, but whether RAIL must have a bay remains unresolved. The UI does not enforce or explain that rule. Destination values remain free text; there is no registry or frontend validation. Dispatch records have no version field and the detail GET does not set an ETag.

List and detail queries use `useApiQuery` for loading, empty, retryable API/network errors, cancellation, and stale-response suppression. Detail handles `404`, `403`, and centralized `401` session expiry; list query context is preserved when returning from detail. The interface exposes no dispatch creation, editing, cancellation, state transitions, gate commands, rail-bay assignment, or destination validation.
