import random
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Tuple

import config
from ev_core import EVWorld, Task
from scheduler import AsyncDispatcher, DispatchMode, label_dispatch_mode


def other_dispatch_mode(mode: str) -> str:
    return DispatchMode.HEAVIEST_FIRST if mode == DispatchMode.NEAREST_FIRST else DispatchMode.NEAREST_FIRST


def other_charge_policy(policy: str) -> str:
    return config.ChargePolicy.OPTIMAL if policy == config.ChargePolicy.NEAREST else config.ChargePolicy.NEAREST


@dataclass
class ComparisonLane:
    lane_id: str
    world: EVWorld
    dispatcher: AsyncDispatcher
    dispatch_mode: str
    charge_policy: str
    history: Dict[str, Deque[float]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.history:
            self.history = {
                "tick": deque(maxlen=300),
                "score": deque(maxlen=300),
                "revenue": deque(maxlen=300),
                "completed": deque(maxlen=300),
                "overdue": deque(maxlen=300),
                "charge_wait": deque(maxlen=300),
                "utilization": deque(maxlen=300),
            }
        self.append_history()

    def step(self, generated_tasks: List[Task]) -> None:
        self.world.step(external_tasks=generated_tasks, generate_tasks=False)
        events = self.world.get_last_step_events()

        if events.generated_tasks:
            self.dispatcher.request_dispatch(self.world)
        elif not self.dispatcher.is_busy and self.world.get_dispatch_snapshot().has_candidates:
            self.dispatcher.request_dispatch(self.world)

        self.dispatcher.advance(self.world)
        self.append_history()

    def append_history(self) -> None:
        summary = self.world.get_world_summary()
        metrics = self.world.get_performance_metrics()
        self.history["tick"].append(summary.tick)
        self.history["score"].append(summary.total_score)
        self.history["revenue"].append(summary.total_revenue)
        self.history["completed"].append(summary.completed_tasks)
        self.history["overdue"].append(summary.overdue_tasks)
        self.history["charge_wait"].append(metrics["avg_charge_wait_time"])
        self.history["utilization"].append(metrics["vehicle_utilization"])


class RealtimeStrategyComparison:
    """Maintain same-tick shadow worlds for strategy comparison."""

    def __init__(self, settings) -> None:
        self.settings = settings
        self.dispatch_lane = self._build_lane(
            lane_id="dispatch",
            dispatch_mode=other_dispatch_mode(settings.dispatch_mode),
            charge_policy=settings.charge_policy,
        )
        self.charge_lane = self._build_lane(
            lane_id="charge",
            dispatch_mode=settings.dispatch_mode,
            charge_policy=other_charge_policy(settings.charge_policy),
        )

    def step(self, generated_tasks: List[Task]) -> None:
        tasks = list(generated_tasks)
        self.dispatch_lane.step(tasks)
        self.charge_lane.step(tasks)

    def build_payload(
        self,
        primary_world: EVWorld,
        primary_dispatcher: AsyncDispatcher,
        primary_history: Dict[str, Deque[float]],
    ) -> Dict[str, object]:
        primary = self._build_lane_payload(
            role="primary",
            world=primary_world,
            dispatcher=primary_dispatcher,
            dispatch_mode=self.settings.dispatch_mode,
            charge_policy=self.settings.charge_policy,
        )
        dispatch_comparison = self._build_lane_payload(
            role="comparison",
            world=self.dispatch_lane.world,
            dispatcher=self.dispatch_lane.dispatcher,
            dispatch_mode=self.dispatch_lane.dispatch_mode,
            charge_policy=self.dispatch_lane.charge_policy,
        )
        charge_comparison = self._build_lane_payload(
            role="comparison",
            world=self.charge_lane.world,
            dispatcher=self.charge_lane.dispatcher,
            dispatch_mode=self.charge_lane.dispatch_mode,
            charge_policy=self.charge_lane.charge_policy,
        )

        return {
            "enabled": True,
            "tick": primary_world.global_tick,
            "fairness": {
                "same_map": True,
                "same_initial_vehicles": True,
                "same_generated_tasks": True,
                "same_time_axis": True,
                "same_charge_station_layout": True,
            },
            "dispatch": {
                "title": "运力调度策略实时对比",
                "tick": primary_world.global_tick,
                "primary": primary,
                "comparison": dispatch_comparison,
                "deltas": self._build_deltas(primary, dispatch_comparison, self._dispatch_metric_specs()),
                "history": self._build_history(primary_history, self.dispatch_lane.history),
            },
            "charge": {
                "title": "补能调度策略实时对比",
                "tick": primary_world.global_tick,
                "primary": primary,
                "comparison": charge_comparison,
                "deltas": self._build_deltas(primary, charge_comparison, self._charge_metric_specs()),
                "history": self._build_history(primary_history, self.charge_lane.history),
            },
        }

    def _build_lane(self, lane_id: str, dispatch_mode: str, charge_policy: str) -> ComparisonLane:
        world = self._create_shadow_world(charge_policy)
        dispatcher = AsyncDispatcher(
            network=world.network,
            mode=dispatch_mode,
            thinking_delay=self.settings.thinking_delay,
        )
        return ComparisonLane(
            lane_id=lane_id,
            world=world,
            dispatcher=dispatcher,
            dispatch_mode=dispatch_mode,
            charge_policy=charge_policy,
        )

    def _create_shadow_world(self, charge_policy: str) -> EVWorld:
        random_state = random.getstate()
        saved_config = {
            "GLOBAL_TICK": config.GLOBAL_TICK,
            "TASK_ID_COUNTER": config.TASK_ID_COUNTER,
            "MAX_TICK": config.MAX_TICK,
            "BASE_TASK_PROB": config.BASE_TASK_PROB,
        }
        try:
            random.seed(self.settings.random_seed)
            config.GLOBAL_TICK = 0
            config.TASK_ID_COUNTER = 0
            config.MAX_TICK = self.settings.max_tick
            config.BASE_TASK_PROB = self.settings.task_probability
            world = EVWorld(charge_policy=charge_policy)
            world.create_world(scale=self.settings.scale)
            return world
        finally:
            random.setstate(random_state)
            config.GLOBAL_TICK = saved_config["GLOBAL_TICK"]
            config.TASK_ID_COUNTER = saved_config["TASK_ID_COUNTER"]
            config.MAX_TICK = saved_config["MAX_TICK"]
            config.BASE_TASK_PROB = saved_config["BASE_TASK_PROB"]

    def _build_lane_payload(
        self,
        role: str,
        world: EVWorld,
        dispatcher: AsyncDispatcher,
        dispatch_mode: str,
        charge_policy: str,
    ) -> Dict[str, object]:
        summary = world.get_world_summary()
        performance = world.get_performance_metrics()
        dispatcher_metrics = dispatcher.get_metrics()
        jobs = dispatcher_metrics.get("dispatch_jobs", [])
        applied = sum(int(job.get("applied", 0)) for job in jobs)
        rejected = sum(int(job.get("rejected", 0)) for job in jobs)
        total_dispatches = max(1, applied + rejected)

        metrics = {
            "total_score": float(summary.total_score),
            "total_revenue": float(summary.total_revenue),
            "total_penalty": float(summary.total_penalty),
            "completed_tasks": float(summary.completed_tasks),
            "overdue_tasks": float(summary.overdue_tasks),
            "pending_tasks": float(summary.pending_tasks),
            "running_tasks": float(summary.running_tasks),
            "avg_path_length": float(performance["avg_path_length"]),
            "avg_wait_time": float(performance["avg_wait_time"]),
            "avg_completion_time": float(performance["avg_completion_time"]),
            "avg_charge_count": float(performance["avg_charge_count"]),
            "total_energy_consumption": float(performance["total_energy_consumption"]),
            "total_vehicle_distance": float(performance["total_vehicle_distance"]),
            "vehicle_utilization": float(performance["vehicle_utilization"]),
            "avg_charge_wait_time": float(performance["avg_charge_wait_time"]),
            "avg_charge_service_time": float(performance["avg_charge_service_time"]),
            "vehicle_idle_time": float(performance["vehicle_idle_time"]),
            "battery_failed_tasks": float(performance["battery_failed_tasks"]),
            "dispatch_success_rate": applied / total_dispatches,
            "dispatch_applied": float(applied),
            "dispatch_rejected": float(rejected),
            "avg_solve_time_ms": float(dispatcher_metrics.get("avg_solve_time_ms", 0.0)),
        }
        return {
            "role": role,
            "tick": summary.tick,
            "dispatch_policy": dispatch_mode,
            "dispatch_policy_label": label_dispatch_mode(dispatch_mode),
            "charge_policy": charge_policy,
            "charge_policy_label": config.CHARGE_POLICY_LABELS.get(charge_policy, charge_policy),
            "metrics": metrics,
        }

    def _build_deltas(
        self,
        primary: Dict[str, object],
        comparison: Dict[str, object],
        specs: List[Tuple[str, str, str, str]],
    ) -> List[Dict[str, object]]:
        primary_metrics = primary["metrics"]
        comparison_metrics = comparison["metrics"]
        rows: List[Dict[str, object]] = []
        for key, label, unit, better in specs:
            primary_value = float(primary_metrics.get(key, 0.0))
            comparison_value = float(comparison_metrics.get(key, 0.0))
            delta = comparison_value - primary_value
            if abs(delta) < 1e-9:
                winner = "tie"
            elif better == "higher":
                winner = "comparison" if delta > 0 else "primary"
            else:
                winner = "comparison" if delta < 0 else "primary"
            rows.append(
                {
                    "key": key,
                    "label": label,
                    "unit": unit,
                    "better": better,
                    "primary": primary_value,
                    "comparison": comparison_value,
                    "delta": delta,
                    "winner": winner,
                }
            )
        return rows

    def _build_history(
        self,
        primary_history: Dict[str, Deque[float]],
        comparison_history: Dict[str, Deque[float]],
    ) -> Dict[str, object]:
        return {
            "primary": {key: list(values) for key, values in primary_history.items()},
            "comparison": {key: list(values) for key, values in comparison_history.items()},
        }

    def _dispatch_metric_specs(self) -> List[Tuple[str, str, str, str]]:
        return [
            ("total_revenue", "总收益", "分", "higher"),
            ("completed_tasks", "完成任务数", "单", "higher"),
            ("overdue_tasks", "超时任务数", "单", "lower"),
            ("avg_path_length", "平均路径长度", "px", "lower"),
            ("avg_completion_time", "平均完成时间", "Tick", "lower"),
            ("avg_charge_count", "充电次数", "次/车", "lower"),
            ("avg_charge_wait_time", "平均充电等待时间", "Tick", "lower"),
            ("vehicle_utilization", "车辆利用率", "%", "higher"),
        ]

    def _charge_metric_specs(self) -> List[Tuple[str, str, str, str]]:
        return [
            ("total_revenue", "总收益", "分", "higher"),
            ("completed_tasks", "完成任务数", "单", "higher"),
            ("overdue_tasks", "超时任务数", "单", "lower"),
            ("avg_path_length", "平均路径长度", "px", "lower"),
            ("avg_completion_time", "平均完成时间", "Tick", "lower"),
            ("avg_charge_count", "充电次数", "次/车", "lower"),
            ("avg_charge_wait_time", "平均充电等待时间", "Tick", "lower"),
            ("vehicle_utilization", "车辆利用率", "%", "higher"),
        ]
