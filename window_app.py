from __future__ import annotations

from typing import Optional

from app_controller import SessionSettings, SimulationSession
from web_dashboard import WebDashboardServer


def run_window_app(
    session: Optional[SimulationSession] = None,
    host: str = "127.0.0.1",
    port: int = 0,
) -> None:
    try:
        import webview
    except ModuleNotFoundError as exc:
        raise RuntimeError("未安装 pywebview，无法启动独立窗口应用。请先执行: pip install -r requirements.txt") from exc

    owns_session = session is None
    current_session = session or SimulationSession(SessionSettings())
    server = WebDashboardServer(
        session=current_session,
        host=host,
        port=port,
        open_browser=False,
    )
    server.start_background()

    try:
        webview.create_window(
            title="新能源物流车队协同调度系统",
            url=server.base_url,
            width=1600,
            height=960,
            min_size=(1280, 820),
            text_select=True,
            background_color="#f3efe6",
        )
        webview.start(debug=False)
    finally:
        server.close()
        if owns_session:
            current_session.close()


if __name__ == "__main__":
    run_window_app()
