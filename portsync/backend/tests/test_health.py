import anyio
import httpx

from app.api import health as health_routes
from app.main import app


def get(path: str) -> httpx.Response:
    async def request() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.get(path)

    return anyio.run(request)


def test_liveness_does_not_require_dependencies() -> None:
    response = get("/api/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_reports_all_dependencies(monkeypatch) -> None:
    monkeypatch.setattr(health_routes.health, "check_database", lambda: None)
    monkeypatch.setattr(health_routes.health, "check_redis", lambda: None)
    monkeypatch.setattr(health_routes.health, "check_mqtt", lambda: None)

    response = get("/api/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "services": {"postgresql": "ok", "redis": "ok", "mqtt": "ok"},
    }


def test_readiness_is_unavailable_if_a_dependency_fails(monkeypatch) -> None:
    monkeypatch.setattr(health_routes.health, "check_database", lambda: None)
    monkeypatch.setattr(health_routes.health, "check_redis", lambda: (_ for _ in ()).throw(OSError()))
    monkeypatch.setattr(health_routes.health, "check_mqtt", lambda: None)

    response = get("/api/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "code": "SERVICE_UNAVAILABLE",
        "message": "One or more dependencies are unavailable",
        "details": {
            "status": "degraded",
            "services": {"postgresql": "ok", "redis": "unavailable", "mqtt": "ok"},
        },
    }
