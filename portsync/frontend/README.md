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
