from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from types import SimpleNamespace
from uuid import uuid4

import anyio
import httpx
import pytest
from psycopg.types.range import Range
from sqlalchemy import delete, select, text

from app import academic_execution as exec_mod
from app.api import academic_execution as api_exec_mod
from app.api import optimization as opt_route_mod
from app.core import database as db_mod
from app.core.config import Settings
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import (
    Capability,
    Command,
    Compatibility,
    Container,
    Dispatch,
    DurationProfile,
    Event,
    Job,
    JobResourceRequirement,
    Plan,
    Reservation,
    Resource,
    ResourceAvailabilityWindow,
    ResourceCapability,
    Task,
    User,
    Vessel,
    VesselVisit,
    YardSlot,
)
from app.scheduling import academic_policy, eligibility, optimization_api, optimization_snapshot

UTC = timezone.utc


def request(method: str, path: str, **kwargs) -> httpx.Response:
    async def call() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.request(method, path, **kwargs)

    return anyio.run(call)


def _enable_academic_routes():
    if not any(getattr(route, "path", "").startswith("/api/academic/") for route in app.routes):
        app.include_router(api_exec_mod.router, prefix="/api")


def _academic_settings(instance_id=None, ttl=600):
    return SimpleNamespace(
        app_name="PortSync API",
        app_env="academic-demo",
        academic_demo=True,
        academic_inputs=True,
        evaluation_mvp=False,
        academic_proposal_ttl_seconds=ttl,
        demo_instance_id=instance_id or uuid4(),
        auth_secret=SimpleNamespace(get_secret_value=lambda: "academic-test-secret-0123456789abcdef0123456789"),
        database_url=str(db_mod.get_engine().url),
        redis_url="redis://redis:6379/0",
        mqtt_host="mosquitto",
        mqtt_port=1883,
    )


