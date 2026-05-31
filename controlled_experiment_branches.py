import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Sequence

import config
from scheduler import DispatchMode

from controlled_benchmark import (
    BenchmarkResult,
    run_async_dispatch,
    run_async_dispatch_and_record,
    run_gurobi_matching,
)


SEEDS = [11, 23, 42, 59, 77]
HORIZON = 720
THINKING_DELAY = 3


@dataclass(frozen=True)
class ControlledCase:
    experiment_id: str
    scenario: str
    seed: int
    scale: str
    task_probability: float
    primary_dispatch: str
    primary_charge: str
    shadow_dispatch: str
    shadow_charge: str
    comparison_axis: str


def build_cases() -> List[ControlledCase]:
    cases: List[ControlledCase] = []

    for seed in SEEDS:
        cases.append(
            ControlledCase(
                experiment_id="exp_01_strategy",
                scenario="dispatch_nearest_vs_heaviest",
                seed=seed,
                scale="medium",
                task_probability=0.04,
                primary_dispatch=DispatchMode.NEAREST_FIRST,
                primary_charge=config.ChargePolicy.NEAREST,
                shadow_dispatch=DispatchMode.HEAVIEST_FIRST,
                shadow_charge=config.ChargePolicy.NEAREST,
                comparison_axis="dispatch_policy",
            )
        )

    for seed in SEEDS:
        cases.append(
            ControlledCase(
                experiment_id="exp_02_charging",
                scenario="charge_nearest_vs_balanced",
                seed=seed,
                scale="medium",
                task_probability=0.05,
                primary_dispatch=DispatchMode.NEAREST_FIRST,
                primary_charge=config.ChargePolicy.NEAREST,
                shadow_dispatch=DispatchMode.NEAREST_FIRST,
                shadow_charge=config.ChargePolicy.OPTIMAL,
                comparison_axis="charge_policy",
            )
        )

    for scale in ["small", "medium", "large"]:
        for seed in SEEDS:
            cases.append(
                ControlledCase(
                    experiment_id="exp_03_scalability",
                    scenario=f"scale_{scale}",
                    seed=seed,
                    scale=scale,
                    task_probability=0.04,
                    primary_dispatch=DispatchMode.NEAREST_FIRST,
                    primary_charge=config.ChargePolicy.NEAREST,
                    shadow_dispatch=DispatchMode.HEAVIEST_FIRST,
                    shadow_charge=config.ChargePolicy.NEAREST,
                    comparison_axis="scale_dispatch_policy",
                )
            )

    for task_probability in [0.02, 0.05, 0.08]:
        for seed in SEEDS:
            cases.append(
                ControlledCase(
                    experiment_id="exp_04_dynamic_load",
                    scenario=f"load_{task_probability:.2f}",
                    seed=seed,
                    scale="medium",
                    task_probability=task_probability,
                    primary_dispatch=DispatchMode.NEAREST_FIRST,
                    primary_charge=config.ChargePolicy.OPTIMAL,
                    shadow_dispatch=DispatchMode.NEAREST_FIRST,
                    shadow_charge=config.ChargePolicy.NEAREST,
                    comparison_axis="task_probability",
                )
            )

    return cases


def result_to_row(case: ControlledCase, branch: str, label: str, result: BenchmarkResult) -> Dict[str, object]:
    summary = result.summary
    completion_rate = summary.completed_tasks / max(1, result.task_count)
    return {
        "experiment_id": case.experiment_id,
        "scenario": case.scenario,
        "comparison_axis": case.comparison_axis,
        "seed": case.seed,
        "branch": branch,
        "branch_label": label,
        "method": result.method,
        "scale": case.scale,
        "dispatch_mode": case.primary_dispatch if branch != "shadow" else case.shadow_dispatch,
        "charge_policy": case.primary_charge if branch != "shadow" else case.shadow_charge,
        "task_probability": f"{case.task_probability:.4f}",
        "horizon": HORIZON,
        "task_count": result.task_count,
        "total_score": f"{summary.total_score:.2f}",
        "total_revenue": f"{summary.total_revenue:.2f}",
        "total_penalty": f"{summary.total_penalty:.2f}",
        "completed_tasks": summary.completed_tasks,
        "overdue_tasks": summary.overdue_tasks,
        "pending_tasks": summary.pending_tasks,
        "running_tasks": summary.running_tasks,
        "completion_rate": f"{completion_rate:.4f}",
        "avg_path_length": f"{result.avg_path_length:.2f}",
        "vehicle_utilization": f"{result.vehicle_utilization:.4f}",
        "avg_charge_wait_time": f"{result.avg_charge_wait_time:.2f}",
        "avg_solve_time_ms": f"{result.avg_solve_time_ms:.3f}",
        "max_solve_time_ms": f"{result.max_solve_time_ms:.3f}",
        "dispatch_jobs": result.dispatch_jobs,
    }


