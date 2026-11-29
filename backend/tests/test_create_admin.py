import sys

import pytest
from sqlalchemy.exc import IntegrityError

import app.create_admin as create_admin
from app.core.security import verify_password
from app.models import User


class FakeSession:
    def __init__(self, flush_error: IntegrityError | None = None) -> None:
        self.flush_error = flush_error
        self.user: User | None = None
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def add(self, instance: object) -> None:
        if isinstance(instance, User):
            self.user = instance

    def flush(self) -> None:
        if self.flush_error is not None:
            raise self.flush_error
        assert self.user is not None
        self.user.id = 41

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True

    def close(self) -> None:
        self.closed = True


def install_fake_session(monkeypatch, session: FakeSession) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    monkeypatch.setattr(create_admin, "get_session_factory", lambda: lambda: session)

    def record_event(_session, **kwargs):
        events.append(kwargs)

    monkeypatch.setattr(create_admin, "record_event", record_event)
    return events


def set_admin_arguments(monkeypatch) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        ["create_admin", "--name", "  Port Admin  ", "--email", " ADMIN@example.test "],
    )


def test_admin_password_can_be_supplied_through_environment(monkeypatch, capsys) -> None:
    password = "dummy-password-for-tests"
    monkeypatch.setenv("PORTSYNC_ADMIN_PASSWORD", password)
    set_admin_arguments(monkeypatch)
    session = FakeSession()
    events = install_fake_session(monkeypatch, session)
    monkeypatch.setattr(create_admin, "getpass", lambda _prompt: pytest.fail("unexpected password prompt"))

    create_admin.main()

    assert session.user is not None
    assert session.user.name == "Port Admin"
    assert session.user.email == "admin@example.test"
    assert session.user.role == "ADMIN"
    assert session.user.active is True
    assert session.user.password_hash != password
    assert verify_password(password, session.user.password_hash)
    assert session.committed is True
    assert session.rolled_back is False
    assert session.closed is True
    assert events == [
        {
            "entity_type": "USER",
            "entity_id": "41",
            "event_type": "ADMIN_BOOTSTRAPPED",
            "actor": None,
            "details": {"bootstrap": True},
        }
    ]
    output = capsys.readouterr()
    assert password not in output.out
    assert password not in output.err


def test_interactive_password_prompts_remain_available(monkeypatch, capsys) -> None:
    monkeypatch.delenv("PORTSYNC_ADMIN_PASSWORD", raising=False)
    set_admin_arguments(monkeypatch)
    session = FakeSession()
    install_fake_session(monkeypatch, session)
    password = "dummy-interactive-password"
    prompts: list[str] = []

    def fake_getpass(prompt: str) -> str:
        prompts.append(prompt)
        return password

    monkeypatch.setattr(create_admin, "getpass", fake_getpass)
    create_admin.main()

    assert prompts == ["New administrator password: ", "Confirm password: "]
    assert session.committed is True
    assert session.user is not None
    assert verify_password(password, session.user.password_hash)
    output = capsys.readouterr()
    assert password not in output.out
    assert password not in output.err


def test_empty_environment_password_is_rejected_before_database_access(monkeypatch, capsys) -> None:
    monkeypatch.setenv("PORTSYNC_ADMIN_PASSWORD", "")
    set_admin_arguments(monkeypatch)
    factory_called = False

    def unexpected_factory():
        nonlocal factory_called
        factory_called = True
        pytest.fail("database session must not be opened for an empty password")

    monkeypatch.setattr(create_admin, "get_session_factory", unexpected_factory)
    monkeypatch.setattr(create_admin, "getpass", lambda _prompt: pytest.fail("empty env must not prompt"))

    with pytest.raises(SystemExit) as error:
        create_admin.main()

    assert error.value.code == 2
    assert factory_called is False
    output = capsys.readouterr()
    assert "password is empty" in output.err


def test_duplicate_email_rolls_back_and_does_not_expose_password(monkeypatch, capsys) -> None:
    password = "dummy-duplicate-password"
    monkeypatch.setenv("PORTSYNC_ADMIN_PASSWORD", password)
    set_admin_arguments(monkeypatch)
    session = FakeSession(IntegrityError("insert users", {}, Exception("duplicate")))
    events = install_fake_session(monkeypatch, session)

    with pytest.raises(SystemExit) as error:
        create_admin.main()

    assert error.value.code == 2
    assert session.rolled_back is True
    assert session.committed is False
    assert session.closed is True
    assert events == []
    output = capsys.readouterr()
    assert "email is already registered" in output.err
    assert password not in output.out
    assert password not in output.err