@pytest.fixture
def academic_env(monkeypatch):
    _enable_academic_routes()
    settings = _academic_settings()
    for target in (
        exec_mod,
        api_exec_mod,
        opt_route_mod,
        optimization_api,
        optimization_snapshot,
        eligibility,
        db_mod,
    ):
        monkeypatch.setattr(target, "get_settings", lambda: settings)

    def _check_identity_allowing_test_db(db):
        if not settings.academic_demo:
            raise exec_mod.HTTPException(404, "Academic execution unavailable")

    monkeypatch.setattr(exec_mod, "check_identity", _check_identity_allowing_test_db)
    monkeypatch.setattr(api_exec_mod, "check_identity", _check_identity_allowing_test_db)
    monkeypatch.setattr(optimization_api, "check_identity", _check_identity_allowing_test_db)

    published: list = []
    monkeypatch.setattr(api_exec_mod, "publish_resource_state_event", lambda event: published.append(event) or True)

    tag = uuid4().hex[:8].upper()
    created = {
        "user_ids": [],
        "vessel_ids": [],
        "visit_ids": [],
        "slot_ids": [],
        "container_ids": [],
        "job_ids": [],
        "dispatch_ids": [],
        "resource_ids": [],
        "capability_ids": [],
        "profile_ids": [],
        "link_ids": [],
        "window_ids": [],
        "req_ids": [],
    }

    with db_mod.get_session_factory()() as db:
        db.info[exec_mod.MARKER] = True
        users = {}
        for role in ("ADMIN", "PORT_OPERATOR", "YARD_OPERATOR", "CUSTOMS_DISPATCH"):
            user = User(
                name=f"R5 {role}",
                email=f"r5-{tag.lower()}-{role.lower()}@example.test",
                password_hash=hash_password("test-passphrase-1234"),
                role=role,
                active=True,
                account_status="ACTIVE",
            )
            db.add(user)
            db.flush()
            created["user_ids"].append(user.id)
            token_str, _ = create_access_token(user.id)
            users[role] = {
                "id": user.id,
                "headers": {"Authorization": f"Bearer {token_str}"},
            }

        now = datetime.now(UTC).replace(microsecond=0)
        horizon_start = now - timedelta(minutes=1)
        horizon_end = now + timedelta(hours=2)
        period = Range(horizon_start, horizon_end + timedelta(days=1), bounds="[)")

        bays = list(academic_policy.ACADEMIC_BAYS)
        for bay_id in bays:
            existing_bay = db.get(Resource, bay_id)
            if existing_bay is None:
                db.add(Resource(id=bay_id, type="RAIL_BAY", status="AVAILABLE", position={"source": "synthetic"}))
                created["resource_ids"].append(bay_id)
            else:
                existing_bay.status = "AVAILABLE"
                existing_bay.version += 1

        cap_code = academic_policy.ACADEMIC_OPERATION
        cap = db.scalar(select(Capability).where(Capability.code == cap_code))
        if cap is None:
            cap = Capability(code=cap_code, description=academic_policy.ACADEMIC_SOURCE, created_by=users["ADMIN"]["id"])
            db.add(cap)
            db.flush()
            created["capability_ids"].append(cap.id)

        for bay_id in bays:
            link = ResourceCapability(
                resource_id=bay_id,
                capability_id=cap.id,
                effective_period=period,
                source=academic_policy.ACADEMIC_SOURCE,
                created_by=users["ADMIN"]["id"],
            )
            win = ResourceAvailabilityWindow(
                resource_id=bay_id,
                period=period,
                kind="AVAILABLE",
                source=academic_policy.ACADEMIC_SOURCE,
                created_by=users["ADMIN"]["id"],
            )
            db.add_all([link, win])
            db.flush()
            created["link_ids"].append(link.id)
            created["window_ids"].append(win.id)

        existing_profile = db.scalar(
            select(DurationProfile).where(
                DurationProfile.operation_code == academic_policy.ACADEMIC_OPERATION,
                DurationProfile.role_code == academic_policy.ACADEMIC_ROLE,
                DurationProfile.capability_id == cap.id,
                DurationProfile.approval_status == "DRAFT",
                DurationProfile.provenance_type == "SYNTHETIC",
                DurationProfile.source == academic_policy.ACADEMIC_SOURCE,
                DurationProfile.effective_period.contains(Range(horizon_start, horizon_end, bounds="[)")),
            )
        )
        if existing_profile is None:
            next_ver = (
                db.scalar(
                    select(DurationProfile.version)
                    .where(
                        DurationProfile.operation_code == academic_policy.ACADEMIC_OPERATION,
                        DurationProfile.role_code == academic_policy.ACADEMIC_ROLE,
                        DurationProfile.capability_id == cap.id,
                    )
                    .order_by(DurationProfile.version.desc())
                    .limit(1)
                )
                or 0
            ) + 1
            profile = DurationProfile(
                operation_code=academic_policy.ACADEMIC_OPERATION,
                role_code=academic_policy.ACADEMIC_ROLE,
                capability_id=cap.id,
                version=next_ver,
                duration_value=academic_policy.ACADEMIC_SECONDS,
                duration_unit="SECOND",
                effective_period=period,
                provenance_type="SYNTHETIC",
                source=academic_policy.ACADEMIC_SOURCE,
                approval_status="DRAFT",
                created_by=users["ADMIN"]["id"],
            )
            db.add(profile)
            db.flush()
            created["profile_ids"].append(profile.id)
        else:
            profile = existing_profile

        vessel = Vessel(name=f"R5 Vessel {tag}", imo=f"R5-IMO-{tag}")
        db.add(vessel)
        db.flush()
        created["vessel_ids"].append(vessel.id)

        visit = VesselVisit(vessel_id=vessel.id, eta=now - timedelta(hours=1), ata=now, status="OPERATING")
        db.add(visit)
        db.flush()
        created["visit_ids"].append(visit.id)

        slot = YardSlot(id=f"R5-Y-{tag}", block="R5", capacity=2, occupied=1)
        db.add(slot)
        created["slot_ids"].append(slot.id)

        c1 = Container(
            id=f"R5-C1-{tag}",
            visit_id=visit.id,
            type="SYNTHETIC_CONTAINER",
            size_ft=20,
            weight_kg=10000,
            origin="SYNTHETIC_QUAYSIDE",
            destination="RAIL_STAGING",
            yard_slot_id=slot.id,
            status="WAITING",
            clearance="CLEARED",
        )
        c2 = Container(
            id=f"R5-C2-{tag}",
            visit_id=visit.id,
            type="SYNTHETIC_CONTAINER",
            size_ft=20,
            weight_kg=10000,
            origin="SYNTHETIC_QUAYSIDE",
            destination="RAIL_STAGING",
            yard_slot_id=None,
            status="WAITING",
            clearance="CLEARED",
        )
        db.add_all([c1, c2])
        created["container_ids"].extend([c1.id, c2.id])

        j1 = Job(
            container_id=c1.id,
            origin="SYNTHETIC_QUAYSIDE",
            destination="RAIL_STAGING",
            release_at=horizon_start,
            ready_at=horizon_start,
            deadline_at=horizon_end,
        )
        j2 = Job(
            container_id=c2.id,
            origin="SYNTHETIC_QUAYSIDE",
            destination="RAIL_STAGING",
            release_at=horizon_start,
            ready_at=horizon_start,
            deadline_at=horizon_end,
        )
        db.add_all([j1, j2])
        db.flush()
        created["job_ids"].extend([j1.id, j2.id])

        for jid in (j1.id, j2.id):
            req = JobResourceRequirement(
                job_id=jid,
                role_code=academic_policy.ACADEMIC_ROLE,
                operation_code=academic_policy.ACADEMIC_OPERATION,
                capability_id=cap.id,
                created_by=users["PORT_OPERATOR"]["id"],
            )
            db.add(req)
            db.flush()
            created["req_ids"].append(req.id)

        d_other = Dispatch(
            container_id=c2.id,
            mode="RAIL",
            bay_id=bays[0],
            destination="RAIL_OUT",
            planned_at=horizon_start + timedelta(minutes=30),
        )
        d_linked = Dispatch(
            container_id=c1.id,
            mode="RAIL",
            bay_id=bays[0],
            destination="RAIL_OUT",
            planned_at=horizon_start + timedelta(minutes=30),
        )
        db.add_all([d_other, d_linked])
        db.flush()
        created["dispatch_ids"].extend([d_other.id, d_linked.id])
        db.commit()

    try:
        yield SimpleNamespace(
            settings=settings,
            users=users,
            bays=bays,
            slot_id=slot.id,
            containers=(c1.id, c2.id),
            jobs=(j1.id, j2.id),
            dispatches={"linked": d_linked.id, "other": d_other.id},
            visit_id=visit.id,
            capability_id=cap.id,
            profile_id=profile.id,
            horizon={"starts_at": horizon_start.isoformat(), "ends_at": horizon_end.isoformat()},
            published=published,
            created=created,
        )
    finally:
        with db_mod.get_session_factory()() as db:
            db.info[exec_mod.MARKER] = True
            plan_ids = list(
                db.scalars(
                    select(Reservation.plan_id).where(Reservation.job_id.in_(created["job_ids"]))
                ).all()
            )
            if created["job_ids"]:
                db.execute(delete(Reservation).where(Reservation.job_id.in_(created["job_ids"])))
            if plan_ids:
                db.execute(delete(Plan).where(Plan.id.in_(plan_ids)))
                db.execute(delete(Event).where(Event.entity_type == "PLAN", Event.entity_id.in_([str(i) for i in plan_ids])))
            db.execute(delete(Event).where(Event.entity_type == "JOB", Event.entity_id.in_([str(i) for i in created["job_ids"]])))
            db.execute(delete(Event).where(Event.entity_type == "DISPATCH", Event.entity_id.in_([str(i) for i in created["dispatch_ids"]])))
            db.execute(delete(Event).where(Event.entity_type == "CONTAINER", Event.entity_id.in_(created["container_ids"])))
            db.execute(delete(Event).where(Event.entity_type == "YARD_SLOT", Event.entity_id.in_(created["slot_ids"])))
            db.execute(delete(Event).where(Event.entity_type == "RESOURCE", Event.entity_id.in_(created["resource_ids"])))
            db.execute(delete(Event).where(Event.entity_type == "VESSEL_VISIT", Event.entity_id.in_([str(i) for i in created["visit_ids"]])))
            db.execute(delete(Event).where(Event.actor_id.in_(created["user_ids"])))
            db.execute(delete(Dispatch).where(Dispatch.id.in_(created["dispatch_ids"])))
            db.execute(delete(JobResourceRequirement).where(JobResourceRequirement.id.in_(created["req_ids"])))
            db.execute(delete(Job).where(Job.id.in_(created["job_ids"])))
            db.execute(delete(Container).where(Container.id.in_(created["container_ids"])))
            db.execute(delete(YardSlot).where(YardSlot.id.in_(created["slot_ids"])))
            db.execute(delete(VesselVisit).where(VesselVisit.id.in_(created["visit_ids"])))
            db.execute(delete(Vessel).where(Vessel.id.in_(created["vessel_ids"])))
            db.execute(delete(DurationProfile).where(DurationProfile.id.in_(created["profile_ids"])))
            db.execute(delete(ResourceAvailabilityWindow).where(ResourceAvailabilityWindow.id.in_(created["window_ids"])))
            db.execute(delete(ResourceCapability).where(ResourceCapability.id.in_(created["link_ids"])))
            db.execute(delete(Capability).where(Capability.id.in_(created["capability_ids"])))
            db.execute(delete(Resource).where(Resource.id.in_(created["resource_ids"])))
            db.execute(delete(User).where(User.id.in_(created["user_ids"])))
            db.commit()


