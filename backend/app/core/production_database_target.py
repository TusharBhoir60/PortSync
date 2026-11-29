import os
import re
import sys
from urllib.parse import parse_qs, urlsplit


_HOSTNAME_PATTERN = re.compile(
    r"(?=.{1,253}\Z)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)"
    r"(?:\.(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?))+\Z"
)


def is_valid_render_database_target(database_url: str, expected_host: str) -> bool:
    if not database_url or not expected_host:
        return False

    try:
        parsed = urlsplit(database_url)
        hostname = parsed.hostname or ""
        return (
            parsed.scheme == "postgresql+psycopg"
            and bool(_HOSTNAME_PATTERN.fullmatch(hostname))
            and bool(parsed.username)
            and bool(parsed.password)
            and parsed.path not in ("", "/")
            and parse_qs(parsed.query).get("sslmode") == ["require"]
            and hostname.lower() == expected_host.lower()
        )
    except ValueError:
        return False


def main() -> None:
    database_url = os.environ.get("DATABASE_URL", "")
    expected_host = os.environ.get("RENDER_DATABASE_HOST", "")
    if not is_valid_render_database_target(database_url, expected_host):
        print(
            "::error::Production database target validation failed; "
            "check the configured GitHub secret and variable."
        )
        sys.exit(1)

    print("External PostgreSQL URL format verified; connection details are redacted.")


if __name__ == "__main__":
    main()
