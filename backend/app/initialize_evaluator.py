"""Initialize an empty evaluator PostgreSQL database over verified TLS."""

import argparse
import re
import warnings
from getpass import GetPassWarning, getpass
from uuid import UUID

import psycopg
from psycopg import sql


class BootstrapError(ValueError):
    pass


def initialize(connection: psycopg.Connection, instance: UUID, password: str) -> None:
    with connection.transaction():
        owner, fresh = connection.execute("""
            SELECT current_database() = 'portsync_academic'
                   AND current_user = 'evaluator_owner'
                   AND session_user = current_user
                   AND pg_get_userbyid(datdba) = current_user,
                   shobj_description(oid, 'pg_database') IS NULL
                   AND NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'academic_app')
                   AND NOT EXISTS (
                       SELECT FROM pg_class JOIN pg_namespace ON pg_namespace.oid = relnamespace
                       WHERE nspname = 'public'
                   )
            FROM pg_database WHERE datname = current_database()
        """).fetchone()
        if not owner or not fresh:
            raise BootstrapError("Expected an empty, unmarked portsync_academic database owned by evaluator_owner")

        # PostgreSQL can log Bind values even when query text contains only placeholders.
        for setting in ("log_parameter_max_length", "log_parameter_max_length_on_error"):
            if connection.execute("SELECT has_parameter_privilege(current_user, %s, 'SET')", (setting,)).fetchone()[0]:
                connection.execute("SELECT set_config(%s, '0', true)", (setting,))
        safe_logging = connection.execute("""
            SELECT current_setting('log_parameter_max_length_on_error') = '0'
               AND (current_setting('log_parameter_max_length') = '0' OR (
                    current_setting('log_statement') = 'none'
                    AND current_setting('log_min_duration_statement') = '-1'
                    AND current_setting('log_min_duration_sample') = '-1'
                    AND current_setting('log_transaction_sample_rate')::numeric = 0))
               AND current_setting('pgaudit.log_parameter', true) IS DISTINCT FROM 'on'
               AND (current_setting('pg_stat_statements.track', true) IS DISTINCT FROM 'all'
                    OR current_setting('pg_stat_statements.track_utility', true) = 'off')
        """).fetchone()[0]
        if not safe_logging:
            raise BootstrapError("Database query logging may capture credentials. Check the evaluator database's logging settings.")

        connection.execute("SET LOCAL password_encryption = 'scram-sha-256'")
        connection.execute("""
            CREATE FUNCTION pg_temp.create_academic_role(secret text) RETURNS void
            LANGUAGE plpgsql AS $body$
            BEGIN
                EXECUTE format(
                    'CREATE ROLE academic_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD %L',
                    secret
                );
            EXCEPTION WHEN OTHERS THEN
                RAISE EXCEPTION USING ERRCODE = SQLSTATE, MESSAGE = 'Could not create the evaluator role';
            END
            $body$
        """)
        # Bind plaintext for Neon to process at commit. The client never builds a password-bearing SQL string.
        connection.execute("SELECT pg_temp.create_academic_role(%s)", (password,))
        connection.execute("DROP FUNCTION pg_temp.create_academic_role(text)")
        connection.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
        connection.execute("GRANT USAGE, CREATE ON SCHEMA public TO academic_app")
        connection.execute("GRANT CONNECT ON DATABASE portsync_academic TO academic_app")
        connection.execute(sql.SQL("COMMENT ON DATABASE portsync_academic IS {}").format(
            sql.Literal(f"portsync-academic:{instance}"),
        ))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="Direct PostgreSQL hostname from the evaluator project")
    parser.add_argument("--instance-id", required=True, type=UUID)
    parser.add_argument("--ca-file", default="/etc/ssl/certs/ca-certificates.crt")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9]+(?:[.-][a-zA-Z0-9]+)*", args.host) or "-pooler." in args.host.lower():
        parser.error("--host must be a direct PostgreSQL hostname")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            owner_password = getpass("Database owner password: ")
            app_password = getpass("New academic_app password: ")
            confirmation = getpass("Confirm academic_app password: ")
    except (GetPassWarning, EOFError, KeyboardInterrupt):
        parser.exit(1, "Initialization requires a private interactive terminal.\n")
    if (not owner_password or len(app_password) < 20 or app_password != confirmation
            or any("\0" in secret for secret in (owner_password, app_password))):
        parser.error("Provide an owner password and matching academic_app passwords of at least 20 characters")

    try:
        with psycopg.connect(
            host=args.host, port=5432, dbname="portsync_academic", user="evaluator_owner",
            password=owner_password, sslmode="verify-full", sslrootcert=args.ca_file,
            gssencmode="disable", connect_timeout=15, autocommit=True,
        ) as connection:
            initialize(connection, args.instance_id, app_password)
    except BootstrapError as error:
        parser.exit(1, f"{error}\n")
    except psycopg.Error as error:
        parser.exit(1, f"Initialization failed (SQLSTATE {error.sqlstate or 'unavailable'}). "
                    "Confirm the target, TLS trust, privileges and database state before retrying.\n")
    print("Evaluator database initialized.")


if __name__ == "__main__":
    main()
