from uuid import uuid4

import psycopg
import pytest

from app import initialize_evaluator as bootstrap
from app.core.database import get_engine


def test_initializer_rejects_non_evaluator_database():
    target = get_engine().url
    with psycopg.connect(target.set(drivername="postgresql").render_as_string(hide_password=False)) as connection:
        with pytest.raises(ValueError, match="empty, unmarked portsync_academic"):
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
    assert "SQLSTATE XX000" in output.err
    assert owner_secret not in output.err + output.out
    assert app_secret not in output.err + output.out