def _propose(env, job_id: int) -> httpx.Response:
    return request(
        "POST",
        "/api/operations/scheduling/optimization",
        headers=env.users["PORT_OPERATOR"]["headers"],
        json={
            "schema_version": "1.1",
            "job_ids": [job_id],
            "horizon": env.horizon,
            "solver_configuration": {"max_time_seconds": 2, "max_jobs": 1, "random_seed": 0, "num_search_workers": 1},
            "objective_configuration": {"primary": "MINIMIZE_UNASSIGNED_JOBS", "minimize_resource_idle_time": False},
        },
    )


def test_standard_and_production_reject_academic_execution_and_identity_mismatch(db_session, monkeypatch):
    # Default settings: academic_demo is False
    assert not Settings(_env_file=None).academic_demo
    with pytest.raises(exec_mod.HTTPException) as exc:
        exec_mod.check_identity(db_session)
    assert exc.value.status_code == 404

    # Even with academic_demo=True, an unmarked/non-academic database is refused with 403
    prod_like = _academic_settings()
    monkeypatch.setattr(exec_mod, "get_settings", lambda: prod_like)
    with pytest.raises(exec_mod.HTTPException) as mismatch:
        exec_mod.check_identity(db_session)
    assert mismatch.value.status_code == 403


def test_proposal_remains_side_effect_free_and_enforces_authorization(academic_env):
    env = academic_env
    res = _propose(env, env.jobs[0])
    assert res.status_code == 200, res.text
    token = res.headers.get("X-Academic-Proposal")
    assert token

    # Proposal generation alone does not persist plans/reservations or mutate job/resource
    with db_mod.get_session_factory()() as db:
        assert db.scalar(select(Reservation.id).where(Reservation.job_id == env.jobs[0])) is None
        assert db.get(Job, env.jobs[0]).status == "PENDING"

    # Unauthenticated and non-PORT_OPERATOR roles cannot approve
    assert request("POST", "/api/academic/plans", json={"proposal": token}).status_code == 401
    for role in ("ADMIN", "YARD_OPERATOR", "CUSTOMS_DISPATCH"):
        denied = request("POST", "/api/academic/plans", headers=env.users[role]["headers"], json={"proposal": token})
        assert denied.status_code == 403


