# Registration and account lifecycle design (M4.8.1)

## Status and scope

M4.8.1 recorded the design in this document. M4.8.2 now implements the backend lifecycle described below; the frontend registration and administrator pages remain unimplemented in this milestone. The opening inspection and proposal sections preserve the original design rationale. Current implementation facts and verification are recorded at the end. Product/security choices that remain unresolved are marked **Decision needed**.

## Existing implementation inspected

- `backend/app/models/entities.py` maps `User` to `users(id, name, email, password_hash, role, active)`. `email` is unique by exact database value; `role` is required and checked against the five existing roles. There is no lifecycle status.
- `backend/migrations/versions/0002_core_entities.py` created that table. There is no lifecycle migration today.
- `backend/app/core/security.py` uses `argon2-cffi`'s `PasswordHasher` for hashing and verification. Access tokens are signed, expiring application tokens, not a JWT contract.
- `POST /api/auth/login` strips and lowercases the email, verifies the Argon2 hash, and issues a bearer token only if `User.active` is true. Invalid credentials and inactive users receive the same `401` response.
- `get_current_user` resolves the token subject to a fresh PostgreSQL `User` row on every HTTP request and accepts only `active=True`. `/api/auth/me` returns only `id`, `name`, and verified `role`. There is no refresh or server logout/revocation endpoint.
- Exact role checks use `require_roles`; there is no hierarchy or implicit ADMIN override. Existing `/api/users` list/create/detail/patch routes require `ADMIN`. They currently permit an administrator to create an active user with a client-specified existing role and to edit role, active, and password. These routes are admin management, not public registration.
- User create/update and `ADMIN_BOOTSTRAPPED` write `Event` rows through `record_event` in the same SQLAlchemy transaction as the user change. The documented architecture requires append-only events, but the inspected migrations do not establish a database privilege/trigger enforcing event immutability.
- `backend/app/create_admin.py` remains a one-time controlled bootstrap: hidden interactive prompts or `PORTSYNC_ADMIN_PASSWORD`, Argon2 hash, role `ADMIN`, `active=True`, and `ADMIN_BOOTSTRAPPED`. No default production password is required. Do not remove this path in favor of public registration.
- `backend/app/core/config.py` currently has the source default `AUTH_SECRET=local-development-only` and defaults `APP_ENV` to `development`; no production guard requiring an overridden secret was found. This is not an account password, but a production deployment that omits `AUTH_SECRET` would use a publicly known signing key. Treat production secret enforcement as a security blocker and resolve it before enabling registration or deploying account changes.
- Frontend `AuthContext` gets role only from `/api/auth/me`; states are `checking`, `authenticated`, `unauthenticated`, and `unavailable`. It clears the token on logout/401. `LoginPage` gives a generic invalid-credentials message. `AppLayout` already conditionally shows Optimization to the verified `PORT_OPERATOR`; a route guard checks the same role.
- No registration page or account-management page exists. The frontend has no hard-coded account credentials. `.env.example` contains explicitly local development placeholders and the README labels them as such; these are not production credentials. No email-delivery integration was found in the inspected configuration/dependencies.

## Proposed account model

Add a lifecycle field to the existing `users` entity; do not create a second account table:

| `account_status` | Meaning | Operational authentication |
|---|---|---|
| `PENDING` | Public registration awaiting administrator action | Denied |
| `ACTIVE` | Approved account with an assigned role | Allowed |
| `REJECTED` | Registration explicitly rejected | Denied |
| `DISABLED` | Previously active account deactivated by an administrator | Denied |

`role` must be nullable for unapproved registrations because public users must not choose a role and there is no existing least-privileged “unassigned” role. A database check should require a defined role for `ACTIVE` accounts. Rejected requests may retain a null role; disabled accounts retain their assigned role for audit/history. New registrations are always `PENDING`.

### Existing-row migration and compatibility

Use an additive Alembic migration with a checked status column and a backfill: old `active=true` rows become `ACTIVE`, old `active=false` rows become `DISABLED`. Existing identities, role values, password hashes, and operational data are not rewritten. Existing accounts therefore retain their current effective authentication behavior.

The current `active` field has many code and response-contract consumers. The migration plan must either (a) update every authentication, authorization, user API, bootstrap, and WebSocket check in the same deployable change and then remove `active` in a later compatibility migration, or (b) temporarily retain `active` as a strictly derived compatibility projection with an enforced invariant `active = (account_status = 'ACTIVE')`. Do not allow two independently writable lifecycle fields. Prefer the second rollout only if the database can enforce the invariant safely; otherwise make the status cutover atomic across API and worker deployments. Public registration must never inherit the current `active` default.

