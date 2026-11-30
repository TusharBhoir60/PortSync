# Identity and authorization contract audit

## Status and scope

This document records the backend behavior inspected for Milestone 3, Phase 3.3. It is an audit of the current implementation, not an approval of the business permissions it enforces. No backend authorization or frontend behavior was changed for this audit.

**Historical note:** The current-user endpoint described as absent/proposed below was implemented later in M4.7.2. Current verified identity behavior is summarized in `docs/architecture/api-specification.md`; M4.8.1 account lifecycle proposals are design-only in [`docs/modules/account-lifecycle.md`](../modules/account-lifecycle.md). The findings in this audit remain a historical account of the inspected M3 state.

Inspected sources include the auth and user routers, auth dependencies, `User` model and Pydantic schemas, the six operational routers (`vessels`, `visits`, `containers`, `yard`, `jobs`, `dispatches`), their existing API tests, the API specification, safety/security source notes, frontend API documentation, roadmap and progress log.

## Verified identity contract

### Login and bearer authentication

- `POST /api/auth/login` accepts `LoginRequest { email: string, password: string }`. Login strips and lowercases the email, checks the password hash and rejects missing or inactive users with `401`.
- Success returns `TokenResponse { access_token: string, token_type: "bearer", expires_in: number }`. The response does not contain a user ID, name, email or role.
- The access token is an application-specific HMAC-signed token with a subject and expiry, not a standard JWT contract. `get_current_user` verifies it, loads the corresponding user from PostgreSQL and rejects missing, invalid, expired or inactive users. The frontend must not decode it to infer identity.
- `get_current_user` is the common authentication dependency. `require_roles(...)` performs exact role-string membership checks; there is no role hierarchy or implicit administrator override.
- The database role check and Pydantic `UserRole` literal both define exactly: `ADMIN`, `PORT_OPERATOR`, `EQUIPMENT_OPERATOR`, `YARD_OPERATOR`, `CUSTOMS_DISPATCH`.
- There is no `/api/auth/me`, `/api/users/me`, or equivalent current-user/profile route.
- `GET /api/users/{user_id}` exists, returns `UserRead { id, name, email, role, active }`, and is restricted to `ADMIN` for any requested ID. It is an admin user-management route, not a current-user endpoint. The response schema does not include `password_hash`.
- `/api/users` list/create and `/api/users/{user_id}` read/update require `ADMIN`. There is no user-delete route.

### Minimal profile endpoint proposal (not implemented)

If the product approves profile retrieval, the smallest compatible addition is:

```http
GET /api/auth/me
Authorization: Bearer <access_token>
```

Use `Depends(get_current_user)` and the existing `UserRead` response model, with a response such as:

```json
{
  "id": 17,
  "name": "Example Operator",
  "email": "operator@example.test",
  "role": "PORT_OPERATOR",
  "active": true
}
```

This requires no database change and returns only fields already exposed by `UserRead`. It would return `401` under the same invalid/expired/inactive-user conditions as other authenticated routes. Adding the endpoint is not authorized by a documented product requirement found during this audit, so it remains a proposal pending product approval.

## Role and permission matrix: six operational modules

The matrix describes authorization gates in the current route code. `A` means **Confirmed allowed**, `D` means **Confirmed denied**, `NE` means **Not established**, and `NA` means **Not applicable**. “Allowed” means the role passes the route's role check; data validation, resource state, version, foreign-key and conflict checks can still reject the operation. Unauthenticated requests are rejected with `401` across these modules.

### Read access

Every list and detail route in all six modules depends on `get_current_user`, not `require_roles`. Consequently any active authenticated account can read the global collection and individual records, subject to ordinary filtering and `404` behavior.

| List and detail | ADMIN | PORT_OPERATOR | EQUIPMENT_OPERATOR | YARD_OPERATOR | CUSTOMS_DISPATCH |
|---|---|---|---|---|---|
| Vessels | A | A | A | A | A |
| Visits | A | A | A | A | A |
| Containers | A | A | A | A | A |
| Yard slots | A | A | A | A | A |
| Jobs | A | A | A | A | A |
| Dispatches | A | A | A | A | A |

### Write access

| Module operation | ADMIN | PORT_OPERATOR | EQUIPMENT_OPERATOR | YARD_OPERATOR | CUSTOMS_DISPATCH |
|---|---:|---:|---:|---:|---:|
| Vessels — create | D | A | D | D | D |
| Vessels — update | D | A | D | D | D |
| Vessels — delete unused vessel | D | A | D | D | D |
| Visits — create | D | A | D | D | D |
| Visits — update | D | A | D | D | D |
| Visits — cancel (`DELETE`) | D | A | D | D | D |
| Containers — create with `clearance=PENDING` | D | D | D | A | D |
| Containers — update fields other than clearance | D | D | D | A | D |
| Containers — update only clearance | D | D | D | D | A |
| Containers — update clearance and another field together | D | D | D | D | D |
| Containers — delete unused container | D | D | D | A | D |
| Yard slots — create | D | D | D | A | D |
| Yard slots — update | D | D | D | A | D |
| Yard slots — delete unreferenced slot | D | D | D | A | D |
| Jobs — create | D | A | D | D | D |
| Jobs — update | D | A | D | D | D |
| Jobs — cancel (`DELETE`) | D | A | D | D | D |
| Dispatches — create | D | D | D | D | A |
| Dispatches — update | D | D | D | D | A |
| Dispatches — cancel (`DELETE`) | D | D | D | D | A |

For container creation, the role gate permits `YARD_OPERATOR`, but the handler separately returns `403` if a request specifies a clearance other than `PENDING`. Clearance changes must be a separate patch containing only the `clearance` field and are permitted to `CUSTOMS_DISPATCH`.