def test_manipulated_wrong_instance_and_expired_proposals_are_rejected(academic_env, monkeypatch):
    env = academic_env
    res = _propose(env, env.jobs[0])
    token = res.headers["X-Academic-Proposal"]
    body, sig = token.split(".")

    # Tampered signature or body -> 409
    tampered_sig = token[:-1] + ("A" if token[-1] != "A" else "B")
    assert request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"],
                   json={"proposal": tampered_sig}).status_code == 409
    tampered_body = ("A" if body[0] != "A" else "B") + body[1:] + "." + sig
    assert request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"],
                   json={"proposal": tampered_body}).status_code == 409

    # Wrong academic instance UUID -> 409
    other_settings = _academic_settings(instance_id=uuid4())
    monkeypatch.setattr(exec_mod, "get_settings", lambda: other_settings)
    monkeypatch.setattr(api_exec_mod, "get_settings", lambda: other_settings)
    assert request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"],
                   json={"proposal": token}).status_code == 409

    # Restore instance and expire TTL -> 409
    monkeypatch.setattr(exec_mod, "get_settings", lambda: env.settings)
    monkeypatch.setattr(api_exec_mod, "get_settings", lambda: _academic_settings(instance_id=env.settings.demo_instance_id, ttl=0))
    expired = request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": token})
    assert expired.status_code == 409
    assert "expired" in expired.json()["message"].lower()


@pytest.mark.parametrize("mutation", ["job_version", "clearance_held", "profile_revoked", "availability_cancelled", "capability_revoked", "resource_busy"])
def test_stale_operational_or_config_state_rejects_approval(academic_env, mutation):
    env = academic_env
    token = _propose(env, env.jobs[0]).headers["X-Academic-Proposal"]

    with db_mod.get_session_factory()() as db:
        db.info[exec_mod.MARKER] = True
        if mutation == "job_version":
            job = db.get(Job, env.jobs[0])
            job.destination = "CHANGED_DESTINATION"
            job.version += 1
        elif mutation == "clearance_held":
            box = db.get(Container, env.containers[0])
            box.clearance = "HELD"
            box.version += 1
        elif mutation == "profile_revoked":
            db.get(DurationProfile, env.profile_id).approval_status = "REVOKED"
        elif mutation == "availability_cancelled":
            for win_id in env.created["window_ids"]:
                db.get(ResourceAvailabilityWindow, win_id).status = "CANCELLED"
        elif mutation == "capability_revoked":
            for link_id in env.created["link_ids"]:
                db.get(ResourceCapability, link_id).status = "REVOKED"
        elif mutation == "resource_busy":
            for bay_id in env.bays:
                bay = db.get(Resource, bay_id)
                bay.status = "MAINTENANCE"
                bay.version += 1
        db.commit()

    rejected = request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": token})
    assert rejected.status_code == 409
    assert "stale" in rejected.json()["message"].lower()


