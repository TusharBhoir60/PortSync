from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING

from psycopg.types.range import Range
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    Capability,
    Container,
    DurationProfile,
    Job,
    JobResourceRequirement,
    Reservation,
    Resource,
    ResourceAvailabilityWindow,
    ResourceCapability,
    VesselVisit,
)
from app.scheduling.academic_policy import (
    ACADEMIC_BAYS, ACADEMIC_OPERATION, ACADEMIC_ROLE, ACADEMIC_SECONDS, ACADEMIC_SOURCE,
)
from app.schemas.scheduling_data import EligibilityItem, EligibilityRequest, EligibilityResponse


def usable_duration_profile():
    approved = (DurationProfile.approval_status == "APPROVED") & (
        DurationProfile.provenance_type.in_(["MEASURED", "APPROVED_STUDY"])
    )
    if not get_settings().academic_inputs:
        return approved
    return approved | (
        (DurationProfile.approval_status == "DRAFT")
        & (DurationProfile.provenance_type == "SYNTHETIC")
        & (DurationProfile.source == ACADEMIC_SOURCE)
        & (DurationProfile.operation_code == ACADEMIC_OPERATION)
        & (DurationProfile.capability_id.in_(select(Capability.id).where(Capability.code == ACADEMIC_OPERATION)))
        & (DurationProfile.role_code == ACADEMIC_ROLE)
        & (DurationProfile.duration_unit == "SECOND")
        & (DurationProfile.duration_value == ACADEMIC_SECONDS)
    )


def _covers_interval(period, start: datetime, end: datetime) -> bool:
    return period.lower <= start and period.upper >= end


def _candidate_start(
    *,
    horizon_start: datetime,
    horizon_end: datetime,
    earliest_start: datetime,
    duration: timedelta,
    capability_period,
    profile_period,
    available_period,
    reservations: list,
) -> datetime | None:
    start = max(horizon_start, earliest_start, capability_period.lower, profile_period.lower, available_period.lower)
    limit = min(horizon_end, capability_period.upper, profile_period.upper, available_period.upper)
    blockers = sorted(
        (item.period.lower, item.period.upper)
        for item in reservations
        if item.period.lower < limit and item.period.upper > start
    )
    for blocked_start, blocked_end in blockers:
        finish = start + duration
        if finish <= blocked_start:
            return start if finish <= limit else None
        if start < blocked_end and finish > blocked_start:
            start = max(start, blocked_end)
            if start + duration > limit:
                return None
    return start if start + duration <= limit else None


