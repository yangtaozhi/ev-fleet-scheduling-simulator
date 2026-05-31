# 新能源物流车队协同调度系统：纯代码交付版

本目录是答辩交付用的精简纯代码版本，只保留可运行源码、Web UI、启动脚本、依赖文件和 Gurobi 实验数据。PPT、讲稿、逐行注释、视频素材、截图、历史说明文档等均已移除。

## 运行环境

- Python 3.10+ 建议使用 Python 3.11/3.12/3.13。
- 普通运行需要 `pywebview`。
- 重新运行 Gurobi 对照实验需要本机已安装并授权 `gurobipy`。

安装依赖：

```powershell
python -m pip install -r requirements.txt
```

## 启动方式

独立窗口模式：

```powershell
python main.py --ui window
```

浏览器 Web 模式：

```powershell
python main.py --ui web --port 8765
```

无界面快速仿真：

```powershell
python main.py --headless --ticks 360 --scale medium --mode nearest_first
```

## 核心代码文件

- `config.py`：规模参数、车辆参数、任务生成概率、充电策略、评分权重等全局配置。
- `ev_core.py`：道路图结构、Dijkstra 最短路径、车辆状态、任务状态、补能站队列、超载任务拆分。
- `scheduler.py`：异步调度器，包含 snapshot、thinking_delay、ready_tick、约束校验、拒绝冷却、任务优先级提升。
- `app_controller.py`：仿真主循环 Tick，负责推进世界、触发调度、汇总 UI 状态。
- `task_generator.py`：动态任务生成。
- `strategy_comparison.py`：同种子影子世界，用于比较邻近优先和重载优先。
- `offline_baseline.py`：Gurobi/启发式静态快照基线。
- `controlled_benchmark.py`：严格同任务流下的主线动态调度 vs Gurobi 静态快照基线。
- `controlled_experiment_branches.py`：四组实验的主线、影子世界、Gurobi 三支线对照。
- `web_dashboard.py`、`webui/`：本地 Web 服务和前端可视化界面。
- `window_app.py`、`desktop_ui.py`：独立窗口/桌面展示入口。

## Gurobi 数据位置

所有已跑出的 Gurobi 和三支线对照结果都放在：

```text
gurobi_results/
```

关键文件：

- `三支线实验对比_简洁汇总.csv`：最适合直接放入报告或 PPT 的简洁汇总。
- `controlled_branch_comparison_summary.csv`：四组实验按分支聚合后的完整摘要。
- `controlled_branch_comparison_runs.csv`：所有实验种子的明细结果。
- `controlled_benchmark_medium2880_primary.csv`：2880 Tick 严格同任务流主线与 Gurobi 对照。
- `offline_baseline_*_gurobi.csv`：不同规模/时长下的 Gurobi 静态快照基线结果。

## 重新运行 Gurobi 对照

单次 2880 Tick 受控对照：

```powershell
python controlled_benchmark.py --scale medium --seed 42 --ticks 2880 --task-probability 0.05 --solver gurobi
```

四组实验三支线对照：

```powershell
python controlled_experiment_branches.py
```

注意：本项目中的 Gurobi 是“静态快照 0/1 匹配强基线”，不是完整动态 VRP 全局最优。它用于在相同任务流下提供一个严谨的优化器对照，不能讲成已经求出了所有未来任务、补能排队和多段路径的完整上帝视角最优解。

## 答辩核心口径

本项目使用图结构实现道路和寻路，用 Tick 主循环模拟动态任务，用异步调度器模拟算法计算延迟。核心算法包括 Dijkstra 最短路径、邻近优先贪心调度、重载优先优先级调度、载重/电量/返仓可达性约束过滤、补能站有限槽位排队、最近补能与负载均衡补能、snapshot + thinking_delay + ready_tick 异步机制，以及快照刷新、拒绝冷却、任务优先级提升等鲁棒性机制。
