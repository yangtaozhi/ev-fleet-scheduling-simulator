import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Protocol, Set, Tuple

import config

NodeID = int
TaskID = int
Coordinate = Tuple[float, float]


class RoadNetworkLike(Protocol):
    node_positions: Dict[NodeID, Coordinate]

    def get_all_nodes_by_type(self, node_type: str) -> List[NodeID]:
        ...

    def get_node_degree(self, node_id: NodeID) -> int:
        ...

    def get_node_region_kind(self, node_id: NodeID) -> str:
        ...


@dataclass
class GeneratedTask:
    """任务生成器产生的原始任务数据。"""

    task_id: TaskID
    create_tick: int
    node_id: NodeID
    coordinate: Coordinate
    display_weight: float
    display_weight_unit: str = config.TASK_WEIGHT_GENERATION_UNIT

    @property
    def internal_weight(self) -> float:
        """把展示用重量（kg）换算为主世界内部重量（吨）。"""
        return round(self.display_weight * config.TASK_WEIGHT_TO_INTERNAL_SCALE, 4)

    def as_list(self) -> List[object]:
        """返回通用展示格式：[产生时间, 坐标, 重量, 单位]。"""
        return [self.create_tick, self.coordinate, self.display_weight, self.display_weight_unit]


class TaskGenerator:
    """
    动态任务生成器。

    特点：
    - 支持按时间阶段调整任务涌现强度。
    - 支持按节点度加权，核心节点更容易出任务。
    - 支持单 Tick 多任务生成。
    - 生成阶段使用 kg，接入主系统时自动换算成吨。
    """

    def __init__(
        self,
        network: RoadNetworkLike,
        seed: Optional[int] = None,
        normal_node_type: str = "normal",
    ) -> None:
        self.network = network
        self.normal_node_type = normal_node_type
        self.random = random if seed is None else random.Random(seed)
        self.task_id_counter = config.TASK_ID_COUNTER

    def sync_task_counter(self, current_counter: int) -> None:
        """和主系统的任务编号保持一致。"""
        self.task_id_counter = max(self.task_id_counter, current_counter)

    def generate(self, current_tick: int, blocked_node_ids: Optional[Set[NodeID]] = None) -> List[GeneratedTask]:
        candidate_nodes = self._get_candidate_nodes(blocked_node_ids or set())
        if not candidate_nodes:
            return []

        task_count = self._sample_task_count(current_tick)
        if task_count <= 0:
            return []

        task_count = min(task_count, len(candidate_nodes), config.MAX_TASKS_PER_TICK)
        node_weights = [self._node_weight(node_id) for node_id in candidate_nodes]
        selected_nodes = self._weighted_sample_without_replacement(candidate_nodes, node_weights, task_count)
        return [self._build_task(current_tick, node_id) for node_id in selected_nodes]

    def generate_as_lists(self, current_tick: int, blocked_node_ids: Optional[Set[NodeID]] = None) -> List[List[object]]:
        return [task.as_list() for task in self.generate(current_tick, blocked_node_ids)]

    def _sample_task_count(self, current_tick: int) -> int:
        expected = config.BASE_TASK_PROB * self._time_weight(current_tick) * config.MAX_TASKS_PER_TICK
        count = 0
        while expected > 1:
            count += 1
            expected -= 1
        if self.random.random() < expected:
            count += 1
        return count

    def _build_task(self, current_tick: int, node_id: NodeID) -> GeneratedTask:
        self.task_id_counter += 1
        config.TASK_ID_COUNTER = self.task_id_counter
        return GeneratedTask(
            task_id=self.task_id_counter,
            create_tick=current_tick,
            node_id=node_id,
            coordinate=self.network.node_positions[node_id],
            display_weight=self._sample_display_weight(),
        )

    def _sample_display_weight(self) -> float:
        weight = self.random.gauss(config.TASK_WEIGHT_MEAN, config.TASK_WEIGHT_STD)
        weight = max(config.TASK_WEIGHT_MIN, min(config.TASK_WEIGHT_MAX, weight))
        return round(weight, 2)

    def _time_weight(self, current_tick: int) -> float:
        return config.get_task_phase_weight(current_tick)

    def _node_weight(self, node_id: NodeID) -> float:
        degree = self.network.get_node_degree(node_id)
        region_kind = self.network.get_node_region_kind(node_id) if hasattr(self.network, "get_node_region_kind") else "community"
        phase_key = config.get_task_phase_key(config.GLOBAL_TICK)
        district_base = config.DISTRICT_KIND_BASE_WEIGHTS.get(region_kind, 1.0)
        phase_multiplier = config.DISTRICT_KIND_PHASE_MULTIPLIERS.get(phase_key, {}).get(region_kind, 1.0)

        if degree >= config.NODE_DEGREE_CATEGORIES["high"][0]:
            degree_weight = config.NODE_WEIGHT_VALUES["high"]
        elif degree >= config.NODE_DEGREE_CATEGORIES["medium"][0]:
            degree_weight = config.NODE_WEIGHT_VALUES["medium"]
        else:
            degree_weight = config.NODE_WEIGHT_VALUES["low"]
        return degree_weight * district_base * phase_multiplier

    def _get_candidate_nodes(self, blocked_node_ids: Set[NodeID]) -> List[NodeID]:
        if hasattr(self.network, "get_all_nodes_by_type"):
            nodes = self.network.get_all_nodes_by_type(self.normal_node_type)
        else:
            nodes = list(self.network.node_positions.keys())
        return [node_id for node_id in nodes if node_id not in blocked_node_ids]

    def _weighted_sample_without_replacement(
        self,
        items: List[NodeID],
        weights: List[float],
        count: int,
    ) -> List[NodeID]:
        pool = list(zip(items, weights))
        selected: List[NodeID] = []

        for _ in range(count):
            total_weight = sum(weight for _, weight in pool)
            if total_weight <= 0:
                break

            pick = self.random.uniform(0, total_weight)
            accumulator = 0.0
            for index, (item, weight) in enumerate(pool):
                accumulator += weight
                if accumulator >= pick:
                    selected.append(item)
                    pool.pop(index)
                    break
        return selected