Before adding case-insensitive uniqueness, perform a read-only production collision check on normalized emails. Existing creation/login paths strip and lowercase email, but the database unique constraint is case-sensitive. If normalized collisions exist, stop for an explicit account-owner resolution; do not merge, delete, or rename users in a migration. Proposed registration normalization is trim surrounding whitespace and lowercase the whole address, matching current application convention. Select a well-maintained email validator already available or approve a dependency before implementation; the current check only verifies an `@` shape and is insufficient validation.

## Proposed lifecycle and state transitions

```text
Public registration -> PENDING -> ACTIVE (administrator approval + role)
                              `-> REJECTED (administrator decision)
ACTIVE -> DISABLED (administrator deactivation)
```

All transitions are performed by an authenticated `ADMIN`, against a locked current row, with explicit valid-transition checks and one database transaction containing the user change and audit event. Approval assigns exactly one existing `UserRole` and activates the account atomically. A requester cannot supply or later mutate their role. Registration is not an alternate administrator-bootstrap mechanism. An administrator cannot approve/reject their own registration or grant themselves a role through the registration flow.

**Decision needed:** whether a regular ADMIN may assign the `ADMIN` role, disable/re-enable themselves, disable the last active administrator, or restore a `REJECTED`/`DISABLED` account. Safe initial recommendation: only an already active ADMIN may manage accounts; reject self-approval; block deactivation of the last active administrator; require an explicit audited transition for reactivation; and require a separate owner-approved rule for granting `ADMIN`. Keep the existing bootstrap as the recovery path. The current user API does not implement these safeguards.

## Proposed API contract

All examples are design contracts, not implemented routes. Standard error envelope remains `{"code":"...","message":"...","details":{}}`.

### Public registration

`POST /api/auth/register` is the only unauthenticated route addition. Request fields:

```json
{
  "name": "Full name",
  "email": "person@example.test",
  "password": "user-entered secret",
  "password_confirmation": "user-entered secret"
}
```

Reject unexpected fields (especially `role`, `active`, `account_status`, or IDs); require trimmed non-empty name, normalized syntactically valid email within the existing 320-character column bound, and matching non-empty password/confirmation. Confirmation is validated and discarded; only the Argon2 hash is persisted. Never log either password field, include them in errors, or place them in URLs or analytics. Exact password length/strength policy and request-body cap require security-owner approval; the current implementation requires only non-empty passwords, which is not a suitable policy decision for registration.

Return the same generic `202 Accepted` response for a new registration and a duplicate normalized email, e.g. `{ "message": "If this registration can be accepted, it is awaiting administrator review." }`. Do not disclose duplicate status or account existence. Enforce uniqueness in PostgreSQL as well as application validation to handle races. Without email delivery or verification, the response must not claim that the address was verified or that the requester owns it.

### Administrator account management

Reuse `/api/users` and its exact `ADMIN` dependency rather than adding another authorization system. Add a status filter to the paginated list so administrators can find `PENDING` records; return only necessary account fields. Define explicit action routes rather than overloading generic `PATCH` for state transitions, for example:

- `GET /api/users?account_status=PENDING` — paginated pending list; `ADMIN` only.
- `POST /api/users/{id}/approve` with `{ "role": "PORT_OPERATOR" }` — `ADMIN` only; pending-only, atomic role assignment and activation.
- `POST /api/users/{id}/reject` with a documented decision/reason contract — `ADMIN` only; pending-only.
- `POST /api/users/{id}/deactivate` — `ADMIN` only; active-only.
- `POST /api/users/{id}/reactivate` — proposed only; requires a confirmed status-transition policy.
- `PATCH /api/users/{id}` may continue to handle permitted profile/role edits only after the role-change policy is resolved. Never accept public role changes.

Use paginated bounds already established by `/api/users` (page size 1–100). Responses should include stable ID, name, normalized email, account status, nullable role, and non-secret timestamps/decision actor fields only if stored and needed. Never include `password_hash` or a credential. Decide whether requester IP, user-agent, rejection reason, and decision history are retained before adding such fields.

Expected errors: `401 UNAUTHENTICATED`; `403 FORBIDDEN`; `404` for unknown account; `409` for invalid transition, duplicate, self-approval, last-admin protection, or concurrent state conflict; `422` for malformed input. Registration should use a generic outcome to reduce enumeration; rate limits may return a generic throttling response.

## Authentication, token, and account-state behavior

- Login checks the account status and verifies the password without revealing whether the email exists. Only `ACTIVE` can obtain a token. `PENDING`, `REJECTED`, `DISABLED`, missing users, and invalid passwords use the same generic response/status.
- `GET /api/auth/me`, all REST dependencies, and WebSocket authentication accept only `ACTIVE`. `/me` remains the sole frontend source of identity and role; the frontend must not decode token claims. Pending users never receive operational sessions.
- Because every REST request currently reloads its user from PostgreSQL, changing status to `DISABLED` blocks subsequent HTTP requests using an already-issued token. The token is not a session row and does not have immediate server-side revocation.
- The current WebSocket checks the account only during its first-frame authentication. A status change does not itself close an already established socket. Before account-management implementation is approved, choose and implement a bounded revocation rule (e.g. server-managed connection close on account-state events or periodic DB revalidation). Do not describe current deactivation as immediately terminating existing WebSocket sessions.
- No email verification, password reset, refresh token, server logout, session inventory, or account recovery infrastructure was found. Email verification is explicitly deferred until delivery/provider capability, abuse controls, and verification-token lifecycle are designed.

## Frontend design

- Keep `/login`; add `/register` with full-name/email/password/confirmation inputs, accessible validation, no role control, and no credentials retained after submit. Use the dark industrial styles and avoid exposing whether an email is already registered.
- On the generic accepted response, show a separate “Request received” page explaining administrator review is required and that sign-in is available only after approval. Phrase it so duplicate addresses are not confirmed as existing.
- Pending/rejected/disabled login failures remain generic. A safe neutral hint may say “Access may require administrator approval or reactivation; contact your PortSync administrator” without stating the submitted email’s account state. Do not mint a frontend identity or session for pending users.
- Add an administrator user-management page only for verified `ADMIN` identity. Route and navigation remain hidden while identity is loading/unavailable and for every other role; backend `ADMIN` checks remain authoritative. Provide pending list, account status, approve with explicit role selection, reject confirmation, and active-account deactivation confirmation. Never put credentials in a list or detail view.
- Require explicit confirmation for approval/rejection/deactivation, announce results/errors accessibly, preserve pagination, and display a clear status label independent of color. Do not add a client-side self-approval bypass; API enforces transition and actor/target rules.
- Exact UI copy, whether registration is enabled in all deployments, and whether an operator may register without an invitation remain product decisions. No email verification screen should be designed before email infrastructure exists.

## Security controls and audit

- Public body accepts no role/status/active/user ID. Use existing `hash_password` (Argon2) and generic duplicate responses. Password and confirmation must be excluded from structured request logging, traces, exceptions and audit details.
- Apply rate limiting to login and registration. No dedicated rate-limiting service/configuration was identified. Decide deployment edge/proxy controls and per-source/per-account policies, including behavior across API replicas; do not rely solely on an in-process counter or Redis as authoritative account state.
- Add transactional audit event types for `USER_REGISTRATION_REQUESTED`, `USER_APPROVED`, `USER_REJECTED`, `USER_ROLE_CHANGED`, `USER_DEACTIVATED` (and `USER_REACTIVATED` only if approved). Include actor ID, target user ID, event timestamp, old/new role/status and non-sensitive decision metadata. Never include password, hash, token, or full request body. For public creation, actor is null because there is no authenticated user. Persist the account transition and event atomically; rollback both on failure.
- `Event` already has nullable actor FK and JSONB details. Its current append-only guarantee is documented architecturally but no event immutability enforcement was found in the inspected migrations. Before using it as a security audit trail, verify the production database role cannot update/delete events or add a separately reviewed enforcement mechanism.
- Keep administrator bootstrap controlled and out of public routes. Remove local placeholder secrets from production configuration; no source default password should exist.

## Decision register

| Area | Classification | Current assessment / next decision |
|---|---|---|
| Password hashing | CONFIRMED | Reuse Argon2 `hash_password` / `verify_password`; no plaintext storage. |
| Backend identity | CONFIRMED | Bearer token is resolved against PostgreSQL; `/api/auth/me` is authoritative. |
| Role vocabulary | CONFIRMED | Existing five roles only; exact server-side checks, no hierarchy. |
| Existing account behavior | CONFIRMED | Current rows map `active=true` to active access and false to denied access. |
| Public registration role | CONFIRMED | Must not be accepted from requester; new record is PENDING. |
| Lifecycle status model | PROPOSED | Add PENDING/ACTIVE/REJECTED/DISABLED on existing user; migration/backfill and legacy `active` compatibility must be designed. |
| Pending/rejected role storage | PROPOSED | Nullable role until an authorized approval assigns one; enforce role for ACTIVE. |
| Email canonicalization | PROPOSED | Trim and lowercase to match existing create/login behavior; preflight normalized collisions before adding DB-level normalized uniqueness. |
| Duplicate-registration response | PROPOSED | Same generic 202 body for existing/new address; owner to approve enumeration/usability trade-off. |
| Registration email verification | DEFERRED | No email delivery capability found; no claim of address ownership. |
| Login status response | PROPOSED | Generic 401 for pending/rejected/disabled/missing/incorrect password. |
| Deactivation and REST tokens | CONFIRMED | Current per-request DB lookup can reject later REST requests once status/active is changed. |
| Existing WebSocket revocation | MISSING | Current handshake-only status check cannot terminate established connections; choose bounded revocation/revalidation mechanism. |
| Account approval authority | PROPOSED | Exact ADMIN route guard; decide whether ADMIN grants ADMIN, self-change, last-admin, and reactivation rules. |
| Audit events | PROPOSED | Use `record_event` and atomic transaction; verify database append-only enforcement. |
| Production signing secret | MISSING | Settings fall back to the literal `local-development-only`; require a production secret and fail startup if absent/weak before account rollout. |
| Rate limits | MISSING | No dedicated control located; define edge/backend policy and deployment scope before public rollout. |
| Password policy | MISSING | Current non-empty-only validation is insufficient; approve strength, max input size, and Unicode/length semantics. |
| Email validation | MISSING | Existing `@` shape check is inadequate; pick validator/dependency and normalization policy. |
| Frontend registration/admin views | PROPOSED | Add only after API and role/status lifecycle contract approval. |

## Implementation sequence after design approval

1. Resolve decisions above, especially email uniqueness/collision handling, password limits, admin role grant/last-admin policy, rate limits, and socket revocation.
2. Write shared request/response schemas and API contract first.
3. Add an Alembic migration for status, role nullability, constraints, existing-row backfill, and normalized uniqueness only after collision preflight. Preserve existing production accounts and bootstrap behavior.
4. Update login, `/me`, REST and WebSocket status enforcement together; add admin transitions, transactional audit events, race-safe uniqueness and tests.
5. Add frontend registration/pending and admin management views using verified `/me` identity. Keep pending users unauthenticated and all operational routes protected server-side.
6. Run migration compatibility checks and tests against existing accounts, duplicate/case-normalized emails, concurrent registrations, account transitions, token deactivation, WebSocket revocation, authorization, audit atomicity, and secret-free logs before enabling public registration.

## M4.8.2 backend implementation and verification

- Alembic revision `0004_user_account_lifecycle` adds `account_status` with `PENDING`, `ACTIVE`, `REJECTED`, and `DISABLED`; backfills existing `active=true` accounts to `ACTIVE` and `false` accounts to `DISABLED`; makes `role` nullable only for non-active accounts; preserves `active` as a compatibility projection constrained to match status; adds status lookup and case-insensitive normalized-email uniqueness using `lower(btrim(email))`. It fails before changing rows if existing values collide after trim/lower normalization. Existing identities and role values are preserved; email text is normalized to the existing application convention.
- `POST /api/auth/register` accepts only name, email, password, and confirmation; validates and normalizes email, applies a 12–128 character password length bound, hashes through the existing Argon2 function, creates PENDING with null role/inactive projection, records `USER_REGISTRATION_REQUESTED`, and returns the same generic `202` for existing and new normalized addresses. No token is issued.
- Redis-backed fixed-window rate limits are applied to login and registration. Defaults are registration 10/IP and 3/normalized email per hour; login 30/IP and 10/normalized email per 15 minutes. All limits/windows are validated settings. If Redis is unavailable, auth requests fail closed with `503`; identifiers are HMAC-hashed in Redis keys and are not logged. `request.client.host` is the IP source; proxy-header trust and deployment-specific limits remain operational configuration concerns.
- M4.9.3 uses a shared process-local Redis connection pool bounded by `AUTH_RATE_LIMIT_REDIS_MAX_CONNECTIONS` (default 32, accepted range 1–256). Pool exhaustion and Redis command/connection errors remain fail-closed `503` responses. Safe server logs contain the fixed operation name, login/register action, exception class, allowlisted error category, and a best-effort Redis reachability result; raw exception messages, keys, identifiers and connection details are omitted. `GET /api/health/ready` only checks Redis `PING`, so readiness does not prove that the application credential is permitted to run the limiter's `EVAL` script or its `INCR`, `TTL`, and `EXPIRE` commands. Redis ACL configuration must permit those commands; this implementation calls `EVAL` directly and does not require `EVALSHA`. The Lua script repairs a counter lacking an expiry after a transient prior script error. A persistent ACL denial remains an operational failure and is not bypassed.
- Login, bearer resolution, `/api/auth/me`, and WebSocket authentication require account status ACTIVE and the consistent `active` projection. Pending/rejected/disabled states use the same generic login `401`. Existing signed token format and Argon2 verification remain unchanged. Authenticated HTTP requests reload status from PostgreSQL. WebSocket sessions revalidate status at subscription and every 30 seconds; after disablement an established socket closes at the next recheck.
- Existing ADMIN user routes now filter by `account_status`; explicit approve, reject, deactivate and reactivate actions require exact ADMIN. Approval assigns one existing role and activates atomically; reject/deactivate/reactivate update status and `active` together. Role edits remain admin-only and audited. A PostgreSQL transaction-scoped advisory lock serializes account lifecycle changes that could remove the last active ADMIN. Last active administrators cannot be disabled or demoted, self-approval/rejection is rejected, and unapproved users cannot receive roles via generic update. Admin-provisioned account creation and first-admin bootstrap remain available and create ACTIVE users.
- Account transition events (`USER_APPROVED`, `USER_REJECTED`, `USER_ROLE_CHANGED`, `USER_DEACTIVATED`, `USER_REACTIVATED`) are written in the same transaction as the change. Registration events carry no email/password. Validation errors omit rejected input values globally to prevent password echo. Production `APP_ENV=production|prod` now refuses the known local signing-secret placeholders or values shorter than 32 characters.
- Migration is additive and rollback refuses if PENDING/REJECTED or role-null rows cannot be represented by the legacy schema. Reverting email normalization is intentionally not attempted.
- Verification on a fresh disposable PostgreSQL database: all migrations through `0004_user_account_lifecycle` applied; migration backfill preserved existing roles and active/disabled state, and normalized-email collision preflight aborted without changing rows. Focused account/auth/admin-bootstrap/WebSocket tests passed (32); full backend suite passed (259). Python compilation, OpenAPI route generation, backend Docker build, and `git diff --check` passed. Redis limiter behavior was unit-tested with mocks; no production Redis or production database was contacted.

### Remaining limits and decisions

- No email verification, password reset, or user notification service exists. Registration does not prove email ownership; duplicate users receive a non-enumerating generic response.
- The 12-character minimum/128-character maximum and Redis rate-limit defaults are explicit initial security defaults, not operations-derived values; security owners may revise them through reviewed configuration/policy changes.
- `AUTH_SECRET` has a production validator, but deployment secret provisioning still needs operational verification. The configured values must be unique, random and stored by the deployment secret manager.
- Account lifecycle events use the existing `Event` append convention; database-level immutability permissions were not established in this milestone.
- The frontend registration and administrator account-management pages are implemented in M4.8.3 (details recorded below). Backend authentication and authorization remain the security boundary.

## M4.8.3 registration and account-management frontend

- Added `/register` using only `POST /api/auth/register` with the documented `name`, `email`, `password`, and `password_confirmation` body. Client validation mirrors backend bounds and confirmation; server validation errors are shown without echoing submitted values. A successful or generic duplicate response shows pending approval and a sign-in link without creating a browser session.
- Login retains the backend's generic 401 behavior for pending, rejected, disabled, and invalid credentials; explanatory text says accounts must be active without revealing a specific account state.
- Added `/accounts` for backend-verified ADMIN users only. It lists users through `GET /api/users?account_status=...`, shows status and role, and calls the existing approve/reject/deactivate/reactivate routes. Approval requires an explicit existing role selection. Actions require browser confirmation, serialize submissions, and refresh the current filtered page after success. Exact role gating controls navigation and route content; `PORT_OPERATOR` optimization gating is unchanged.
- These interfaces do not replace backend authorization. No email confirmation/notification, password recovery, or public state-specific account lookup was added.
- Verification: focused registration/account/API/login/routing tests passed (58); final full frontend suite passed (279 tests across 28 files); `npx tsc -b`, `npm run build`, and `git diff --check` passed. No Playwright runner/configuration is declared in `frontend/package.json`; the available browser MCP also could not connect to Chrome at `127.0.0.1:9222`, so no browser E2E run was completed.
