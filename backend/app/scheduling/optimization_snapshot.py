"""Read-only adapter from the M4.3 eligibility snapshot to pure CP-SAT input."""

from __future__ import annotations

import time
from decimal import Decimal, ROUND_CEILING

from psycopg.types.range import Range
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    DurationProfile,
    Job,
    JobResourceRequirement,
    Reservation,
    ResourceAvailabilityWindow,
    ResourceCapability,
)
from app.scheduling.cp_sat import (
    ActiveReservation,
    ApprovedSoftDeadlinePolicy,
    ExcludedJob,
    ObjectiveConfiguration,
    OptimizationProblem,
    ResourceOption,
    SchedulableJob,
    TimeInterval,
)
from app.scheduling.eligibility import assess_scheduling_eligibility, usable_duration_profile
from app.schemas.scheduling_data import EligibilityRequest


def _intersection(start, end, other_start, other_end):
    starts_at = max(start, other_start)
    ends_at = min(end, other_end)
    return TimeInterval(starts_at, ends_at) if starts_at < ends_at else None


def duration_profile_to_seconds(value: Decimal, unit: str) -> int:
    """Convert the approved profile duration upward to whole seconds."""

    if value <= 0 or unit not in {"SECOND", "MINUTE"}:
        raise ValueError("duration must be positive and use SECOND or MINUTE")
    seconds = value * (60 if unit == "MINUTE" else 1)
    return int(seconds.to_integral_value(rounding=ROUND_CEILING))


def build_validated_optimization_problem(
    db: Session,
    request: EligibilityRequest,
    *,
    soft_deadline_policy: ApprovedSoftDeadlinePolicy | None = None,
) -> OptimizationProblem:
    """Build solver input only after M4.3 eligibility passes in this snapshot.

    The caller must provide the existing read-only REPEATABLE READ session from
    ``get_repeatable_read_db``. This function performs queries only and does not
    commit, flush, or modify operational records.
    """

    snapshot_started = time.perf_counter()
    eligibility = assess_scheduling_eligibility(db, request)
    horizon = TimeInterval(request.starts_at, request.ends_at)
    horizon_range = Range(request.starts_at, request.ends_at, bounds="[)")
    eligibility_by_job = {item.job_id: item for item in eligibility.items}
    eligible_ids = [item.job_id for item in eligibility.items if item.status == "ELIGIBLE"]
    jobs_by_id = {
        row.id: row for row in db.scalars(select(Job).where(Job.id.in_(eligible_ids))).all()
    } if eligible_ids else {}

    excluded = [
        ExcludedJob(item.job_id, tuple(item.reasons), item.status)
        for item in eligibility.items
        if item.status != "ELIGIBLE"
    ]
    jobs: list[SchedulableJob] = []
    resource_ids: set[str] = set()

    for job_id in eligible_ids:
        job = jobs_by_id.get(job_id)
        item = eligibility_by_job[job_id]
        if job is None or item.duration_profile_id is None:
            raise RuntimeError("M4.3 eligibility result is inconsistent with its database snapshot")
        requirements = db.scalars(select(JobResourceRequirement).where(
            JobResourceRequirement.job_id == job_id
        )).all()
        if len(requirements) != 1:
            raise RuntimeError("M4.3 eligibility admitted a job without exactly one resource role")
        requirement = requirements[0]
        profile = db.scalar(select(DurationProfile).where(
            DurationProfile.id == item.duration_profile_id, usable_duration_profile()
        ))
        if (
            profile is None
            or profile.version != item.duration_profile_version
            or profile.capability_id != requirement.capability_id
            or profile.role_code != requirement.role_code
            or profile.operation_code != requirement.operation_code
        ):
            raise RuntimeError("M4.3 eligibility selected a mismatched or unapproved duration profile")

        duration_seconds = duration_profile_to_seconds(Decimal(profile.duration_value), profile.duration_unit)
        options: list[ResourceOption] = []
        for resource_id in item.candidate_resource_ids:
            resource_ids.add(resource_id)
            links = db.scalars(select(ResourceCapability).where(
                ResourceCapability.resource_id == resource_id,
                ResourceCapability.capability_id == requirement.capability_id,
                ResourceCapability.status == "ACTIVE",
                ResourceCapability.effective_period.op("&&")(horizon_range),
            )).all()
            windows = db.scalars(select(ResourceAvailabilityWindow).where(
                ResourceAvailabilityWindow.resource_id == resource_id,
                ResourceAvailabilityWindow.kind == "AVAILABLE",
                ResourceAvailabilityWindow.status == "ACTIVE",
                ResourceAvailabilityWindow.period.op("&&")(horizon_range),
            )).all()
            intervals = []
            for link in links:
                for window in windows:
                    first = _intersection(
                        request.starts_at,
                        request.ends_at,
                        link.effective_period.lower,
                        link.effective_period.upper,
                    )
                    if first is None:
                        continue
                    combined = _intersection(
                        first.starts_at,
                        first.ends_at,
                        profile.effective_period.lower,
                        profile.effective_period.upper,
                    )
                    if combined is None:
                        continue
                    available = _intersection(
                        combined.starts_at,
                        combined.ends_at,
                        window.period.lower,
                        window.period.upper,
                    )
                    if available is not None:
                        intervals.append(available)
            if intervals:
                options.append(ResourceOption(resource_id, requirement.capability_id, tuple(sorted(
                    intervals, key=lambda interval: interval.starts_at
                ))))

        if job.ready_at is None:
            raise RuntimeError("M4.3 eligibility admitted a job without ready_at")
        jobs.append(SchedulableJob(
            job_id=job.id,
            earliest_start=max(job.release_at, job.ready_at),
            deadline_at=job.deadline_at,
            duration_seconds=duration_seconds,
            duration_profile_id=profile.id,
            duration_profile_version=profile.version,
            duration_profile_approval_status=profile.approval_status,
            duration_profile_provenance=profile.provenance_type,
            required_capability_id=requirement.capability_id,
            required_role_count=len(requirements),
            resource_options=tuple(options),
        ))

    reservations = db.scalars(select(Reservation).where(
        Reservation.resource_id.in_(resource_ids) if resource_ids else False,
        Reservation.status == "ACTIVE",
        Reservation.period.op("&&")(horizon_range),
    )).all() if resource_ids else []
    active_reservations = tuple(
        ActiveReservation(
            resource_id=row.resource_id,
            interval=TimeInterval(row.period.lower, row.period.upper),
            reservation_id=row.id,
        )
        for row in reservations
    )
    return OptimizationProblem(
        data_snapshot_at=eligibility.data_snapshot_at,
        horizon=horizon,
        jobs=tuple(jobs),
        input_provenance="ACADEMIC_SNAPSHOT" if get_settings().academic_inputs else "OPERATIONAL_SNAPSHOT",
        active_reservations=active_reservations,
        excluded_jobs=tuple(excluded),
        objective_config=ObjectiveConfiguration(soft_deadline_policy=soft_deadline_policy),
        snapshot_preparation_ms=(time.perf_counter() - snapshot_started) * 1000,
    )