def test_partial_failure_rolls_back_approval_atomically(academic_env, monkeypatch):
    env = academic_env
    token = _propose(env, env.jobs[0]).headers["X-Academic-Proposal"]

    def fail_finish(*_args, **_kwargs):
        raise RuntimeError("simulated post-flush failure")

    monkeypatch.setattr(api_exec_mod, "finish", fail_finish)
    with pytest.raises(RuntimeError, match="simulated post-flush failure"):
        request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": token})

    with db_mod.get_session_factory()() as db:
        assert db.scalar(select(Reservation.id).where(Reservation.job_id == env.jobs[0])) is None
        assert db.get(Job, env.jobs[0]).status == "PENDING"
        for bay_id in env.bays:
            assert db.get(Resource, bay_id).status == "AVAILABLE"


def test_concurrent_approvals_and_duplicate_retry_preserve_integrity(academic_env):
    env = academic_env
    t1_a = _propose(env, env.jobs[0]).headers["X-Academic-Proposal"]
    # Second distinct proposal for the same job (different seed)
    t1_b = request(
        "POST",
        "/api/operations/scheduling/optimization",
        headers=env.users["PORT_OPERATOR"]["headers"],
        json={
            "schema_version": "1.1",
            "job_ids": [env.jobs[0]],
            "horizon": env.horizon,
            "solver_configuration": {"max_time_seconds": 2, "max_jobs": 1, "random_seed": 7, "num_search_workers": 1},
            "objective_configuration": {"primary": "MINIMIZE_UNASSIGNED_JOBS", "minimize_resource_idle_time": False},
        },
    ).headers["X-Academic-Proposal"]

    # Real concurrent requests against PostgreSQL with two distinct proposals for the same job
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(request, "POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": t1_a})
        f2 = pool.submit(request, "POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": t1_b})
        r1, r2 = f1.result(), f2.result()

    statuses = sorted([r1.status_code, r2.status_code])
    assert statuses == [200, 409], (r1.text, r2.text)

    winner = r1 if r1.status_code == 200 else r2
    winner_token = t1_a if r1.status_code == 200 else t1_b
    # Idempotent retry of the exact same winning proposal returns the same plan_id
    retry = request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": winner_token})
    assert retry.status_code == 200
    assert retry.json()["plan_id"] == winner.json()["plan_id"]

    with db_mod.get_session_factory()() as db:
        reserves = db.scalars(select(Reservation).where(Reservation.job_id == env.jobs[0])).all()
        assert len(reserves) == 1
        assert reserves[0].status == "ACTIVE"


