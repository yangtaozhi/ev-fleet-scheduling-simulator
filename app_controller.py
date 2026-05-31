import json
import math
import random
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Deque, Dict, List, Optional, Tuple

import config
from ev_core import EVWorld, Task, WorldSummary
from scheduler import AsyncDispatcher, DispatchMode, label_dispatch_mode
from strategy_comparison import RealtimeStrategyComparison, other_charge_policy, other_dispatch_mode


@dataclass
class SessionSettings:
    scale: str = "medium"
    dispatch_mode: str = DispatchMode.NEAREST_FIRST
    charge_policy: str = config.ChargePolicy.NEAREST
    thinking_delay: int = 3
    random_seed: int = 42
    max_tick: int = config.MAX_TICK
    task_probability: float = config.BASE_TASK_PROB
    ticks_per_cycle: int = 2
    auto_start: bool = True


class SimulationSession:
    """统一管理运行环境、异步调度器、日志与历史统计。"""

    def __init__(self, settings: SessionSettings):
        self.settings = settings
        self._base_max_tick = config.MAX_TICK
        self._base_task_probability = config.BASE_TASK_PROB
        self.logs: Deque[str] = deque(maxlen=200)
        self.history: Dict[str, Deque[float]] = {}
        self.last_step_logs: List[str] = []
        self.running = False
        self.finished = False
        self._policy_comparison_cache_key: Optional[Tuple[object, ...]] = None
        self._policy_comparison_cache: Optional[Dict[str, object]] = None
        self._dispatch_policy_comparison_cache_key: Optional[Tuple[object, ...]] = None
        self._dispatch_policy_comparison_cache: Optional[Dict[str, object]] = None
        self.world: EVWorld
        self.dispatcher: AsyncDispatcher
        self.reset()

    def reset(self, note: Optional[str] = None) -> None:
        self._invalidate_policy_comparison()
        self._apply_runtime_config()
        self.world = EVWorld(charge_policy=self.settings.charge_policy)
        self.world.create_world(scale=self.settings.scale)
        self.dispatcher = AsyncDispatcher(
            network=self.world.network,
            mode=self.settings.dispatch_mode,
            thinking_delay=self.settings.thinking_delay,
        )
        # Create alternative dispatcher for real-time comparison
        alt_mode = DispatchMode.HEAVIEST_FIRST if self.settings.dispatch_mode == DispatchMode.NEAREST_FIRST else DispatchMode.NEAREST_FIRST
        self.alternative_dispatcher = AsyncDispatcher(
            network=self.world.network,
            mode=alt_mode,
            thinking_delay=self.settings.thinking_delay,
        )
        self.strategy_comparison = RealtimeStrategyComparison(self.settings)
        self.history = {
            "tick": deque(maxlen=300),
            "pending": deque(maxlen=300),
            "running": deque(maxlen=300),
            "completed": deque(maxlen=300),
            "overdue": deque(maxlen=300),
            "score": deque(maxlen=300),
            "revenue": deque(maxlen=300),
            "penalty": deque(maxlen=300),
            "charge_wait": deque(maxlen=300),
            "utilization": deque(maxlen=300),
        }
        self.logs.clear()
        self.last_step_logs = []
        self.finished = False
        self.running = False
        self._append_history()
        self._record(
            "运行环境已初始化 | "
            f"规模={config.label_scale(self.settings.scale)} | 调度={self.dispatcher.mode_label} | "
            f"对比调度={label_dispatch_mode(other_dispatch_mode(self.settings.dispatch_mode))} | "
            f"补能={config.CHARGE_POLICY_LABELS[self.settings.charge_policy]} | "
            f"对比补能={config.CHARGE_POLICY_LABELS[other_charge_policy(self.settings.charge_policy)]} | "
            f"求解延迟={self.settings.thinking_delay} Tick | 种子={self.settings.random_seed}"
        )
        if note:
            self._record(note)
        if self.settings.auto_start:
            self.start()

    def close(self) -> None:
        self.running = False
        config.MAX_TICK = self._base_max_tick
        config.BASE_TASK_PROB = self._base_task_probability

    def start(self) -> None:
        if self.finished:
            return
        if not self.running:
            self.running = True
            self._record("运行环境开始推进。")

    def pause(self) -> None:
        if self.running:
            self.running = False
            self._record("运行环境已暂停。")

    def toggle_running(self) -> None:
        if self.running:
            self.pause()
        else:
            self.start()

    def set_scale(self, scale: str) -> None:
        if scale != self.settings.scale:
            self.settings.scale = scale
            self.reset(note=f"场景规模切换为 {config.label_scale(scale)}，运行环境已重建。")

    def set_dispatch_mode(self, dispatch_mode: str) -> None:
        if dispatch_mode != self.settings.dispatch_mode:
            self.settings.dispatch_mode = dispatch_mode
            self.reset(note=f"调度策略切换为 {self._dispatch_mode_label()}，运行环境已重置。")

    def set_thinking_delay(self, delay: int) -> None:
        delay = max(0, int(delay))
        if delay != self.settings.thinking_delay:
            self.settings.thinking_delay = delay
            self.reset(note=f"调度求解延迟调整为 {delay} Tick，运行环境已重置。")

    def set_charge_policy(self, charge_policy: str) -> None:
        if charge_policy != self.settings.charge_policy:
            self.settings.charge_policy = charge_policy
            self.reset(note=f"补能策略切换为 {config.CHARGE_POLICY_LABELS[charge_policy]}，运行环境已重置。")

    def set_ticks_per_cycle(self, ticks_per_cycle: int) -> None:
        self.settings.ticks_per_cycle = max(1, int(ticks_per_cycle))

    def set_task_probability(self, probability: float) -> None:
        probability = min(1.0, max(0.0, float(probability)))
        if abs(probability - self.settings.task_probability) > 1e-9:
            self.settings.task_probability = probability
            self.reset(note=f"任务生成概率调整为 {probability:.3f}，运行环境已重置。")

    def step_once(self) -> List[str]:
        if self.finished:
            return []

        logs: List[str] = []
        still_running = self.world.step()
        events = self.world.get_last_step_events()

        for task in events.generated_tasks:
            logs.append(self._format_created_task(events.tick, task))
        for task_id in events.completed_task_ids:
            breakdown = events.score_breakdowns.get(task_id)
            if breakdown is None:
                logs.append(f"[Tick {events.tick}] 任务{task_id} 已完成，车辆返回可调度状态。")
            else:
                logs.append(
                    f"[Tick {events.tick}] 任务{task_id} 已完成 | 收益 {breakdown.revenue:.1f} | "
                    f"惩罚 {breakdown.penalty:.1f} | 净得分 {breakdown.net_score:.1f}。"
                )
        for task_id in events.overdue_task_ids:
            breakdown = events.score_breakdowns.get(task_id)
            if breakdown is None:
                logs.append(f"[Tick {events.tick}] 任务{task_id} 超时，已从待分配队列移除。")
            else:
                logs.append(
                    f"[Tick {events.tick}] 任务{task_id} 超时，已从待分配队列移除 | "
                    f"惩罚 {breakdown.penalty:.1f}。"
                )
        logs.extend(events.system_logs)

        snapshot = self.world.get_dispatch_snapshot()
        if events.generated_tasks or self.dispatcher.is_busy:
            logs.extend(self.dispatcher.request_dispatch(self.world))
            self.alternative_dispatcher.request_dispatch(self.world)  # Request for alternative, no logs
        elif snapshot.has_candidates:
            logs.extend(self.dispatcher.request_dispatch(self.world))
            self.alternative_dispatcher.request_dispatch(self.world)  # Request for alternative, no logs

        logs.extend(self.dispatcher.advance(self.world))
        self.alternative_dispatcher.advance(self.world, apply_results=False)  # Advance alternative without applying
        self.strategy_comparison.step(events.generated_tasks)

        if not still_running:
            self.finished = True
            self.running = False
            logs.append(f"[Tick {self.world.global_tick}] 达到最大运行时长，系统已自动停止。")

        self._append_history()
        self.last_step_logs = list(logs)
        for line in logs:
            self._record(line)
        return logs

    def advance_ticks(self, tick_count: int, echo: bool = False) -> List[str]:
        emitted_logs: List[str] = []
        for _ in range(max(1, tick_count)):
            current_logs = self.step_once()
            emitted_logs.extend(current_logs)
            if echo:
                for line in current_logs:
                    print(line)
            if self.finished:
                break
        return emitted_logs

    def run_headless(self, target_ticks: Optional[int] = None, echo: bool = True) -> WorldSummary:
        self.running = True
        tick_limit = target_ticks if target_ticks is not None else self.settings.max_tick
        while not self.finished and self.world.global_tick < tick_limit:
            self.advance_ticks(1, echo=echo)

        if target_ticks is not None and self.world.global_tick >= tick_limit and not self.finished:
            self.running = False
            self._record(f"[Tick {self.world.global_tick}] 达到 headless 运行上限，主动结束本次执行。")
            if echo:
                print(self.logs[-1])
        return self.world.get_world_summary()

    def get_summary(self) -> WorldSummary:
        return self.world.get_world_summary()

    def get_temporal_profile(self) -> dict[str, object]:
        return self.world.get_temporal_profile()

    def get_recent_logs(self, max_lines: int = 14) -> List[str]:
        return list(self.logs)[-max_lines:]

    def add_log(self, message: str) -> None:
        self._record(message)

    def export_current_replay_frame(self, output_path: Optional[str] = None) -> dict[str, object]:
        frame = self.world.export_replay_frame(events=self.last_step_logs or self.get_recent_logs(8))
        if output_path:
            path = Path(output_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(frame, ensure_ascii=False, indent=2), encoding="utf-8")
            self._record(f"当前 replay 帧已导出到 {path}")
        return frame

    def export_replay_bundle(self, output_path: str, target_ticks: Optional[int] = None, echo: bool = True) -> dict[str, object]:
        self.running = True
        tick_limit = target_ticks if target_ticks is not None else self.settings.max_tick
        frames = [self.world.export_replay_frame(events=self.get_recent_logs(4))]

        while not self.finished and self.world.global_tick < tick_limit:
            current_logs = self.step_once()
            if echo:
                for line in current_logs:
                    print(line)
            frames.append(self.world.export_replay_frame(events=current_logs))

        if target_ticks is not None and self.world.global_tick >= tick_limit and not self.finished:
            self.running = False
            self._record(f"[Tick {self.world.global_tick}] 达到 replay 导出上限，主动结束本次执行。")
            if echo:
                print(self.logs[-1])

        bundle = {
            "meta": {
                "scale": self.settings.scale,
                "dispatch_mode": self.settings.dispatch_mode,
                "charge_policy": self.settings.charge_policy,
                "thinking_delay": self.settings.thinking_delay,
                "random_seed": self.settings.random_seed,
                "max_tick": self.settings.max_tick,
                "frame_count": len(frames),
            },
            "frames": frames,
        }

        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
        self._record(f"Replay 回放数据已导出到 {path}")
        return bundle

    def get_vehicle_rows(self, max_rows: int = 12) -> List[Dict[str, object]]:
        status_priority = {
            config.VehicleStatus.MOVING: 0,
            config.VehicleStatus.CHARGING: 1,
            config.VehicleStatus.QUEUING: 2,
            config.VehicleStatus.RETURNING: 3,
            config.VehicleStatus.IDLE: 4,
        }
        vehicles = sorted(
            self.world.get_all_vehicles(),
            key=lambda vehicle: (status_priority.get(vehicle.status, 99), vehicle.vehicle_id),
        )
        rows: List[Dict[str, str]] = []
        for vehicle in vehicles[:max_rows]:
            battery_pct = vehicle.battery / config.MAX_BATTERY * 100
            task_label = str(vehicle.assigned_task.task_id) if vehicle.assigned_task else "-"
            target_label = "-"
            if vehicle.assigned_task is not None:
                target_label = str(vehicle.assigned_task.target_node_id)
            elif vehicle.pending_charge_station is not None:
                target_label = f"CS{vehicle.pending_charge_station}"
            rows.append(
                {
                    "vehicle_id": f"V{vehicle.vehicle_id:02d}",
                    "vehicle_id_raw": vehicle.vehicle_id,
                    "status": config.label_vehicle_status(vehicle.status),
                    "status_key": vehicle.status,
                    "battery": f"{battery_pct:.1f}%",
                    "battery_ratio": round(vehicle.battery / config.MAX_BATTERY, 4),
                    "node": str(vehicle.current_node_id),
                    "task": task_label,
                    "target": target_label,
                    "pending_charge_station": vehicle.pending_charge_station,
                }
            )
        return rows

    def get_task_rows(self, max_rows: int = 12) -> List[Dict[str, object]]:
        tasks = sorted(
            self.world.get_all_tasks(),
            key=lambda task: (self._task_sort_key(task.status), task.deadline, task.task_id),
        )
        rows: List[Dict[str, object]] = []
        current_tick = self.world.global_tick
        for task in tasks[:max_rows]:
            remaining_tick = task.deadline - current_tick
            if task.status == config.TASK_STATUS_COMPLETED:
                urgency = "done"
            elif task.status == config.TASK_STATUS_OVERDUE or remaining_tick < 0:
                urgency = "overdue"
            elif remaining_tick <= 8:
                urgency = "urgent"
            elif remaining_tick <= 20:
                urgency = "watch"
            else:
                urgency = "normal"
            rows.append(
                {
                    "task_id": f"T{task.task_id}",
                    "task_id_raw": task.task_id,
                    "status": config.label_task_status(task.status),
                    "status_key": task.status,
                    "target": str(task.target_node_id),
                    "target_node_id": task.target_node_id,
                    "weight": self._format_weight(task.weight),
                    "weight_raw": task.weight,
                    "deadline": task.deadline,
                    "remaining_tick": remaining_tick,
                    "urgency": urgency,
                    "create_tick": task.create_tick,
                    "arrive_tick": task.arrive_tick,
                }
            )
        return rows

    def get_district_rows(self, max_rows: int = 6) -> List[Dict[str, object]]:
        district_styles = {
            str(district["name"]): {
                "kind": str(district.get("kind", "community")),
                "color": str(district.get("color", "#d8ecef")),
            }
            for district in getattr(self.world, "city_districts", [])
        }
        active_statuses = {
            config.TASK_STATUS_PENDING,
            config.TASK_STATUS_RUNNING,
            config.TASK_STATUS_OVERDUE,
        }
        rows_by_name: Dict[str, Dict[str, object]] = {}

        for task in self.world.get_all_tasks():
            if task.status not in active_statuses:
                continue

            district_name = self.world.network.get_node_region_name(task.target_node_id) or "未分区节点"
            district_kind = self.world.network.get_node_region_kind(task.target_node_id) or "community"
            style = district_styles.get(
                district_name,
                {"kind": district_kind, "color": "#d8ecef"},
            )
            row = rows_by_name.setdefault(
                district_name,
                {
                    "district": district_name,
                    "kind": district_kind,
                    "kind_label": config.DISTRICT_KIND_LABELS.get(district_kind, district_kind),
                    "color": style["color"],
                    "active": 0,
                    "pending": 0,
                    "running": 0,
                    "overdue": 0,
                },
            )
            row["active"] = int(row["active"]) + 1
            if task.status == config.TASK_STATUS_PENDING:
                row["pending"] = int(row["pending"]) + 1
            elif task.status == config.TASK_STATUS_RUNNING:
                row["running"] = int(row["running"]) + 1
            elif task.status == config.TASK_STATUS_OVERDUE:
                row["overdue"] = int(row["overdue"]) + 1

        rows = list(rows_by_name.values())
        total_active = sum(int(row["active"]) for row in rows)
        for row in rows:
            row["share"] = int(row["active"]) / max(1, total_active)

        rows.sort(key=lambda row: (-int(row["active"]), -int(row["running"]), str(row["district"])))
        return rows[:max_rows]

    def get_charge_station_rows(self) -> List[Dict[str, object]]:
        charge_nodes = sorted(self.world.network.get_all_nodes_by_type("charge"))
        all_vehicles = self.world.get_all_vehicles()
        release_target = config.MAX_BATTERY * config.CHARGE_RELEASE_RATIO
        trigger_target = config.MAX_BATTERY * config.CHARGE_TRIGGER_RATIO
        avg_service_ticks = max(1, math.ceil(max(0.0, release_target - trigger_target) / config.R_CHARGE))

        rows: List[Dict[str, object]] = []
        for node_id in charge_nodes:
            queue = list(self.world.charge_stations.get(node_id, []))
            charging = sum(
                1
                for vehicle in queue
                if vehicle.current_node_id == node_id and vehicle.status == config.VehicleStatus.CHARGING
            )
            waiting = sum(1 for vehicle in queue if vehicle.status == config.VehicleStatus.QUEUING)
            inbound = sum(
                1
                for vehicle in all_vehicles
                if vehicle.pending_charge_station == node_id and vehicle.current_node_id != node_id
            )
            free_slots = max(0, config.MAX_SLOTS - charging)
            blocked_waiters = max(0, waiting - free_slots)
            pressure_score = charging * 1.0 + waiting * 2.6 + inbound * 1.8
            wait_ticks = int((blocked_waiters + inbound) * avg_service_ticks)

            if pressure_score >= 8:
                level = "高压"
            elif pressure_score >= 4:
                level = "中压"
            else:
                level = "通畅"

            rows.append(
                {
                    "station_id": node_id,
                    "station_label": f"CS{node_id}",
                    "charging": charging,
                    "waiting": waiting,
                    "inbound": inbound,
                    "occupancy": f"{charging}/{config.MAX_SLOTS}",
                    "pressure_score": pressure_score,
                    "pressure_text": f"{pressure_score:.1f}",
                    "wait_ticks": wait_ticks,
                    "wait_text": f"{wait_ticks} Tick",
                    "level": level,
                }
            )

        rows.sort(key=lambda row: (-float(row["pressure_score"]), int(row["station_id"])))
        return rows

    def get_charge_network_stats(self) -> Dict[str, object]:
        rows = self.get_charge_station_rows()
        if not rows:
            return {
                "station_count": 0,
                "active_station_count": 0,
                "queue_station_count": 0,
                "overload_station_count": 0,
                "avg_wait_ticks": 0.0,
                "avg_pressure": 0.0,
                "pressure_std": 0.0,
                "peak_share": 0.0,
                "total_pressure": 0.0,
                "peak_station": "-",
                "peak_pressure": 0.0,
                "charge_demand_count": 0,
            }

        pressures = [float(row["pressure_score"]) for row in rows]
        waits = [int(row["wait_ticks"]) for row in rows]
        total_pressure = sum(pressures)
        mean_pressure = total_pressure / len(rows)
        variance = sum((pressure - mean_pressure) ** 2 for pressure in pressures) / len(pressures)
        active_rows = [
            row
            for row in rows
            if float(row["pressure_score"]) > 0
            or int(row["waiting"]) > 0
            or int(row["inbound"]) > 0
            or int(row["charging"]) > 0
        ]
        peak_row = rows[0]
        charge_demand_count = sum(int(row["charging"]) + int(row["waiting"]) + int(row["inbound"]) for row in rows)

        return {
            "station_count": len(rows),
            "active_station_count": len(active_rows),
            "queue_station_count": sum(1 for row in rows if int(row["waiting"]) > 0),
            "overload_station_count": sum(1 for row in rows if float(row["pressure_score"]) >= 8.0),
            "avg_wait_ticks": (sum(int(row["wait_ticks"]) for row in active_rows) / max(1, len(active_rows))),
            "avg_pressure": mean_pressure,
            "pressure_std": math.sqrt(variance),
            "peak_share": (float(peak_row["pressure_score"]) / total_pressure) if total_pressure > 0 else 0.0,
            "total_pressure": total_pressure,
            "peak_station": str(peak_row["station_label"]),
            "peak_pressure": float(peak_row["pressure_score"]),
            "charge_demand_count": charge_demand_count,
        }

    def get_charge_policy_comparison(self, horizon_ticks: int = 720) -> Dict[str, object]:
        """Run a cached same-seed comparison for the two charging policies."""

        horizon_ticks = max(30, min(int(horizon_ticks), self.settings.max_tick))
        cache_key = (
            self.settings.scale,
            self.settings.dispatch_mode,
            self.settings.thinking_delay,
            self.settings.random_seed,
            self.settings.max_tick,
            round(float(self.settings.task_probability), 6),
            horizon_ticks,
        )
        if self._policy_comparison_cache_key == cache_key and self._policy_comparison_cache is not None:
            return self._policy_comparison_cache

        rows = [
            self._run_charge_policy_probe(config.ChargePolicy.NEAREST, horizon_ticks),
            self._run_charge_policy_probe(config.ChargePolicy.OPTIMAL, horizon_ticks),
        ]
        nearest_row, optimal_row = rows
        comparison = {
            "horizon_ticks": horizon_ticks,
            "seed": self.settings.random_seed,
            "scale": self.settings.scale,
            "dispatch_mode": self.settings.dispatch_mode,
            "task_probability": self.settings.task_probability,
            "rows": rows,
            "delta": {
                "score": float(optimal_row["total_score"]) - float(nearest_row["total_score"]),
                "completed_tasks": int(optimal_row["completed_tasks"]) - int(nearest_row["completed_tasks"]),
                "overdue_tasks": int(optimal_row["overdue_tasks"]) - int(nearest_row["overdue_tasks"]),
                "avg_wait_ticks": float(optimal_row["avg_wait_ticks"]) - float(nearest_row["avg_wait_ticks"]),
                "peak_share": float(optimal_row["peak_share"]) - float(nearest_row["peak_share"]),
                "overload_station_count": int(optimal_row["overload_station_count"]) - int(nearest_row["overload_station_count"]),
            },
        }
        self._policy_comparison_cache_key = cache_key
        self._policy_comparison_cache = comparison
        return comparison

    def _run_charge_policy_probe(self, charge_policy: str, horizon_ticks: int) -> Dict[str, object]:
        random_state = random.getstate()
        saved_config = {
            "MAX_TICK": config.MAX_TICK,
            "BASE_TASK_PROB": config.BASE_TASK_PROB,
            "GLOBAL_TICK": config.GLOBAL_TICK,
            "TASK_ID_COUNTER": config.TASK_ID_COUNTER,
        }
        try:
            probe_settings = SessionSettings(
                scale=self.settings.scale,
                dispatch_mode=self.settings.dispatch_mode,
                charge_policy=charge_policy,
                thinking_delay=self.settings.thinking_delay,
                random_seed=self.settings.random_seed,
                max_tick=max(horizon_ticks, self.settings.max_tick),
                task_probability=self.settings.task_probability,
                ticks_per_cycle=1,
                auto_start=False,
            )
            probe = SimulationSession(probe_settings)
            probe.run_headless(target_ticks=horizon_ticks, echo=False)
            summary = probe.get_summary()
            charge_stats = probe.get_charge_network_stats()
            metrics = probe.dispatcher.get_metrics()
            jobs = metrics.get("dispatch_jobs", [])
            applied = sum(int(job.get("applied", 0)) for job in jobs)
            rejected = sum(int(job.get("rejected", 0)) for job in jobs)
            return {
                "policy": charge_policy,
                "label": config.CHARGE_POLICY_LABELS[charge_policy],
                "tick": summary.tick,
                "total_score": summary.total_score,
                "total_revenue": summary.total_revenue,
                "total_penalty": summary.total_penalty,
                "completed_tasks": summary.completed_tasks,
                "overdue_tasks": summary.overdue_tasks,
                "pending_tasks": summary.pending_tasks,
                "running_tasks": summary.running_tasks,
                "avg_wait_ticks": charge_stats["avg_wait_ticks"],
                "peak_share": charge_stats["peak_share"],
                "peak_station": charge_stats["peak_station"],
                "overload_station_count": charge_stats["overload_station_count"],
                "active_station_count": charge_stats["active_station_count"],
                "dispatch_jobs": len(jobs),
                "applied_assignments": applied,
                "rejected_assignments": rejected,
            }
        finally:
            random.setstate(random_state)
            config.MAX_TICK = saved_config["MAX_TICK"]
            config.BASE_TASK_PROB = saved_config["BASE_TASK_PROB"]
            config.GLOBAL_TICK = saved_config["GLOBAL_TICK"]
            config.TASK_ID_COUNTER = saved_config["TASK_ID_COUNTER"]

    def get_dispatch_policy_comparison(self, horizon_ticks: int = 720) -> Dict[str, object]:
        """Run a cached same-seed comparison for the two dispatch policies."""

        horizon_ticks = max(30, min(int(horizon_ticks), self.settings.max_tick))
        cache_key = (
            self.settings.scale,
            self.settings.charge_policy,
            self.settings.thinking_delay,
            self.settings.random_seed,
            self.settings.max_tick,
            round(float(self.settings.task_probability), 6),
            horizon_ticks,
        )
        if (
            self._dispatch_policy_comparison_cache_key == cache_key
            and self._dispatch_policy_comparison_cache is not None
        ):
            return self._dispatch_policy_comparison_cache

        rows = [
            self._run_dispatch_policy_probe(DispatchMode.NEAREST_FIRST, horizon_ticks),
            self._run_dispatch_policy_probe(DispatchMode.HEAVIEST_FIRST, horizon_ticks),
        ]
        nearest_row, heaviest_row = rows
        comparison = {
            "horizon_ticks": horizon_ticks,
            "seed": self.settings.random_seed,
            "scale": self.settings.scale,
            "charge_policy": self.settings.charge_policy,
            "task_probability": self.settings.task_probability,
            "rows": rows,
            "delta": {
                "score": float(heaviest_row["total_score"]) - float(nearest_row["total_score"]),
                "completed_tasks": int(heaviest_row["completed_tasks"]) - int(nearest_row["completed_tasks"]),
                "overdue_tasks": int(heaviest_row["overdue_tasks"]) - int(nearest_row["overdue_tasks"]),
                "success_rate": float(heaviest_row["success_rate"]) - float(nearest_row["success_rate"]),
                "avg_solve_time_ms": float(heaviest_row["avg_solve_time_ms"]) - float(nearest_row["avg_solve_time_ms"]),
                "rejected_assignments": int(heaviest_row["rejected_assignments"]) - int(nearest_row["rejected_assignments"]),
            },
        }
        self._dispatch_policy_comparison_cache_key = cache_key
        self._dispatch_policy_comparison_cache = comparison
        return comparison

    def _run_dispatch_policy_probe(self, dispatch_mode: str, horizon_ticks: int) -> Dict[str, object]:
        random_state = random.getstate()
        saved_config = {
            "MAX_TICK": config.MAX_TICK,
            "BASE_TASK_PROB": config.BASE_TASK_PROB,
            "GLOBAL_TICK": config.GLOBAL_TICK,
            "TASK_ID_COUNTER": config.TASK_ID_COUNTER,
        }
        try:
            probe_settings = SessionSettings(
                scale=self.settings.scale,
                dispatch_mode=dispatch_mode,
                charge_policy=self.settings.charge_policy,
                thinking_delay=self.settings.thinking_delay,
                random_seed=self.settings.random_seed,
                max_tick=max(horizon_ticks, self.settings.max_tick),
                task_probability=self.settings.task_probability,
                ticks_per_cycle=1,
                auto_start=False,
            )
            probe = SimulationSession(probe_settings)
            probe.run_headless(target_ticks=horizon_ticks, echo=False)
            summary = probe.get_summary()
            metrics = probe.dispatcher.get_metrics()
            jobs = metrics.get("dispatch_jobs", [])
            applied = sum(int(job.get("applied", 0)) for job in jobs)
            rejected = sum(int(job.get("rejected", 0)) for job in jobs)
            total_assignments = max(1, applied + rejected)
            return {
                "policy": dispatch_mode,
                "label": label_dispatch_mode(dispatch_mode),
                "tick": summary.tick,
                "total_score": summary.total_score,
                "total_revenue": summary.total_revenue,
                "total_penalty": summary.total_penalty,
                "completed_tasks": summary.completed_tasks,
                "overdue_tasks": summary.overdue_tasks,
                "pending_tasks": summary.pending_tasks,
                "running_tasks": summary.running_tasks,
                "dispatch_jobs": len(jobs),
                "applied_assignments": applied,
                "rejected_assignments": rejected,
                "success_rate": applied / total_assignments,
                "avg_solve_time_ms": float(metrics.get("avg_solve_time_ms", 0.0)),
                "max_solve_time_ms": float(metrics.get("max_solve_time_ms", 0.0)),
            }
        finally:
            random.setstate(random_state)
            config.MAX_TICK = saved_config["MAX_TICK"]
            config.BASE_TASK_PROB = saved_config["BASE_TASK_PROB"]
            config.GLOBAL_TICK = saved_config["GLOBAL_TICK"]
            config.TASK_ID_COUNTER = saved_config["TASK_ID_COUNTER"]

    def get_dashboard_payload(self, max_logs: int = 18) -> Dict[str, object]:
        summary = self.get_summary()
        temporal = self.get_temporal_profile()
        replay_frame = self.world.export_replay_frame(events=self.last_step_logs or self.get_recent_logs(8))
        dispatcher_metrics = self.dispatcher.get_metrics()
        strategy_comparison = (
            self.strategy_comparison.build_payload(
                self.world,
                self.dispatcher,
                self.history,
            )
            if hasattr(self, "strategy_comparison")
            else {}
        )
        replay_frame.update(dispatcher_metrics)
        return {
            "summary": summary.__dict__.copy(),
            "temporal": temporal,
            "runtime": {
                "running": self.running,
                "finished": self.finished,
                "dispatcher_mode_label": self.dispatcher.mode_label,
                "dispatcher_status": self.dispatcher.get_status_line(summary.tick),
            },
            "settings": {
                "scale": self.settings.scale,
                "scale_label": config.label_scale(self.settings.scale),
                "dispatch_mode": self.settings.dispatch_mode,
                "dispatch_mode_label": self.dispatcher.mode_label,
                "comparison_dispatch_mode": other_dispatch_mode(self.settings.dispatch_mode),
                "comparison_dispatch_mode_label": label_dispatch_mode(other_dispatch_mode(self.settings.dispatch_mode)),
                "charge_policy": self.settings.charge_policy,
                "charge_policy_label": config.CHARGE_POLICY_LABELS[self.settings.charge_policy],
                "comparison_charge_policy": other_charge_policy(self.settings.charge_policy),
                "comparison_charge_policy_label": config.CHARGE_POLICY_LABELS[other_charge_policy(self.settings.charge_policy)],
                "thinking_delay": self.settings.thinking_delay,
                "ticks_per_cycle": self.settings.ticks_per_cycle,
                "task_probability": self.settings.task_probability,
                "max_tick": self.settings.max_tick,
                "random_seed": self.settings.random_seed,
            },
            "options": {
                "scales": [
                    {"value": scale, "label": config.label_scale(scale)}
                    for scale in ("small", "medium", "large")
                ],
                "dispatch_modes": [
                    {"value": DispatchMode.NEAREST_FIRST, "label": label_dispatch_mode(DispatchMode.NEAREST_FIRST)},
                    {"value": DispatchMode.HEAVIEST_FIRST, "label": label_dispatch_mode(DispatchMode.HEAVIEST_FIRST)},
                ],
                "charge_policies": [
                    {
                        "value": config.ChargePolicy.NEAREST,
                        "label": config.CHARGE_POLICY_LABELS[config.ChargePolicy.NEAREST],
                    },
                    {
                        "value": config.ChargePolicy.OPTIMAL,
                        "label": config.CHARGE_POLICY_LABELS[config.ChargePolicy.OPTIMAL],
                    },
                ],
            },
            "history": {
                key: list(values)
                for key, values in self.history.items()
            },
            "logs": self.get_recent_logs(max_logs),
            "task_rows": self.get_task_rows(max_rows=18),
            "vehicle_rows": self.get_vehicle_rows(max_rows=18),
            "district_rows": self.get_district_rows(max_rows=8),
            "charge_rows": self.get_charge_station_rows(),
            "charge_stats": self.get_charge_network_stats(),
            "performance_metrics": self.world.get_performance_metrics(),
            "scheduler_metrics": dispatcher_metrics,
            "alternative_scheduler_metrics": self.alternative_dispatcher.get_metrics() if hasattr(self, "alternative_dispatcher") else {},
            "strategy_comparison": strategy_comparison,
            "dispatch_strategy_comparison": strategy_comparison.get("dispatch", {}),
            "charge_strategy_comparison": strategy_comparison.get("charge", {}),
            "frame": replay_frame,
        }

    def _invalidate_policy_comparison(self) -> None:
        self._policy_comparison_cache_key = None
        self._policy_comparison_cache = None
        self._dispatch_policy_comparison_cache_key = None
        self._dispatch_policy_comparison_cache = None

    def _apply_runtime_config(self) -> None:
        import random

        random.seed(self.settings.random_seed)
        config.GLOBAL_TICK = 0
        config.TASK_ID_COUNTER = 0
        config.MAX_TICK = self.settings.max_tick
        config.BASE_TASK_PROB = self.settings.task_probability

    def _append_history(self) -> None:
        summary = self.world.get_world_summary()
        metrics = self.world.get_performance_metrics()
        self.history["tick"].append(summary.tick)
        self.history["pending"].append(summary.pending_tasks)
        self.history["running"].append(summary.running_tasks)
        self.history["completed"].append(summary.completed_tasks)
        self.history["overdue"].append(summary.overdue_tasks)
        self.history["score"].append(summary.total_score)
        self.history["revenue"].append(summary.total_revenue)
        self.history["penalty"].append(summary.total_penalty)
        self.history["charge_wait"].append(metrics["avg_charge_wait_time"])
        self.history["utilization"].append(metrics["vehicle_utilization"])

    def _record(self, message: str) -> None:
        self.logs.append(message)

    def _dispatch_mode_label(self) -> str:
        return self.dispatcher.mode_label if hasattr(self, "dispatcher") else self.settings.dispatch_mode

    @staticmethod
    def _task_sort_key(status: str) -> int:
        order = {
            config.TASK_STATUS_RUNNING: 0,
            config.TASK_STATUS_PENDING: 1,
            config.TASK_STATUS_OVERDUE: 2,
            config.TASK_STATUS_COMPLETED: 3,
        }
        return order.get(status, 99)

    @staticmethod
    def _format_created_task(tick: int, task: Task) -> str:
        return (
            f"[Tick {tick}] 产生新任务：任务{task.task_id} "
            f"(节点{task.target_node_id}, 重量{SimulationSession._format_weight(task.weight)}, 截止{task.deadline})。"
        )

    @staticmethod
    def _format_weight(weight_in_ton: float) -> str:
        if weight_in_ton < 0.1:
            display_weight = weight_in_ton / config.TASK_WEIGHT_TO_INTERNAL_SCALE
            rounded_weight = round(display_weight, 1)
            if abs(rounded_weight - round(rounded_weight)) < 1e-9:
                return f"{int(round(rounded_weight))}{config.TASK_WEIGHT_GENERATION_UNIT}"
            return f"{rounded_weight:.1f}{config.TASK_WEIGHT_GENERATION_UNIT}"
        return f"{weight_in_ton:.2f}吨"