def assess_scheduling_eligibility(db: Session, request: EligibilityRequest) -> EligibilityResponse:
    snapshot_at = db.scalar(select(func.transaction_timestamp()))
    jobs = {
        job.id: job
        for job in db.scalars(select(Job).where(Job.id.in_(request.job_ids))).all()
    }
    items: list[EligibilityItem] = []

    for job_id in request.job_ids:
        job = jobs.get(job_id)
        reasons: list[str] = []
        candidates: set[str] = set()
        used_profile: DurationProfile | None = None
        proposed_reservation_blocked = False
        role_count = 0
        if job is None:
            items.append(EligibilityItem(job_id=job_id, status="INELIGIBLE", reasons=["JOB_NOT_FOUND"],
                                         requirement_role_count=0, candidate_resource_ids=[],
                                         duration_profile_id=None, duration_profile_version=None))
            continue

        # This is the explicit M4.3 policy; it is not an implicit dependency on
        # the EDF endpoint's eligibility implementation.
        if job.status != "PENDING":
            reasons.append(f"JOB_STATUS_{job.status}_NOT_CANDIDATE")
        existing_job_reservations = db.scalars(select(Reservation).where(
            Reservation.job_id == job_id,
            Reservation.status.in_(["ACTIVE", "PROPOSED"]),
        )).all()
        if any(row.status == "ACTIVE" for row in existing_job_reservations):
            reasons.append("JOB_HAS_ACTIVE_RESERVATION_FIXED")
        elif existing_job_reservations:
            reasons.append("JOB_HAS_PROPOSED_RESERVATION_POLICY_UNRESOLVED")
        if job.ready_at is None:
            reasons.append("READY_AT_REQUIRED")
        earliest_start = max(job.release_at, job.ready_at) if job.ready_at is not None else job.release_at
        if earliest_start >= request.ends_at:
            reasons.append("JOB_NOT_READY_WITHIN_HORIZON")

        container = db.get(Container, job.container_id)
        if container is None:
            reasons.append("CONTAINER_REFERENCE_MISSING")
        elif container.clearance == "HELD":
            reasons.append("CONTAINER_CLEARANCE_HELD")
        elif container.clearance != "CLEARED":
            # Pending clearance is deliberately indeterminate: clearance's
            # relation to each move type is not yet an approved rule.
            reasons.append("CONTAINER_CLEARANCE_POLICY_UNRESOLVED")
        if container is not None:
            if container.status != "WAITING":
                reasons.append("CONTAINER_STATE_POLICY_UNRESOLVED")
            if container.visit_id is not None:
                visit = db.get(VesselVisit, container.visit_id)
                if visit is None or visit.status in {"COMPLETED", "CANCELLED"}:
                    reasons.append("VESSEL_VISIT_STATE_POLICY_UNRESOLVED")

        requirement_rows = db.scalars(select(JobResourceRequirement).where(
            JobResourceRequirement.job_id == job_id
        ).order_by(JobResourceRequirement.role_code)).all()
        role_count = len(requirement_rows)
        if role_count == 0:
            reasons.append("RESOURCE_REQUIREMENT_MISSING")
        elif role_count > 1:
            reasons.append("MULTI_RESOURCE_ROLE_UNSUPPORTED")
        else:
            requirement = requirement_rows[0]
            capability = db.get(Capability, requirement.capability_id)
            if capability is None or not capability.active:
                reasons.append("REQUIRED_CAPABILITY_INACTIVE_OR_MISSING")
            profiles = db.scalars(select(DurationProfile).where(
                DurationProfile.operation_code == requirement.operation_code,
                DurationProfile.role_code == requirement.role_code,
                DurationProfile.capability_id == requirement.capability_id,
                usable_duration_profile(),
                DurationProfile.effective_period.contains(
                    Range(request.starts_at, request.ends_at, bounds="[)")
                ),
            )).all()
            if not profiles:
                reasons.append("APPROVED_DURATION_PROFILE_MISSING")
            elif len(profiles) > 1:
                reasons.append("APPROVED_DURATION_PROFILE_AMBIGUOUS")
            else:
                used_profile = profiles[0]
                resources = db.scalars(select(Resource).where(Resource.status == "AVAILABLE")).all()
                for resource in resources:
                    if used_profile.provenance_type == "SYNTHETIC" and (
                        resource.type != "RAIL_BAY" or resource.id not in ACADEMIC_BAYS
                    ):
                        continue
                    links = db.scalars(select(ResourceCapability).where(
                        ResourceCapability.resource_id == resource.id,
                        ResourceCapability.capability_id == requirement.capability_id,
                        ResourceCapability.status == "ACTIVE",
                        ResourceCapability.effective_period.op("&&")(
                            Range(request.starts_at, request.ends_at, bounds="[)")
                        ),
                    )).all()
                    windows = db.scalars(select(ResourceAvailabilityWindow).where(
                        ResourceAvailabilityWindow.resource_id == resource.id,
                        ResourceAvailabilityWindow.kind == "AVAILABLE",
                        ResourceAvailabilityWindow.status == "ACTIVE",
                        ResourceAvailabilityWindow.period.op("&&")(
                            Range(request.starts_at, request.ends_at, bounds="[)")
                        ),
                    )).all()
                    reservations = db.scalars(select(Reservation).where(
                        Reservation.resource_id == resource.id,
                        Reservation.status == "ACTIVE",
                        Reservation.period.op("&&")(
                            Range(request.starts_at, request.ends_at, bounds="[)")
                        ),
                    )).all()
                    proposed_reservations = db.scalars(select(Reservation).where(
                        Reservation.resource_id == resource.id,
                        Reservation.status == "PROPOSED",
                        Reservation.period.op("&&")(
                            Range(request.starts_at, request.ends_at, bounds="[)")
                        ),
                    )).all()
                    raw_seconds = Decimal(used_profile.duration_value) * (60 if used_profile.duration_unit == "MINUTE" else 1)
                    duration_seconds = int(raw_seconds.to_integral_value(rounding=ROUND_CEILING))
                    duration = timedelta(seconds=duration_seconds)
                    for link in links:
                        for window in windows:
                            fit_without_proposals = _candidate_start(
                                horizon_start=request.starts_at,
                                horizon_end=request.ends_at,
                                earliest_start=earliest_start,
                                duration=duration,
                                capability_period=link.effective_period,
                                profile_period=used_profile.effective_period,
                                available_period=window.period,
                                reservations=reservations,
                            )
                            if fit_without_proposals is None:
                                continue
                            fit_with_proposals = _candidate_start(
                                horizon_start=request.starts_at,
                                horizon_end=request.ends_at,
                                earliest_start=earliest_start,
                                duration=duration,
                                capability_period=link.effective_period,
                                profile_period=used_profile.effective_period,
                                available_period=window.period,
                                reservations=reservations + proposed_reservations,
                            )
                            if fit_with_proposals is not None:
                                candidates.add(resource.id)
                            else:
                                proposed_reservation_blocked = True
                if not candidates:
                    reasons.append(
                        "PROPOSED_RESERVATION_POLICY_UNRESOLVED" if proposed_reservation_blocked
                        else "NO_RESOURCE_WITH_CAPABILITY_DURATION_AND_AVAILABILITY"
                    )

        hard_reasons = {
            "JOB_NOT_FOUND", "JOB_STATUS_COMPLETED_NOT_CANDIDATE", "JOB_STATUS_CANCELLED_NOT_CANDIDATE",
            "JOB_STATUS_ACTIVE_NOT_CANDIDATE", "JOB_STATUS_PLANNED_NOT_CANDIDATE", "JOB_STATUS_HELD_NOT_CANDIDATE",
            "READY_AT_REQUIRED", "JOB_NOT_READY_WITHIN_HORIZON", "CONTAINER_REFERENCE_MISSING",
            "CONTAINER_CLEARANCE_HELD", "RESOURCE_REQUIREMENT_MISSING", "MULTI_RESOURCE_ROLE_UNSUPPORTED",
            "JOB_HAS_ACTIVE_RESERVATION_FIXED", "REQUIRED_CAPABILITY_INACTIVE_OR_MISSING", "APPROVED_DURATION_PROFILE_MISSING",
            "NO_RESOURCE_WITH_CAPABILITY_DURATION_AND_AVAILABILITY",
        }
        if any(reason in hard_reasons for reason in reasons):
            state = "INELIGIBLE"
        elif reasons:
            state = "INDETERMINATE"
        else:
            state = "ELIGIBLE"
        items.append(EligibilityItem(
            job_id=job_id,
            status=state,
            reasons=reasons,
            requirement_role_count=role_count,
            candidate_resource_ids=sorted(candidates),
            duration_profile_id=used_profile.id if used_profile else None,
            duration_profile_version=used_profile.version if used_profile else None,
        ))

    return EligibilityResponse(
        data_snapshot_at=snapshot_at,
        horizon_starts_at=request.starts_at,
        horizon_ends_at=request.ends_at,
        items=items,
    )
