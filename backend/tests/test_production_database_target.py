import pytest

from app.core.production_database_target import is_valid_render_database_target, main


EXPECTED_HOST = "db.example.render.com"
VALID_URL = (
    "postgresql+psycopg://bootstrap%40example:dummy%40pass%3Aword%25@"
    f"{EXPECTED_HOST}:5432/portsync?sslmode=require"
)


@pytest.mark.parametrize(
    ("database_url", "expected_host", "valid"),
    [
        (VALID_URL, EXPECTED_HOST, True),
        (VALID_URL, EXPECTED_HOST.upper(), True),
        (VALID_URL, "other.example.render.com", False),
        (VALID_URL, f"{EXPECTED_HOST}:5432", False),
        (VALID_URL, f"https://{EXPECTED_HOST}", False),
        (VALID_URL, "*.example.render.com", False),
        ("", EXPECTED_HOST, False),
        (VALID_URL, "", False),
        (VALID_URL.replace("postgresql+psycopg://", "postgresql://", 1), EXPECTED_HOST, False),
        (VALID_URL.replace("/portsync?", "/?"), EXPECTED_HOST, False),
        (VALID_URL.replace("bootstrap%40example:dummy%40pass%3Aword%25@", "bootstrap:@"), EXPECTED_HOST, False),
        (VALID_URL.replace("?sslmode=require", ""), EXPECTED_HOST, False),
        (VALID_URL + "&sslmode=disable", EXPECTED_HOST, False),
        ("postgresql+psycopg://u:p@[broken-host/db?sslmode=require", EXPECTED_HOST, False),
    ],
)
def test_render_database_target_validation(database_url: str, expected_host: str, valid: bool) -> None:
    assert is_valid_render_database_target(database_url, expected_host) is valid


def test_database_target_cli_never_prints_connection_details(monkeypatch, capsys) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_URL)
    monkeypatch.setenv("RENDER_DATABASE_HOST", EXPECTED_HOST)

    main()

    output = capsys.readouterr()
    assert VALID_URL not in output.out
    assert EXPECTED_HOST not in output.out
    assert "bootstrap%40example" not in output.out
    assert "dummy%40pass%3Aword%25" not in output.out
    assert output.err == ""


def test_invalid_database_target_cli_fails_without_printing_url(monkeypatch, capsys) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_URL)
    monkeypatch.setenv("RENDER_DATABASE_HOST", "other.example.render.com")

    with pytest.raises(SystemExit) as error:
        main()

    assert error.value.code == 1
    output = capsys.readouterr()
    assert VALID_URL not in output.out
    assert EXPECTED_HOST not in output.out
    assert "bootstrap%40example" not in output.out
    assert "dummy%40pass%3Aword%25" not in output.out
    assert output.err == ""
