# Local academic demonstration

Use Docker Compose with Linux containers, shell and Python 3. Run commands from the repository root. The launcher pins project `portsync-academic` and reads `.env.academic`. Standard Compose uses project `portsync` and its own `.env`.

```sh
scripts/academic-demo secrets    # first setup only
scripts/academic-demo up        # builds existing Dockerfiles, checks identity, migrates and waits
scripts/academic-demo accounts   # provisions missing accounts and checks each login
scripts/academic-demo ps
```

The secrets command creates an owner-readable/writable gitignored file with random, independent values. It refuses to overwrite an existing file. Keep a private backup with the demo volume. Losing or regenerating the file breaks access to the existing instance. Use a private editor to retrieve the password for a role and enter it on the [demo login page](http://127.0.0.1:25173/login).

| Login | Key in `.env.academic` |
|---|---|
| `admin@academic.example.test` | `DEMO_ADMIN_PASSWORD` |
| `port-operator@academic.example.test` | `DEMO_PORT_OPERATOR_PASSWORD` |
| `yard-operator@academic.example.test` | `DEMO_YARD_OPERATOR_PASSWORD` |
| `customs-dispatch@academic.example.test` | `DEMO_CUSTOMS_DISPATCH_PASSWORD` |

The other required file keys are `DEMO_PG_ADMIN_PASSWORD`, `DEMO_DB_PASSWORD`, `DEMO_AUTH_SECRET` and `DEMO_INSTANCE_ID`. The launcher generates URI-safe credentials. Keep the file private and use the generated values consistently. Avoid exporting overrides for these keys. Account passwords reach the initializer on stdin. The frontend receives only its relative API path and project-local proxy target.

The administrator uses the existing audited bootstrap. Each operator registers, receives administrator approval, signs in, and calls `/api/auth/me`. A repeated run verifies the stored password, lifecycle state and role. A matching pending registration can resume approval. A password mismatch, rejected/disabled account or conflicting role stops initialization for investigation. The launcher does not rotate credentials. Normal login/registration rate limits apply on every run.

## Isolation and verification

The browser connects to frontend port 25173. Its `/api` proxy targets the demo backend. The backend also publishes loopback port 28000. PostgreSQL, Redis and Mosquitto run only on the project's internal network and have project-owned volumes. Only frontend and backend attach to the additional web bridge. The local broker uses the repository's development listener. The demo defines no hosted service URLs or device integrations.

Compose sets `APP_ENV=academic-demo`, `ACADEMIC_DEMO=true` and the instance UUID explicitly. Settings require the dedicated PostgreSQL target, Redis URL and MQTT host/port. The PostgreSQL image's empty-volume initializer stamps the database with the UUID as a database-owner comment. The separate non-superuser `academic_app` login can migrate the application schema. It does not own the database or its identity marker. Every new academic application and Alembic connection checks database name, authenticated role and stored marker. Offline academic migrations are refused. The existing four application migrations run on startup.

```sh
curl -fsS http://127.0.0.1:28000/api/health/live
curl -fsS http://127.0.0.1:25173/api/health/ready
python3 scripts/test-academic-demo.py
```

The integration check expects both local stacks running on their documented ports and the four demo accounts already provisioned. It checks credentials, roles, access denials, repeat initialization, wrong-marker rejection, proxy routing and Redis/network isolation. It makes normal demo logins and uses a short-lived demo Redis key. Repeated checks within a rate-limit window may return 429. Wait for expiry before retrying.

## Shutdown and restart

```sh
scripts/academic-demo stop       # stop just the demo services
scripts/academic-demo up         # restart and wait for health
scripts/academic-demo down       # optional, removes demo containers and networks, keeps named volumes
```

Restart after either shutdown with `scripts/academic-demo up` and the original `.env.academic`. Removing volumes destroys the demo database and its marker. The standard stack has separate [startup instructions](../../README.md#start-the-standard-local-stack).

## R2 handoff

Start any academic fixture command with `app.core.database.require_academic_database()` before writes. Use the guarded engine, idempotent records and audit events. Specify a separately reviewed contract for synthetic duration assumptions, including source, units, version, validity and visible synthetic labels in proposal results. Keep the existing duration-profile approval and live eligibility rules intact. Verify one single-resource proposal through the browser and prove that the same synthetic assumptions are rejected outside the demo. R1 contains no scheduling fixtures, measurements or executable plans.
