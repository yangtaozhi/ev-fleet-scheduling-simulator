import math
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import config
from ev_core import DispatchSnapshot, DispatchTaskView, DispatchVehicleView, EVWorld, RoadNetwork


class DispatchMode:
    NEAREST_FIRST = "nearest_first"
    HEAVIEST_FIRST = "heaviest_first"


DISPATCH_MODE_LABELS = {
    DispatchMode.NEAREST_FIRST: "邻近优先",
    DispatchMode.HEAVIEST_FIRST: "重载优先",
}


def label_dispatch_mode(mode: str) -> str:
    return DISPATCH_MODE_LABELS.get(mode, mode)


@dataclass
class DispatchInstruction:
    vehicle_id: int
    task_id: int
    distance: float


@dataclass
class ThinkingJob:
    job_id: int
    snapshot: DispatchSnapshot
    submit_tick: int
    ready_tick: int
    mode: str


class AsyncDispatcher:
    """
    异步调度引擎。

    - 运行环境持续推进，不阻塞真实 Tick。
    - 调度器拿到状态切片后，延迟若干 Tick 再返回分配结果。
    """

    def __init__(self, network: RoadNetwork, mode: str = DispatchMode.NEAREST_FIRST, thinking_delay: int = 3):
        if mode not in {DispatchMode.NEAREST_FIRST, DispatchMode.HEAVIEST_FIRST}:
            raise ValueError(f"不支持的调度模式: {mode}")

        self.network = network
        self.mode = mode
        self.thinking_delay = max(0, int(thinking_delay))
        self.active_job: Optional[ThinkingJob] = None
        self.replan_requested = False
        self.job_counter = 0
        self._distance_cache: Dict[Tuple[int, int], float] = {}
        self.solve_times: List[float] = []
        self.recent_dispatch_jobs: List[dict[str, object]] = []
        self.last_instructions: List[dict[str, object]] = []
        self.task_rejection_counts: Dict[int, int] = {}
        self.cooldown_pairs: Dict[Tuple[int, int], int] = {}
        self.recent_rejection_rates: List[float] = []
        self.snapshot_refresh_count = 0
        self.current_job_refresh_count = 0
        self.adaptive_delay_ticks = self.thinking_delay

    @property
    def is_busy(self) -> bool:
        return self.active_job is not None

    @property
    def mode_label(self) -> str:
        return label_dispatch_mode(self.mode)

    def get_status_line(self, current_tick: int) -> str:
        if self.active_job is None:
            return f"{self.mode_label} | 空闲"
        remaining = max(0, self.active_job.ready_tick - current_tick)
        return f"{self.mode_label} | 求解中 | 剩余 {remaining} Tick"

    def request_dispatch(self, world: EVWorld) -> List[str]:
        snapshot = world.get_dispatch_snapshot()
        if not snapshot.has_candidates:
            return []

        if self.active_job is None:
            self._start_job(snapshot)
            return [
                f"[Tick {snapshot.tick}] 状态切片已提交至调度引擎，开始异步求解"
                f"（策略：{self.mode_label}，预计 Tick {self.active_job.ready_tick} 返回）。"
            ]

        old_task_ids, old_vehicle_ids, new_task_ids, new_vehicle_ids = self._snapshot_id_sets(snapshot)
        has_incremental_change = bool((new_task_ids - old_task_ids) or (new_vehicle_ids - old_vehicle_ids))
        if not has_incremental_change:
            return []

        if (
            self.current_job_refresh_count < config.MAX_SNAPSHOT_REFRESH_PER_JOB
            and self._should_refresh_snapshot(snapshot)
        ):
            old_job_id = self.active_job.job_id
            old_refresh_count = self.current_job_refresh_count
            self._start_job(snapshot, reset_refresh_count=False)
            self.snapshot_refresh_count += 1
            self.current_job_refresh_count = old_refresh_count + 1
            return [
                f"[Tick {snapshot.tick}] 新状态变化较大，取消旧快照#{old_job_id}并刷新调度切片"
                f"（预计 Tick {self.active_job.ready_tick} 返回）。"
            ]

        self.replan_requested = True
        return [f"[Tick {snapshot.tick}] 新状态切片已到达，当前求解完成后会立即重算。"]

    def advance(self, world: EVWorld, apply_results: bool = True) -> List[str]:
        if self.active_job is None:
            return []

        current_tick = world.global_tick
        if current_tick < self.active_job.ready_tick:
            return [f"[Tick {current_tick}] 运行环境继续推进，车辆保持当前执行状态，主线程未阻塞。"]

        started_at = time.perf_counter()
        instructions = self._solve(self.active_job.snapshot)
        solve_time_ms = (time.perf_counter() - started_at) * 1000
        self.solve_times.append(solve_time_ms)
        if len(self.solve_times) > 100:
            self.solve_times = self.solve_times[-100:]

        applied: List[DispatchInstruction] = []
        rejected: List[DispatchInstruction] = []

        if apply_results:
            for instruction in instructions:
                if world.assign_task_to_vehicle(instruction.vehicle_id, instruction.task_id):
                    applied.append(instruction)
                else:
                    rejected.append(instruction)
        else:
            # For alternative dispatcher, simulate application without modifying world
            vehicle_dict = {v.vehicle_id: v for v in self.active_job.snapshot.idle_vehicles}
            task_dict = {t.task_id: t for t in self.active_job.snapshot.pending_tasks}
            for instruction in instructions:
                vehicle = vehicle_dict.get(instruction.vehicle_id)
                task = task_dict.get(instruction.task_id)
                if vehicle and task and self._is_feasible(vehicle, task):
                    applied.append(instruction)
                else:
                    rejected.append(instruction)

        self._record_dispatch_job(current_tick, solve_time_ms, applied, rejected)
        logs = []
        if apply_results:
            logs = [self._build_completion_log(current_tick, applied, rejected)]
        self.active_job = None

        if rejected and apply_results:
            self.replan_requested = True
            self._record_rejections(rejected, current_tick)

        if apply_results:
            total = len(applied) + len(rejected)
            if total:
                self._record_rejection_rate(len(rejected) / total)

        if self.replan_requested and apply_results:
            self.replan_requested = False
            logs.extend(self.request_dispatch(world))
        return logs

    def get_metrics(self) -> dict[str, object]:
        return {
            "dispatch_jobs": list(self.recent_dispatch_jobs),
            "recent_dispatch_jobs": list(self.recent_dispatch_jobs),
            "last_instructions": list(self.last_instructions),
            "avg_solve_time_ms": sum(self.solve_times) / max(1, len(self.solve_times)),
            "max_solve_time_ms": max(self.solve_times, default=0.0),
            "snapshot_refresh_count": self.snapshot_refresh_count,
            "current_job_refresh_count": self.current_job_refresh_count,
            "adaptive_delay_ticks": self.adaptive_delay_ticks,
            "cooldown_pairs": len(self.cooldown_pairs),
            "task_rejection_counts": dict(self.task_rejection_counts),
        }

    def _start_job(self, snapshot: DispatchSnapshot, reset_refresh_count: bool = True) -> None:
        self.job_counter += 1
        if reset_refresh_count:
            self.current_job_refresh_count = 0
        self.adaptive_delay_ticks = self._current_thinking_delay()
        self.active_job = ThinkingJob(
            job_id=self.job_counter,
            snapshot=snapshot,
            submit_tick=snapshot.tick,
            ready_tick=snapshot.tick + self.adaptive_delay_ticks,
            mode=self.mode,
        )
        self._expire_cooldowns(snapshot.tick)

    def _record_dispatch_job(
        self,
        current_tick: int,
        solve_time_ms: float,
        applied: List[DispatchInstruction],
        rejected: List[DispatchInstruction],
    ) -> None:
        job_id = self.active_job.job_id if self.active_job else self.job_counter
        submit_tick = self.active_job.submit_tick if self.active_job else current_tick
        ready_tick = self.active_job.ready_tick if self.active_job else current_tick
        applied_rows = [
            {
                "vehicle_id": instruction.vehicle_id,
                "task_id": instruction.task_id,
                "distance": round(instruction.distance, 2),
                "status": "applied",
            }
            for instruction in applied
        ]
        rejected_rows = [
            {
                "vehicle_id": instruction.vehicle_id,
                "task_id": instruction.task_id,
                "distance": round(instruction.distance, 2),
                "status": "rejected",
            }
            for instruction in rejected
        ]
        job = {
            "job_id": job_id,
            "tick": current_tick,
            "submit_tick": submit_tick,
            "ready_tick": ready_tick,
            "mode": self.mode_label,
            "applied": len(applied_rows),
            "rejected": len(rejected_rows),
            "solve_time_ms": round(solve_time_ms, 3),
            "adaptive_delay_ticks": self.adaptive_delay_ticks,
            "instructions": applied_rows + rejected_rows,
        }
        self.recent_dispatch_jobs.append(job)
        self.recent_dispatch_jobs = self.recent_dispatch_jobs[-10:]
        self.last_instructions = applied_rows[-8:]

    def _solve(self, snapshot: DispatchSnapshot) -> List[DispatchInstruction]:
        self._distance_cache.clear()
        if self.mode == DispatchMode.NEAREST_FIRST:
            return self._solve_nearest_first(snapshot)
        return self._solve_heaviest_first(snapshot)

    def _solve_nearest_first(self, snapshot: DispatchSnapshot) -> List[DispatchInstruction]:
        remaining_tasks = {task.task_id: task for task in snapshot.pending_tasks}
        remaining_vehicles = {vehicle.vehicle_id: vehicle for vehicle in snapshot.idle_vehicles}
        instructions: List[DispatchInstruction] = []

        while remaining_tasks and remaining_vehicles:
            best_match: Optional[Tuple[Tuple[float, int, int, int], DispatchInstruction]] = None

            for task in remaining_tasks.values():
                for vehicle in remaining_vehicles.values():
                    if not self._is_feasible(vehicle, task):
                        continue
                    if self._is_in_cooldown(vehicle.vehicle_id, task.task_id, snapshot.tick):
                        continue

                    distance = self._distance(vehicle.current_node_id, task.target_node_id)
                    priority_bonus = self.task_rejection_counts.get(task.task_id, 0) * config.TASK_REJECTION_PRIORITY_WEIGHT
                    candidate_key = (distance - priority_bonus, task.create_tick, task.task_id, vehicle.vehicle_id)
                    candidate_instruction = DispatchInstruction(
                        vehicle_id=vehicle.vehicle_id,
                        task_id=task.task_id,
                        distance=distance,
                    )

                    if best_match is None or candidate_key < best_match[0]:
                        best_match = (candidate_key, candidate_instruction)

            if best_match is None:
                break

            instruction = best_match[1]
            instructions.append(instruction)
            remaining_tasks.pop(instruction.task_id, None)
            remaining_vehicles.pop(instruction.vehicle_id, None)

        return instructions

    def _solve_heaviest_first(self, snapshot: DispatchSnapshot) -> List[DispatchInstruction]:
        tasks = sorted(
            snapshot.pending_tasks,
            key=lambda task: (
                -self._task_priority_weight(task),
                task.deadline,
                task.create_tick,
                task.task_id,
            ),
        )
        remaining_vehicles = {vehicle.vehicle_id: vehicle for vehicle in snapshot.idle_vehicles}
        instructions: List[DispatchInstruction] = []

        for task in tasks:
            best_match: Optional[Tuple[float, int, DispatchInstruction]] = None

            for vehicle in remaining_vehicles.values():
                if not self._is_feasible(vehicle, task):
                    continue
                if self._is_in_cooldown(vehicle.vehicle_id, task.task_id, snapshot.tick):
                    continue

                distance = self._distance(vehicle.current_node_id, task.target_node_id)
                candidate = (
                    distance,
                    vehicle.vehicle_id,
                    DispatchInstruction(
                        vehicle_id=vehicle.vehicle_id,
                        task_id=task.task_id,
                        distance=distance,
                    ),
                )

                if best_match is None or candidate < best_match:
                    best_match = candidate

            if best_match is None:
                continue

            instruction = best_match[2]
            instructions.append(instruction)
            remaining_vehicles.pop(instruction.vehicle_id, None)

        return instructions

    def _distance(self, start: int, end: int) -> float:
        cache_key = (start, end)
        if cache_key not in self._distance_cache:
            _, dist = self.network.shortest_path(start, end)
            self._distance_cache[cache_key] = dist
        return self._distance_cache[cache_key]

    def _is_feasible(self, vehicle: DispatchVehicleView, task: DispatchTaskView) -> bool:
        if task.weight > vehicle.max_load:
            return False

        to_task = self._distance(vehicle.current_node_id, task.target_node_id)
        back_home = self._distance(task.target_node_id, 0)
        if math.isinf(to_task) or math.isinf(back_home):
            return False

        total_dist = to_task + back_home
        total_consume = total_dist * (config.C_BASE + task.weight * config.C_DRAG) * 1.2
        return vehicle.battery >= total_consume

    def _task_priority_weight(self, task: DispatchTaskView) -> float:
        rejection_bonus = self.task_rejection_counts.get(task.task_id, 0) * config.TASK_REJECTION_PRIORITY_WEIGHT
        return task.weight + rejection_bonus

    def _should_refresh_snapshot(self, snapshot: DispatchSnapshot) -> bool:
        if self.active_job is None:
            return False

        old_task_ids, old_vehicle_ids, new_task_ids, new_vehicle_ids = self._snapshot_id_sets(snapshot)

        new_task_count = len(new_task_ids - old_task_ids)
        new_idle_count = len(new_vehicle_ids - old_vehicle_ids)
        return (
            new_task_count >= config.SNAPSHOT_REFRESH_NEW_TASKS
            or new_idle_count >= config.SNAPSHOT_REFRESH_NEW_IDLE_VEHICLES
        )

    def _snapshot_id_sets(self, snapshot: DispatchSnapshot) -> Tuple[set[int], set[int], set[int], set[int]]:
        if self.active_job is None:
            return set(), set(), set(), set()
        old_task_ids = {task.task_id for task in self.active_job.snapshot.pending_tasks}
        old_vehicle_ids = {vehicle.vehicle_id for vehicle in self.active_job.snapshot.idle_vehicles}
        new_task_ids = {task.task_id for task in snapshot.pending_tasks}
        new_vehicle_ids = {vehicle.vehicle_id for vehicle in snapshot.idle_vehicles}
        return old_task_ids, old_vehicle_ids, new_task_ids, new_vehicle_ids

    def _record_rejections(self, rejected: List[DispatchInstruction], current_tick: int) -> None:
        for instruction in rejected:
            self.task_rejection_counts[instruction.task_id] = self.task_rejection_counts.get(instruction.task_id, 0) + 1
            self.cooldown_pairs[(instruction.vehicle_id, instruction.task_id)] = (
                current_tick + config.REJECTION_COOLDOWN_TICKS
            )

    def _expire_cooldowns(self, current_tick: int) -> None:
        expired_pairs = [pair for pair, expire_tick in self.cooldown_pairs.items() if expire_tick <= current_tick]
        for pair in expired_pairs:
            self.cooldown_pairs.pop(pair, None)

    def _is_in_cooldown(self, vehicle_id: int, task_id: int, current_tick: int) -> bool:
        expire_tick = self.cooldown_pairs.get((vehicle_id, task_id))
        if expire_tick is None:
            return False
        if expire_tick <= current_tick:
            self.cooldown_pairs.pop((vehicle_id, task_id), None)
            return False
        return True

    def _record_rejection_rate(self, rate: float) -> None:
        self.recent_rejection_rates.append(rate)
        self.recent_rejection_rates = self.recent_rejection_rates[-config.HIGH_REJECTION_WINDOW :]

    def _current_thinking_delay(self) -> int:
        if self.thinking_delay <= config.MIN_ADAPTIVE_THINKING_DELAY:
            return self.thinking_delay
        if len(self.recent_rejection_rates) < config.HIGH_REJECTION_WINDOW:
            return self.thinking_delay
        avg_rate = sum(self.recent_rejection_rates) / len(self.recent_rejection_rates)
        if avg_rate >= config.HIGH_REJECTION_RATE:
            return max(config.MIN_ADAPTIVE_THINKING_DELAY, self.thinking_delay - 1)
        return self.thinking_delay

    def _build_completion_log(
        self,
        current_tick: int,
        applied: List[DispatchInstruction],
        rejected: List[DispatchInstruction],
    ) -> str:
        if applied:
            command_text = "；".join(
                f"分配 {instruction.vehicle_id}号车执行任务{instruction.task_id}"
                for instruction in applied
            )
            base_log = f"[Tick {current_tick}] 调度引擎求解完成，下发指令：{command_text}。"
        else:
            base_log = f"[Tick {current_tick}] 调度引擎求解完成，当前状态切片暂无可执行分配。"

        if not rejected:
            return base_log

        rejected_text = "；".join(
            f"{instruction.vehicle_id}号车->任务{instruction.task_id}"
            for instruction in rejected
        )
        return f"{base_log} 其中 {rejected_text} 因状态过期未能下发，已进入重算准备。"
