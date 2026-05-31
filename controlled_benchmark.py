import argparse
import csv
import math
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import config
from ev_core import DispatchSnapshot, EVWorld, Task, WorldSummary
from scheduler import AsyncDispatcher, DispatchMode, label_dispatch_mode


@dataclass(frozen=True)
class TaskSpec:
    task_id: int
    target_node_id: int
    weight: float
    create_tick: int
    deadline: int
    parent_id: Optional[int] = None


@dataclass
class BenchmarkResult:
    method: str
    scale: str
    seed: int
    horizon: int
    task_probability: float
    task_count: int
    summary: WorldSummary
    avg_path_length: float
    vehicle_utilization: float
    avg_charge_wait_time: float
    avg_solve_time_ms: float
    max_solve_time_ms: float
    dispatch_jobs: int


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="同任务流受控对比：异步动态调度 vs Gurobi 即时匹配基线。")
    parser.add_argument("--scale", choices=["small", "medium", "large"], default="medium")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--horizon", type=int, default=config.MAX_TICK)
    parser.add_argument("--task-probability", type=float, default=config.BASE_TASK_PROB)
    parser.add_argument("--dispatch-mode", choices=[DispatchMode.NEAREST_FIRST, DispatchMode.HEAVIEST_FIRST], default=DispatchMode.NEAREST_FIRST)
    parser.add_argument("--charge-policy", choices=[config.ChargePolicy.NEAREST, config.ChargePolicy.OPTIMAL], default=config.ChargePolicy.NEAREST)
    parser.add_argument("--thinking-delay", type=int, default=3)
    parser.add_argument(
        "--task-stream-source",
        choices=["primary_async", "exogenous"],
        default="primary_async",
        help="primary_async 表示先跑主线并记录真实任务流；exogenous 表示独立生成固定外部任务流。",
    )
    parser.add_argument("--output", type=str, default="docs/controlled_benchmark.csv")
    return parser.parse_args()


def reset_runtime(seed: int, horizon: int, task_probability: float) -> None:
    random.seed(seed)
    config.GLOBAL_TICK = 0
    config.TASK_ID_COUNTER = 0
    config.MAX_TICK = horizon
    config.BASE_TASK_PROB = min(1.0, max(0.0, task_probability))


def build_world(scale: str, seed: int, horizon: int, task_probability: float, charge_policy: str) -> EVWorld:
    reset_runtime(seed, horizon, task_probability)
    world = EVWorld(charge_policy=charge_policy)
    world.create_world(scale=scale)
    return world


def clone_task(spec: TaskSpec) -> Task:
    return Task(
        task_id=spec.task_id,
        target_node_id=spec.target_node_id,
        weight=spec.weight,
        create_tick=spec.create_tick,
        deadline=spec.deadline,
        parent_id=spec.parent_id,
    )


def group_tasks_by_tick(tasks: Sequence[TaskSpec]) -> Dict[int, List[TaskSpec]]:
    grouped: Dict[int, List[TaskSpec]] = {}
    for task in tasks:
        grouped.setdefault(task.create_tick, []).append(task)
    return grouped


def generate_fixed_task_stream(scale: str, seed: int, horizon: int, task_probability: float) -> List[TaskSpec]:
    world = build_world(scale, seed, horizon, task_probability, config.ChargePolicy.NEAREST)
    generated: List[TaskSpec] = []

    for _ in range(horizon):
        world.step(generate_tasks=True)
        for task in world.get_last_step_events().generated_tasks:
            generated.append(
                TaskSpec(
                    task_id=task.task_id,
                    target_node_id=task.target_node_id,
                    weight=task.weight,
                    create_tick=task.create_tick,
                    deadline=task.deadline,
                    parent_id=task.parent_id,
                )
            )

    return generated