def test_full_r5_lifecycle_clock_protection_and_dispatch_handoff(academic_env):
    env = academic_env
    # Force assignment onto bays[0] so it matches the linked RAIL dispatch bay_id
    with db_mod.get_session_factory()() as db:
        db.info[exec_mod.MARKER] = True
        bay2 = db.get(Resource, env.bays[1])
        bay2.status = "MAINTENANCE"
        bay2.version += 1
        db.commit()

    token = _propose(env, env.jobs[0]).headers["X-Academic-Proposal"]
    approved = request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": token})
    assert approved.status_code == 200, approved.text
    plan_data = approved.json()
    plan_id = plan_data["plan_id"]
    bay_id = plan_data["assignment"]["resource_id"]
    assert bay_id == env.bays[0]
    assert plan_data["status"] == "APPROVED"
    assert plan_data["job_status"] == "PLANNED"
    assert plan_data["reservation_status"] == "ACTIVE"
    assert plan_data["resource_status"] == "RESERVED"

    # Generic PATCH/DELETE on approved job, protected container, visit, or reserved bay is blocked by protect_assignments
    job_res = request("GET", f"/api/jobs/{env.jobs[0]}", headers=env.users["PORT_OPERATOR"]["headers"])
    etag = job_res.headers["ETag"]
    assert request("PATCH", f"/api/jobs/{env.jobs[0]}", headers={**env.users["PORT_OPERATOR"]["headers"], "If-Match": etag},
                   json={"destination": "ILLEGAL_EDIT"}).status_code == 409
    assert request("DELETE", f"/api/jobs/{env.jobs[0]}", headers={**env.users["PORT_OPERATOR"]["headers"], "If-Match": etag}).status_code == 409
    bay_res = request("GET", f"/api/resources/{bay_id}", headers=env.users["ADMIN"]["headers"])
    assert request("PATCH", f"/api/resources/{bay_id}", headers={**env.users["ADMIN"]["headers"], "If-Match": bay_res.headers["ETag"]},
                   json={"status": "MAINTENANCE"}).status_code == 409
    box_res = request("GET", f"/api/containers/{env.containers[0]}", headers=env.users["CUSTOMS_DISPATCH"]["headers"])
    assert request("PATCH", f"/api/containers/{env.containers[0]}", headers={**env.users["CUSTOMS_DISPATCH"]["headers"], "If-Match": box_res.headers["ETag"]},
                   json={"clearance": "HELD"}).status_code == 409

    # Cannot complete before start or step beyond boundary
    assert request("POST", f"/api/academic/plans/{plan_id}/transition/complete",
                   headers=env.users["PORT_OPERATOR"]["headers"]).status_code == 409

    # Role checks on transitions
    assert request("POST", f"/api/academic/plans/{plan_id}/transition/start",
                   headers=env.users["CUSTOMS_DISPATCH"]["headers"]).status_code == 403

    # Start simulated job (clock is already at horizon start == reservation start)
    started = request("POST", f"/api/academic/plans/{plan_id}/transition/start",
                      headers=env.users["PORT_OPERATOR"]["headers"])
    assert started.status_code == 200, started.text
    assert started.json()["job_status"] == "ACTIVE"
    assert started.json()["resource_status"] == "OPERATING"

    # Duplicate start & active cancellation & premature complete are rejected
    assert request("POST", f"/api/academic/plans/{plan_id}/transition/start",
                   headers=env.users["PORT_OPERATOR"]["headers"]).status_code == 409
    assert request("POST", f"/api/academic/plans/{plan_id}/transition/cancel",
                   headers=env.users["PORT_OPERATOR"]["headers"]).status_code == 409
    assert request("POST", f"/api/academic/plans/{plan_id}/transition/complete",
                   headers=env.users["PORT_OPERATOR"]["headers"]).status_code == 409

    # Step simulated clock to reservation end, then complete
    stepped = request("POST", f"/api/academic/plans/{plan_id}/transition/step",
                      headers=env.users["PORT_OPERATOR"]["headers"])
    assert stepped.status_code == 200, stepped.text
    assert datetime.fromisoformat(stepped.json()["clock"].replace("Z", "+00:00")) == datetime.fromisoformat(
        plan_data["assignment"]["ends_at"].replace("Z", "+00:00")
    )

    # Handoff before job completion is rejected
    assert request("POST", f"/api/academic/dispatches/{env.dispatches['linked']}/handoff/{plan_id}",
                   headers=env.users["CUSTOMS_DISPATCH"]["headers"]).status_code == 409

    completed = request("POST", f"/api/academic/plans/{plan_id}/transition/complete",
                        headers=env.users["PORT_OPERATOR"]["headers"])
    assert completed.status_code == 200, completed.text
    assert completed.json()["job_status"] == "COMPLETED"
    assert completed.json()["reservation_status"] == "COMPLETED"
    assert completed.json()["resource_status"] == "AVAILABLE"

    # Duplicate completion is rejected
    assert request("POST", f"/api/academic/plans/{plan_id}/transition/complete",
                   headers=env.users["PORT_OPERATOR"]["headers"]).status_code == 409

    # Wrong-container dispatch & unauthorized role handoff are rejected
    assert request("POST", f"/api/academic/dispatches/{env.dispatches['other']}/handoff/{plan_id}",
                   headers=env.users["CUSTOMS_DISPATCH"]["headers"]).status_code == 409
    assert request("POST", f"/api/academic/dispatches/{env.dispatches['linked']}/handoff/{plan_id}",
                   headers=env.users["PORT_OPERATOR"]["headers"]).status_code == 403

    # Valid CUSTOMS_DISPATCH handoff completes dispatch, releases yard slot, and updates container
    handed_off = request("POST", f"/api/academic/dispatches/{env.dispatches['linked']}/handoff/{plan_id}",
                         headers=env.users["CUSTOMS_DISPATCH"]["headers"])
    assert handed_off.status_code == 200, handed_off.text
    assert handed_off.json()["dispatch_id"] == env.dispatches["linked"]

    # Duplicate handoff is rejected
    assert request("POST", f"/api/academic/dispatches/{env.dispatches['linked']}/handoff/{plan_id}",
                   headers=env.users["CUSTOMS_DISPATCH"]["headers"]).status_code == 409

    with db_mod.get_session_factory()() as db:
        box = db.get(Container, env.containers[0])
        slot = db.get(YardSlot, env.slot_id)
        dispatch = db.get(Dispatch, env.dispatches["linked"])
        assert box.status == "DISPATCHED"
        assert box.yard_slot_id is None
        assert slot.occupied == 0
        assert dispatch.status == "DISPATCHED"
        assert dispatch.actual_at is not None

        # Verify audit events were written with actor and simulated clock
        event_types = set(
            db.scalars(select(Event.type).where(Event.entity_type == "PLAN", Event.entity_id == str(plan_id))).all()
        )
        assert {"ACADEMIC_PLAN_APPROVED", "ACADEMIC_JOB_ACTIVE", "ACADEMIC_CLOCK_STEPPED",
                "ACADEMIC_JOB_COMPLETED", "ACADEMIC_HANDOFF_CONFIRMED"}.issubset(event_types)
        assert len(env.published) >= 3  # RESERVED, OPERATING, AVAILABLE


