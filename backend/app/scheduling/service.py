from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Job
from app.operations.validation import validate_operational_request
from app.scheduling.edf import EdfCandidate, order_earliest_deadline_first
from app.schemas.operational_validation import OperationalValidationRequest
from app.schemas.scheduling import (
    EdfExcludedJob,
    EdfOrderedJob,
    EdfScheduleRequest,
    EdfScheduleResponse,
    ExcludedJobReason,
    ScheduleExplanation,
    SchedulingAssessment,
    UnresolvedSchedulingConstraint,
)

ALGORITHM_VERSION = "1.0"
TIE_BREAKER = "deadline_at ascending, then stable job_id ascending"
NON_BLOCKING_ORDERING_RULES = frozenset({
    "job dependencies and sequencing: the Job schema has no dependency/precedence representation",
})

ASSUMPTIONS = [
    "This is an EDF priority ordering only; it does not establish execution feasibility or assign resources.",
    "Job rows have no created_at or priority field; equal deadlines are ordered by stable numeric job_id ascending.",
    "Only caller-supplied jobs with status PENDING and ready_at set are included; no job status is modified.",
]


def _unresolved_constraints(
    *,
    requested_job_ids: list[int],
    ordered_job_ids: list[int],
    validation_not_assessed: list[str],
) -> list[UnresolvedSchedulingConstraint]:
    constraints: list[UnresolvedSchedulingConstraint] = []
    if NON_BLOCKING_ORDERING_RULES.intersection(validation_not_assessed):
        constraints.append(UnresolvedSchedulingConstraint(
            code="JOB_DEPENDENCIES_UNMODELED",
            status="NON_BLOCKING_FOR_PRIORITY_ORDERING",
            explanation=(
                "The shared validator cannot assess job dependencies or precedence. This is non-blocking only "
                "for producing a deadline priority order; it remains unresolved for execution planning."
            ),
            affected_job_ids=requested_job_ids,
            details={"source": "M3.11.1 operational validation result"},
        ))
    constraints.extend([
        UnresolvedSchedulingConstraint(
            code="PROCESSING_DURATIONS_UNDEFINED",
            explanation="No approved per-job handling or processing duration is available to assess finish times or deadline feasibility.",
            affected_job_ids=ordered_job_ids,
        ),
        UnresolvedSchedulingConstraint(
            code="RESOURCE_COMPATIBILITY_UNDEFINED",
            explanation="The job-to-resource compatibility contract and compatibility-pair semantics are not defined; EDF assigns no equipment.",
            affected_job_ids=ordered_job_ids,
        ),
        UnresolvedSchedulingConstraint(
            code="RESERVATION_WINDOWS_UNDEFINED",
            explanation="No approved job handling windows, berth stay durations, or reservation intervals are available for this ordering.",
            affected_job_ids=ordered_job_ids,
        ),
        UnresolvedSchedulingConstraint(
            code="EQUIPMENT_FRESHNESS_THRESHOLDS_UNDEFINED",
            explanation="Required equipment readings, freshness limits, and approved health/fuel assignment thresholds are not established by this scheduling request.",
            affected_job_ids=ordered_job_ids,
        ),
        UnresolvedSchedulingConstraint(
            code="PLANNING_WINDOW_UNRESOLVED",
            explanation="The source 32-job operational window remains an assumption; this endpoint accepts up to 100 IDs as an API bound and does not select a planning window.",
            affected_job_ids=requested_job_ids,
            details={"source_window_assumption": 32, "endpoint_request_limit": 100},
        ),
    ])
    return constraints


