"""Reproducible synthetic benchmark harness for the pure CP-SAT solver.

The generated cases are engineering fixtures only. They are not calibrated
port data and cannot establish operational feasibility or production latency.
Run with ``python -m app.scheduling.benchmark --smoke`` from ``backend/``.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

import ortools

from app.scheduling.cp_sat import (
    ActiveReservation,
    OptimizationProblem,
    ResourceOption,
    SchedulableJob,
    SolveConfig,
    TimeInterval,
    solve_cp_sat,
)

UTC = timezone.utc
BENCHMARK_START = datetime(2035, 1, 1, tzinfo=UTC)
HORIZON_SECONDS = 3_600


@dataclass(frozen=True)
class BenchmarkDimensions:
    case_name: str
    job_count: int
    resource_count: int
    availability_windows_per_resource: int
    reservation_density: float
    seed: int

    def __post_init__(self) -> None:
        if not self.case_name.strip():
            raise ValueError("case name is required")
        if not 1 <= self.job_count <= 100:
            raise ValueError("benchmark job count must be between 1 and 100")
        if not 1 <= self.resource_count <= 32:
            raise ValueError("benchmark resource count must be between 1 and 32")
        if not 1 <= self.availability_windows_per_resource <= 12:
            raise ValueError("availability window count must be between 1 and 12")
        if not 0 <= self.reservation_density <= 0.75:
            raise ValueError("reservation density must be between 0 and 0.75")
        if type(self.seed) is not int or not 0 <= self.seed <= (1 << 31) - 1:
            raise ValueError("benchmark seed must be a non-negative 31-bit integer")


def default_benchmark_cases(seed: int = 20261130) -> tuple[BenchmarkDimensions, ...]:
    """Return small, medium and larger synthetic workloads."""

    return (
        BenchmarkDimensions("small", 10, 2, 1, 0.00, seed),
        BenchmarkDimensions("medium", 30, 4, 3, 0.15, seed + 1),
        BenchmarkDimensions("larger", 60, 8, 4, 0.30, seed + 2),
    )


def generate_synthetic_problem(dimensions: BenchmarkDimensions) -> OptimizationProblem:
    """Build an identical normalized fixture for a given dimensions/seed pair."""

    rng = random.Random(dimensions.seed)
    resources = tuple(f"SYNTHETIC-RESOURCE-{index:02d}" for index in range(dimensions.resource_count))

    window_width = HORIZON_SECONDS // dimensions.availability_windows_per_resource
    windows: tuple[TimeInterval, ...] = tuple(
        TimeInterval(
            BENCHMARK_START + timedelta(seconds=index * window_width + (2 if index else 0)),
            BENCHMARK_START + timedelta(seconds=(index + 1) * window_width - (
                2 if index + 1 < dimensions.availability_windows_per_resource else 0
            )),
        )
        for index in range(dimensions.availability_windows_per_resource)
    )
    resource_options = tuple(ResourceOption(resource_id, 700, windows) for resource_id in resources)

    jobs: list[SchedulableJob] = []
    for job_id in range(1, dimensions.job_count + 1):
        jobs.append(SchedulableJob(
            job_id=job_id,
            earliest_start=BENCHMARK_START + timedelta(seconds=rng.randrange(0, 2_400)),
            deadline_at=BENCHMARK_START + timedelta(seconds=rng.randrange(300, 4_200)),
            duration_seconds=rng.randrange(20, 121),
            duration_profile_id=100_000 + job_id,
            duration_profile_version=1,
            duration_profile_approval_status="DRAFT",
            duration_profile_provenance="SYNTHETIC",
            required_capability_id=700,
            required_role_count=1,
            resource_options=resource_options,
        ))

    reservation_slots = 24
    reservation_count = round(reservation_slots * dimensions.reservation_density)
    reservations: list[ActiveReservation] = []
    for resource_id in resources:
        selected_slots = sorted(rng.sample(range(reservation_slots), reservation_count))
        for slot in selected_slots:
            starts_at = BENCHMARK_START + timedelta(seconds=slot * 150 + 45)
            reservations.append(ActiveReservation(
                resource_id=resource_id,
                interval=TimeInterval(starts_at, starts_at + timedelta(seconds=30)),
                reservation_id=f"SYNTHETIC-RESERVATION-{resource_id}-{slot:02d}",
            ))

    return OptimizationProblem(
        data_snapshot_at=BENCHMARK_START,
        horizon=TimeInterval(BENCHMARK_START, BENCHMARK_START + timedelta(seconds=HORIZON_SECONDS)),
        jobs=tuple(jobs),
        active_reservations=tuple(reservations),
        input_provenance="SYNTHETIC_BENCHMARK",
    )


def run_benchmark_case(
    dimensions: BenchmarkDimensions,
    *,
    repeats: int = 2,
    max_time_seconds: float = 2.0,
    random_seed: int = 0,
    num_search_workers: int = 1,
) -> dict:
    if type(repeats) is not int or not 1 <= repeats <= 20:
        raise ValueError("benchmark repeats must be between 1 and 20")
    problem = generate_synthetic_problem(dimensions)
    config = SolveConfig(
        max_time_seconds=max_time_seconds,
        max_jobs=100,
        random_seed=random_seed,
        num_search_workers=num_search_workers,
    )
    runs = []
    for repeat_index in range(repeats):
        result = solve_cp_sat(problem, config)
        runs.append({
            "repeat": repeat_index + 1,
            "result_status": result.result_status,
            "solver_status": result.solver_status,
            "validation_status": result.validation.status,
            "lexicographic_optimality_established": result.lexicographic_optimality_established,
            "objective_value": result.objective_value,
            "objective_stages": [asdict(stage) for stage in result.objective_stages],
            "objective_metrics": result.objective_metrics,
            "unassigned_count": result.objective_metrics.get("unassigned_count"),
            "configuration": {
                "max_time_seconds": config.max_time_seconds,
                "max_jobs": config.max_jobs,
                "random_seed": result.metadata.random_seed,
                "num_search_workers": result.metadata.num_search_workers,
            },
            "timing_ms": {
                "solver": result.metadata.solver_elapsed_ms,
                "model_build": result.metadata.model_build_elapsed_ms,
                "model_validation": result.metadata.model_validation_elapsed_ms,
                "validation": result.metadata.validation_elapsed_ms,
                "snapshot_preparation": result.metadata.snapshot_preparation_ms,
                "total": result.metadata.elapsed_ms,
            },
            "ortools_version": result.metadata.ortools_version,
        })
    return {
        "dataset_label": "SYNTHETIC_ENGINEERING_BENCHMARK_NOT_OPERATIONAL_DATA",
        "case": asdict(dimensions),
        "dimensions": {
            "job_count": dimensions.job_count,
            "resource_count": dimensions.resource_count,
            "availability_windows_per_resource": dimensions.availability_windows_per_resource,
            "reservation_density": dimensions.reservation_density,
            "reservation_count": len(problem.active_reservations),
            "resource_option_count": sum(len(job.resource_options) for job in problem.jobs),
            "planning_horizon_seconds": HORIZON_SECONDS,
        },
        "runs": runs,
    }


def run_benchmark(
    *,
    cases: Iterable[BenchmarkDimensions] | None = None,
    repeats: int = 2,
    max_time_seconds: float = 2.0,
    random_seed: int = 0,
    num_search_workers: int = 1,
) -> dict:
    selected_cases = tuple(cases if cases is not None else default_benchmark_cases())
    return {
        "schema_version": "1.0",
        "methodology": (
            "Pure CP-SAT runs over generated in-memory fixtures. Identical case seed recreates the same input. "
            "Runs share a configured overall solver budget. Wall-clock values are machine-specific measurements, "
            "not production performance claims."
        ),
        "environment": {
            "python_version": sys.version.split()[0],
            "ortools_version": ortools.__version__,
            "platform": platform.platform(),
            "logical_cpu_count": os.cpu_count(),
        },
        "dataset_label": "SYNTHETIC_ENGINEERING_BENCHMARK_NOT_OPERATIONAL_DATA",
        "cases": [
            run_benchmark_case(
                case,
                repeats=repeats,
                max_time_seconds=max_time_seconds,
                random_seed=random_seed,
                num_search_workers=num_search_workers,
            )
            for case in selected_cases
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="run one small fixture once")
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--time-limit-seconds", type=float, default=2.0)
    parser.add_argument("--seed", type=int, default=0, help="CP-SAT solver seed")
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    cases = (
        BenchmarkDimensions("smoke", 5, 2, 2, 0.10, 17),
    ) if args.smoke else None
    print(json.dumps(run_benchmark(
        cases=cases,
        repeats=1 if args.smoke else args.repeats,
        max_time_seconds=args.time_limit_seconds,
        random_seed=args.seed,
        num_search_workers=args.workers,
    ), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
