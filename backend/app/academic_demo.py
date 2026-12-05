"""Check the isolated database or provision academic accounts using the local API."""

import argparse
import json
import os
import subprocess
import sys
from http.client import HTTPConnection

from dotenv import dotenv_values
from sqlalchemy import select

from app.core.database import get_session_factory, require_academic_database
from app.core.security import decode_access_token, verify_password
from app.models import User

ROLES = ("ADMIN", "PORT_OPERATOR", "YARD_OPERATOR", "CUSTOMS_DISPATCH")


def request(method, path, payload=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    http = HTTPConnection("127.0.0.1", 8000, timeout=10)
    try:
        http.request(method, "/api" + path, json.dumps(payload) if payload else None, headers)
        response = http.getresponse()
        if response.status >= 300:
            raise RuntimeError(f"{method} {path} returned {response.status}")
        return json.load(response)
    finally:
        http.close()


def existing_account(email, password, role):
    with get_session_factory()() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            return None
        pending = role != "ADMIN" and user.account_status == "PENDING" and user.role is None
        active = user.active and user.account_status == "ACTIVE" and user.role == role
        if not (pending or active) or not verify_password(password, user.password_hash):
            raise RuntimeError(f"Existing {role} account has different credentials or lifecycle state")
        return user.id, user.account_status


def initialize_accounts(secrets):
    require_academic_database()
    admin_token = None
    for role in ROLES:
        email = role.lower().replace("_", "-") + "@academic.example.test"
        name = "Academic " + role.replace("_", " ").title()
        password = secrets.get(f"DEMO_{role}_PASSWORD")
        if not password or not 12 <= len(password) <= 128:
            raise RuntimeError(f"Missing or invalid DEMO_{role}_PASSWORD")
        account = existing_account(email, password, role)
        if account is None:
            if role == "ADMIN":
                subprocess.run(
                    [sys.executable, "-m", "app.create_admin", "--name", name, "--email", email],
                    env={**os.environ, "PORTSYNC_ADMIN_PASSWORD": password}, check=True,
                )
            else:
                request("POST", "/auth/register", {
                    "email": email, "name": name, "password": password, "password_confirmation": password,
                })
            account = existing_account(email, password, role)
            if account is None:
                raise RuntimeError("Local API and initialization database disagree")
        user_id, status = account
        if status == "PENDING":
            request("POST", f"/users/{user_id}/approve", {"role": role}, admin_token)
        login = request("POST", "/auth/login", {"email": email, "password": password})
        if decode_access_token(login["access_token"]) != user_id:
            raise RuntimeError("Local API returned a session from another signing identity")
        identity = request("GET", "/auth/me", token=login["access_token"])
        if (identity["id"], identity["role"]) != (user_id, role):
            raise RuntimeError("Unexpected authenticated identity")
        if role == "ADMIN":
            admin_token = login["access_token"]
        print(f"Verified {role} ({email})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "accounts"))
    if parser.parse_args().action == "check":
        require_academic_database()
    else:
        initialize_accounts(dotenv_values(stream=sys.stdin, interpolate=False))


if __name__ == "__main__":
    main()