def run_async_dispatch_and_record(
    scale: str,
    seed: int,
    horizon: int,
    task_probability: float,
    dispatch_mode: str,
    charge_policy: str,
    thinking_delay: int,
) -> Tuple[BenchmarkResult, List[TaskSpec]]:
    world = build_world(scale, seed, horizon, task_probability, charge_policy)
    dispatcher = AsyncDispatcher(world.network, mode=dispatch_mode, thinking_delay=thinking_delay)
    generated: List[TaskSpec] = []

    for _ in range(horizon):
        world.step(generate_tasks=True)
        events = world.get_last_step_events()
        for task in events.generated_tasks:
            generated.append(
                TaskSpec(
                    task_id=task.task_id,
                    target_node_id=task.target_node_id,
                    weight=task.weight,
                    create_tick=task.create_tick,
                    deadline=task.deadline,
                    parent_id=task.parent_id,
                )
            )

        snapshot = world.get_dispatch_snapshot()
        if events.generated_tasks or dispatcher.is_busy:
            dispatcher.request_dispatch(world)
        elif snapshot.has_candidates:
            dispatcher.request_dispatch(world)
        dispatcher.advance(world)

    result = build_benchmark_result(
        method=f"async_{dispatch_mode}",
        scale=scale,
        seed=seed,
        horizon=horizon,
        task_probability=task_probability,
        task_count=len(generated),
        world=world,
        avg_solve_time_ms=float(dispatcher.get_metrics().get("avg_solve_time_ms", 0.0)),
        max_solve_time_ms=float(dispatcher.get_metrics().get("max_solve_time_ms", 0.0)),
        dispatch_jobs=dispatcher.job_counter,
    )
    return result, generated


def run_async_dispatch(
    tasks: Sequence[TaskSpec],
    scale: str,
    seed: int,
    horizon: int,
    task_probability: float,
    dispatch_mode: str,
    charge_policy: str,
    thinking_delay: int,
) -> BenchmarkResult:
    world = build_world(scale, seed, horizon, task_probability, charge_policy)
    dispatcher = AsyncDispatcher(world.network, mode=dispatch_mode, thinking_delay=thinking_delay)
    tasks_by_tick = group_tasks_by_tick(tasks)

    for _ in range(horizon):
        next_tick = world.global_tick + 1
        external_tasks = [clone_task(task) for task in tasks_by_tick.get(next_tick, [])]
        world.step(external_tasks=external_tasks, generate_tasks=False)

        snapshot = world.get_dispatch_snapshot()
        if external_tasks or dispatcher.is_busy:
            dispatcher.request_dispatch(world)
        elif snapshot.has_candidates:
            dispatcher.request_dispatch(world)
        dispatcher.advance(world)

    return build_benchmark_result(
        method=f"async_{dispatch_mode}",
        scale=scale,
        seed=seed,
        horizon=horizon,
        task_probability=task_probability,
        task_count=len(tasks),
        world=world,
        avg_solve_time_ms=float(dispatcher.get_metrics().get("avg_solve_time_ms", 0.0)),
        max_solve_time_ms=float(dispatcher.get_metrics().get("max_solve_time_ms", 0.0)),
        dispatch_jobs=dispatcher.job_counter,
    )


def run_gurobi_matching(
    tasks: Sequence[TaskSpec],
    scale: str,
    seed: int,
    horizon: int,
    task_probability: float,
    charge_policy: str,
) -> BenchmarkResult:
    world = build_world(scale, seed, horizon, task_probability, charge_policy)
    tasks_by_tick = group_tasks_by_tick(tasks)
    solve_times: List[float] = []
    dispatch_jobs = 0

    for _ in range(horizon):
        next_tick = world.global_tick + 1
        external_tasks = [clone_task(task) for task in tasks_by_tick.get(next_tick, [])]
        world.step(external_tasks=external_tasks, generate_tasks=False)

        snapshot = world.get_dispatch_snapshot()
        if not snapshot.has_candidates:
            continue

        started_at = time.perf_counter()
        instructions = solve_snapshot_with_gurobi_matching(world, snapshot)
        solve_times.append((time.perf_counter() - started_at) * 1000)
        dispatch_jobs += 1
        for vehicle_id, task_id in instructions:
            world.assign_task_to_vehicle(vehicle_id, task_id)

    return build_benchmark_result(
        method="gurobi_online_matching",
        scale=scale,
        seed=seed,
        horizon=horizon,
        task_probability=task_probability,
        task_count=len(tasks),
        world=world,
        avg_solve_time_ms=sum(solve_times) / max(1, len(solve_times)),
        max_solve_time_ms=max(solve_times, default=0.0),
        dispatch_jobs=dispatch_jobs,
    )


