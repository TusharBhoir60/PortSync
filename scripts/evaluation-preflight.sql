\set ON_ERROR_STOP on
\pset pager off
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT current_database() AS database_name,
       current_user AS authenticated_role,
       pg_get_userbyid(datdba) AS database_owner,
       session_user = current_user AND pg_get_userbyid(datdba) = current_user AS owner_verified,
       shobj_description(oid, 'pg_database') IS NOT NULL AS marker_present,
       (SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()) AS tls
FROM pg_database WHERE datname = current_database();

SELECT version_num AS migration_revision FROM public.alembic_version;
SELECT count(*) AS users FROM public.users;
SELECT count(*) AS non_account_events FROM public.events WHERE entity_type <> 'USER';
SELECT format('SELECT %L AS relation, count(*) AS rows FROM %I.%I;',
              tablename, schemaname, tablename)
FROM pg_tables
WHERE schemaname = 'public' AND tablename NOT IN ('users', 'events', 'alembic_version')
ORDER BY tablename
\gexec
COMMIT;
