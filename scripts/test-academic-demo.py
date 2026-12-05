"""R1 integration checks. Run after provisioning with both local Compose stacks up."""

import json
import subprocess
from http.client import HTTPConnection
from pathlib import Path
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
DEMO = ["docker", "compose", "-p", "portsync-academic", "--env-file", ".env.academic",
        "-f", "compose.academic.yml"]
STANDARD = ["docker", "compose", "-p", "portsync", "-f", "docker-compose.yml"]


def run(args, **kwargs):
    return subprocess.run(args, cwd=ROOT, text=True, capture_output=True, **kwargs)


def output(args):
    return run(args, check=True).stdout.strip()


def http(port, path, *, method="GET", payload=None, token=None):
    client = HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        client.request(method, path, json.dumps(payload) if payload else None, headers)
        response = client.getresponse()
        return response.status, response.read()
    finally:
        client.close()


def account_state():
    # Include credential hashes and audit count in the comparison without printing either.
    return output(DEMO + ["exec", "-T", "postgres", "psql", "-U", "postgres", "-d",
                          "portsync_academic", "-Atc", "SELECT id, role, account_status, password_hash, "
                          "(SELECT count(*) FROM events) FROM users ORDER BY id"])


def main():
    secrets = (ROOT / ".env.academic").read_text()
    config = dict(line.split("=", 1) for line in secrets.splitlines())
    state = account_state()
    output(["scripts/academic-demo", "accounts"])
    assert account_state() == state
    # Give the initializer a different existing operator password. It must stop before approval.
    bad = secrets.replace(config["DEMO_PORT_OPERATOR_PASSWORD"], uuid4().hex)
    result = run(DEMO + ["exec", "-T", "backend", "python", "-m", "app.academic_demo", "accounts"], input=bad)
    assert result.returncode and "different credentials or lifecycle state" in result.stderr
    assert account_state() == state
    wrong_marker = run(DEMO + ["exec", "-T", "-e", f"DEMO_INSTANCE_ID={uuid4()}", "backend",
                               "python", "-m", "app.academic_demo", "check"])
    assert wrong_marker.returncode and "database identity mismatch" in wrong_marker.stderr

    for port in (28000, 25173):
        assert http(port, "/api/health/live")[0] == 200
        status, body = http(port, "/api/health/ready")
        assert status == 200 and json.loads(body)["services"] == dict(postgresql="ok", redis="ok", mqtt="ok")
        assert http(port, "/api/auth/me")[0] == 401
    assert b"PortSync" in http(25173, "/login")[1]

    for role in ("ADMIN", "PORT_OPERATOR", "YARD_OPERATOR", "CUSTOMS_DISPATCH"):
        email = role.lower().replace("_", "-") + "@academic.example.test"
        status, body = http(28000, "/api/auth/login", method="POST",
                            payload={"email": email, "password": config[f"DEMO_{role}_PASSWORD"]})
        assert status == 200
        token = json.loads(body)["access_token"]
        status, body = http(25173, "/api/auth/me", token=token)
        assert status == 200 and json.loads(body)["role"] == role
        assert http(25173, "/api/resources", token=token)[0] == 200
        expected = 200 if role == "ADMIN" else 403
        assert http(25173, "/api/users", token=token)[0] == expected
        assert http(15173, "/api/auth/me", token=token)[0] == 401
        print(role, "verified through demo proxy; standard proxy rejected demo session")

    key = "portsync:r1:verify:" + uuid4().hex
    assert output(DEMO + ["exec", "-T", "redis", "redis-cli", "SET", key, "1", "EX", "30"]) == "OK"
    assert output(STANDARD + ["exec", "-T", "redis", "redis-cli", "EXISTS", key]) == "0"
    for service in ("postgres", "redis", "mosquitto"):
        networks = []
        for stack in (STANDARD, DEMO):
            container = output(stack + ["ps", "-q", service])
            networks.append(json.loads(output(["docker", "inspect", "--format",
                                               "{{json .NetworkSettings.Networks}}", container])))
        assert set(networks[0]).isdisjoint(networks[1])
    print("Health, permissions, repeat initialization, credential retention and service isolation passed")


if __name__ == "__main__":
    main()
