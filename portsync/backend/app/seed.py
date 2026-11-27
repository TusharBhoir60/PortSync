"""Insert the repeatable synthetic dataset for local development and tests."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.database import get_session_factory
from app.models import Container, Event, Resource, Vessel, VesselVisit, YardSlot

SEED_SET = "milestone2-foundation"


def _mark_synthetic(session: Session, entity_type: str, entity_id: str) -> None:
    session.add(
        Event(
            entity_type=entity_type,
            entity_id=entity_id,
            type="SYNTHETIC_SEED",
            actor_id=None,
            details={"source": "synthetic", "seed_set": SEED_SET},
        )
    )


def seed(session: Session) -> dict[str, int]:
    """Idempotently add sample rows; every inserted row gets a synthetic event."""
    counts = {"berths": 0, "cranes": 0, "trucks": 0, "rail_bays": 0, "gates": 0,
              "vessels": 0, "visits": 0, "containers": 0, "yard_slots": 0}

    resource_rows = [
        *((f"B{i}", "BERTH") for i in range(1, 5)),
        *((f"C{i}", "CRANE") for i in range(1, 5)),
        *((f"T{i:02d}", "TRUCK") for i in range(1, 17)),
        ("RB1", "RAIL_BAY"),
        ("RB2", "RAIL_BAY"),
        ("G1", "GATE"),
    ]
    for resource_id, resource_type in resource_rows:
        if session.get(Resource, resource_id) is not None:
            continue
        resource = Resource(
            id=resource_id,
            type=resource_type,
            status="AVAILABLE",
            health_pct=100 if resource_type == "CRANE" else None,
            fuel_pct=100 if resource_type == "TRUCK" else None,
            position={"source": "synthetic", "x": len(resource_id), "y": 0},
        )
        session.add(resource)
        session.flush()
        _mark_synthetic(session, "RESOURCE", resource_id)
        counts[{"BERTH": "berths", "CRANE": "cranes", "TRUCK": "trucks",
                "RAIL_BAY": "rail_bays", "GATE": "gates"}[resource_type]] += 1

    vessel_rows = [
        ("SYN-IMO-0001", "SYNTHETIC MV Northstar"),
        ("SYN-IMO-0002", "SYNTHETIC MV Harborlight"),
        ("SYN-IMO-0003", "SYNTHETIC MV Blue Meridian"),
    ]
    vessel_ids: list[int] = []
    for imo, name in vessel_rows:
        vessel = session.query(Vessel).filter(Vessel.imo == imo).one_or_none()
        if vessel is None:
            vessel = Vessel(imo=imo, name=name)
            session.add(vessel)
            session.flush()
            _mark_synthetic(session, "VESSEL", str(vessel.id))
            counts["vessels"] += 1
        vessel_ids.append(vessel.id)

    now = datetime.now(timezone.utc)
    for index, vessel_id in enumerate(vessel_ids, start=1):
        seed_marker = f"{SEED_SET}-VISIT-{index}"
        visit = session.query(VesselVisit).filter(VesselVisit.cargo_type == seed_marker).one_or_none()
        if visit is None:
            visit = VesselVisit(
                vessel_id=vessel_id,
                eta=now + timedelta(days=index),
                cargo_type=seed_marker,
                status="APPROACHING",
            )
            session.add(visit)
            session.flush()
            _mark_synthetic(session, "VESSEL_VISIT", str(visit.id))
            counts["visits"] += 1

    slot_rows = [("YSA-001", "YARD-A"), ("YSA-002", "YARD-A"), ("YSB-001", "YARD-B"), ("YSB-002", "YARD-B")]
    for slot_id, block in slot_rows:
        if session.get(YardSlot, slot_id) is not None:
            continue
        session.add(YardSlot(id=slot_id, block=block, position={"source": "synthetic"}, capacity=10, occupied=0))
        session.flush()
        _mark_synthetic(session, "YARD_SLOT", slot_id)
        counts["yard_slots"] += 1

    visits = session.query(VesselVisit).filter(VesselVisit.cargo_type.like(f"{SEED_SET}-VISIT-%")).order_by(VesselVisit.id).all()
    sample_containers = [
        ("SYN-CNT-0001", 20, "GENERAL"),
        ("SYN-CNT-0002", 40, "REFRIGERATED"),
        ("SYN-CNT-0003", 40, "GENERAL"),
        ("SYN-CNT-0004", 20, "HAZARDOUS"),
    ]
    for index, (container_id, size_ft, category) in enumerate(sample_containers):
        if session.get(Container, container_id) is not None:
            continue
        container = Container(
            id=container_id,
            visit_id=visits[index % len(visits)].id if visits else None,
            type="SYNTHETIC_CONTAINER",
            size_ft=size_ft,
            weight_kg=12000 + index * 1500,
            cargo_category=category,
            origin="SYNTHETIC_ORIGIN",
            destination="SYNTHETIC_DESTINATION",
            yard_slot_id=None,
            status="WAITING",
            clearance="PENDING",
        )
        session.add(container)
        session.flush()
        _mark_synthetic(session, "CONTAINER", container_id)
        counts["containers"] += 1

    return counts


def main() -> None:
    factory = get_session_factory()
    with factory.begin() as session:
        counts = seed(session)
    print(f"Synthetic seed set {SEED_SET}: {counts}")


if __name__ == "__main__":
    main()