def estimate_task_score(world: EVWorld, task: object, finish_tick: int) -> float:
    _, base_distance = world.network.shortest_path(0, task.target_node_id)
    if math.isinf(base_distance):
        base_distance = 0.0
    distance_factor = max(config.MIN_DISTANCE_REWARD_FACTOR, 1.0 / (1.0 + base_distance * config.GAMMA))
    base_reward = task.weight * config.SCORE_BASE_REWARD_PER_TON * distance_factor
    earliness_reward = max(0, task.deadline - finish_tick) * config.ALPHA
    lateness_penalty = max(0, finish_tick - task.deadline) * config.BETA
    return base_reward + earliness_reward - lateness_penalty


def solve_snapshot_with_gurobi_matching(world: EVWorld, snapshot: DispatchSnapshot) -> List[Tuple[int, int]]:
    candidates: List[Tuple[int, int, float]] = []

    for vehicle in snapshot.idle_vehicles:
        for task in snapshot.pending_tasks:
            if task.weight > vehicle.max_load:
                continue

            _, to_task = world.network.shortest_path(vehicle.current_node_id, task.target_node_id)
            _, back_home = world.network.shortest_path(task.target_node_id, 0)
            if math.isinf(to_task) or math.isinf(back_home):
                continue

            total_consume = (to_task + back_home) * (config.C_BASE + task.weight * config.C_DRAG) * 1.2
            if vehicle.battery < total_consume:
                continue

            finish_tick = world.global_tick + math.ceil(to_task / config.SPEED)
            score = estimate_task_score(world, task, finish_tick)
            if score <= 0:
                continue
            candidates.append((vehicle.vehicle_id, task.task_id, score))

    if not candidates:
        return []

    try:
        import gurobipy as gp
        from gurobipy import GRB
    except ImportError:
        return solve_snapshot_with_greedy_matching(candidates)

    model = gp.Model("controlled_online_matching")
    model.Params.OutputFlag = 0
    x = model.addVars(len(candidates), vtype=GRB.BINARY, name="assign")
    model.setObjective(gp.quicksum(score * x[i] for i, (_, _, score) in enumerate(candidates)), GRB.MAXIMIZE)

    vehicle_ids = sorted({vehicle_id for vehicle_id, _, _ in candidates})
    task_ids = sorted({task_id for _, task_id, _ in candidates})
    for vehicle_id in vehicle_ids:
        model.addConstr(
            gp.quicksum(x[i] for i, candidate in enumerate(candidates) if candidate[0] == vehicle_id) <= 1,
            name=f"vehicle_{vehicle_id}",
        )
    for task_id in task_ids:
        model.addConstr(
            gp.quicksum(x[i] for i, candidate in enumerate(candidates) if candidate[1] == task_id) <= 1,
            name=f"task_{task_id}",
        )

    model.optimize()
    if model.Status != GRB.OPTIMAL:
        return solve_snapshot_with_greedy_matching(candidates)

    return [
        (vehicle_id, task_id)
        for i, (vehicle_id, task_id, _) in enumerate(candidates)
        if x[i].X > 0.5
    ]


def solve_snapshot_with_greedy_matching(candidates: Sequence[Tuple[int, int, float]]) -> List[Tuple[int, int]]:
    used_vehicles: set[int] = set()
    used_tasks: set[int] = set()
    selected: List[Tuple[int, int]] = []
    for vehicle_id, task_id, _ in sorted(candidates, key=lambda item: (-item[2], item[0], item[1])):
        if vehicle_id in used_vehicles or task_id in used_tasks:
            continue
        used_vehicles.add(vehicle_id)
        used_tasks.add(task_id)
        selected.append((vehicle_id, task_id))
    return selected


