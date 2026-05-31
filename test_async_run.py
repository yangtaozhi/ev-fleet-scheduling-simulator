import random
import sys
from typing import Dict, List, Tuple

import config
from ev_core import EVWorld
from scheduler import AsyncDispatcher, DispatchMode

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def format_weight(weight_in_ton: float) -> str:
    if weight_in_ton < 0.1:
        display_weight = weight_in_ton / config.TASK_WEIGHT_TO_INTERNAL_SCALE
        rounded_weight = round(display_weight, 1)
        if abs(rounded_weight - round(rounded_weight)) < 1e-9:
            return f"{int(round(rounded_weight))}{config.TASK_WEIGHT_GENERATION_UNIT}"
        return f"{rounded_weight:.1f}{config.TASK_WEIGHT_GENERATION_UNIT}"
    return f"{weight_in_ton:.2f}吨"


def reset_runtime_config() -> Dict[str, float]:
    snapshot = {
        "GLOBAL_TICK": config.GLOBAL_TICK,
        "TASK_ID_COUNTER": config.TASK_ID_COUNTER,
        "MAX_TICK": config.MAX_TICK,
        "BASE_TASK_PROB": config.BASE_TASK_PROB,
    }
    config.GLOBAL_TICK = 0
    config.TASK_ID_COUNTER = 0
    config.MAX_TICK = 90
    config.BASE_TASK_PROB = 0.0
    return snapshot


def restore_runtime_config(snapshot: Dict[str, float]) -> None:
    config.GLOBAL_TICK = int(snapshot["GLOBAL_TICK"])
    config.TASK_ID_COUNTER = int(snapshot["TASK_ID_COUNTER"])
    config.MAX_TICK = int(snapshot["MAX_TICK"])
    config.BASE_TASK_PROB = float(snapshot["BASE_TASK_PROB"])


def run_async_demo(mode: str) -> None:
    saved_config = reset_runtime_config()
    random.seed(7)

    try:
        world = EVWorld()
        world.create_world(scale="small")
        dispatcher = AsyncDispatcher(world.network, mode=mode, thinking_delay=3)

        normal_nodes = sorted(
            world.network.get_all_nodes_by_type("normal"),
            key=lambda node_id: world.network.shortest_path(0, node_id)[1],
        )
        scripted_tasks: Dict[int, List[Tuple[int, float]]] = {
            5: [(normal_nodes[0], 0.8)],
            8: [(normal_nodes[1], 1.6)],
            14: [(normal_nodes[2], 0.5)],
        }

        print(f"\n=== 异步调度验证 | 模式: {dispatcher.mode_label} ===")

        while world.step():
            tick = world.global_tick
            events = world.get_last_step_events()

            for task_id in events.completed_task_ids:
                print(f"[Tick {tick}] 任务{task_id} 已完成，车辆进入下一阶段状态流转。")
            for task_id in events.overdue_task_ids:
                print(f"[Tick {tick}] 任务{task_id} 已超时。")

            if tick in scripted_tasks:
                for target_node_id, weight in scripted_tasks[tick]:
                    tasks = world.inject_task(target_node_id=target_node_id, weight=weight)
                    task_desc = "、".join(
                        f"任务{task.task_id}(节点{task.target_node_id}, {format_weight(task.weight)})"
                        for task in tasks
                    )
                    print(f"[Tick {tick}] 产生新任务：{task_desc}。")

                for line in dispatcher.request_dispatch(world):
                    print(line)
            elif not dispatcher.is_busy and world.get_dispatch_snapshot().has_candidates:
                for line in dispatcher.request_dispatch(world):
                    print(line)

            for line in dispatcher.advance(world):
                print(line)

            all_pending = world.task_manager.get_available_tasks()
            all_active = [
                vehicle
                for vehicle in world.get_all_vehicles()
                if vehicle.assigned_task is not None or vehicle.status != config.VehicleStatus.IDLE
            ]
            if tick >= 40 and not dispatcher.is_busy and not all_pending and not all_active:
                break

        all_tasks = world.get_all_tasks()
        print(
            f"[Summary] 完成 {len([task for task in all_tasks if task.status == '已完成'])} 个任务，"
            f"超时 {len([task for task in all_tasks if task.status == '超时'])} 个，总得分 {world.total_score:.2f}。"
        )
    finally:
        restore_runtime_config(saved_config)


if __name__ == "__main__":
    run_async_demo(DispatchMode.NEAREST_FIRST)
    run_async_demo(DispatchMode.HEAVIEST_FIRST)