No `NA` cell is needed in the matrix because each listed module has list, detail, create, update and delete/cancel operations in the current routers. Some unimplemented action families are outside this matrix; their permissions are not established.

## Authorization behavior beyond the matrix

- Role checks are global by role. The six routers do not scope records by user, facility, assignment, berth, yard block, or ownership. A permitted role can operate on any record accepted by the route's business checks; any authenticated role can read records across the module.
- No resource-level authorization or equipment-to-user assignment check exists in these six routers.
- The `EQUIPMENT_OPERATOR` role has no write permission in these six routes.
- Within these six modules, `ADMIN` passes read checks but is explicitly denied all listed writes because write dependencies require one of the other exact role strings. `ADMIN` write access to users and shared resources is implemented separately.
- A clearance-only container patch does not run a documented status-transition rule for clearance; the enum/request validation is applied, but the code does not define a transition graph. Whether `PENDING`, `CLEARED`, and `HELD` can move freely between values is not established as a product rule.
- Other update/cancel routes enforce their respective status-transition, version and record-integrity checks after role authorization. Passing the role check does not guarantee a state change will be accepted.
- `containers.update_container` is an ordering exception: it loads/locks the row and checks `If-Match` before checking the actor's role. An unauthorized authenticated user can receive `404`, `428`, or `409` before the route returns `403`; stale-version `409` includes the current version. This differs from the other role-gated writes, where `require_roles` runs before handler-level row lookup. The behavior should be reviewed for information disclosure and consistent authorization response ordering.

## Differences from documented role material

The legacy `portsync/docs/modules/safety-security.md` table is explicitly marked `Roles (A)` and describes assumptions, not approved policy. Compared with that table:

- It lists `PORT_OPERATOR` for visits/jobs/planning/simulations/approval/gate commands but does not list vessel CRUD. Current `/api/vessels` writes are `PORT_OPERATOR` only.
- It says `EQUIPMENT_OPERATOR` may change status for assigned cranes or trucks. Current `/api/resources` writes require `ADMIN`; the six operational routers provide no equipment-operator write path, and the ownership mapping is absent.
- It says `ADMIN` may change users/settings/resources. Current `/api/users` and `/api/resources` writes require `ADMIN`; there is no settings API in the inspected implementation. In the six operational routers, `ADMIN` has no write override.
- It says `YARD_OPERATOR` may change containers/yard slots and `CUSTOMS_DISPATCH` may change clearance/dispatch status. The current code splits container record writes (`YARD_OPERATOR`) from standalone clearance patch (`CUSTOMS_DISPATCH`); dispatch CRUD is `CUSTOMS_DISPATCH`, though status transitions are narrower than unrestricted status editing.
- The current API specification describes the operational mapping as the source's assumed role table and says owner confirmation is unresolved. The roadmap says the role matrix should be specified before implementation, but the operational writes have already been implemented from the assumption. No approved policy decision resolving that gap was found.

## Authorization test coverage inspected

Existing tests provide useful examples, but they do not establish an exhaustive role-by-operation policy matrix:

- `test_operational_module_reads_require_authentication` checks unauthenticated list requests for all six modules return `401`; it does not test each role's read access or detail routes.
- Module CRUD tests exercise a successful role for each write family: `PORT_OPERATOR` for vessels/visits/jobs, `YARD_OPERATOR` for containers/yard, and `CUSTOMS_DISPATCH` for dispatches.
- The container test checks yard denial for clearance changes, customs allowance for a clearance-only patch, and ordinary yard container updates. It does not test mixed clearance-plus-other-field payloads across roles.
- `test_module_write_roles_are_enforced` checks `PORT_OPERATOR` denied yard creation and `YARD_OPERATOR` denied job creation. It does not test all other role/action combinations, including `ADMIN` or `EQUIPMENT_OPERATOR` writes in these modules.
- Resource tests verify `ADMIN` resource CRUD and that `PORT_OPERATOR` cannot create a resource.
- No dedicated auth/login or user-management route tests were found in the backend test suite inspected. No test covers a current-user profile route because none exists.

## Frontend implications

The current Phase 3.2 frontend correctly avoids inventing user identity and role-specific navigation. Its restored-session check at `GET /api/resources?page=1&page_size=1` proves only that the bearer token currently passes an authenticated read; it does not return identity or authorization scope.

After the profile endpoint is approved and implemented, the minimum frontend work is to add a typed current-user response matching `UserRead`, add a `getCurrentUser()` auth-service operation, and populate `AuthContext.user` only from that response. The frontend can then display backend-returned identity. Role-specific links and action affordances should wait for an approved permission matrix; they must remain a usability aid, never a security boundary. The server must continue enforcing every operation and returning `403` for denied requests.

## Product decisions required

1. Approve or revise the exact role-by-operation matrix, including whether administrators have an override for operational writes.
2. Decide whether all active users may read all operational records or whether reads need facility, assignment, or other resource-level scope.
3. Decide whether `EQUIPMENT_OPERATOR` can update resource status, which resource types/fields are allowed, and how assignment/ownership is represented and enforced.
4. Approve the split between yard container operations and customs clearance operations; define allowed clearance state transitions and whether a clearance-only patch may set any enum value.
5. Confirm whether `PORT_OPERATOR` should own vessel CRUD in addition to visit/job operations.
6. Decide whether a self-profile endpoint is required for the UI. If approved, confirm route and fields; the proposed `GET /api/auth/me` can reuse `UserRead` without a migration.
7. Decide whether denials should consistently return `403` before object lookup/version checks, including for container patch.
8. Confirm roles and policy for future planning, simulation, approval, commands, settings, events and telemetry endpoints before those APIs are implemented.

Until these decisions are recorded, keep the frontend navigation role-neutral and do not describe the assumed legacy role table as approved policy.
