# Hosted evaluator preview and release

The submitted entry point is `https://port-sync-three.vercel.app/login`. Regular sign-in, registration, approvals and session restoration use the existing same-origin `/api` rewrite to `portsync-i193.onrender.com`. **Explore Interactive Demo** opens a short-lived session against a second HTTPS API. The same Vercel build supports both. Only public URLs belong in Vite variables.

## Hosting and cost decision

Use the existing Vercel project and a separate **Render Free** evaluator API with **Neon Free**, **Upstash Free** and **EMQX Serverless** at a spend limit of zero. Check each account's free plan before provisioning. Keep payment methods, automatic upgrades and paid overages off. The existing Render account API continues to use its own credentials and data.

Render counts both free web services against the workspace's shared **750 hours/month**. After 15 minutes without inbound traffic a free service sleeps, and the next request can take about one minute. Render can suspend services on exhausted bandwidth or compute and restrict heavy outbound traffic. Neon Free includes **100 CU-hours, 1 GB storage and 5 GB public transfer per project**, and suspends idle compute after five minutes. Upstash Free includes **one database, 500,000 commands and 10 GB bandwidth per month**. Verify Vercel usage and Hobby eligibility in the existing project's dashboard. Exhausted quotas can interrupt access. [Render free limits](https://render.com/docs/free) · [Neon plans](https://neon.com/docs/introduction/plans) · [Upstash Free](https://upstash.com/pricing/redis) · [Vercel Hobby](https://vercel.com/docs/plans/hobby)

## Create Neon and Upstash

1. In the Neon Console, confirm the organization is on **Free**, then select **New Project** and name it `portsync-evaluation`. Choose a nearby region. Under **Roles**, create `evaluator_owner` and store its generated password. Under **Databases → New database**, create `portsync_academic` owned by `evaluator_owner`. This project is exclusively for the synthetic fixture. [Neon roles](https://neon.com/docs/manage/roles) · [Neon databases](https://neon.com/docs/manage/databases)
2. Under **Connect**, select `evaluator_owner` and `portsync_academic` and turn **Connection pooling** off. Follow the diagnostic and bootstrap steps below using that exact direct hostname.
3. In Upstash Console, choose **Redis → Create Database → Free**. Name it `portsync-evaluation`, choose a nearby primary region, and keep auto-upgrade off. From **Details → Connect**, record the native Redis TCP hostname and password for the `default` user. Use the `.upstash.io` hostname, port `6379`, and TLS. The application's Lua limiter uses the TCP endpoint. [Upstash TCP and command compatibility](https://upstash.com/docs/redis/overall/compatibility)

### Diagnose and initialize the evaluator database

From the repository root, use Python 3.12 with the backend dependencies and a system CA bundle. Set `EVAL_NEON_HOST` to the direct hostname. Set `EVAL_INSTANCE_ID` to the UUID already chosen for this database. For a new database use `EVAL_INSTANCE_ID=$(python3 -c 'import uuid; print(uuid.uuid4())')` and save it for Render. Run:

   ```sh
   PYTHONPATH=backend backend/.venv/bin/python -m app.initialize_evaluator \
     --host "$EVAL_NEON_HOST" --instance-id "$EVAL_INSTANCE_ID" \
     --ca-file /etc/ssl/certs/ca-certificates.crt --check-only
   ```

The read-only check prompts for the owner password and reports only booleans. If `marker_present=false`, `role_exists=false`, and `schema_empty=true`, repeat the command without `--check-only` once to obtain the operation and SQLSTATE. Enter the new `academic_app` password at the hidden prompts. Use at least 20 random characters from a password manager. The code requires verified TLS, sends the password as a bound value and checks PostgreSQL logging settings. The same SQL path works with a direct TLS endpoint and trusted CA for an isolated Render or standard PostgreSQL database. [Neon roles](https://neon.com/docs/manage/roles) · [Neon extensions](https://neon.com/docs/extensions/pg-extensions)

- **Connection or ownership/state check.** Confirm the direct hostname, certificate trust, database name, authenticated login and owner in the evaluator project's dashboard.
- **Credential logging check.** Review the database's logging settings. Use the scoped Neon CLI path below if the settings prevent supplying a credential safely.
- **Application role creation or transaction commit.** Run `--check-only` again before retrying. Neon forwards role changes to its control plane during pre-commit, and an HTTP failure there can produce `XX000`. The code and SQLSTATE alone do not establish which provider validation failed. If the database is still empty and unmarked, follow the scoped CLI path. If the marker already matches and the role is restricted, verify an `academic_app` login before proceeding. Stop on a different marker or a partially initialized state and inspect the evaluator branch. [Neon pre-commit source](https://github.com/neondatabase/neon/blob/fa504217c61bbcaf5c512d75830564541f917f8f/pgxn/neon/neon_ddl_handler.c#L532-L538)
- **Extension, grants or database comment.** Check the named operation and SQLSTATE with the evaluator database owner. Preserve the role restrictions and the owner-controlled marker. `--check-only` reports extension and marker state without echoing their contents.

### Use a scoped Neon CLI role

Use this alternative when Neon rejects the role step or its commit. It separates role and password provisioning from the initializer transaction. The current official CLI creates a scoped role as the database owner, replaces the temporary password through the Neon API, and enables login only after applying the generated password. It can still encounter provider SQL errors. The default CLI role access is administrative. [Neon CLI roles](https://neon.com/docs/cli/roles) · [Neon scoped role implementation](https://github.com/neondatabase/neon-pkgs/blob/f0b0e41e8728976b9f9d5e7e8f9779e6e067cf60/packages/sdk/src/neon/resources/roles.ts#L252-L363)

1. Use the current `neon` CLI from Neon's installation guide. Confirm `neon roles create --help` lists `--access`, `--database` and `--schema`. Sign in with `neon login`. Set `EVAL_NEON_PROJECT` and `EVAL_NEON_BRANCH` from the dedicated evaluator project. Start only from an empty unmarked database without an existing `academic_app` role.
2. Create the scoped role. Suppress CLI output because the command can print its generated credential. If it fails, run `--check-only` and inspect the evaluator branch in the Neon Console before retrying.

   ```sh
   neon roles create --project-id "$EVAL_NEON_PROJECT" --branch "$EVAL_NEON_BRANCH" \
     --name academic_app --access read_write --database portsync_academic --schema public \
     >/dev/null 2>&1
   ```

3. Retrieve the generated password through **Neon Console → Connect**, selecting the branch, database and `academic_app` with pooling off. Keep it in a password manager or enter it directly as a secret in Render. Use the initializer's read-only check again. Expect `role_exists=true`, `role_restricted=true`, `marker_present=false`, and `schema_empty=true`. Then run:

   ```sh
   PYTHONPATH=backend backend/.venv/bin/python -m app.initialize_evaluator \
     --host "$EVAL_NEON_HOST" --instance-id "$EVAL_INSTANCE_ID" \
     --ca-file /etc/ssl/certs/ca-certificates.crt --use-existing-role
   ```

   This mode prompts only for the owner password. It refuses roles with administrative attributes, role memberships, or database ownership. It grants the existing database and public schema permissions needed for migrations, installs `btree_gist`, and stamps the UUID atomically. The previously provisioned role remains if this transaction fails.
4. Run `--check-only` once more. Expect `marker_matches=true`, `role_restricted=true`, and `extension_installed=true`. Verify an `academic_app` login at the direct endpoint with the generated password at the psql prompt:

   ```sh
   PGGSSENCMODE=disable PGSSLMODE=verify-full PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt \
     psql -X -W -h "$EVAL_NEON_HOST" -U academic_app -d portsync_academic \
     -c "SELECT current_user = 'academic_app' AS application_login;"
   ```

   Then proceed to the Render configuration and the guarded migration and fixture command below. Keep the owner credential outside Render.

## Create the Render Free evaluator backend

1. Configure EMQX below. In Render select **New → Web Service**, choose the PortSync repository and `feat/hosted-evaluator-access`, and name the service `portsync-evaluation-api`. Select **Free**, **Docker**, a nearby region, root directory `backend`, Dockerfile `./Dockerfile`, and **Auto-Deploy → Off**. Use one process. Set **Settings → Health Checks → Health Check Path** to `/api/health/live`. Render's frequent platform probes should check process liveness. Verify dependencies separately with `/api/health/ready`. [Render Docker](https://render.com/docs/docker) · [Render health checks](https://render.com/docs/health-checks)
2. Under the new service's **Environment** tab set these values. URL-encode the passwords and use a signing secret specific to the evaluator.

   | Variable | Evaluator value |
   | --- | --- |
   | `APP_ENV`, `ACADEMIC_DEMO`, `EVALUATOR_ACCESS` | `academic-demo`, `true`, `true` |
   | `DEMO_INSTANCE_ID`, `AUTH_SECRET` | The UUID used by the owner script and a new random signing secret of at least 32 characters |
   | `EVALUATOR_NEON_POSTGRES_HOST` | Exact direct `ep-….<region>.aws.neon.tech` or Azure Neon hostname |
   | `DATABASE_URL` | `postgresql+psycopg://academic_app:<encoded-password>@<neon-host>:5432/portsync_academic?sslmode=verify-full&sslrootcert=/etc/ssl/certs/ca-certificates.crt` |
   | `EVALUATOR_UPSTASH_REDIS_HOST` | Exact `<endpoint>.upstash.io` hostname |
   | `REDIS_URL` | `rediss://default:<encoded-password>@<upstash-host>:6379/0?ssl_cert_reqs=required&ssl_check_hostname=true` |
   | `AUTH_RATE_LIMIT_REDIS_MAX_CONNECTIONS` | `8` |
   | `EVALUATOR_ALLOWED_ORIGINS` | Initially `[]`. Add the exact Vercel preview HTTPS origin after Vercel assigns it. Use a JSON array and omit trailing slashes. |
   | `MQTT_HOST`, `MQTT_PORT`, `MQTT_TLS`, `MQTT_USERNAME`, `MQTT_PASSWORD`, `MQTT_CA_FILE` | See broker configuration below. |

   Both endpoints require certificate and hostname verification. Leave both `EVALUATOR_RENDER_*` variables unset in this mode. The private Render configuration and local Compose retain their own settings. The database guard checks the database name, login and UUID on each new connection.
3. For the first manual deployment of the dedicated evaluator service, use this **Docker Command** to apply Alembic revisions `0001` through `0005` and initialize the synthetic fixture:

   ```sh
   sh -ec 'python -m app.academic_demo check && alembic upgrade head && python -m app.academic_fixture && exec uvicorn app.main:app --host 0.0.0.0 --port "$PORT"'
   ```

   The fresh evaluator fixture uses one disabled, roleless attribution record for scheduling foreign keys. Hosted session issuance checks that this is the sole account. Run the fixture command again to reuse the manifest. The evaluator replays the original window. For subsequent deploys use the runtime-only command below. Apply future schema changes as separately reviewed evaluator migrations.

   ```sh
   sh -ec 'python -m app.academic_demo check && exec uvicorn app.main:app --host 0.0.0.0 --port "$PORT"'
   ```

4. Check `/api/health/ready` directly over HTTPS. Expect HTTP 200 with PostgreSQL, Redis and MQTT all `ok`. Confirm the fixture contains **27 resources, 3 vessels, 3 visits, 12 containers, 8 yard slots, 8 pending jobs and 3 pending dispatches**. One capability, two rail-bay links, eight job requirements, two availability windows and one draft `SYNTHETIC` profile support 180 simulated seconds on RB1 and RB2.

   The API reuses PostgreSQL and Redis connections. The evaluator UI checks readiness once per shell load without periodic polling. Leave uptime pingers off so Render and Neon can sleep. The login page allows 90 seconds for the initial demo request and explains the wake-up delay. Use the Render **Metrics** tab to check memory after solving all eight jobs on the deployed Free instance.

## Broker configuration

An authenticated MQTT **CONNECT** is sufficient for the current readiness probe. It publishes and subscribes to zero topics. One free option is EMQX Cloud Serverless. At **Deployments → New → Serverless** choose the region and set **Spend Limit = 0**. The free allowance is one million session minutes and 1 GB traffic per month. Exhausting the allowance stops the service. Confirm account deployment quotas before requesting an additional tenant. [EMQX setup](https://docs.emqx.com/en/cloud/latest/connect_to_deployments/deploy_mqtt_broker.html) · [Spend limit](https://docs.emqx.com/en/cloud/latest/deployments/spend_limit.html)

1. From the broker **Overview**, copy its assigned DNS hostname and download its server CA certificate. Use TLS on port **8883**. Use the actual hostname for certificate verification and SNI.
2. In **Access Control → Client Authentication**, create a unique username and password for each backend health probe. In **Client Authorization**, give each probe a username-specific **Deny / Publish & Subscribe** for `#` and `$SYS/#`; ensure no preceding rule grants topic access. On a fresh dedicated tenant, add the all-users fallback deny as well. Preserve unrelated clients' ACLs on an existing broker. Give any future telemetry device its own separately scoped credentials. [EMQX authorization](https://docs.emqx.com/en/cloud/latest/deployments/default_authz.html)
3. On the backend using that probe, set `MQTT_HOST=<broker DNS>`, `MQTT_PORT=8883`, `MQTT_TLS=true`, `MQTT_USERNAME=<probe user>`, and `MQTT_PASSWORD=<probe secret>`. The client verifies server certificates and hostname. If the system trust store does not contain the broker CA, add its PEM in **Render → Environment → Secret Files** as `mqtt-ca.pem` and set `MQTT_CA_FILE=/etc/secrets/mqtt-ca.pem` on an R5.2 build. The existing R5 backend uses system trust only. For recovery on that build, use a chain trusted by its image or separately release the CA-file support before selecting a private CA. Confirm readiness on the appropriate service after its owner applies the configuration.
4. Browser clients never receive broker credentials. For ordinary accounts, set Vercel's public `VITE_RESOURCE_WS_URL=wss://portsync-i193.onrender.com/api/ws/resource-state`. Render accepts the WebSocket upgrade directly. The account bearer travels in the first protocol frame. Verify **Resource events: Live** after normal sign-in. The academic viewer explicitly displays **Snapshot only** and reloads persisted resources through its own REST API. [Render WebSockets](https://render.com/docs/websocket)

## Prepare and verify the Vercel preview

1. Open the **existing** Vercel project that owns `port-sync-three.vercel.app`. Confirm **Settings → Build and Deployment** uses root `frontend`, Vite, `npm run build`, and output `dist`. Its checked-in `frontend/vercel.json` forwards `/api/*` to the account backend and serves the SPA for other paths.
2. Under **Settings → Environment Variables**, scope the following to **Preview** first. Use `VITE_API_BASE_URL=/api`, `VITE_EVALUATOR_API_BASE_URL=https://<verified-evaluator-service>.onrender.com/api`, `VITE_RESOURCE_WS_URL=wss://portsync-i193.onrender.com/api/ws/resource-state` and `VITE_ACADEMIC_EXECUTION=false`. These values are compiled into the bundle.
3. A linked Vercel CLI can upload only the current tracked frontend sources as a Preview without a Git push. From the repository root:

   ```sh
   preview_dir=$(mktemp -d)
   git ls-files -z -- frontend | tar --null -T - -cf - | tar -xf - -C "$preview_dir"
   cd "$preview_dir"
   vercel link
   vercel deploy --target=preview
   ```

   Select the **existing project and team** when linking. Confirm the deployment is a **Preview** and keep its exact HTTPS origin. In the evaluator backend, set `EVALUATOR_ALLOWED_ORIGINS` to a JSON array containing this origin and apply the change. Keep the preview protected according to the team's settings. From a fresh browser with preview access, open its `/login`. [Vercel deployment environments](https://vercel.com/docs/deployments/environments)
4. Choose **Explore Interactive Demo**. Confirm **Academic demo · Synthetic data · Read-only** and **Snapshot only**. Browse Vessels, Visits, Containers, Yard, Jobs and Dispatches. Select a truck in the terminal schematic. In **Optimization**, select the eight fixture jobs, retain the prefilled replay window, choose **Check eligibility**, include the eligible jobs, then **Request optimization proposal**. Inspect job and bay IDs, independent validation and the `SYNTHETIC` duration in the rendered assignments. Refresh to restore the evaluator session, then sign out. A new solve starts from the stored inputs.
5. Verify the separate normal sign-in through `/api/auth/login`, the actual role through `/api/auth/me`, account WebSocket readiness, refresh and sign-out using an authorized account. The two origins use distinct signers and tab-scoped tokens. The evaluator allows fixture browsing, eligibility and CP-SAT only. Account administration, operational writes, approval and execution are unavailable to this role. Evaluator API database requests are read-only. Redis enforces separate issuance and planning limits of 12 per IP per minute and fails closed. Planning uses one worker and up to two solver seconds. The default session lasts 30 minutes. Check forwarded client IP handling from two clients; configure Uvicorn's `FORWARDED_ALLOW_IPS` only for verified trusted proxy peers. With an unidentified proxy, its users share a limit.
6. **Owner release after preview acceptance.** Record the previous healthy Vercel production deployment for rollback. Add `https://port-sync-three.vercel.app` to the academic allowlist and apply the same four verified frontend values to the Vercel **Production** environment. Manually promote the reviewed deployment in the **same project**, then repeat the walkthrough in a fresh independent browser at the submitted URL. Promotion rebuilds with production-scoped variables. If either account login or evaluator access regresses, use **Deployments → previous production deployment → Instant Rollback**. Remove the temporary preview origin after acceptance. [Preview promotion](https://vercel.com/docs/deployments/promote-preview-to-production) · [Vercel rollback](https://vercel.com/docs/instant-rollback)

For a local rehearsal, use a fresh academic Compose project with its own secrets and volumes. Set `DEMO_EVALUATOR_ACCESS=true`, `DEMO_FRONTEND_EVALUATOR_API_BASE_URL=/api`, and `DEMO_FRONTEND_EXECUTION=false` before starting it, then run the academic fixture command. The evaluator creates its own disabled author on the empty database. The ordinary local academic simulation retains the existing account bootstrap and execution workflow. [Academic Compose runbook](academic-demo.md)

## Move the account database before Render Free expires

Render Free PostgreSQL expires after 30 days and has no managed backups. Record the expiry from the **existing database → Info** and allow time to rehearse the restore. Create a second Neon Free project, `portsync-accounts`, with enough storage and the same or a newer PostgreSQL major version. Under **Roles** create a dedicated account backend role, then under **Databases** create the empty target database owned by that role. Use both providers' direct endpoints and the database name, owner and hostname shown in their dashboards. Keep the account project separate from the evaluator project. [Render Free databases](https://render.com/docs/free) · [Neon import guide](https://neon.com/docs/import/migrate-from-postgres)

1. Export and rehearse before scheduling the switch. Use `pg_dump` at least as recent as the source server and put the archive in a private directory. Supply endpoint names and logins in the environment. Enter passwords at the client prompts or use a private PostgreSQL password file.

   ```sh
   umask 077
   export PGSSLMODE=verify-full PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt
   pg_dump -W -h "$ACCOUNT_RENDER_HOST" -U "$ACCOUNT_RENDER_ROLE" -d "$ACCOUNT_RENDER_DB" \
     --format=custom --no-owner --no-acl --file "$PRIVATE_BACKUP/account-rehearsal.dump"
   pg_restore --list "$PRIVATE_BACKUP/account-rehearsal.dump"
   pg_restore -W -h "$ACCOUNT_NEON_HOST" -U "$ACCOUNT_NEON_ROLE" -d "$ACCOUNT_NEON_DB" \
     --no-owner --no-acl --single-transaction --exit-on-error "$PRIVATE_BACKUP/account-rehearsal.dump"
   ```

2. Confirm the restored Alembic revision matches the source, check `btree_gist`, compare account status and role counts, and check operational row counts. Check authentication against the rehearsal target using an isolated instance. Review any source grants that need recreation because the dump omits provider ACLs. Keep the existing migration workflow pointed at its original database during the rehearsal.
3. For the final switch, pause API and worker writes, take a fresh export and restore it to a **fresh empty** database in the accounts project. Repeat the checks. In the existing account Render service and any account worker, change `DATABASE_URL` to the new direct Neon target with `sslmode=verify-full` and the CA bundle. Keep `APP_ENV=production`, its independent signing secret and its existing Redis. Update the target variables and verify TLS policy in any separate production migration workflow before running it against Neon.
4. Resume the account service and verify login, registration, account approval and the existing Vercel proxy. Keep the original Render database and final dump available for rollback until acceptance. Before reopening writes, rollback is a connection switch. After new writes, reconcile them before any switch back. Check the account project's Neon usage separately from the evaluator's.
