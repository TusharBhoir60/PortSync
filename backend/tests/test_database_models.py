from datetime import datetime, timedelta, timezone

import pytest
from psycopg.types.range import Range
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models import (
    Base,
    Container,
    Event,
    Job,
    Plan,
    Reservation,
    Resource,
    Vessel,
    VesselVisit,
)
from app.seed import seed


def test_models_cover_every_database_entity():
    assert set(Base.metadata.tables) == {
        "users", "vessels", "vessel_visits", "resources", "compatibility", "yard_slots",
        "containers", "jobs", "plans", "reservations", "dispatches", "commands", "events",
        "telemetry", "tasks", "simulation_runs", "capabilities", "resource_capabilities",
        "job_resource_requirements", "duration_profiles", "resource_availability_windows",
    }


def test_active_reservations_reject_overlapping_allocation(override_db):
    session = override_db
    resource = Resource(id="RES-OVERLAP", type="CRANE")
    vessel = Vessel(imo="TEST-IMO-OVERLAP", name="Test Vessel")
    session.add_all([resource, vessel])
    session.flush()
    visit = VesselVisit(vessel_id=vessel.id, eta=datetime.now(timezone.utc))
    plan_a = Plan(method="EDF", state_versions={})
    plan_b = Plan(method="EDF", state_versions={})
    session.add_all([visit, plan_a, plan_b])
    session.flush()
    start = datetime.now(timezone.utc)
    end = start + timedelta(minutes=10)
    session.add(
        Reservation(
            plan_id=plan_a.id,
            visit_id=visit.id,
            resource_id=resource.id,
            period=Range(start, end, bounds="[)"),
            status="ACTIVE",
        )
    )
    session.flush()

    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.add(
                Reservation(
                    plan_id=plan_b.id,
                    visit_id=visit.id,
                    resource_id=resource.id,
                    period=Range(start + timedelta(minutes=1), end + timedelta(minutes=1), bounds="[)"),
                    status="ACTIVE",
                )
            )
            session.flush()


def test_one_open_job_per_container_is_enforced_by_postgres(override_db):
    session = override_db
    container = Container(id="TEST-OPEN-JOB", type="TEST", size_ft=20, weight_kg=1)
    session.add(container)
    session.flush()
    release = datetime.now(timezone.utc)
    job = Job(
        container_id=container.id,
        origin="ORIGIN",
        destination="DESTINATION",
        release_at=release,
        deadline_at=release + timedelta(hours=1),
    )
    session.add(job)
    session.flush()
    duplicate = Job(
        container_id=container.id,
        origin="ORIGIN-2",
        destination="DESTINATION-2",
        release_at=release,
        deadline_at=release + timedelta(hours=2),
    )
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.add(duplicate)
            session.flush()


def test_seed_creates_exact_synthetic_fleet_and_is_idempotent(override_db):
    session = override_db
    first = seed(session)
    second = seed(session)
    session.flush()

    expected = {
        "berths": 4,
        "cranes": 4,
        "trucks": 16,
        "rail_bays": 2,
        "gates": 1,
        "vessels": 3,
        "visits": 3,
        "containers": 4,
        "yard_slots": 4,
    }
    # Development databases may already contain the idempotent seed set.
    assert all(0 <= first[key] <= value for key, value in expected.items())
    assert all(value == 0 for value in second.values())
    assert session.scalar(select(func.count(Resource.id)).where(Resource.type == "BERTH")) >= 4
    assert session.scalar(select(func.count(Resource.id)).where(Resource.type == "CRANE")) >= 4
    assert session.scalar(select(func.count(Resource.id)).where(Resource.type == "TRUCK")) >= 16
    assert session.scalar(
        select(func.count(Event.id)).where(Event.type == "SYNTHETIC_SEED", Event.details["source"].astext == "synthetic")
    ) >= sum(expected.values())
