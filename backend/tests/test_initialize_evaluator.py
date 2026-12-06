from contextlib import contextmanager
from unittest.mock import Mock
from uuid import uuid4

import psycopg
import pytest

from app import initialize_evaluator as bootstrap
from app.core.database import get_engine


def test_initializer_rejects_non_evaluator_database():
    target = get_engine().url
    with psycopg.connect(target.set(drivername="postgresql").render_as_string(hide_password=False)) as connection:
        with pytest.raises(ValueError, match="owned by the authenticated evaluator_owner"):
            bootstrap.initialize(connection, uuid4(), "unused-test-password")


def test_cli_requires_verified_tls_and_redacts_failure(monkeypatch, capsys):
    instance = uuid4()
    host = "ep-test.us-east-2.aws.neon.tech"
    owner_secret = "test-owner-secret"
    app_secret = "test-app-secret-with-'quotes'"
    answers = iter([owner_secret, app_secret, app_secret])
    monkeypatch.setattr(bootstrap, "getpass", lambda _prompt: next(answers))
    monkeypatch.setattr("sys.argv", ["initialize_evaluator", "--host", host, "--instance-id", str(instance)])

    class ProviderError(psycopg.Error):
        sqlstate = "XX000"

    def connect(**options):
        assert options["host"] == host
        assert options["user"] == "evaluator_owner"
        assert options["password"] == owner_secret
        assert options["dbname"] == "portsync_academic"
        assert options["sslmode"] == "verify-full"
        assert options["sslrootcert"] == "/etc/ssl/certs/ca-certificates.crt"
        assert options["gssencmode"] == "disable"
        raise ProviderError("Provider detail: " + owner_secret + app_secret)

    monkeypatch.setattr(bootstrap.psycopg, "connect", connect)
    with pytest.raises(SystemExit, match="1"):
        bootstrap.main()
    output = capsys.readouterr()
    assert "database connection (SQLSTATE XX000)" in output.err
    assert owner_secret not in output.err + output.out
    assert app_secret not in output.err + output.out


@pytest.mark.parametrize(("sql_prefix", "operation"), [
    ("SELECT pg_temp.create_academic_role", "application role creation"),
    ("CREATE EXTENSION", "btree_gist extension installation"),
    ("GRANT CONNECT", "schema and database grants"),
    ("COMMENT ON DATABASE", "database identity comment"),
    (None, "transaction commit"),
])
def test_initializer_reports_redacted_operation(monkeypatch, sql_prefix, operation):
    class ProviderError(psycopg.Error):
        sqlstate = "XX000"

    @contextmanager
    def transaction():
        yield
        if sql_prefix is None:
            raise ProviderError("private provider response")

    def execute(query, *_args):
        statement = query if isinstance(query, str) else query.as_string()
        if sql_prefix and statement.startswith(sql_prefix):
            raise ProviderError("private provider response")

    connection = Mock(transaction=transaction, execute=execute)
    monkeypatch.setattr(bootstrap, "read_state", lambda *_: bootstrap.DatabaseState(
        owner=True, marker_present=False, marker_matches=False, schema_empty=True,
        role_exists=False, role_restricted=False, extension_installed=False,
    ))
    monkeypatch.setattr(bootstrap, "verify_password_logging", lambda _: None)
    with pytest.raises(bootstrap.BootstrapError, match=f"during {operation} \\(SQLSTATE XX000\\)") as failure:
        bootstrap.initialize(connection, uuid4(), "test-password")
    assert "private provider response" not in str(failure.value)
    assert failure.value.__suppress_context__


def test_preprovisioned_role_path_checks_restrictions_without_changing_password(monkeypatch):
    @contextmanager
    def transaction():
        yield

    state = bootstrap.DatabaseState(
        owner=True, marker_present=False, marker_matches=False, schema_empty=True,
        role_exists=True, role_restricted=True, extension_installed=False,
    )
    monkeypatch.setattr(bootstrap, "read_state", lambda *_: state)
    connection = Mock(transaction=transaction)
    bootstrap.initialize(connection, uuid4(), None)
    assert connection.execute.call_count == 4
    assert all("PASSWORD" not in str(call) and "CREATE ROLE" not in str(call)
               for call in connection.execute.call_args_list)
    connection.reset_mock()
    state = state._replace(role_restricted=False)
    with pytest.raises(bootstrap.BootstrapError, match="existing restricted academic_app"):
        bootstrap.initialize(connection, uuid4(), None)
    connection.execute.assert_not_called()