def test_concurrent_overlapping_bay_approvals_for_distinct_jobs(academic_env):
    env = academic_env
    # Disable second bay so both Job 0 and Job 1 target the exact same bay[0] and same start interval
    with db_mod.get_session_factory()() as db:
        db.info[exec_mod.MARKER] = True
        bay2 = db.get(Resource, env.bays[1])
        bay2.status = "MAINTENANCE"
        bay2.version += 1
        db.commit()

    t1 = _propose(env, env.jobs[0]).headers["X-Academic-Proposal"]
    t2 = _propose(env, env.jobs[1]).headers["X-Academic-Proposal"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(request, "POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": t1})
        f2 = pool.submit(request, "POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": t2})
        r1, r2 = f1.result(), f2.result()

    assert sorted([r1.status_code, r2.status_code]) == [200, 409], (r1.text, r2.text)

    # Attempting to approve the loser sequentially must still be rejected cleanly (stale/conflict)
    loser_token = t2 if r1.status_code == 200 else t1
    seq_retry = request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": loser_token})
    assert seq_retry.status_code == 409

    with db_mod.get_session_factory()() as db:
        active = db.scalars(select(Reservation).where(Reservation.resource_id == env.bays[0], Reservation.status == "ACTIVE")).all()
        assert len(active) == 1


def test_planned_job_cancellation_releases_reservation_and_bay(academic_env):
    env = academic_env
    token = _propose(env, env.jobs[1]).headers["X-Academic-Proposal"]
    approved = request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": token})
    assert approved.status_code == 200
    plan_id = approved.json()["plan_id"]
    bay_id = approved.json()["assignment"]["resource_id"]

    cancelled = request("POST", f"/api/academic/plans/{plan_id}/transition/cancel",
                        headers=env.users["PORT_OPERATOR"]["headers"])
    assert cancelled.status_code == 200, cancelled.text
    body = cancelled.json()
    assert body["job_status"] == "CANCELLED"
    assert body["reservation_status"] == "CANCELLED"
    assert body["resource_status"] == "AVAILABLE"

    with db_mod.get_session_factory()() as db:
        assert db.get(Resource, bay_id).status == "AVAILABLE"
        assert db.get(Job, env.jobs[1]).status == "CANCELLED"


def test_step_before_start_when_ready_after_horizon_start(academic_env):
    env = academic_env
    # Shift job 1 readiness 5 minutes past horizon_start so clock must step to start first
    with db_mod.get_session_factory()() as db:
        db.info[exec_mod.MARKER] = True
        job = db.get(Job, env.jobs[1])
        job.ready_at = datetime.fromisoformat(env.horizon["starts_at"]) + timedelta(minutes=5)
        job.version += 1
        db.commit()

    token = _propose(env, env.jobs[1]).headers["X-Academic-Proposal"]
    approved = request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": token})
    assert approved.status_code == 200
    plan_id = approved.json()["plan_id"]
    assert approved.json()["clock"] != approved.json()["assignment"]["starts_at"]

    # Starting before simulated clock reaches reservation start fails
    assert request("POST", f"/api/academic/plans/{plan_id}/transition/start",
                   headers=env.users["PORT_OPERATOR"]["headers"]).status_code == 409

    # Step clock to reservation start, then start succeeds
    step_to_start = request("POST", f"/api/academic/plans/{plan_id}/transition/step",
                            headers=env.users["PORT_OPERATOR"]["headers"])
    assert step_to_start.status_code == 200
    assert datetime.fromisoformat(step_to_start.json()["clock"].replace("Z", "+00:00")) == datetime.fromisoformat(
        approved.json()["assignment"]["starts_at"].replace("Z", "+00:00")
    )
    assert request("POST", f"/api/academic/plans/{plan_id}/transition/start",
                   headers=env.users["PORT_OPERATOR"]["headers"]).status_code == 200


