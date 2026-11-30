from app.scheduling.benchmark import (
    BenchmarkDimensions,
    default_benchmark_cases,
    generate_synthetic_problem,
    run_benchmark,
)
from app.scheduling.cp_sat import SolveConfig, solve_cp_sat


def test_synthetic_input_generation_is_repeatable_and_explicitly_labelled():
    dimensions = BenchmarkDimensions("repeatable", 8, 3, 2, 0.2, 17)

    first = generate_synthetic_problem(dimensions)
    second = generate_synthetic_problem(dimensions)

    assert first == second
    assert first.input_provenance == "SYNTHETIC_BENCHMARK"
    assert all(job.duration_profile_provenance == "SYNTHETIC" for job in first.jobs)
    assert all(job.duration_profile_approval_status == "DRAFT" for job in first.jobs)


def test_synthetic_draft_profiles_are_allowed_only_for_explicit_benchmark_input():
    dimensions = BenchmarkDimensions("guard", 2, 1, 1, 0, 3)
    benchmark_input = generate_synthetic_problem(dimensions)
    benchmark_result = solve_cp_sat(benchmark_input, SolveConfig(max_time_seconds=1))

    operational_input = benchmark_input.__class__(
        data_snapshot_at=benchmark_input.data_snapshot_at,
        horizon=benchmark_input.horizon,
        jobs=benchmark_input.jobs,
        active_reservations=benchmark_input.active_reservations,
    )
    operational_result = solve_cp_sat(operational_input, SolveConfig(max_time_seconds=1))

    assert benchmark_result.solver_status == "OPTIMAL"
    assert benchmark_result.metadata.input_provenance == "SYNTHETIC_BENCHMARK"
    assert operational_result.solver_status == "MODEL_INVALID"
    assert operational_result.assignments == ()


def test_default_benchmark_cases_vary_problem_dimensions():
    cases = default_benchmark_cases()

    assert [case.case_name for case in cases] == ["small", "medium", "larger"]
    assert len({case.job_count for case in cases}) == 3
    assert len({case.resource_count for case in cases}) == 3
    assert len({case.availability_windows_per_resource for case in cases}) == 3
    assert len({case.reservation_density for case in cases}) == 3


def test_benchmark_output_contains_configuration_stages_bounds_and_measurements():
    dimensions = BenchmarkDimensions("smoke-test", 4, 2, 2, 0.1, 8)
    report = run_benchmark(
        cases=(dimensions,), repeats=1, max_time_seconds=1, random_seed=12, num_search_workers=1,
    )

    assert report["dataset_label"] == "SYNTHETIC_ENGINEERING_BENCHMARK_NOT_OPERATIONAL_DATA"
    assert report["environment"]["ortools_version"]
    case = report["cases"][0]
    assert case["dimensions"]["job_count"] == 4
    assert case["dimensions"]["resource_count"] == 2
    assert case["dimensions"]["availability_windows_per_resource"] == 2
    assert case["dimensions"]["reservation_density"] == 0.1
    run = case["runs"][0]
    assert run["configuration"] == {
        "max_time_seconds": 1,
        "max_jobs": 100,
        "random_seed": 12,
        "num_search_workers": 1,
    }
    assert run["solver_status"] in {"OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN", "MODEL_INVALID"}
    assert run["objective_stages"]
    assert all("best_bound" in stage and "remaining_budget_ms" in stage
               for stage in run["objective_stages"])
    assert set(run["timing_ms"]) == {
        "solver", "model_build", "model_validation", "validation", "snapshot_preparation", "total",
    }
    assert run["unassigned_count"] is not None
