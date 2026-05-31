import heapq
import math
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import config
from task_generator import TaskGenerator

# 类型别名
NodeID = int
TaskID = int
VehicleID = int
Distance = float
Battery = float
Weight = float


# ===================== 1. 路网模块（封装接口） =====================
class RoadNetwork:
    """路网管理类：提供最短路径、节点管理等接口"""

    def __init__(self):
        self.adj_list: Dict[NodeID, Dict[NodeID, Distance]] = {}
        self.node_positions: Dict[NodeID, Tuple[float, float]] = {}
        self.node_types: Dict[NodeID, str] = {}
        self.node_region_names: Dict[NodeID, str] = {}
        self.node_region_kinds: Dict[NodeID, str] = {}
        self.edge_types: Dict[frozenset[int], str] = {}

    def add_node(
        self,
        node_id: NodeID,
        pos: Tuple[float, float],
        node_type: str = "normal",
        region_name: str = "",
        region_kind: str = "",
    ) -> None:
        self.adj_list[node_id] = {}
        self.node_positions[node_id] = pos
        self.node_types[node_id] = node_type
        self.node_region_names[node_id] = region_name
        self.node_region_kinds[node_id] = region_kind

    def add_edge(self, u: NodeID, v: NodeID, road_type: str = "local") -> None:
        dx = self.node_positions[u][0] - self.node_positions[v][0]
        dy = self.node_positions[u][1] - self.node_positions[v][1]
        dist = math.hypot(dx, dy)
        self.adj_list[u][v] = dist
        self.adj_list[v][u] = dist
        edge_key = frozenset({u, v})
        current_type = self.edge_types.get(edge_key)
        if current_type is None:
            self.edge_types[edge_key] = road_type
            return
        current_priority = config.ROAD_TYPE_PRIORITY.get(current_type, 0)
        incoming_priority = config.ROAD_TYPE_PRIORITY.get(road_type, 0)
        if incoming_priority >= current_priority:
            self.edge_types[edge_key] = road_type

    def get_neighbors(self, node_id: NodeID) -> List[NodeID]:
        return list(self.adj_list[node_id].keys())

    def get_node_type(self, node_id: NodeID) -> str:
        return self.node_types.get(node_id, "normal")

    def get_node_region_name(self, node_id: NodeID) -> str:
        return self.node_region_names.get(node_id, "")

    def get_node_region_kind(self, node_id: NodeID) -> str:
        return self.node_region_kinds.get(node_id, "")

    def get_node_degree(self, node_id: NodeID) -> int:
        return len(self.get_neighbors(node_id))

    def get_edge_type(self, u: NodeID, v: NodeID) -> str:
        return self.edge_types.get(frozenset({u, v}), "local")

    def shortest_path(self, start: NodeID, end: NodeID) -> Tuple[List[NodeID], Distance]:
        """
        Dijkstra 最短路径算法
        :return: (路径列表, 总距离)
        """
        if start not in self.adj_list or end not in self.adj_list:
            return [], float("inf")

        dist = {node_id: float("inf") for node_id in self.adj_list}
        prev = {node_id: None for node_id in self.adj_list}
        dist[start] = 0.0
        heap = [(0.0, start)]
        visited = set()

        while heap:
            current_dist, current = heapq.heappop(heap)
            if current in visited:
                continue
            if current == end:
                break
            visited.add(current)

            for neighbor, weight in self.adj_list[current].items():
                new_dist = current_dist + weight
                if new_dist < dist[neighbor]:
                    dist[neighbor] = new_dist
                    prev[neighbor] = current
                    heapq.heappush(heap, (new_dist, neighbor))

        if math.isinf(dist[end]):
            return [], float("inf")

        path: List[NodeID] = []
        cursor: Optional[NodeID] = end
        while cursor is not None:
            path.append(cursor)
            cursor = prev[cursor]
        path.reverse()
        return path, dist[end]

    def get_all_nodes_by_type(self, node_type: str) -> List[NodeID]:
        return [node_id for node_id, current_type in self.node_types.items() if current_type == node_type]


# ===================== 2. 任务模块（封装接口） =====================
@dataclass
class Task:
    """任务类：封装任务属性和状态"""

    task_id: TaskID
    target_node_id: NodeID
    weight: Weight
    create_tick: int
    deadline: int
    parent_id: Optional[TaskID] = None
    status: str = "待分配"
    arrive_tick: Optional[int] = None
    assigned_tick: Optional[int] = None

    @property
    def is_overdue(self) -> bool:
        return config.GLOBAL_TICK > self.deadline

    @property
    def is_split(self) -> bool:
        return self.parent_id is not None


@dataclass
class StepEvents:
    """记录单个 Tick 内发生的关键事件，供主线程和调度器读取"""

    tick: int
    generated_tasks: List[Task] = field(default_factory=list)
    completed_task_ids: List[TaskID] = field(default_factory=list)
    overdue_task_ids: List[TaskID] = field(default_factory=list)
    system_logs: List[str] = field(default_factory=list)
    score_breakdowns: Dict[TaskID, "TaskScoreBreakdown"] = field(default_factory=dict)


@dataclass
class DispatchTaskView:
    task_id: TaskID
    target_node_id: NodeID
    weight: Weight
    create_tick: int
    deadline: int


@dataclass
class DispatchVehicleView:
    vehicle_id: VehicleID
    current_node_id: NodeID
    battery: Battery
    max_load: Weight
    status: str


@dataclass
class DispatchSnapshot:
    tick: int
    pending_tasks: List[DispatchTaskView] = field(default_factory=list)
    idle_vehicles: List[DispatchVehicleView] = field(default_factory=list)

    @property
    def has_candidates(self) -> bool:
        return bool(self.pending_tasks) and bool(self.idle_vehicles)


@dataclass
class WorldSummary:
    tick: int
    total_score: float
    total_revenue: float
    total_penalty: float
    missed_task_penalty: float
    late_delivery_penalty: float
    battery_depletion_penalty: float
    total_tasks: int
    pending_tasks: int
    running_tasks: int
    completed_tasks: int
    overdue_tasks: int
    idle_vehicles: int
    moving_vehicles: int
    charging_vehicles: int
    queued_vehicles: int
    returning_vehicles: int
    charge_policy: str


@dataclass
class TaskScoreBreakdown:
    revenue: float
    penalty: float
    distance_factor: float = 0.0
    base_reward: float = 0.0
    earliness_reward: float = 0.0
    lateness_penalty: float = 0.0
    battery_penalty: float = 0.0
    missed_task_penalty: float = 0.0

    @property
    def net_score(self) -> float:
        return self.revenue - self.penalty