def test_proposal_signature_uses_derived_subkey(academic_env):
    env = academic_env
    token = _propose(env, env.jobs[0]).headers["X-Academic-Proposal"]
    body, sig = token.split(".")
    raw_secret = env.settings.auth_secret.get_secret_value().encode()
    raw_hmac = hmac.new(raw_secret, b"portsync-academic-plan-v1\0" + body.encode(), hashlib.sha256).hexdigest()
    assert sig != raw_hmac
    forged = f"{body}.{raw_hmac}"
    rejected = request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": forged})
    assert rejected.status_code == 409
    assert "signature" in rejected.json()["message"].lower()


def test_concurrent_generic_mutation_race_with_approval(academic_env):
    env = academic_env
    token = _propose(env, env.jobs[0]).headers["X-Academic-Proposal"]
    etag = request("GET", f"/api/jobs/{env.jobs[0]}", headers=env.users["PORT_OPERATOR"]["headers"]).headers["ETag"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_approve = pool.submit(request, "POST", "/api/academic/plans",
                                headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": token})
        f_patch = pool.submit(request, "PATCH", f"/api/jobs/{env.jobs[0]}",
                              headers={**env.users["PORT_OPERATOR"]["headers"], "If-Match": etag},
                              json={"destination": "CONCURRENT_EDIT"})
        r_approve, r_patch = f_approve.result(), f_patch.result()

    assert sorted([r_approve.status_code, r_patch.status_code]) == [200, 409], (r_approve.text, r_patch.text)
    with db_mod.get_session_factory()() as db:
        job = db.get(Job, env.jobs[0])
        reserves = db.scalars(select(Reservation).where(Reservation.job_id == env.jobs[0])).all()
        if r_approve.status_code == 200:
            assert job.status == "PLANNED"
            assert len(reserves) == 1 and reserves[0].status == "ACTIVE"
        else:
            assert job.status == "PENDING" and job.destination == "CONCURRENT_EDIT"
            assert len(reserves) == 0


def test_scheduling_data_routes_and_post_commit_publish_guards(academic_env, monkeypatch):
    env = academic_env
    # Failed approval leaves zero resource-state publications and zero equipment commands/tasks
    token = _propose(env, env.jobs[0]).headers["X-Academic-Proposal"]
    with monkeypatch.context() as mp:
        mp.setattr(api_exec_mod, "publish_resource_state_event", lambda _ev: (_ for _ in ()).throw(AssertionError("should not publish")))
        mp.setattr(api_exec_mod, "finish", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("pre-commit abort")))
        with pytest.raises(RuntimeError, match="pre-commit abort"):
            request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": token})
    assert env.published == []

    approved = request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": token})
    assert approved.status_code == 200, approved.text
    bay_id = approved.json()["assignment"]["resource_id"]

    # Active reservation blocks ADMIN maintenance window and new duration profile writes
    win = request("POST", f"/api/resources/{bay_id}/availability-windows", headers=env.users["ADMIN"]["headers"],
                  json={"starts_at": env.horizon["starts_at"], "ends_at": env.horizon["ends_at"],
                        "kind": "MAINTENANCE", "source": "TEST_GUARD"})
    assert win.status_code == 409
    prof = request("POST", "/api/operations/scheduling/duration-profiles", headers=env.users["ADMIN"]["headers"],
                   json={"operation_code": "ACADEMIC_RAIL_STAGE", "role_code": "RAIL_BAY",
                         "capability_id": env.capability_id, "duration_value": "120", "duration_unit": "SECOND",
                         "starts_at": env.horizon["starts_at"], "ends_at": env.horizon["ends_at"],
                         "provenance_type": "MEASURED", "source": "TEST_GUARD"})
    assert prof.status_code == 409

    with db_mod.get_session_factory()() as db:
        assert db.scalar(select(Command.id)) is None
        assert db.scalar(select(Task.id)) is None


def test_idempotent_retry_succeeds_after_ttl_while_unapproved_expired_fails(academic_env, monkeypatch):
    env = academic_env
    t_approved = _propose(env, env.jobs[0]).headers["X-Academic-Proposal"]
    t_unapproved = _propose(env, env.jobs[1]).headers["X-Academic-Proposal"]
    first = request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": t_approved})
    assert first.status_code == 200

    # Simulate TTL expiration after first approval succeeded
    expired_settings = _academic_settings(instance_id=env.settings.demo_instance_id, ttl=0)
    monkeypatch.setattr(api_exec_mod, "get_settings", lambda: expired_settings)
    monkeypatch.setattr(exec_mod, "get_settings", lambda: expired_settings)

    retry = request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": t_approved})
    assert retry.status_code == 200
    assert retry.json()["plan_id"] == first.json()["plan_id"]

    unapproved_expired = request("POST", "/api/academic/plans", headers=env.users["PORT_OPERATOR"]["headers"], json={"proposal": t_unapproved})
    assert unapproved_expired.status_code == 409
    assert "expired" in unapproved_expired.json()["message"].lower()