def build_benchmark_result(
    method: str,
    scale: str,
    seed: int,
    horizon: int,
    task_probability: float,
    task_count: int,
    world: EVWorld,
    avg_solve_time_ms: float,
    max_solve_time_ms: float,
    dispatch_jobs: int,
) -> BenchmarkResult:
    metrics = world.get_performance_metrics()
    return BenchmarkResult(
        method=method,
        scale=scale,
        seed=seed,
        horizon=horizon,
        task_probability=task_probability,
        task_count=task_count,
        summary=world.get_world_summary(),
        avg_path_length=metrics["avg_path_length"],
        vehicle_utilization=metrics["vehicle_utilization"],
        avg_charge_wait_time=metrics["avg_charge_wait_time"],
        avg_solve_time_ms=avg_solve_time_ms,
        max_solve_time_ms=max_solve_time_ms,
        dispatch_jobs=dispatch_jobs,
    )


def write_results(path: Path, results: Iterable[BenchmarkResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(results)
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(
            [
                "method",
                "scale",
                "seed",
                "horizon",
                "task_probability",
                "task_count",
                "total_score",
                "total_revenue",
                "total_penalty",
                "completed_tasks",
                "overdue_tasks",
                "pending_tasks",
                "running_tasks",
                "avg_path_length",
                "vehicle_utilization",
                "avg_charge_wait_time",
                "avg_solve_time_ms",
                "max_solve_time_ms",
                "dispatch_jobs",
            ]
        )
        for result in rows:
            summary = result.summary
            writer.writerow(
                [
                    result.method,
                    result.scale,
                    result.seed,
                    result.horizon,
                    f"{result.task_probability:.6f}",
                    result.task_count,
                    f"{summary.total_score:.2f}",
                    f"{summary.total_revenue:.2f}",
                    f"{summary.total_penalty:.2f}",
                    summary.completed_tasks,
                    summary.overdue_tasks,
                    summary.pending_tasks,
                    summary.running_tasks,
                    f"{result.avg_path_length:.2f}",
                    f"{result.vehicle_utilization:.4f}",
                    f"{result.avg_charge_wait_time:.2f}",
                    f"{result.avg_solve_time_ms:.3f}",
                    f"{result.max_solve_time_ms:.3f}",
                    result.dispatch_jobs,
                ]
            )


def print_results(results: Sequence[BenchmarkResult], output: Path) -> None:
    print("=== Controlled Benchmark ===")
    for result in results:
        summary = result.summary
        print(
            f"{result.method}: score={summary.total_score:.2f}, "
            f"completed={summary.completed_tasks}/{result.task_count}, "
            f"overdue={summary.overdue_tasks}, running={summary.running_tasks}, "
            f"revenue={summary.total_revenue:.2f}, penalty={summary.total_penalty:.2f}"
        )
    print(f"csv: {output}")


def main() -> None:
    args = parse_args()
    if args.task_stream_source == "primary_async":
        primary_result, tasks = run_async_dispatch_and_record(
            scale=args.scale,
            seed=args.seed,
            horizon=args.horizon,
            task_probability=args.task_probability,
            dispatch_mode=args.dispatch_mode,
            charge_policy=args.charge_policy,
            thinking_delay=args.thinking_delay,
        )
    else:
        tasks = generate_fixed_task_stream(args.scale, args.seed, args.horizon, args.task_probability)
        primary_result = run_async_dispatch(
            tasks=tasks,
            scale=args.scale,
            seed=args.seed,
            horizon=args.horizon,
            task_probability=args.task_probability,
            dispatch_mode=args.dispatch_mode,
            charge_policy=args.charge_policy,
            thinking_delay=args.thinking_delay,
        )

    results = [
        primary_result,
        run_gurobi_matching(
            tasks=tasks,
            scale=args.scale,
            seed=args.seed,
            horizon=args.horizon,
            task_probability=args.task_probability,
            charge_policy=args.charge_policy,
        ),
    ]
    output = Path(args.output)
    write_results(output, results)
    print_results(results, output)


if __name__ == "__main__":
    main()