class TaskManager:
    """任务管理器：封装任务生成、拆分、状态管理接口"""

    def __init__(self, network: RoadNetwork):
        self.network = network
        self.tasks: Dict[TaskID, Task] = {}
        self.task_id_counter = config.TASK_ID_COUNTER
        self.generator = TaskGenerator(network)

    def split_task(self, parent_task: Task) -> List[Task]:
        max_load = config.SPLIT_THRESHOLD
        total_weight = parent_task.weight
        if total_weight <= max_load:
            return [parent_task]

        subtasks: List[Task] = []
        remaining_weight = total_weight
        num_vehicles = math.ceil(total_weight / max_load)

        for index in range(num_vehicles):
            if index == num_vehicles - 1:
                current_weight = remaining_weight
            else:
                current_weight = min(max_load, remaining_weight)
                remaining_weight -= current_weight

            subtasks.append(
                Task(
                    task_id=self._generate_task_id(),
                    target_node_id=parent_task.target_node_id,
                    weight=current_weight,
                    create_tick=parent_task.create_tick,
                    deadline=parent_task.deadline,
                    parent_id=parent_task.task_id,
                )
            )
        return subtasks

    def compute_safe_deadline(self, target_node: NodeID, current_tick: int) -> int:
        _, dist = self.network.shortest_path(0, target_node)
        if math.isinf(dist):
            return current_tick + config.SAFE_MARGIN
        ticks_needed = dist * config.DEADLINE_PER_PIXEL
        return current_tick + int(ticks_needed) + config.SAFE_MARGIN

    def create_task(
        self,
        target_node: NodeID,
        weight: Weight,
        current_tick: int,
        deadline: Optional[int] = None,
        task_id: Optional[TaskID] = None,
    ) -> List[Task]:
        safe_weight = max(config.MIN_TASK_WEIGHT, float(weight))
        safe_deadline = deadline if deadline is not None else self.compute_safe_deadline(target_node, current_tick)
        parent_task_id = self._take_task_id(task_id)

        parent_task = Task(
            task_id=parent_task_id,
            target_node_id=target_node,
            weight=safe_weight,
            create_tick=current_tick,
            deadline=safe_deadline,
        )

        subtasks = self.split_task(parent_task)
        for task in subtasks:
            self.tasks[task.task_id] = task
        return subtasks

    def generate_task(self, current_tick: int) -> List[Task]:
        occupied_nodes = {
            task.target_node_id
            for task in self.tasks.values()
            if task.status in {"待分配", "执行中"}
        }

        self.generator.sync_task_counter(self.task_id_counter)
        generated_tasks = self.generator.generate(current_tick, blocked_node_ids=occupied_nodes)

        created_tasks: List[Task] = []
        for generated_task in generated_tasks:
            created_tasks.extend(
                self.create_task(
                    target_node=generated_task.node_id,
                    weight=generated_task.internal_weight,
                    current_tick=current_tick,
                    task_id=generated_task.task_id,
                )
            )
        self.task_id_counter = max(self.task_id_counter, self.generator.task_id_counter)
        config.TASK_ID_COUNTER = self.task_id_counter
        return created_tasks

    def update_task_status(self, task_id: TaskID, status: str, arrive_tick: Optional[int] = None) -> None:
        task = self.tasks.get(task_id)
        if task is None:
            return
        task.status = status
        if arrive_tick is not None:
            task.arrive_tick = arrive_tick

    def get_available_tasks(self) -> List[Task]:
        return sorted(
            (task for task in self.tasks.values() if task.status == "待分配"),
            key=lambda task: (task.create_tick, task.task_id),
        )

    def add_existing_task(self, source_task: Task) -> Optional[Task]:
        """Insert a task generated by the primary world into a shadow world."""
        if source_task.task_id in self.tasks:
            return None

        task = Task(
            task_id=source_task.task_id,
            target_node_id=source_task.target_node_id,
            weight=source_task.weight,
            create_tick=source_task.create_tick,
            deadline=source_task.deadline,
            parent_id=source_task.parent_id,
            status=config.TASK_STATUS_PENDING,
        )
        self.tasks[task.task_id] = task
        self.task_id_counter = max(self.task_id_counter, task.task_id)
        config.TASK_ID_COUNTER = max(config.TASK_ID_COUNTER, self.task_id_counter)
        return task

    def _generate_task_id(self) -> TaskID:
        self.task_id_counter += 1
        config.TASK_ID_COUNTER = self.task_id_counter
        return self.task_id_counter

    def _take_task_id(self, task_id: Optional[TaskID]) -> TaskID:
        if task_id is None:
            return self._generate_task_id()

        if task_id <= self.task_id_counter:
            return self._generate_task_id()

        self.task_id_counter = task_id
        config.TASK_ID_COUNTER = self.task_id_counter
        return task_id


# ===================== 3. 车辆模块（封装所有公式接口） =====================
@dataclass
class Vehicle:
    """车辆类：封装行驶、电量、显示位置等状态"""

    vehicle_id: VehicleID
    current_node_id: NodeID = 0
    battery: Battery = config.MAX_BATTERY
    max_load: Weight = config.MAX_LOAD
    load: Weight = 0.0
    status: str = config.VehicleStatus.IDLE
    assigned_task: Optional[Task] = None
    path: List[NodeID] = field(default_factory=list)
    edge_progress: float = 0.0
    queue_ticks: int = 0
    is_visible: bool = True
    pending_charge_station: Optional[NodeID] = None
    total_distance: float = 0.0
    total_energy_consumed: float = 0.0
    charge_request_count: int = 0
    charge_wait_ticks_total: int = 0
    charge_service_ticks_total: int = 0
    idle_ticks: int = 0

    def calc_travel_time(self, distance: Distance) -> int:
        return math.ceil(distance / config.SPEED)

    def calc_battery_consume(self, distance: Distance, cargo_weight: Weight = 0.0) -> Battery:
        return distance * (config.C_BASE + cargo_weight * config.C_DRAG)

    def calc_charge_time(self, target_battery: Battery = config.MAX_BATTERY) -> int:
        need_charge = max(0.0, target_battery - self.battery)
        charge_ticks = math.ceil(need_charge / config.R_CHARGE)
        return self.queue_ticks + charge_ticks

    def calc_task_score_breakdown(self, task: Task, shortest_distance: Distance) -> TaskScoreBreakdown:
        distance_factor = max(
            config.MIN_DISTANCE_REWARD_FACTOR,
            1.0 / (1.0 + shortest_distance * config.GAMMA),
        )
        base_reward = task.weight * config.SCORE_BASE_REWARD_PER_TON * distance_factor
        if self.battery <= 0:
            return TaskScoreBreakdown(
                revenue=0.0,
                penalty=config.PENALTY_BATTERY_DEPLETION,
                distance_factor=distance_factor,
                base_reward=base_reward,
                battery_penalty=config.PENALTY_BATTERY_DEPLETION,
            )

        if task.arrive_tick is None:
            return TaskScoreBreakdown(
                revenue=base_reward,
                penalty=config.PENALTY_BATTERY_DEPLETION,
                distance_factor=distance_factor,
                base_reward=base_reward,
                battery_penalty=config.PENALTY_BATTERY_DEPLETION,
            )

        earliness_reward = max(0, task.deadline - task.arrive_tick) * config.ALPHA
        lateness_penalty = max(0, task.arrive_tick - task.deadline) * config.BETA
        return TaskScoreBreakdown(
            revenue=base_reward + earliness_reward,
            penalty=lateness_penalty,
            distance_factor=distance_factor,
            base_reward=base_reward,
            earliness_reward=earliness_reward,
            lateness_penalty=lateness_penalty,
        )

    def current_position(self, network: RoadNetwork) -> Tuple[float, float]:
        if len(self.path) < 2 or self.edge_progress <= 0:
            return network.node_positions[self.current_node_id]

        start_node = self.path[0]
        next_node = self.path[1]
        edge_length = network.adj_list[start_node][next_node]
        if edge_length <= 0:
            return network.node_positions[next_node]

        ratio = min(1.0, self.edge_progress / edge_length)
        x1, y1 = network.node_positions[start_node]
        x2, y2 = network.node_positions[next_node]
        return (x1 + (x2 - x1) * ratio, y1 + (y2 - y1) * ratio)

    def move_step(self, network: RoadNetwork) -> bool:
        if self.status not in {config.VehicleStatus.MOVING, config.VehicleStatus.RETURNING}:
            return False
        if len(self.path) < 2:
            if len(self.path) <= 1:
                self.path = []
            return False

        remaining_distance = config.SPEED
        moved = False

        while remaining_distance > 1e-9 and len(self.path) >= 2:
            start_node = self.path[0]
            next_node = self.path[1]
            edge_length = network.adj_list[start_node][next_node]
            edge_remaining = edge_length - self.edge_progress
            move_distance = min(remaining_distance, edge_remaining)

            energy_consumed = self.calc_battery_consume(move_distance, self.load)
            self.battery = max(0.0, self.battery - energy_consumed)
            self.total_distance += move_distance
            self.total_energy_consumed += energy_consumed
            self.edge_progress += move_distance
            remaining_distance -= move_distance
            moved = True

            if self.edge_progress >= edge_length - 1e-9:
                self.current_node_id = next_node
                self.path = self.path[1:]
                self.edge_progress = 0.0

        if len(self.path) <= 1:
            self.path = []
        return moved

    def is_battery_enough(self, network: RoadNetwork, target_node: NodeID, cargo_weight: Weight) -> bool:
        _, d1 = network.shortest_path(self.current_node_id, target_node)
        _, d2 = network.shortest_path(target_node, 0)
        if math.isinf(d1) or math.isinf(d2):
            return False
        total_dist = d1 + d2
        total_consume = self.calc_battery_consume(total_dist, cargo_weight) * 1.2
        return self.battery >= total_consume


