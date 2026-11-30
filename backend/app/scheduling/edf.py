from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable


@dataclass(frozen=True)
class EdfCandidate:
    job_id: int
    deadline_at: datetime | None


@dataclass(frozen=True)
class EdfEntry:
    job_id: int
    deadline_at: datetime
    tie_break_key: int


@dataclass(frozen=True)
class EdfExclusion:
    job_id: int
    code: str
    reason: str


def order_earliest_deadline_first(
    candidates: Iterable[EdfCandidate],
) -> tuple[list[EdfEntry], list[EdfExclusion]]:
    """Return a deterministic deadline ordering, excluding records without usable deadlines."""
    eligible: list[EdfEntry] = []
    excluded: list[EdfExclusion] = []
    for candidate in candidates:
        deadline = candidate.deadline_at
        if deadline is None:
            excluded.append(EdfExclusion(candidate.job_id, "MISSING_DEADLINE", "Job has no deadline and cannot be ordered by EDF."))
            continue
        if deadline.utcoffset() is None:
            excluded.append(EdfExclusion(candidate.job_id, "INVALID_DEADLINE_TIMEZONE", "Job deadline is not timezone-aware."))
            continue
        eligible.append(EdfEntry(candidate.job_id, deadline.astimezone(timezone.utc), candidate.job_id))
    eligible.sort(key=lambda entry: (entry.deadline_at, entry.tie_break_key))
    return eligible, excluded
