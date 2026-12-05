#!/bin/sh
# The official image runs this only during initialization of an empty cluster.
set -eu
psql -v ON_ERROR_STOP=1 -U postgres -d portsync_academic <<'SQL'
\getenv app_password DEMO_DB_PASSWORD
\getenv instance DEMO_INSTANCE_ID
BEGIN;
CREATE ROLE academic_app LOGIN PASSWORD :'app_password';
CREATE EXTENSION btree_gist;
GRANT USAGE, CREATE ON SCHEMA public TO academic_app;
SELECT 'portsync-academic:' || :'instance' AS marker \gset
COMMENT ON DATABASE portsync_academic IS :'marker';
COMMIT;
SQL
