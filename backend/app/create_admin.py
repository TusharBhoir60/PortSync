import argparse
import os
from getpass import getpass

from sqlalchemy.exc import IntegrityError

from app.core.database import get_session_factory
from app.core.events import record_event
from app.core.security import hash_password
from app.models import User


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the first PortSync administrator")
    parser.add_argument("--name", required=True)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    password = os.environ.get("PORTSYNC_ADMIN_PASSWORD")
    if password is None:
        password = getpass("New administrator password: ")
        confirmation = getpass("Confirm password: ")
        if not password or password != confirmation:
            parser.error("password is empty or the confirmation does not match")
    elif not password:
        parser.error("password is empty")
    if len(password) < 12 or len(password) > 128:
        parser.error("password must contain between 12 and 128 characters")

    session = get_session_factory()()
    try:
        user = User(
            name=args.name.strip(),
            email=args.email.strip().lower(),
            password_hash=hash_password(password),
            role="ADMIN",
            active=True,
            account_status="ACTIVE",
        )
        session.add(user)
        session.flush()
        record_event(
            session,
            entity_type="USER",
            entity_id=str(user.id),
            event_type="ADMIN_BOOTSTRAPPED",
            actor=None,
            details={"bootstrap": True},
        )
        session.commit()
        print(f"Created administrator account {user.email} (user id {user.id}).")
    except IntegrityError:
        session.rollback()
        parser.error("email is already registered")
    finally:
        session.close()


if __name__ == "__main__":
    main()
