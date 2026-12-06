# Hosted evaluator preview and release

The submitted entry point is `https://port-sync-three.vercel.app/login`. Regular sign-in, registration, approvals and session restoration use the existing same-origin `/api` rewrite to `portsync-i193.onrender.com`. **Explore Interactive Demo** opens a short-lived session against a second HTTPS API. The same Vercel build supports both. Only public URLs belong in Vite variables.

## Hosting and cost decision

Use a new Render web service, Postgres **instance** and Key Value **instance** in the same region. Use separate application and broker credentials. Render assigns private hostnames to its stores. The evaluator accepts only the two configured internal hosts and still checks the PostgreSQL database name, actual login and owner-set instance UUID. The standard service retains its existing configuration.

Check **Render Dashboard → Billing** and each instance's plan before creating anything. Each workspace can have one active free PostgreSQL and one active free Key Value. A free database expires after 30 days. Free web services sleep after 15 minutes idle and can take about one minute to wake. For immediate committee access, budget an always-on web instance. Published entry prices are $7/month for web, $6/month for Postgres plus $0.30/GB storage, and $10/month for paid Key Value. With 1 GB storage and all three paid, the estimate is **$23.30/month** before any additional usage or taxes. A free eligible store lowers this amount. An existing always-on VM can avoid incremental compute charges if it has capacity and authenticated TLS infrastructure. Review the displayed estimate and obtain approval before selecting paid resources. [Render free limits](https://render.com/docs/free) · [Render pricing](https://render.com/pricing) · [Private networking](https://render.com/docs/private-network)

## Prepare the isolated Render backend

1. In a separate Render project or environment, choose **New → Postgres**. Use service name `portsync-evaluation-db`, Database `portsync_academic` and initial User `evaluator_owner`. Use a new instance and a fresh UUID from `python3 -c 'import uuid; print(uuid.uuid4())'`. Keep that UUID with the evaluator configuration. Confirm the new instance ID, owner and database in **Info**. Keep external access restricted to the operator's IP during bootstrap and remove that allowance afterwards. [Render Postgres setup](https://render.com/docs/postgresql-creating-connecting)
2. Connect **only to the new database** with `psql`. Use the new external hostname from **Connect**, TLS, a password prompt and a trusted CA bundle. For example, from the repository root:

   ```sh
   PGSSLMODE=verify-full PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt \
     psql -X -W -h "$EVAL_DB_EXTERNAL_HOST" -U evaluator_owner -d portsync_academic \
     -f infra/academic/init-render.psql
   ```

   The script checks the database name, initial user, existing marker, application role and public tables before it writes. Enter the instance UUID and a new `academic_app` password from your password manager at the prompts. In one transaction it installs `btree_gist`, creates the non-owner login, grants schema access and stamps the database. It refuses to restamp an existing instance. If the provider rejects role creation or the database comment, stop and inspect owner privileges on this new instance. Keep the owner credential out of the API service.
3. Choose **New → Key Value**. Name it `portsync-evaluation-kv`, choose the same region and keep external access closed. On that **new** instance choose **Info → Connections → Enable Internal Authentication** and copy the authenticated internal URL. Verify both new store IDs differ from the account service's store IDs. [Render Key Value](https://render.com/docs/key-value)
4. Configure the broker as described below. Choose **New → Web Service**, name it `portsync-evaluation-api`, choose **Docker**, the same region, root directory `backend`, Dockerfile `./Dockerfile`, one instance and **Auto-Deploy → Off**. Use a reviewed revision containing R5.2 or a reviewed private image of the backend. The baseline on main predates evaluator support. If using an image, the existing backend Dockerfile is the build source. [Render Docker configuration](https://render.com/docs/docker)
5. Under the **new web service → Environment**, set the following. URL-encode database/Redis credentials when composing URLs. Use independent secrets from the password manager.

   | Variable | Evaluator value |
   | --- | --- |
   | `APP_ENV`, `ACADEMIC_DEMO`, `EVALUATOR_ACCESS` | `academic-demo`, `true`, `true` |
   | `DEMO_INSTANCE_ID`, `AUTH_SECRET` | The UUID used by the owner script and a new random signing secret of at least 32 characters |
   | `EVALUATOR_RENDER_POSTGRES_HOST` | Exact private `dpg-…` hostname copied from the new Postgres instance |
   | `DATABASE_URL` | `postgresql+psycopg://academic_app:<encoded-password>@<new-private-pg-host>:5432/portsync_academic?sslmode=require` |
   | `EVALUATOR_RENDER_REDIS_HOST` | Exact private `red-…` hostname copied from the new Key Value instance |
   | `REDIS_URL` | Authenticated internal `redis://default:<encoded-password>@<new-private-kv-host>:6379/0` |
   | `EVALUATOR_ALLOWED_ORIGINS` | Initially `[]`. Add the exact Vercel preview HTTPS origin after Vercel assigns it. Use a JSON array and omit trailing slashes. |
   | `MQTT_HOST`, `MQTT_PORT`, `MQTT_TLS`, `MQTT_USERNAME`, `MQTT_PASSWORD`, `MQTT_CA_FILE` | See broker configuration below. |

   Render's private Postgres connection uses TLS with `sslmode=require`. The separate SQL identity check runs on each new academic connection. Internal Render Key Value uses authenticated Redis on the private network. Keep the existing account service in production mode with its own DB, Redis and signer. [Postgres connection modes](https://render.com/docs/postgresql-creating-connecting)
6. For the first manual deployment of the **new evaluator service**, use this **Docker Command**. Set **Health Check Path** to `/api/health/ready`; all three dependencies must report healthy.

   ```sh
   sh -ec 'python -m app.academic_demo check && alembic upgrade head && python -m app.academic_fixture && exec uvicorn app.main:app --host 0.0.0.0 --port "$PORT"'
   ```

   The fresh evaluator fixture uses one disabled, roleless attribution record for scheduling foreign keys. Hosted session issuance checks that this is the sole account. Run the fixture command again to reuse the manifest. The evaluator replays the original window. For subsequent deploys use the runtime-only command below. Apply future schema changes as separately reviewed evaluator migrations.

   ```sh
   sh -ec 'python -m app.academic_demo check && exec uvicorn app.main:app --host 0.0.0.0 --port "$PORT"'
   ```

7. Check `/api/health/ready` directly over HTTPS. Expect HTTP 200 with PostgreSQL, Redis and MQTT all `ok`. The fixture contains **27 resources, 3 vessels, 3 visits, 12 containers, 8 yard slots, 8 pending jobs and 3 pending dispatches**. One capability, two rail-bay links, eight job requirements, two availability windows and one draft `SYNTHETIC` profile support rail staging on RB1 and RB2 for 180 simulated seconds.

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
