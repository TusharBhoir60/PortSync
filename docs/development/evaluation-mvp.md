# Hosted evaluation MVP

The existing Vercel project and Render API serve the academic evaluation. Use the submitted login address, existing Render PostgreSQL and existing Render Key Value. Use a named account with ordinary administrator approval. Evaluation mode is proposal only and uses synthetic operational records.

## Verify the existing services

In **Render → existing API → Environment**, confirm which PostgreSQL database and Key Value instance the API uses. In **PostgreSQL → Info**, record the plan, exact expiry date, database name and internal hostname. Free Render PostgreSQL expires 30 days after creation and has no managed backups. Make a fresh private logical backup before expiry. Confirm that the free services have sufficient quota for the evaluation dates. [Render Free limits](https://render.com/docs/free)

From a fresh browser, open `https://port-sync-three.vercel.app/login`. Sign in with an authorized administrator. To test the lifecycle and prepare the evaluator:

1. Open **Create an account** in a separate browser session. Register a dedicated evaluator identity controlled by the project owner and set a unique password in a password manager.
2. Confirm the registration shows pending approval. A sign-in attempt should be denied while the account is pending.
3. In the administrator session, open **Account management → Pending**. Verify the intended account, select **PORT_OPERATOR**, and confirm approval. Record the existing administrator's user ID and the new operator's user ID for fixture attribution. They can each view their own ID through authenticated `/api/auth/me`.
4. Sign in as the evaluator and verify the `PORT_OPERATOR` role. Reload to restore the session, then sign out. A protected URL should prompt for sign-in. Share the credential only through an approved private password-sharing channel. Deactivate the account through Account management when the evaluation ends.

`PORT_OPERATOR` is the existing role authorized for CP-SAT. Provision and test the account only with the owner's approval for hosted account writes. Share the login after the evaluation runtime is active. In the ordinary runtime this same role includes operational writes. During evaluation mode all operational records are read-only through the API, while the existing administrator account workflow remains available.

## Approve the database before any writes

The owner must confirm this precise database is reserved for the demo and contains no operational records or history. A successful health probe confirms connectivity only. Existing user and account audit records can stay. An older backup can guide the check, but the owner must inspect the current database. If the database contains operational data, keep its current purpose and stop the synthetic release.

From the repository root, set `EVAL_DB_EXTERNAL_HOST`, `EVAL_DB_OWNER` and `EVAL_DB_NAME` from the approved Render database's **Connect** panel. This single command prompts for the password and runs all queries in a read-only snapshot:

```sh
PGGSSENCMODE=disable PGSSLMODE=verify-full PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt \
  psql -X -W -h "$EVAL_DB_EXTERNAL_HOST" -U "$EVAL_DB_OWNER" -d "$EVAL_DB_NAME" \
    -f scripts/evaluation-preflight.sql
```

Match the database and role to the dashboard. Expect `owner_verified=t`, `tls=t`, migration `0005_academic_proposal_key` and zero operational rows and non-account events. Stop on an unexpected marker or any mismatch. Save a private backup and record its restore procedure. **Get explicit owner authorization for hosted account changes and a separate explicit authorization for database marking and seeding.** After both approvals and a second current preflight, mark the approved database:

```sh
EVAL_INSTANCE_ID=$(python3 -c 'import uuid; print(uuid.uuid4())')
PGGSSENCMODE=disable PGSSLMODE=verify-full PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt \
  psql -X -W -v ON_ERROR_STOP=1 -v instance_id="$EVAL_INSTANCE_ID" \
    -h "$EVAL_DB_EXTERNAL_HOST" -U "$EVAL_DB_OWNER" -d "$EVAL_DB_NAME" <<'SQL'
BEGIN;
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM pg_database WHERE datname = current_database()
          AND pg_get_userbyid(datdba) = session_user AND session_user = current_user
          AND shobj_description(oid, 'pg_database') IS NULL
    ) THEN
        RAISE EXCEPTION 'Expected an unmarked database and its authenticated owner';
    END IF;
END $$;
SELECT current_database() AS db_name, 'portsync-evaluation:' || :'instance_id'::uuid::text AS marker
\gset
COMMENT ON DATABASE :"db_name" IS :'marker';
COMMIT;
SQL
```

The mode checks the pinned hostname in configuration and PostgreSQL's actual database name, authenticated role and marker at connection time. Retain the original deployment and configuration for rollback. Migration `0005_academic_proposal_key` is the existing schema head.

## Release the approved dataset

1. Record the current Render deploy and service settings and the current Vercel production deployment. In the **existing Render API** service, select the reviewed evaluation revision and turn **Auto-Deploy off**. Configure these environment variables:

   | Variable | Value |
   | --- | --- |
   | `APP_ENV` | `evaluation-mvp` |
   | `ACADEMIC_DEMO` | `false` |
   | `DEMO_INSTANCE_ID` | `EVAL_INSTANCE_ID` from the approved marker |
   | `EVALUATION_POSTGRES_HOST` | Exact internal `dpg-…` hostname of the approved database |
   | `DATABASE_URL` | `postgresql+psycopg://<user>:<encoded-password>@<dpg-host>:5432/<db>?sslmode=require` |
   | `AUTH_SECRET`, `REDIS_URL` | Existing secret and existing Render Key Value URL |
   | `EVALUATION_ADMIN_ID`, `EVALUATION_OPERATOR_ID` | Existing approved administrator and evaluator account IDs |

   Keep connection strings and secrets in Render. The URL uses the existing database login and the approved database name.
2. In **Settings → Health Checks**, use `/api/health/live` for platform routing. The readiness endpoint still reports PostgreSQL, Redis and MQTT independently. MQTT and WebSockets are outside this evaluation workflow. The terminal uses real persisted snapshots of synthetic records. PostgreSQL and Redis are required. Keep any telemetry worker off in this mode. The submitted Vercel project's existing `/api` rewrite continues to use this same API.
3. First deploy the marked evaluation runtime using only `sh -ec 'exec uvicorn app.main:app --host 0.0.0.0 --port "$PORT"'` as the Docker Command. Wait for the previous write-enabled deployment to drain and verify that an operational mutation is now guarded. This keeps the old runtime from briefly sharing the seeded database during Render's deployment handoff. Once read-only mode is serving, seed with a second manual deployment using this Docker Command:

   ```sh
   sh -ec 'python -m app.academic_fixture --admin-id "$EVALUATION_ADMIN_ID" --operator-id "$EVALUATION_OPERATOR_ID" && exec uvicorn app.main:app --host 0.0.0.0 --port "$PORT"'
   ```

   Initial seeding locks the operational tables, refuses existing rows or non-account history, and commits the synthetic records with the manifest. A repeat run returns the existing manifest. The command leaves user accounts and audit entries intact. It creates 27 resources, three vessels and visits, 12 containers, eight yard slots, eight jobs, three pending dispatches, and the two rail-bay scheduling configurations with a 180-second synthetic duration. Keep the guarded startup command for repeat starts of this evaluation revision. Stop and inspect any guard failure.
4. In the existing Vercel project, use root directory `frontend`, build command `npm run build`, and output directory `dist`. Set `VITE_API_BASE_URL=/api` and `VITE_ACADEMIC_EXECUTION=false` for the evaluation Preview. Open the commit-specific Preview from the PR's Vercel check and confirm its source is `feat/evaluation-mvp` at the reviewed commit. A Preview redeploy leaves the submitted production alias on its current deployment. Use the production alias only after a separately approved promotion. [Vercel deployment environments](https://vercel.com/docs/deployments/environments)
5. In a fresh browser session, sign in as the evaluator and confirm that the Preview's proxied `/api/auth/me` returns `evaluation_mvp: true`. In Operations Center, confirm **Resource events: Snapshot only**, select a truck, and use **Refresh resources**. In Developer Tools → Network, watch for `/api/ws/resource-state` while signing in, opening another page and returning, and reloading Operations Center. Expect zero attempts. Under **System**, MQTT must still show `unavailable` if the backend readiness check reports it. If the submitted alias still attempts to connect, compare the JavaScript asset URL in `/login` with the verified Preview's and check the alias's deployment source in Vercel.
6. Open **Optimization**, select the eight jobs, check eligibility using the prefilled fixture window, include the eligible jobs, and request a proposal. Confirm independent validation, `SYNTHETIC` duration provenance and proposal-only labels. Confirm writes return `403` and academic execution routes return `404`.
7. Record the accepted Vercel and Render deployment IDs. After an approved promotion, repeat the snapshot and Network checks on the submitted alias.

## Roll back

- **Frontend rollback.** In the existing Vercel project, open **Deployments** and use **Instant Rollback** on the previous production deployment. Verify the submitted alias and regular sign-in. [Vercel rollback](https://vercel.com/docs/instant-rollback)
- **Backend rollback before seeding.** Disable the evaluator account if it was provisioned, restore the saved Render environment and Docker command, and roll back to the recorded deploy in **Render → Deploys**. Restore settings explicitly for future deploys. Remove the database marker only with separate database approval. [Render rollback](https://render.com/docs/rollbacks)
- **Backend rollback after seeding.** Disable the evaluator account or suspend access. Keep the evaluation write guard in place until the owner has approved and verified restoration of the pre-seed database or an equivalent clean target. Preserve account changes and audit records since the backup before any restore or cutover. Then restore the original Render settings and deploy, roll back Vercel as needed, and verify authentication and the database identity. A deployment rollback does not restore database contents. [Render rollback behavior](https://render.com/docs/rollbacks#whats-rolled-back)