# ===================== 4. 主世界（封装整体接口） =====================
class EVWorld:
    """主世界类：对外提供统一接口，并向调度器暴露异步所需状态切片"""

    def __init__(self, charge_policy: str = config.ChargePolicy.NEAREST):
        self.network = RoadNetwork()
        self.task_manager = TaskManager(self.network)
        self.vehicles: Dict[VehicleID, Vehicle] = {}
        self.charge_stations: Dict[NodeID, List[Vehicle]] = {}
        self.city_districts: List[dict[str, object]] = []
        self.node_districts: Dict[NodeID, str] = {}
        self.global_tick = config.GLOBAL_TICK
        self.charge_policy = charge_policy
        self.total_revenue = 0.0
        self.total_penalty = 0.0
        self.missed_task_penalty = 0.0
        self.late_delivery_penalty = 0.0
        self.battery_depletion_penalty = 0.0
        self.total_score = 0.0
        self.last_step_events = StepEvents(tick=self.global_tick)
        self.total_task_path_distance = 0.0
        self.assigned_task_count = 0
        self.completed_task_wait_ticks = 0
        self.completed_task_wait_count = 0
        self.completed_task_duration_ticks = 0
        self.completed_task_duration_count = 0
        self.total_charge_requests = 0
        self.completed_charge_sessions = 0
        self.total_charge_wait_ticks = 0
        self.total_charge_service_ticks = 0
        self.battery_failed_task_ids: set[TaskID] = set()
        self.vehicle_status_ticks: Dict[str, int] = {
            config.VehicleStatus.IDLE: 0,
            config.VehicleStatus.MOVING: 0,
            config.VehicleStatus.CHARGING: 0,
            config.VehicleStatus.QUEUING: 0,
            config.VehicleStatus.RETURNING: 0,
        }

    def create_world(self, scale: str = "medium") -> None:
        scale_config = {
            "small": {"n": 14, "cs": 4, "v": 6},
            "medium": {"n": 28, "cs": 6, "v": 12},
            "large": {"n": 42, "cs": 8, "v": 20},
        }[scale]

        self.network = RoadNetwork()
        self.task_manager = TaskManager(self.network)
        self.vehicles = {}
        self.charge_stations = {}
        self.city_districts = self._build_city_districts(scale)
        self.node_districts = {}

        warehouse_position = (config.CANVAS_WIDTH * 0.52, config.CANVAS_HEIGHT * 0.56)
        self.network.add_node(0, warehouse_position, "warehouse")

        generated_nodes = self._generate_city_node_layout(scale_config["n"])
        for node_id, position, district_name, district_kind in generated_nodes:
            self.network.add_node(
                node_id,
                position,
                "normal",
                region_name=district_name,
                region_kind=district_kind,
            )
            self.node_districts[node_id] = district_name

        charge_start = scale_config["n"] + 1
        for offset, node_id in enumerate(range(charge_start, charge_start + scale_config["cs"])):
            self.network.add_node(node_id, self._generate_charge_station_position(offset), "charge")
            self.charge_stations[node_id] = []

        self._build_edges()
        self._ensure_connected_graph()
        self._init_vehicles_with_safe_battery(scale_config["v"])

    def step(self, external_tasks: Optional[List[Task]] = None, generate_tasks: bool = True) -> bool:
        self.global_tick += 1
        config.GLOBAL_TICK = self.global_tick
        events = StepEvents(tick=self.global_tick)

        self._process_charging(events)

        for task in self.task_manager.get_available_tasks():
            if task.is_overdue:
                self.task_manager.update_task_status(task.task_id, "超时")
                events.overdue_task_ids.append(task.task_id)
                breakdown = self._build_missed_task_penalty(task)
                self._apply_score_breakdown(breakdown)
                events.score_breakdowns[task.task_id] = breakdown

        if external_tasks:
            for source_task in external_tasks:
                injected_task = self.task_manager.add_existing_task(source_task)
                if injected_task is not None:
                    events.generated_tasks.append(injected_task)
        elif generate_tasks:
            events.generated_tasks.extend(self.task_manager.generate_task(self.global_tick))

        self._move_all_vehicles()
        events.completed_task_ids.extend(self._check_task_completion(events))
        self._handle_vehicle_arrivals(events)
        self._battery_check_and_charge(events)
        self._accumulate_vehicle_status_ticks()

        self.last_step_events = events
        return self.global_tick < config.MAX_TICK

    def get_last_step_events(self) -> StepEvents:
        return self.last_step_events

    def get_vehicle(self, vehicle_id: VehicleID) -> Optional[Vehicle]:
        return self.vehicles.get(vehicle_id)

    def get_vehicle_position(self, vehicle_id: VehicleID) -> Tuple[float, float]:
        vehicle = self.get_vehicle(vehicle_id)
        if vehicle is None:
            raise KeyError(f"vehicle_id={vehicle_id} 不存在")
        return vehicle.current_position(self.network)

    def assign_task_to_vehicle(self, vehicle_id: VehicleID, task_id: TaskID) -> bool:
        vehicle = self.get_vehicle(vehicle_id)
        task = self.task_manager.tasks.get(task_id)

        if vehicle is None or task is None:
            return False
        if (
            vehicle.status not in {config.VehicleStatus.IDLE, config.VehicleStatus.MOVING}
            or vehicle.assigned_task is not None
            or vehicle.pending_charge_station is not None
        ):
            return False
        if task.status != "待分配" or task.weight > vehicle.max_load:
            return False
        if not vehicle.is_battery_enough(self.network, task.target_node_id, task.weight):
            self.battery_failed_task_ids.add(task.task_id)
            return False

        path, dist = self.network.shortest_path(vehicle.current_node_id, task.target_node_id)
        if math.isinf(dist):
            return False

        vehicle.path = [] if vehicle.current_node_id == task.target_node_id else path
        vehicle.edge_progress = 0.0
        vehicle.assigned_task = task
        vehicle.load = task.weight
        vehicle.pending_charge_station = None
        vehicle.idle_ticks = 0
        vehicle.status = config.VehicleStatus.MOVING
        task.assigned_tick = self.global_tick
        self.total_task_path_distance += dist
        self.assigned_task_count += 1
        self.task_manager.update_task_status(task_id, "执行中")
        return True

    def inject_task(self, target_node_id: NodeID, weight: Weight, deadline: Optional[int] = None) -> List[Task]:
        return self.task_manager.create_task(
            target_node=target_node_id,
            weight=weight,
            current_tick=self.global_tick,
            deadline=deadline,
        )

    def get_dispatch_snapshot(self) -> DispatchSnapshot:
        pending_tasks = [
            DispatchTaskView(
                task_id=task.task_id,
                target_node_id=task.target_node_id,
                weight=task.weight,
                create_tick=task.create_tick,
                deadline=task.deadline,
            )
            for task in self.task_manager.get_available_tasks()
        ]
        idle_vehicles = []
        for vehicle in sorted(self.vehicles.values(), key=lambda item: item.vehicle_id):
            is_dispatchable_idle = vehicle.status == config.VehicleStatus.IDLE
            is_prepositioning = (
                vehicle.status == config.VehicleStatus.MOVING
                and vehicle.assigned_task is None
                and vehicle.pending_charge_station is None
            )
            if not (is_dispatchable_idle or is_prepositioning):
                continue
            idle_vehicles.append(
                DispatchVehicleView(
                    vehicle_id=vehicle.vehicle_id,
                    current_node_id=vehicle.current_node_id,
                    battery=vehicle.battery,
                    max_load=vehicle.max_load,
                    status=vehicle.status,
                )
            )
        return DispatchSnapshot(tick=self.global_tick, pending_tasks=pending_tasks, idle_vehicles=idle_vehicles)

    def get_task(self, task_id: TaskID) -> Optional[Task]:
        return self.task_manager.tasks.get(task_id)

    def get_all_tasks(self) -> List[Task]:
        return list(self.task_manager.tasks.values())

    def get_all_vehicles(self) -> List[Vehicle]:
        return list(self.vehicles.values())

    def get_task_status_counts(self) -> Dict[str, int]:
        counts = {
            "待分配": 0,
            "执行中": 0,
            "已完成": 0,
            "超时": 0,
        }
        for task in self.task_manager.tasks.values():
            counts[task.status] = counts.get(task.status, 0) + 1
        return counts

    def get_vehicle_status_counts(self) -> Dict[str, int]:
        counts = {
            config.VehicleStatus.IDLE: 0,
            config.VehicleStatus.MOVING: 0,
            config.VehicleStatus.CHARGING: 0,
            config.VehicleStatus.QUEUING: 0,
            config.VehicleStatus.RETURNING: 0,
        }
        for vehicle in self.vehicles.values():
            counts[vehicle.status] = counts.get(vehicle.status, 0) + 1
        return counts

    def get_world_summary(self) -> WorldSummary:
        task_counts = self.get_task_status_counts()
        vehicle_counts = self.get_vehicle_status_counts()
        return WorldSummary(
            tick=self.global_tick,
            total_score=self.total_score,
            total_revenue=self.total_revenue,
            total_penalty=self.total_penalty,
            missed_task_penalty=self.missed_task_penalty,
            late_delivery_penalty=self.late_delivery_penalty,
            battery_depletion_penalty=self.battery_depletion_penalty,
            total_tasks=len(self.task_manager.tasks),
            pending_tasks=task_counts.get("待分配", 0),
            running_tasks=task_counts.get("执行中", 0),
            completed_tasks=task_counts.get("已完成", 0),
            overdue_tasks=task_counts.get("超时", 0),
            idle_vehicles=vehicle_counts.get(config.VehicleStatus.IDLE, 0),
            moving_vehicles=vehicle_counts.get(config.VehicleStatus.MOVING, 0),
            charging_vehicles=vehicle_counts.get(config.VehicleStatus.CHARGING, 0),
            queued_vehicles=vehicle_counts.get(config.VehicleStatus.QUEUING, 0),
            returning_vehicles=vehicle_counts.get(config.VehicleStatus.RETURNING, 0),
            charge_policy=self.charge_policy,
        )

    def get_performance_metrics(self) -> Dict[str, float]:
        vehicle_count = max(1, len(self.vehicles))
        elapsed_vehicle_ticks = max(1, self.global_tick * vehicle_count)
        active_ticks = (
            self.vehicle_status_ticks.get(config.VehicleStatus.MOVING, 0)
            + self.vehicle_status_ticks.get(config.VehicleStatus.CHARGING, 0)
            + self.vehicle_status_ticks.get(config.VehicleStatus.QUEUING, 0)
            + self.vehicle_status_ticks.get(config.VehicleStatus.RETURNING, 0)
        )
        idle_ticks = self.vehicle_status_ticks.get(config.VehicleStatus.IDLE, 0)
        total_distance = sum(vehicle.total_distance for vehicle in self.vehicles.values())
        total_energy = sum(vehicle.total_energy_consumed for vehicle in self.vehicles.values())
        return {
            "avg_path_length": self.total_task_path_distance / max(1, self.assigned_task_count),
            "avg_wait_time": self.completed_task_wait_ticks / max(1, self.completed_task_wait_count),
            "avg_completion_time": self.completed_task_duration_ticks / max(1, self.completed_task_duration_count),
            "avg_charge_count": self.total_charge_requests / vehicle_count,
            "total_energy_consumption": total_energy,
            "total_vehicle_distance": total_distance,
            "vehicle_utilization": active_ticks / elapsed_vehicle_ticks,
            "vehicle_idle_time": idle_ticks / vehicle_count,
            "avg_charge_wait_time": self.total_charge_wait_ticks / max(1, self.total_charge_requests),
            "avg_charge_service_time": self.total_charge_service_ticks / max(1, self.completed_charge_sessions),
            "battery_failed_tasks": float(len(self.battery_failed_task_ids)),
        }

    def get_temporal_profile(self) -> dict[str, object]:
        return config.get_temporal_profile(self.global_tick)

    def export_replay_frame(self, events: Optional[List[str]] = None) -> dict[str, object]:
        summary = self.get_world_summary()
        temporal_profile = self.get_temporal_profile()

        nodes: List[dict[str, object]] = []
        active_tasks_by_node: Dict[NodeID, List[Task]] = {}
        for task in self.task_manager.tasks.values():
            active_tasks_by_node.setdefault(task.target_node_id, []).append(task)

        for node_id in sorted(self.network.node_positions):
            x, y = self.network.node_positions[node_id]
            node_type = self.network.get_node_type(node_id)
            node_tasks = active_tasks_by_node.get(node_id, [])
            nodes.append(
                {
                    "node_id": node_id,
                    "node_type": node_type,
                    "region_name": self.network.get_node_region_name(node_id),
                    "region_kind": self.network.get_node_region_kind(node_id),
                    "x": round(x, 2),
                    "y": round(y, 2),
                    "active_task_count": len([task for task in node_tasks if task.status in {"待分配", "执行中", "超时"}]),
                    "charge_queue": len(self.charge_stations.get(node_id, [])) if node_type == "charge" else 0,
                }
            )

        edges: List[dict[str, object]] = []
        for node_u in sorted(self.network.adj_list):
            for node_v, distance in sorted(self.network.adj_list[node_u].items()):
                if node_u < node_v:
                    edges.append(
                        {
                            "u": node_u,
                            "v": node_v,
                            "distance": round(distance, 2),
                            "road_type": self.network.get_edge_type(node_u, node_v),
                        }
                    )

        vehicles = []
        for vehicle in sorted(self.vehicles.values(), key=lambda item: item.vehicle_id):
            x, y = vehicle.current_position(self.network)
            next_node_id = vehicle.path[1] if len(vehicle.path) >= 2 else None
            edge_length = 0.0
            edge_progress_ratio = 0.0
            if next_node_id is not None:
                edge_length = self.network.adj_list.get(vehicle.current_node_id, {}).get(next_node_id, 0.0)
                if edge_length > 0:
                    edge_progress_ratio = min(1.0, max(0.0, vehicle.edge_progress / edge_length))
            vehicles.append(
                {
                    "vehicle_id": vehicle.vehicle_id,
                    "x": round(x, 2),
                    "y": round(y, 2),
                    "current_node_id": vehicle.current_node_id,
                    "next_node_id": next_node_id,
                    "edge_progress": round(vehicle.edge_progress, 2),
                    "edge_progress_ratio": round(edge_progress_ratio, 4),
                    "edge_length": round(edge_length, 2),
                    "route": list(vehicle.path[:8]),
                    "status": vehicle.status,
                    "battery": round(vehicle.battery, 2),
                    "battery_ratio": round(vehicle.battery / config.MAX_BATTERY, 4),
                    "task_id": vehicle.assigned_task.task_id if vehicle.assigned_task else None,
                    "pending_charge_station": vehicle.pending_charge_station,
                }
            )

        tasks = []
        for task in sorted(self.task_manager.tasks.values(), key=lambda item: item.task_id):
            tasks.append(
                {
                    "task_id": task.task_id,
                    "target_node_id": task.target_node_id,
                    "status": task.status,
                    "weight": round(task.weight, 4),
                    "create_tick": task.create_tick,
                    "deadline": task.deadline,
                    "arrive_tick": task.arrive_tick,
                    "parent_id": task.parent_id,
                }
            )

        return {
            "tick": self.global_tick,
            "time_context": temporal_profile,
            "summary": summary.__dict__.copy(),
            "districts": [
                {
                    "name": district["name"],
                    "center_x": round(float(district["center"][0]), 2),
                    "center_y": round(float(district["center"][1]), 2),
                    "radius_x": round(float(district["radius_x"]), 2),
                    "radius_y": round(float(district["radius_y"]), 2),
                    "color": district["color"],
                }
                for district in self.city_districts
            ],
            "nodes": nodes,
            "edges": edges,
            "vehicles": vehicles,
            "tasks": tasks,
            "events": list(events or self.last_step_events.system_logs),
        }

    def has_unfinished_work(self) -> bool:
        summary = self.get_world_summary()
        active_vehicles = (
            summary.moving_vehicles
            + summary.charging_vehicles
            + summary.queued_vehicles
            + summary.returning_vehicles
        )
        active_tasks = summary.pending_tasks + summary.running_tasks
        return active_vehicles > 0 or active_tasks > 0

    def _generate_valid_position(self, min_dist: float) -> Tuple[float, float]:
        for _ in range(config.MAX_GENERATE_ATTEMPTS):
            x = random.uniform(50, config.CANVAS_WIDTH - 50)
            y = random.uniform(50, config.CANVAS_HEIGHT - 50)
            if all(
                math.hypot(x - px, y - py) >= min_dist
                for px, py in self.network.node_positions.values()
            ):
                return (x, y)
        return (config.CANVAS_WIDTH / 2, config.CANVAS_HEIGHT / 2)

    def _build_city_districts(self, scale: str) -> List[dict[str, object]]:
        district_specs = {
            "small": [
                ("西部社区", "community", 0.18, 0.38, 92, 78, 1.00, "#f2eadc"),
                ("北部商务", "business", 0.50, 0.18, 102, 72, 1.10, "#e9efe0"),
                ("东部商圈", "retail", 0.82, 0.38, 92, 78, 1.05, "#e6eef4"),
                ("南部工业", "industrial", 0.50, 0.82, 108, 76, 1.10, "#f4e5dd"),
                ("中央枢纽", "hub", 0.52, 0.54, 82, 64, 1.20, "#e8ece8"),
            ],
            "medium": [
                ("西部社区", "community", 0.18, 0.34, 96, 84, 1.00, "#f2eadc"),
                ("北部商务", "business", 0.50, 0.16, 112, 76, 1.12, "#e9efe0"),
                ("东部商圈", "retail", 0.82, 0.34, 96, 84, 1.08, "#e6eef4"),
                ("南部工业", "industrial", 0.48, 0.84, 112, 78, 1.14, "#f4e5dd"),
                ("西南社区", "community", 0.24, 0.74, 86, 72, 0.92, "#f2ece8"),
                ("东南零售", "retail", 0.78, 0.74, 86, 72, 0.98, "#edf3e6"),
                ("中央枢纽", "hub", 0.52, 0.54, 82, 68, 1.18, "#e8ece8"),
            ],
            "large": [
                ("西部社区", "community", 0.16, 0.34, 98, 86, 1.00, "#f2eadc"),
                ("北部商务", "business", 0.50, 0.14, 116, 80, 1.12, "#e9efe0"),
                ("东北园区", "industrial", 0.80, 0.18, 92, 74, 0.96, "#e6eef4"),
                ("东部商圈", "retail", 0.86, 0.38, 98, 86, 1.08, "#edf3e6"),
                ("南部工业", "industrial", 0.48, 0.86, 118, 82, 1.16, "#f4e5dd"),
                ("西南社区", "community", 0.22, 0.76, 88, 74, 0.92, "#f2ece8"),
                ("东南零售", "retail", 0.78, 0.76, 88, 74, 1.00, "#eef0dd"),
                ("中央枢纽", "hub", 0.52, 0.54, 84, 68, 1.18, "#e8ece8"),
            ],
        }[scale]

        districts: List[dict[str, object]] = []
        for name, kind, x_ratio, y_ratio, radius_x, radius_y, weight, color in district_specs:
            districts.append(
                {
                    "name": name,
                    "kind": kind,
                    "center": (x_ratio * config.CANVAS_WIDTH, y_ratio * config.CANVAS_HEIGHT),
                    "radius_x": radius_x,
                    "radius_y": radius_y,
                    "weight": weight,
                    "color": color,
                }
            )
        return districts

    def _generate_city_node_layout(self, node_count: int) -> List[Tuple[NodeID, Tuple[float, float], str, str]]:
        if not self.city_districts:
            return [
                (node_id, self._generate_valid_position(config.MIN_NODE_DISTANCE), "默认片区", "community")
                for node_id in range(1, node_count + 1)
            ]

        weights = [float(district["weight"]) for district in self.city_districts]
        total_weight = sum(weights)
        allocations = [max(1, int(node_count * weight / total_weight)) for weight in weights]

        while sum(allocations) < node_count:
            best_index = max(range(len(allocations)), key=lambda idx: weights[idx] / max(1, allocations[idx]))
            allocations[best_index] += 1
        while sum(allocations) > node_count:
            best_index = max(range(len(allocations)), key=lambda idx: allocations[idx])
            if allocations[best_index] > 1:
                allocations[best_index] -= 1
            else:
                break

        generated: List[Tuple[NodeID, Tuple[float, float], str, str]] = []
        temporary_positions = [self.network.node_positions[0]]
        next_node_id = 1

        for district, allocation in zip(self.city_districts, allocations):
            center_x, center_y = district["center"]
            radius_x = float(district["radius_x"])
            radius_y = float(district["radius_y"])
            district_name = str(district["name"])
            district_kind = str(district["kind"])

            for _ in range(allocation):
                position = self._generate_district_position(
                    center_x=center_x,
                    center_y=center_y,
                    radius_x=radius_x,
                    radius_y=radius_y,
                    existing_positions=temporary_positions,
                    min_dist=config.MIN_NODE_DISTANCE,
                )
                generated.append((next_node_id, position, district_name, district_kind))
                temporary_positions.append(position)
                next_node_id += 1

        return generated

    def _generate_district_position(
        self,
        center_x: float,
        center_y: float,
        radius_x: float,
        radius_y: float,
        existing_positions: List[Tuple[float, float]],
        min_dist: float,
    ) -> Tuple[float, float]:
        for _ in range(config.MAX_GENERATE_ATTEMPTS):
            angle = random.uniform(0.0, math.tau)
            radial_factor = math.sqrt(random.uniform(0.15, 1.0))
            x = center_x + math.cos(angle) * radius_x * radial_factor
            y = center_y + math.sin(angle) * radius_y * radial_factor
            x = min(config.CANVAS_WIDTH - 48, max(48, x))
            y = min(config.CANVAS_HEIGHT - 48, max(48, y))

            if all(math.hypot(x - px, y - py) >= min_dist for px, py in existing_positions):
                return (x, y)

        return self._generate_valid_position(min_dist)

    def _generate_charge_station_position(self, region_index: int) -> Tuple[float, float]:
        warehouse_x, warehouse_y = self.network.node_positions[0]
        anchor_x_ratio, anchor_y_ratio = config.CHARGE_STATION_REGIONS[region_index % len(config.CHARGE_STATION_REGIONS)]
        anchor_x = anchor_x_ratio * config.CANVAS_WIDTH
        anchor_y = anchor_y_ratio * config.CANVAS_HEIGHT

        for _ in range(config.MAX_GENERATE_ATTEMPTS):
            x = min(
                config.CANVAS_WIDTH - 50,
                max(50, anchor_x + random.uniform(-config.CHARGE_STATION_JITTER, config.CHARGE_STATION_JITTER)),
            )
            y = min(
                config.CANVAS_HEIGHT - 50,
                max(50, anchor_y + random.uniform(-config.CHARGE_STATION_JITTER, config.CHARGE_STATION_JITTER)),
            )

            if math.hypot(x - warehouse_x, y - warehouse_y) < config.CHARGE_STATION_MIN_WAREHOUSE_DISTANCE:
                continue

            if any(
                math.hypot(x - px, y - py) < config.CHARGE_STATION_NODE_CLEARANCE
                for px, py in self.network.node_positions.values()
            ):
                continue

            return (x, y)

        return self._generate_valid_position(config.MIN_CS_DISTANCE)

    def _build_edges(self) -> None:
        normal_nodes = self.network.get_all_nodes_by_type("normal")
        charge_nodes = self.network.get_all_nodes_by_type("charge")

        for node_id in normal_nodes:
            for neighbor_id in self._nearest_nodes(node_id, [other for other in normal_nodes if other != node_id], config.LOCAL_NEIGHBOR_COUNT):
                self.network.add_edge(node_id, neighbor_id, road_type="local")

        district_gateways: List[NodeID] = []
        for district in self.city_districts:
            district_name = str(district["name"])
            district_nodes = [node_id for node_id, name in self.node_districts.items() if name == district_name]
            if not district_nodes:
                continue

            center_x, center_y = district["center"]
            gateway = min(
                district_nodes,
                key=lambda node_id: math.hypot(
                    self.network.node_positions[node_id][0] - center_x,
                    self.network.node_positions[node_id][1] - center_y,
                ),
            )
            district_gateways.append(gateway)

            for node_id in district_nodes:
                intra_neighbors = self._nearest_nodes(
                    node_id,
                    [other for other in district_nodes if other != node_id],
                    config.GATEWAY_NEIGHBOR_COUNT,
                )
                for neighbor_id in intra_neighbors:
                    self.network.add_edge(node_id, neighbor_id, road_type="collector")

        if district_gateways:
            warehouse_x, warehouse_y = self.network.node_positions[0]
            district_gateways.sort(
                key=lambda node_id: math.atan2(
                    self.network.node_positions[node_id][1] - warehouse_y,
                    self.network.node_positions[node_id][0] - warehouse_x,
                )
            )
            for index, node_id in enumerate(district_gateways):
                next_node = district_gateways[(index + 1) % len(district_gateways)]
                self.network.add_edge(node_id, next_node, road_type="arterial")

                for cross_node in self._nearest_nodes(
                    node_id,
                    [candidate for candidate in district_gateways if candidate != node_id],
                    config.DISTRICT_CROSS_LINK_COUNT,
                ):
                    self.network.add_edge(node_id, cross_node, road_type="arterial")

        for node_id in self._nearest_nodes(0, normal_nodes, config.WAREHOUSE_NEIGHBOR_COUNT):
            self.network.add_edge(0, node_id, road_type="arterial")
        for charge_node in self._nearest_nodes(0, charge_nodes, min(2, len(charge_nodes))):
            self.network.add_edge(0, charge_node, road_type="arterial")

        for charge_node in charge_nodes:
            charge_neighbors = self._nearest_nodes(charge_node, normal_nodes, config.CHARGE_NEIGHBOR_COUNT)
            for neighbor_id in charge_neighbors:
                self.network.add_edge(charge_node, neighbor_id, road_type="charging")

            nearby_charge_nodes = self._nearest_nodes(
                charge_node,
                [other for other in charge_nodes if other != charge_node],
                1,
            )
            for other_charge in nearby_charge_nodes:
                self.network.add_edge(charge_node, other_charge, road_type="charging")

        nodes = list(self.network.node_positions.keys())
        for i, node_u in enumerate(nodes):
            for node_v in nodes[i + 1:]:
                if node_v in self.network.adj_list.get(node_u, {}):
                    continue
                if self._node_distance(node_u, node_v) <= config.CONNECTION_MAX_DIST * 0.65:
                    self.network.add_edge(node_u, node_v, road_type="collector")

    def _nearest_nodes(self, source_node: NodeID, candidates: List[NodeID], count: int) -> List[NodeID]:
        ranked = sorted(candidates, key=lambda node_id: self._node_distance(source_node, node_id))
        return ranked[: max(0, count)]

    def _node_distance(self, node_u: NodeID, node_v: NodeID) -> float:
        x1, y1 = self.network.node_positions[node_u]
        x2, y2 = self.network.node_positions[node_v]
        return math.hypot(x1 - x2, y1 - y2)

    def _ensure_connected_graph(self) -> None:
        warehouse_component = self._get_component(0)
        remaining_nodes = set(self.network.node_positions.keys()) - warehouse_component

        while remaining_nodes:
            closest_pair: Optional[Tuple[float, NodeID, NodeID]] = None
            for connected_node in warehouse_component:
                x1, y1 = self.network.node_positions[connected_node]
                for disconnected_node in remaining_nodes:
                    x2, y2 = self.network.node_positions[disconnected_node]
                    dist = math.hypot(x1 - x2, y1 - y2)
                    if closest_pair is None or dist < closest_pair[0]:
                        closest_pair = (dist, connected_node, disconnected_node)

            if closest_pair is None:
                break

            _, node_u, node_v = closest_pair
            self.network.add_edge(node_u, node_v, road_type="collector")
            warehouse_component = self._get_component(0)
            remaining_nodes = set(self.network.node_positions.keys()) - warehouse_component

    def _get_component(self, start_node: NodeID) -> set[NodeID]:
        visited: set[NodeID] = set()
        stack = [start_node]
        while stack:
            current = stack.pop()
            if current in visited:
                continue
            visited.add(current)
            stack.extend(neighbor for neighbor in self.network.get_neighbors(current) if neighbor not in visited)
        return visited

    def _init_vehicles_with_safe_battery(self, vehicle_num: int) -> None:
        max_consume = 0.0
        normal_nodes = self.network.get_all_nodes_by_type("normal")
        charge_nodes = self.network.get_all_nodes_by_type("charge")

        for node_id in normal_nodes:
            _, d1 = self.network.shortest_path(0, node_id)
            if math.isinf(d1):
                continue

            if charge_nodes:
                d2 = min(
                    self.network.shortest_path(node_id, charge_node)[1]
                    for charge_node in charge_nodes
                )
                if math.isinf(d2):
                    d2 = 0.0
            else:
                d2 = d1

            total_dist = d1 + d2
            consume = Vehicle(vehicle_id=0).calc_battery_consume(total_dist, config.MAX_LOAD)
            max_consume = max(max_consume, consume)

        required_battery = min(config.MAX_BATTERY, max_consume * 1.05)
        init_battery = max(config.MAX_BATTERY * config.INITIAL_BATTERY_RATIO, required_battery)
        init_battery = min(config.MAX_BATTERY, init_battery)
        for vehicle_id in range(1, vehicle_num + 1):
            self.vehicles[vehicle_id] = Vehicle(vehicle_id=vehicle_id, battery=init_battery)

    def _process_charging(self, events: StepEvents) -> None:
        charge_target = config.MAX_BATTERY * config.CHARGE_RELEASE_RATIO
        for charge_node, queue in self.charge_stations.items():
            active_queue: List[Vehicle] = []
            for index, vehicle in enumerate(queue):
                if vehicle.current_node_id != charge_node:
                    continue

                if vehicle.battery >= charge_target - 1e-9:
                    vehicle.battery = charge_target
                    vehicle.status = config.VehicleStatus.IDLE
                    vehicle.pending_charge_station = None
                    vehicle.queue_ticks = 0
                    self.completed_charge_sessions += 1
                    events.system_logs.append(
                        f"[Tick {self.global_tick}] {vehicle.vehicle_id}号车在补能站{charge_node}完成补能，电量恢复至 {vehicle.battery / config.MAX_BATTERY:.0%}。"
                    )
                    continue

                if index < config.MAX_SLOTS:
                    if vehicle.status != config.VehicleStatus.CHARGING:
                        events.system_logs.append(
                            f"[Tick {self.global_tick}] {vehicle.vehicle_id}号车开始接入补能站{charge_node}。"
                        )
                    vehicle.battery = min(charge_target, vehicle.battery + config.R_CHARGE)
                    vehicle.status = config.VehicleStatus.CHARGING
                    vehicle.queue_ticks = 0
                    vehicle.charge_service_ticks_total += 1
                    self.total_charge_service_ticks += 1
                else:
                    if vehicle.status != config.VehicleStatus.QUEUING:
                        events.system_logs.append(
                            f"[Tick {self.global_tick}] {vehicle.vehicle_id}号车到达补能站{charge_node}，当前进入排队。"
                        )
                    vehicle.status = config.VehicleStatus.QUEUING
                    vehicle.queue_ticks += 1
                    vehicle.charge_wait_ticks_total += 1
                    self.total_charge_wait_ticks += 1

                active_queue.append(vehicle)
            self.charge_stations[charge_node] = active_queue

    def _move_all_vehicles(self) -> None:
        for vehicle in self.vehicles.values():
            vehicle.move_step(self.network)

    def _check_task_completion(self, events: StepEvents) -> List[TaskID]:
        completed_task_ids: List[TaskID] = []
        for vehicle in self.vehicles.values():
            if vehicle.assigned_task is None or vehicle.path:
                continue
            if vehicle.current_node_id != vehicle.assigned_task.target_node_id:
                continue

            task = vehicle.assigned_task
            self.task_manager.update_task_status(task.task_id, "已完成", self.global_tick)
            if task.assigned_tick is not None:
                self.completed_task_wait_ticks += max(0, task.assigned_tick - task.create_tick)
                self.completed_task_wait_count += 1
            if task.arrive_tick is not None:
                self.completed_task_duration_ticks += max(0, task.arrive_tick - task.create_tick)
                self.completed_task_duration_count += 1

            _, shortest_dist = self.network.shortest_path(0, task.target_node_id)
            breakdown = vehicle.calc_task_score_breakdown(task, shortest_dist if not math.isinf(shortest_dist) else 0.0)
            self._apply_score_breakdown(breakdown)
            events.score_breakdowns[task.task_id] = breakdown

            vehicle.load = 0.0
            vehicle.assigned_task = None
            vehicle.status = config.VehicleStatus.IDLE
            vehicle.edge_progress = 0.0
            completed_task_ids.append(task.task_id)
        return completed_task_ids

    def _handle_vehicle_arrivals(self, events: StepEvents) -> None:
        for vehicle in self.vehicles.values():
            if vehicle.status == config.VehicleStatus.RETURNING and not vehicle.path and vehicle.current_node_id == 0:
                vehicle.status = config.VehicleStatus.IDLE
                vehicle.edge_progress = 0.0

            if vehicle.status == config.VehicleStatus.MOVING and vehicle.assigned_task is None and not vehicle.path:
                vehicle.status = config.VehicleStatus.IDLE
                vehicle.edge_progress = 0.0

            if (
                vehicle.pending_charge_station is not None
                and not vehicle.path
                and vehicle.current_node_id == vehicle.pending_charge_station
            ):
                queue = self.charge_stations.setdefault(vehicle.pending_charge_station, [])
                if vehicle not in queue:
                    queue.append(vehicle)
                    events.system_logs.append(
                        f"[Tick {self.global_tick}] {vehicle.vehicle_id}号车已到达补能站{vehicle.pending_charge_station}，等待接入补能桩。"
                    )
                if vehicle.status not in {config.VehicleStatus.CHARGING, config.VehicleStatus.QUEUING}:
                    vehicle.status = config.VehicleStatus.QUEUING

    def _battery_check_and_charge(self, events: StepEvents) -> None:
        available_tasks = self.task_manager.get_available_tasks()

        for vehicle in self.vehicles.values():
            if vehicle.status != config.VehicleStatus.IDLE or vehicle.assigned_task is not None:
                vehicle.idle_ticks = 0
                continue

            vehicle.idle_ticks += 1

            battery_ratio = vehicle.battery / config.MAX_BATTERY
            if battery_ratio <= config.CHARGE_TRIGGER_RATIO:
                self._send_vehicle_to_charge(vehicle, events, reason="低电量主动补能", available_tasks=available_tasks)
                continue

            feasible_tasks = [
                task
                for task in available_tasks
                if task.weight <= vehicle.max_load
                and vehicle.is_battery_enough(self.network, task.target_node_id, task.weight)
            ]

            if feasible_tasks:
                if vehicle.idle_ticks >= config.IDLE_RELOCATION_TICKS:
                    self._relocate_idle_vehicle(vehicle, events, feasible_tasks)
                continue

            if available_tasks and not feasible_tasks:
                self._send_vehicle_to_charge(vehicle, events, reason="当前电量不足以执行候选任务", available_tasks=available_tasks)
                continue

            if vehicle.idle_ticks >= config.IDLE_RELOCATION_TICKS:
                if self._relocate_idle_vehicle(vehicle, events, available_tasks):
                    continue

            if vehicle.current_node_id != 0:
                self._route_vehicle_home(vehicle)

    def _route_vehicle_home(self, vehicle: Vehicle) -> bool:
        path, dist = self.network.shortest_path(vehicle.current_node_id, 0)
        if math.isinf(dist):
            return False
        vehicle.path = path
        vehicle.edge_progress = 0.0
        vehicle.idle_ticks = 0
        vehicle.status = config.VehicleStatus.RETURNING
        return True

    def _relocate_idle_vehicle(self, vehicle: Vehicle, events: StepEvents, available_tasks: List[Task]) -> bool:
        if available_tasks:
            target_node = min(
                available_tasks,
                key=lambda task: (
                    self.network.shortest_path(vehicle.current_node_id, task.target_node_id)[1],
                    task.deadline,
                    task.task_id,
                ),
            ).target_node_id
            path, dist = self.network.shortest_path(vehicle.current_node_id, target_node)
            if not math.isinf(dist) and vehicle.current_node_id != target_node:
                vehicle.path = path
                vehicle.edge_progress = 0.0
                vehicle.idle_ticks = 0
                vehicle.status = config.VehicleStatus.MOVING
                events.system_logs.append(
                    f"[Tick {self.global_tick}] {vehicle.vehicle_id}号车空闲等待过久，向任务热点节点{target_node}预定位。"
                )
                return True

        if vehicle.current_node_id != 0 and self._route_vehicle_home(vehicle):
            events.system_logs.append(
                f"[Tick {self.global_tick}] {vehicle.vehicle_id}号车空闲等待过久，自动回仓待命。"
            )
            return True

        return False

    def _send_vehicle_to_charge(
        self,
        vehicle: Vehicle,
        events: StepEvents,
        reason: str,
        available_tasks: Optional[List[Task]] = None,
    ) -> None:
        charge_nodes = self.network.get_all_nodes_by_type("charge")
        if not charge_nodes:
            self._route_vehicle_home(vehicle)
            return

        reachable_charge_nodes = []
        for charge_node in charge_nodes:
            path, dist = self.network.shortest_path(vehicle.current_node_id, charge_node)
            if not math.isinf(dist):
                priority = self._build_charge_station_priority(vehicle, charge_node, dist, available_tasks or [])
                reachable_charge_nodes.append((priority, charge_node, path))

        if not reachable_charge_nodes:
            self._route_vehicle_home(vehicle)
            return

        _, charge_node, path = min(reachable_charge_nodes, key=lambda item: item[0])
        vehicle.path = [] if vehicle.current_node_id == charge_node else path
        vehicle.edge_progress = 0.0
        vehicle.idle_ticks = 0
        vehicle.pending_charge_station = charge_node
        vehicle.charge_request_count += 1
        self.total_charge_requests += 1
        battery_pct = vehicle.battery / config.MAX_BATTERY * 100
        events.system_logs.append(
            f"[Tick {self.global_tick}] {vehicle.vehicle_id}号车电量 {battery_pct:.0f}% ，因“{reason}”前往补能站{charge_node}（策略：{config.CHARGE_POLICY_LABELS[self.charge_policy]}）。"
        )
        if vehicle.current_node_id == charge_node:
            queue = self.charge_stations.setdefault(charge_node, [])
            if vehicle not in queue:
                queue.append(vehicle)
            vehicle.status = config.VehicleStatus.QUEUING
        else:
            vehicle.status = config.VehicleStatus.MOVING

    def _build_charge_station_priority(
        self,
        vehicle: Vehicle,
        charge_node: NodeID,
        current_to_charge_distance: Distance,
        available_tasks: List[Task],
    ) -> Tuple[float, float, float, int]:
        if self.charge_policy == config.ChargePolicy.NEAREST:
            return (current_to_charge_distance, len(self.charge_stations.get(charge_node, [])), 0.0, charge_node)

        travel_ticks = vehicle.calc_travel_time(current_to_charge_distance)
        queue_len = len(self.charge_stations.get(charge_node, []))
        queued_sessions = max(0, queue_len - config.MAX_SLOTS + 1)
        queue_penalty = queued_sessions * config.OPTIMAL_CHARGE_QUEUE_PENALTY_TICKS

        reposition_distances = []
        for task in available_tasks:
            _, dist = self.network.shortest_path(charge_node, task.target_node_id)
            if not math.isinf(dist):
                reposition_distances.append(dist)

        _, home_distance = self.network.shortest_path(charge_node, 0)
        fallback_distance = home_distance if not math.isinf(home_distance) else current_to_charge_distance
        best_reposition_distance = min(reposition_distances) if reposition_distances else fallback_distance
        reposition_ticks = vehicle.calc_travel_time(best_reposition_distance)
        weighted_total = travel_ticks + queue_penalty + reposition_ticks * config.OPTIMAL_CHARGE_REPOSITION_WEIGHT
        return (weighted_total, queue_penalty, current_to_charge_distance, charge_node)

    def _build_missed_task_penalty(self, task: Task) -> TaskScoreBreakdown:
        penalty = config.MISSED_TASK_PENALTY_BASE + task.weight * config.MISSED_TASK_PENALTY_PER_TON
        return TaskScoreBreakdown(
            revenue=0.0,
            penalty=penalty,
            missed_task_penalty=penalty,
        )

    def _apply_score_breakdown(self, breakdown: TaskScoreBreakdown) -> None:
        self.total_revenue += breakdown.revenue
        self.total_penalty += breakdown.penalty
        self.missed_task_penalty += breakdown.missed_task_penalty
        self.late_delivery_penalty += breakdown.lateness_penalty
        self.battery_depletion_penalty += breakdown.battery_penalty
        self.total_score = self.total_revenue - self.total_penalty

    def _accumulate_vehicle_status_ticks(self) -> None:
        for vehicle in self.vehicles.values():
            self.vehicle_status_ticks[vehicle.status] = self.vehicle_status_ticks.get(vehicle.status, 0) + 1