def run_case(case: ControlledCase) -> List[Dict[str, object]]:
    primary_result, tasks = run_async_dispatch_and_record(
        scale=case.scale,
        seed=case.seed,
        horizon=HORIZON,
        task_probability=case.task_probability,
        dispatch_mode=case.primary_dispatch,
        charge_policy=case.primary_charge,
        thinking_delay=THINKING_DELAY,
    )
    shadow_result = run_async_dispatch(
        tasks=tasks,
        scale=case.scale,
        seed=case.seed,
        horizon=HORIZON,
        task_probability=case.task_probability,
        dispatch_mode=case.shadow_dispatch,
        charge_policy=case.shadow_charge,
        thinking_delay=THINKING_DELAY,
    )
    gurobi_result = run_gurobi_matching(
        tasks=tasks,
        scale=case.scale,
        seed=case.seed,
        horizon=HORIZON,
        task_probability=case.task_probability,
        charge_policy=case.primary_charge,
    )

    return [
        result_to_row(case, "main", "主线异步调度", primary_result),
        result_to_row(case, "shadow", "影子世界对照", shadow_result),
        result_to_row(case, "gurobi_static", "Gurobi静态快照", gurobi_result),
    ]


def numeric(row: Dict[str, object], key: str) -> float:
    return float(row[key])


def aggregate_rows(rows: Sequence[Dict[str, object]]) -> List[Dict[str, object]]:
    grouped: Dict[tuple[str, str, str], List[Dict[str, object]]] = {}
    for row in rows:
        key = (str(row["experiment_id"]), str(row["scenario"]), str(row["branch"]))
        grouped.setdefault(key, []).append(row)

    outputs: List[Dict[str, object]] = []
    for (experiment_id, scenario, branch), items in sorted(grouped.items()):
        first = items[0]
        n = len(items)
        outputs.append(
            {
                "experiment_id": experiment_id,
                "scenario": scenario,
                "comparison_axis": first["comparison_axis"],
                "branch": branch,
                "branch_label": first["branch_label"],
                "run_count": n,
                "scale": first["scale"],
                "dispatch_mode": first["dispatch_mode"],
                "charge_policy": first["charge_policy"],
                "task_probability": first["task_probability"],
                "horizon": first["horizon"],
                "task_count_mean": f"{sum(numeric(row, 'task_count') for row in items) / n:.1f}",
                "total_score_mean": f"{sum(numeric(row, 'total_score') for row in items) / n:.2f}",
                "completed_tasks_mean": f"{sum(numeric(row, 'completed_tasks') for row in items) / n:.1f}",
                "overdue_tasks_mean": f"{sum(numeric(row, 'overdue_tasks') for row in items) / n:.1f}",
                "completion_rate_mean": f"{sum(numeric(row, 'completion_rate') for row in items) / n:.4f}",
                "avg_path_length_mean": f"{sum(numeric(row, 'avg_path_length') for row in items) / n:.2f}",
                "avg_charge_wait_time_mean": f"{sum(numeric(row, 'avg_charge_wait_time') for row in items) / n:.2f}",
                "avg_solve_time_ms_mean": f"{sum(numeric(row, 'avg_solve_time_ms') for row in items) / n:.3f}",
                "dispatch_jobs_mean": f"{sum(numeric(row, 'dispatch_jobs') for row in items) / n:.1f}",
            }
        )
    return outputs


def write_csv(path: Path, rows: Sequence[Dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    out_dir = Path("docs") / "experiment_branch_comparison"
    all_rows: List[Dict[str, object]] = []
    for index, case in enumerate(build_cases(), start=1):
        print(
            f"[{index:02d}] {case.experiment_id} {case.scenario} "
            f"seed={case.seed} scale={case.scale} p={case.task_probability:.2f}"
        )
        all_rows.extend(run_case(case))

    aggregate = aggregate_rows(all_rows)
    write_csv(out_dir / "controlled_branch_comparison_runs.csv", all_rows)
    write_csv(out_dir / "controlled_branch_comparison_summary.csv", aggregate)
    print(out_dir / "controlled_branch_comparison_runs.csv")
    print(out_dir / "controlled_branch_comparison_summary.csv")


if __name__ == "__main__":
    main()
