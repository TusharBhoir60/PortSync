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

## Seed the R2 scenario

Run these commands from the repository root after provisioning the R1 accounts.

```sh
scripts/academic-demo up
scripts/academic-demo fixture
```

If the demo is new, run `scripts/academic-demo accounts` after startup and before the fixture command. The fixture prints the saved UTC window, job IDs and duration profile version. It checks the database identity before writing and creates the dataset and audit records in one transaction. A repeat prints the saved manifest without editing records. Conflicting IDs or scheduling ranges abort the transaction. Resolve conflicts explicitly and rerun the command.

## Browser walkthrough

1. Sign in as the academic port operator at [the local demo](http://127.0.0.1:25173/login). In the Operations Center, check the terminal schematic and current counts. The fixture has four available cranes, three active visits and eight pending jobs.
2. Open Jobs and follow job 1 to container `ACA-C01`, visit 1 and vessel 1. The separate Vessels, Visits, Containers, Yard and Dispatches views expose the persisted records.
3. Check the fixture manifest and current job release, readiness and deadline times. Choose a current or future horizon inside the manifest bounds and leave enough time for the staging intervals. Review job deadlines before reusing a renewed window.
4. Open Optimization. Select the manifest's jobs and enter the horizon in the browser timezone shown under the fields. The request converts those times to UTC. For the December 5, 2026 acceptance run, 18:00–19:00 UTC was 23:30 on December 5 to 00:30 on December 6 in Asia/Kolkata. Choose fresh times for later runs.
5. Select **Check eligibility**, include the eligible jobs, and select **Request optimization proposal**. The run used a two-second budget, maximum 32 jobs, seed 0 and one search worker. RB1 and RB2 were candidates for all eight jobs.
6. Inspect the returned UTC horizon, solver status, independent validation, counts and assignment rows. The academic result shows `ACADEMIC_SNAPSHOT`, the profile ID and version, and `SYNTHETIC` for each duration. Use an assignment's job ID in the Jobs view to follow its operational links. The proposal banner shows that execution feasibility is `NOT_EVALUATED`.

A failed eligibility recheck keeps the job selection and clears the previous eligibility and proposal. Use **Retry eligibility check** before selecting jobs for another proposal. A page reload keeps the signed-in session and reloads the job list with an empty planning form.

7. For single-job synthetic proposals (`x-academic-proposal` header present), R5 exposes **Approve academic plan** to `PORT_OPERATOR`. Approving the plan creates a persisted `APPROVED` plan and `ACTIVE` bay reservation without emitting equipment or gate commands.
8. Open `/jobs/<job_id>` as `PORT_OPERATOR` to drive the per-plan logical simulation clock (`Advance simulated time`, `Start simulated job`, `Complete simulated job`, or `Cancel planned job` while `PLANNED`). Generic job edit/readiness/cancel actions are disabled while an academic assignment is `PLANNED` or `ACTIVE`.
9. After simulated completion, sign in as `CUSTOMS_DISPATCH`, create a pending `RAIL` dispatch for the same cleared container and staged bay, and confirm **Confirm simulated rail handoff** on `/dispatches/<dispatch_id>` to mark both dispatch and container `DISPATCHED` and decrement yard slot occupancy if assigned.

For detailed R4/R5 operational rules, see the [R4 operational workflow and API matrix](operational-management.md) and the [R5 academic rail execution guide](../modules/academic-execution.md).

## Academic duration policy

The fixture uses a 180-second illustrative rail staging interval. Its `DRAFT` profile has provenance `SYNTHETIC`, source `SYNTHETIC:academic-rail-staging-v1`, operation and capability `ACADEMIC_RAIL_STAGE`, and role `RAIL_BAY`. Eligibility requires the matching profile to cover the full requested horizon. The bay capability grants and availability windows must also cover each assignment. The solver is limited to proposals for this single resource role. The interval provides no measured duration or execution feasibility evidence.

The exception requires R1's verified academic database and runtime. Standard and production eligibility accept only approved measured or approved-study durations. The existing profile approval route continues to reject synthetic profiles. Optimization requests use version `1.1` to receive the assignment's `duration_provenance` and support academic snapshot metadata. Standard version `1.0` requests keep their previous result shape.

## Renew an expired window

```sh
scripts/academic-demo refresh-expired
```

After the saved seven-day window ends, this command appends a new profile version, bay grants and availability windows. It preserves the prior rows and all job, container, resource and dispatch edits, including dates and statuses. It refuses renewal if an earlier grant or availability window was revoked, cancelled or changed. Conflicting ranges abort the transaction. Review any changed records or expired job deadlines explicitly before reusing the jobs. The proposal objective may assign after a deadline and reports tardiness.
