"""Initialize an empty evaluator PostgreSQL database over verified TLS."""

import argparse
import re
import warnings
from getpass import GetPassWarning, getpass
from typing import NamedTuple
from uuid import UUID

import psycopg
from psycopg import sql


class BootstrapError(ValueError):
    pass


class DatabaseState(NamedTuple):
    owner: bool
    marker_present: bool
    marker_matches: bool
    schema_empty: bool
    role_exists: bool
    role_restricted: bool
    extension_installed: bool


def operation_failure(operation: str, error: psycopg.Error) -> BootstrapError:
    state = error.sqlstate or ""
    sqlstate = state if re.fullmatch(r"[0-9A-Z]{5}", state) else "unavailable"
    return BootstrapError(f"Initialization failed during {operation} (SQLSTATE {sqlstate}).")


def read_state(connection: psycopg.Connection, instance: UUID) -> DatabaseState:
    try:
        row = connection.execute("""
            SELECT current_database() = 'portsync_academic'
                   AND current_user = 'evaluator_owner'
                   AND session_user = current_user
                   AND pg_get_userbyid(datdba) = current_user,
                   shobj_description(oid, 'pg_database') IS NOT NULL,
                   shobj_description(oid, 'pg_database') IS NOT DISTINCT FROM %s,
                   NOT EXISTS (
                       SELECT FROM pg_class JOIN pg_namespace ON pg_namespace.oid = relnamespace
                       WHERE nspname = 'public'
                   ),
                   EXISTS (SELECT FROM pg_roles WHERE rolname = 'academic_app'),
                   EXISTS (
                       SELECT FROM pg_roles AS app WHERE app.rolname = 'academic_app'
                       AND app.rolcanlogin AND NOT (app.rolsuper OR app.rolcreatedb OR app.rolcreaterole
                                                   OR app.rolreplication OR app.rolbypassrls)
                       AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member = app.oid)
                       AND NOT EXISTS (SELECT FROM pg_database WHERE datdba = app.oid)
                   ),
                   EXISTS (SELECT FROM pg_extension WHERE extname = 'btree_gist')
            FROM pg_database WHERE datname = current_database()
        """, (f"portsync-academic:{instance}",)).fetchone()
    except psycopg.Error as error:
        raise operation_failure("database ownership and state check", error) from None
    state = DatabaseState(*row)
    if not state.owner:
        raise BootstrapError("Expected portsync_academic owned by the authenticated evaluator_owner.")
    return state


def verify_password_logging(connection: psycopg.Connection) -> None:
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


def create_role(connection: psycopg.Connection, password: str) -> None:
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


def initialize(connection: psycopg.Connection, instance: UUID, password: str | None) -> None:
    operation = "transaction start"
    try:
        with connection.transaction():
            state = read_state(connection, instance)
            if state.marker_present or not state.schema_empty:
                raise BootstrapError("Expected an empty, unmarked evaluator database.")
            if password is None:
                if not state.role_restricted:
                    raise BootstrapError("Expected an existing restricted academic_app login without role memberships or database ownership.")
            else:
                if state.role_exists:
                    raise BootstrapError("academic_app already exists. Inspect the evaluator branch before retrying.")
                operation = "credential logging check"
                verify_password_logging(connection)
                operation = "application role creation"
                create_role(connection, password)

            operation = "btree_gist extension installation"
            connection.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
            operation = "schema and database grants"
            connection.execute("GRANT USAGE, CREATE ON SCHEMA public TO academic_app")
            connection.execute("GRANT CONNECT ON DATABASE portsync_academic TO academic_app")
            operation = "database identity comment"
            connection.execute(sql.SQL("COMMENT ON DATABASE portsync_academic IS {}").format(
                sql.Literal(f"portsync-academic:{instance}"),
            ))
            operation = "transaction commit"
    except psycopg.Error as error:
        raise operation_failure(operation, error) from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="Direct PostgreSQL hostname from the evaluator project")
    parser.add_argument("--instance-id", required=True, type=UUID)
    parser.add_argument("--ca-file", default="/etc/ssl/certs/ca-certificates.crt")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true", help="Report evaluator database state without changing it")
    mode.add_argument("--use-existing-role", action="store_true", help="Use a pre-provisioned restricted academic_app login")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9]+(?:[.-][a-zA-Z0-9]+)*", args.host) or "-pooler." in args.host.lower():
        parser.error("--host must be a direct PostgreSQL hostname")
    app_password = None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            owner_password = getpass("Database owner password: ")
            if not (args.check_only or args.use_existing_role):
                app_password = getpass("New academic_app password: ")
                if (len(app_password) < 20 or "\0" in app_password
                        or app_password != getpass("Confirm academic_app password: ")):
                    parser.error("Provide matching academic_app passwords of at least 20 characters")
    except (GetPassWarning, EOFError, KeyboardInterrupt):
        parser.exit(1, "Initialization requires a private interactive terminal.\n")
    if not owner_password or "\0" in owner_password:
        parser.error("Provide a valid owner password")

    try:
        connection = psycopg.connect(
            host=args.host, port=5432, dbname="portsync_academic", user="evaluator_owner",
            password=owner_password, sslmode="verify-full", sslrootcert=args.ca_file,
            gssencmode="disable", connect_timeout=15, autocommit=True,
        )
    except psycopg.Error as error:
        parser.exit(1, f"{operation_failure('database connection', error)}\n")
    try:
        with connection:
            if args.check_only:
                state = read_state(connection, args.instance_id)
                for name in DatabaseState._fields[1:]:
                    print(f"{name}={str(getattr(state, name)).lower()}")
                return
            initialize(connection, args.instance_id, app_password)
    except BootstrapError as error:
        parser.exit(1, f"{error}\n")
    print("Evaluator database initialized.")


if __name__ == "__main__":
    main()