def create_edf_order(db: Session, request: EdfScheduleRequest) -> EdfScheduleResponse:
    if not request.job_ids:
        return EdfScheduleResponse(
            algorithm_version=ALGORITHM_VERSION,
            status="NO_ELIGIBLE_JOBS",
            validation_status="NOT_RUN",
            assessment=SchedulingAssessment(
                priority_ordering="NOT_GENERATED",
                operational_validation="NOT_RUN",
                execution_feasibility="NOT_EVALUATED",
            ),
            ordered_jobs=[],
            excluded_jobs=[],
            validation_findings=[],
            validation_not_assessed=[],
            unresolved_constraints=_unresolved_constraints(
                requested_job_ids=[], ordered_job_ids=[], validation_not_assessed=[]
            ),
            data_snapshot_at=None,
            tie_breaker=TIE_BREAKER,
            assumptions=ASSUMPTIONS,
        )

    # The route supplies a read-only REPEATABLE READ session. This timestamp and
    # all validation/job queries below therefore describe one database snapshot.
    data_snapshot_at = db.scalar(select(func.transaction_timestamp()))
    jobs = {
        job.id: job
        for job in db.scalars(select(Job).where(Job.id.in_(request.job_ids))).all()
    }
    validation = validate_operational_request(
        db,
        OperationalValidationRequest(
            job_ids=request.job_ids,
            container_ids=sorted({job.container_id for job in jobs.values()}),
        ),
    )
    findings_by_entity = defaultdict(list)
    for finding in validation.findings:
        findings_by_entity[(finding.entity_type, finding.entity_id)].append(finding)
    findings_by_job = {}
    for job_id in request.job_ids:
        relevant_entities = {("JOB", str(job_id))}
        job = jobs.get(job_id)
        if job is not None:
            relevant_entities.add(("CONTAINER", job.container_id))
        findings_by_job[job_id] = [
            finding
            for entity in relevant_entities
            for finding in findings_by_entity[entity]
        ]

    excluded: list[EdfExcludedJob] = []
    candidates: list[EdfCandidate] = []
    for job_id in request.job_ids:
        reasons: list[ExcludedJobReason] = []
        job = jobs.get(job_id)
        job_findings = findings_by_job[job_id]
        for finding in job_findings:
            if finding.severity == "ERROR":
                reasons.append(ExcludedJobReason(code=finding.code, reason=finding.message))
        if job is None and not reasons:
            reasons.append(ExcludedJobReason(code="JOB_NOT_FOUND", reason="Job does not exist."))
        elif job is not None and job.status != "PENDING":
            reasons.append(ExcludedJobReason(
                code="JOB_STATUS_NOT_ELIGIBLE",
                reason=f"Job status is {job.status}; the documented preview policy includes only PENDING jobs.",
            ))
        elif job is not None and job.ready_at is None:
            reasons.append(ExcludedJobReason(
                code="JOB_NOT_READY",
                reason="Job has no ready_at timestamp; the documented preview policy requires ready_at.",
            ))

        blocking_unassessed = [
            rule for rule in validation.not_assessed if rule not in NON_BLOCKING_ORDERING_RULES
        ]
        if job is not None and not reasons and blocking_unassessed:
            reasons.extend(
                ExcludedJobReason(code="UNRESOLVED_VALIDATION_RULE", reason=rule)
                for rule in blocking_unassessed
            )
        if reasons:
            excluded.append(EdfExcludedJob(
                job_id=job_id,
                reasons=reasons,
                validation_findings=job_findings,
            ))
        else:
            candidates.append(EdfCandidate(job_id=job_id, deadline_at=job.deadline_at))

    ordered, deadline_exclusions = order_earliest_deadline_first(candidates)
    for exclusion in deadline_exclusions:
        excluded.append(EdfExcludedJob(
            job_id=exclusion.job_id,
            reasons=[ExcludedJobReason(code=exclusion.code, reason=exclusion.reason)],
            validation_findings=findings_by_job[exclusion.job_id],
        ))

    deadline_groups: dict[object, list[int]] = defaultdict(list)
    for entry in ordered:
        deadline_groups[entry.deadline_at].append(entry.job_id)
    ordered_jobs: list[EdfOrderedJob] = []
    for index, entry in enumerate(ordered, start=1):
        group_ids = deadline_groups[entry.deadline_at]
        if len(group_ids) > 1:
            tie_reason = (
                f"Jobs {', '.join(str(job_id) for job_id in group_ids)} share this deadline; "
                "ascending stable job_id determines their relative order."
            )
        else:
            tie_reason = None
        if index == 1:
            order_reason = "This is the earliest deadline among eligible jobs."
        else:
            order_reason = f"Rank {index} follows jobs with earlier deadlines or the same deadline and a lower job_id."
        inclusion_reasons = [
            ScheduleExplanation(code="STATUS_PENDING", message="Persisted job status is PENDING."),
            ScheduleExplanation(code="JOB_READY", message=f"Persisted ready_at is {jobs[entry.job_id].ready_at.isoformat()}."),
            ScheduleExplanation(code="VALIDATION_BLOCKING_CHECKS_PASSED", message="No blocking M3.11.1 validation finding applies to this job."),
        ]
        if validation.not_assessed:
            inclusion_reasons.append(ScheduleExplanation(
                code="ORDERING_ONLY_NON_BLOCKING_VALIDATION_GAP",
                message="The unmodeled job-dependency rule is tolerated only for this priority ordering; it is unresolved for execution.",
            ))
        ordered_jobs.append(EdfOrderedJob(
            job_id=entry.job_id,
            rank=index,
            deadline_at=entry.deadline_at,
            tie_break_key=entry.tie_break_key,
            inclusion_reasons=inclusion_reasons,
            ordering_reason=order_reason,
            tie_break_reason=tie_reason,
            validation_findings=findings_by_job[entry.job_id],
        ))

    if not ordered_jobs:
        schedule_status = "NO_ELIGIBLE_JOBS"
    elif excluded:
        schedule_status = "PARTIAL"
    else:
        schedule_status = "ORDERED"
    validation_state = {
        "VALID": "PASSED",
        "INVALID": "FAILED",
        "INDETERMINATE": "INCOMPLETE",
    }[validation.status]
    unresolved = _unresolved_constraints(
        requested_job_ids=request.job_ids,
        ordered_job_ids=[item.job_id for item in ordered_jobs],
        validation_not_assessed=validation.not_assessed,
    )

    return EdfScheduleResponse(
        algorithm_version=ALGORITHM_VERSION,
        status=schedule_status,
        validation_status=validation.status,
        assessment=SchedulingAssessment(
            priority_ordering="GENERATED" if ordered_jobs else "NOT_GENERATED",
            operational_validation=validation_state,
            execution_feasibility="NOT_EVALUATED",
        ),
        ordered_jobs=ordered_jobs,
        excluded_jobs=excluded,
        validation_findings=validation.findings,
        validation_not_assessed=validation.not_assessed,
        unresolved_constraints=unresolved,
        data_snapshot_at=data_snapshot_at,
        tie_breaker=TIE_BREAKER,
        assumptions=ASSUMPTIONS,
    )
