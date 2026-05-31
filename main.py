import argparse
import sys

import config
from app_controller import SessionSettings, SimulationSession
from scheduler import DispatchMode


DEFAULT_WEB_PORT = 8765
DEFAULT_WINDOW_PORT = 0


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="新能源物流车队智能调度平台")
    parser.add_argument("--headless", action="store_true", help="不启动图形界面，直接在控制台推进运行环境")
    parser.add_argument("--ticks", type=int, default=None, help="headless 模式下最多执行多少 Tick")
    parser.add_argument(
        "--ui",
        choices=["window", "web", "desktop"],
        default="window",
        help="图形界面类型：window 为独立窗口应用，web 为浏览器客户端，desktop 为旧版 tkinter 界面",
    )
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Web 服务绑定地址")
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="本地服务监听端口；window 默认随机端口，web 默认 8765",
    )
    parser.add_argument("--no-browser", action="store_true", help="Web 模式下不自动打开浏览器")
    parser.add_argument("--scale", choices=["small", "medium", "large"], default="medium")
    parser.add_argument(
        "--mode",
        type=parse_dispatch_mode,
        default=DispatchMode.NEAREST_FIRST,
        metavar="调度策略",
        help="调度策略：邻近优先 / 重载优先",
    )
    parser.add_argument(
        "--charge-policy",
        choices=[config.ChargePolicy.NEAREST, config.ChargePolicy.OPTIMAL],
        default=config.ChargePolicy.NEAREST,
    )
    parser.add_argument("--thinking-delay", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-tick", type=int, default=config.MAX_TICK)
    parser.add_argument("--ticks-per-cycle", type=int, default=2)
    parser.add_argument("--task-probability", type=float, default=config.BASE_TASK_PROB)
    parser.add_argument("--paused", action="store_true", help="图形界面启动后默认保持暂停")
    parser.add_argument("--export-replay-file", type=str, default=None, help="headless 运行后导出 replay 数据 JSON")
    return parser


def parse_dispatch_mode(value: str) -> str:
    mode_aliases = {
        "邻近优先": DispatchMode.NEAREST_FIRST,
        "重载优先": DispatchMode.HEAVIEST_FIRST,
        DispatchMode.NEAREST_FIRST: DispatchMode.NEAREST_FIRST,
        DispatchMode.HEAVIEST_FIRST: DispatchMode.HEAVIEST_FIRST,
    }
    if value in mode_aliases:
        return mode_aliases[value]
    raise argparse.ArgumentTypeError("调度策略必须为：邻近优先 或 重载优先")


def build_settings(args: argparse.Namespace) -> SessionSettings:
    return SessionSettings(
        scale=args.scale,
        dispatch_mode=args.mode,
        charge_policy=args.charge_policy,
        thinking_delay=max(0, args.thinking_delay),
        random_seed=args.seed,
        max_tick=max(1, args.max_tick),
        task_probability=min(1.0, max(0.0, args.task_probability)),
        ticks_per_cycle=max(1, args.ticks_per_cycle),
        auto_start=not args.paused,
    )


def run_headless(session: SimulationSession, target_ticks: int | None, export_replay_file: str | None) -> None:
    if export_replay_file:
        session.export_replay_bundle(output_path=export_replay_file, target_ticks=target_ticks, echo=True)
        summary = session.get_summary()
        print(f"\nReplay 数据已导出到: {export_replay_file}")
    else:
        summary = session.run_headless(target_ticks=target_ticks, echo=True)

    print("\n=== Headless Summary ===")
    print(f"Tick: {summary.tick}/{session.settings.max_tick}")
    print(f"累计收益: {summary.total_revenue:.2f}")
    print(f"累计惩罚: {summary.total_penalty:.2f}")
    print(f"净得分: {summary.total_score:.2f}")
    print(f"调度策略: {session.dispatcher.mode_label}")
    print(f"补能策略: {config.CHARGE_POLICY_LABELS[summary.charge_policy]}")
    print(f"总任务: {summary.total_tasks}")
    print(f"待分配: {summary.pending_tasks}")
    print(f"执行中: {summary.running_tasks}")
    print(f"已完成: {summary.completed_tasks}")
    print(f"超时: {summary.overdue_tasks}")


def run_desktop(session: SimulationSession) -> None:
    from desktop_ui import DashboardApp

    app = DashboardApp(session)
    app.run()


def run_web(session: SimulationSession, host: str, port: int, open_browser: bool) -> None:
    from web_dashboard import run_web_dashboard

    run_web_dashboard(
        session=session,
        host=host,
        port=port,
        open_browser=open_browser,
    )


def run_window(session: SimulationSession, host: str, port: int) -> None:
    from window_app import run_window_app

    run_window_app(
        session=session,
        host=host,
        port=port,
    )


def resolve_port(args: argparse.Namespace) -> int:
    if args.port is not None:
        return max(0, args.port)
    if args.ui == "web":
        return DEFAULT_WEB_PORT
    return DEFAULT_WINDOW_PORT


def main() -> None:
    args = build_parser().parse_args()
    port = resolve_port(args)
    settings = build_settings(args)
    session = SimulationSession(settings)
    try:
        if args.headless:
            run_headless(session, args.ticks, args.export_replay_file)
        elif args.ui == "desktop":
            run_desktop(session)
        elif args.ui == "web":
            run_web(
                session=session,
                host=args.host,
                port=port,
                open_browser=not args.no_browser,
            )
        else:
            run_window(
                session=session,
                host=args.host,
                port=port,
            )
    finally:
        session.close()


if __name__ == "__main__":
    main()
