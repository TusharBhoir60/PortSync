# PortSync service health checks

PortSync exposes two health probes through the existing API:

- `GET /api/health/live` reports whether the FastAPI process can serve requests. It does not assert that dependencies are ready.
- `GET /api/health/ready` checks PostgreSQL (`SELECT 1`), Redis (`PING`), and MQTT (a broker connection). It returns HTTP 200 with `status: ok` only when all three checks succeed. If any check fails, it returns HTTP 503 with `status: degraded` and an individual `ok` or `unavailable` value for each dependency.

The frontend calls the readiness endpoint without bearer authentication using its configured API base. Local development defaults to same-origin `/api`; Vite proxies that path to `API_PROXY_TARGET`, and Docker Compose sets the target to `http://backend:8000`. The readiness payload can be returned directly or in the standard API error envelope; the frontend extracts dependency details from either form.

The shared shell polls readiness once on mount and again 30 seconds after each completed check. Each request has a five-second client timeout. The sequential timer avoids overlapping probes; unmount aborts the current request and clears the next timer. A dependency outage remains visible as Degraded until a later successful check. A network failure is Unreachable, while an unrecognized response is Unknown. The frontend does not convert failed checks into Ready.

## Local verification procedure

With the Compose stack running, request liveness and readiness directly from the backend and through the frontend `/api` proxy. A controlled dependency check may stop one local dependency briefly, confirm that readiness returns 503 with that dependency marked unavailable while liveness remains 200, and then restart the same service and verify readiness returns to 200. Do not reset volumes. This procedure verifies local integration only; it does not establish production availability or service-level objectives.

## M4.9.1 verified behavior

On the local Compose stack, PostgreSQL, Redis, and Mosquitto were healthy and readiness returned all three dependencies as `ok`. During a temporary Redis stop, liveness remained 200, readiness returned 503 with PostgreSQL and MQTT `ok` and Redis `unavailable`, both directly and through the frontend proxy. After starting the same Redis container, readiness returned 200 with all three dependencies `ok`.

The frontend's prior readiness hook made only one request on mount. If that request saw a transient degraded response, the displayed state could remain Degraded indefinitely. It now repeats bounded checks every 30 seconds so the status can recover when the dependency does.

## M4.9.2 local Compose deployment evidence

The local verification rebuilt and ran backend image `sha256:b5213cf1bedeaaa15d4be3e30e79c62164fada55a67094e31c8b8962f82e8cc` and frontend image `sha256:be697ae958ca687e48849609b662909d8b10fb1a2a40416b439381c2ed66e102`. Only the backend and frontend application containers were recreated. PostgreSQL, Redis, and Mosquitto containers were left in place; no volume reset or cleanup was performed.

After deployment, backend liveness and frontend access returned HTTP 200. Direct backend readiness and readiness through the frontend proxy returned HTTP 200 with PostgreSQL, Redis, and MQTT `ok`; Compose reported PostgreSQL, Redis, Mosquitto, and backend healthy. The Alembic database revision was `0004_user_account_lifecycle`.

In an authenticated browser session, Redis was stopped briefly. Direct readiness returned HTTP 503 with PostgreSQL and MQTT `ok` and Redis `unavailable`; liveness remained HTTP 200. The frontend header rendered **Degraded**. Redis was started again, and the header returned to **Ready** through the existing polling cycle without a page reload. Readiness returned HTTP 200 with every dependency `ok`. Redis was not left stopped.

The same deployment exposed an operational-list pagination count defect: ORM list rows were correctly filtered and paged but `with_entities(func.count())` omitted the FROM source for simple queries, so totals appeared as one. The shared helper now uses `Query.count()`. A PostgreSQL API regression test covers multi-page totals, filtered totals, and empty results; the full backend suite passed after the fix. The local application currently contains no jobs or dispatches, so the optimization UI had no authoritative job to submit and a real solver proposal was not exercised by this deployment check. This record is local evidence only; it does not establish production availability.
