import json
import queue
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import config
from app_controller import SimulationSession
from scheduler import DispatchMode


ASSET_ROOT = Path(__file__).resolve().parent / "webui"
MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
}


class DashboardRuntime:
    def __init__(self, session: SimulationSession, tick_interval: float = 0.18):
        self.session = session
        self.tick_interval = tick_interval
        self.lock = threading.RLock()
        self._comparison_lock = threading.RLock()
        self._comparison_queue: queue.Queue[tuple[str, tuple[object, ...], int]] = queue.Queue()
        self._comparison_states: dict[str, dict[str, Any]] = {}
        self._stop_event = threading.Event()
        self._loop_thread = threading.Thread(
            target=self._loop,
            name="ev-dashboard-runtime",
            daemon=True,
        )
        self._comparison_thread = threading.Thread(
            target=self._comparison_loop,
            name="ev-policy-comparison-worker",
            daemon=True,
        )
        self._loop_started = False
        self._comparison_started = False

    def start(self) -> None:
        if self._loop_started:
            return
        self._loop_started = True
        self._loop_thread.start()
        self._comparison_started = True
        self._comparison_thread.start()
        comparer = threading.Timer(0.5, self.schedule_policy_comparisons)
        comparer.daemon = True
        comparer.start()

    def close(self) -> None:
        self._stop_event.set()
        if self._loop_started and self._loop_thread.is_alive():
            self._loop_thread.join(timeout=2.0)
        if self._comparison_started and self._comparison_thread.is_alive():
            self._comparison_thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            with self.lock:
                should_advance = self.session.running and not self.session.finished
                ticks_per_cycle = self.session.settings.ticks_per_cycle

            if should_advance:
                with self.lock:
                    self.session.advance_ticks(ticks_per_cycle, echo=False)
                time.sleep(self.tick_interval)
            else:
                time.sleep(0.08)

    def get_state(self) -> dict[str, object]:
        with self.lock:
            return self.session.get_dashboard_payload()

    def get_charge_policy_comparison(self) -> dict[str, object]:
        return self._get_policy_comparison("charge")

    def get_dispatch_policy_comparison(self) -> dict[str, object]:
        return self._get_policy_comparison("dispatch")

    def handle_control(self, action: str) -> dict[str, object]:
        with self.lock:
            if action == "start":
                self.session.start()
            elif action == "pause":
                self.session.pause()
            elif action == "toggle":
                self.session.toggle_running()
            elif action == "step":
                self.session.pause()
                self.session.step_once()
            elif action == "reset":
                self._reset_session(preserve_running=False, note="Web 客户端已重置仿真。")
                self.schedule_policy_comparisons()
            else:
                raise ValueError(f"Unsupported action: {action}")
            return self.session.get_dashboard_payload()

    def handle_settings(self, payload: dict[str, object]) -> dict[str, object]:
        with self.lock:
            reset_needed = False
            preserve_running = self.session.running

            scale = payload.get("scale")
            if scale is not None and scale != self.session.settings.scale:
                if scale not in {"small", "medium", "large"}:
                    raise ValueError("scale must be one of: small, medium, large")
                self.session.settings.scale = str(scale)
                reset_needed = True

            dispatch_mode = payload.get("dispatch_mode")
            if dispatch_mode is not None and dispatch_mode != self.session.settings.dispatch_mode:
                if dispatch_mode not in {DispatchMode.NEAREST_FIRST, DispatchMode.HEAVIEST_FIRST}:
                    raise ValueError("dispatch_mode is invalid")
                self.session.settings.dispatch_mode = str(dispatch_mode)
                reset_needed = True

            charge_policy = payload.get("charge_policy")
            if charge_policy is not None and charge_policy != self.session.settings.charge_policy:
                if charge_policy not in {config.ChargePolicy.NEAREST, config.ChargePolicy.OPTIMAL}:
                    raise ValueError("charge_policy is invalid")
                self.session.settings.charge_policy = str(charge_policy)
                reset_needed = True

            thinking_delay = payload.get("thinking_delay")
            if thinking_delay is not None:
                thinking_delay_value = max(0, int(thinking_delay))
                if thinking_delay_value != self.session.settings.thinking_delay:
                    self.session.settings.thinking_delay = thinking_delay_value
                    reset_needed = True

            task_probability = payload.get("task_probability")
            if task_probability is not None:
                probability_value = min(1.0, max(0.0, float(task_probability)))
                if abs(probability_value - self.session.settings.task_probability) > 1e-9:
                    self.session.settings.task_probability = probability_value
                    reset_needed = True

            ticks_per_cycle = payload.get("ticks_per_cycle")
            if ticks_per_cycle is not None:
                self.session.settings.ticks_per_cycle = max(1, int(ticks_per_cycle))

            if reset_needed:
                self._reset_session(
                    preserve_running=preserve_running,
                    note="Web 客户端已应用新配置并重建仿真。",
                )
                self.schedule_policy_comparisons()

            return self.session.get_dashboard_payload()

    def _reset_session(self, preserve_running: bool, note: str) -> None:
        previous_auto_start = self.session.settings.auto_start
        self.session.settings.auto_start = False
        try:
            self.session.reset(note=note)
        finally:
            self.session.settings.auto_start = previous_auto_start

        if preserve_running and not self.session.finished:
            self.session.start()
        else:
            self.session.pause()

    def schedule_policy_comparisons(self) -> None:
        for kind in ("dispatch", "charge"):
            key, horizon_ticks = self._comparison_key(kind)
            with self._comparison_lock:
                current = self._comparison_states.get(kind)
                if current and current.get("key") == key and current.get("status") in {"queued", "running", "completed"}:
                    continue
                self._comparison_states[kind] = {
                    "kind": kind,
                    "key": key,
                    "status": "queued",
                    "message": "策略对照已进入后台计算队列。",
                    "horizon_ticks": horizon_ticks,
                    "requested_at": time.time(),
                    "started_at": None,
                    "completed_at": None,
                    "error": None,
                    "result": None,
                }
            self._comparison_queue.put((kind, key, horizon_ticks))

    def _get_policy_comparison(self, kind: str) -> dict[str, object]:
        key, horizon_ticks = self._comparison_key(kind)
        with self._comparison_lock:
            current = self._comparison_states.get(kind)
            if current is None or current.get("key") != key or current.get("status") == "error":
                self._comparison_states[kind] = {
                    "kind": kind,
                    "key": key,
                    "status": "queued",
                    "message": "策略对照已进入后台计算队列。",
                    "horizon_ticks": horizon_ticks,
                    "requested_at": time.time(),
                    "started_at": None,
                    "completed_at": None,
                    "error": None,
                    "result": None,
                }
                self._comparison_queue.put((kind, key, horizon_ticks))
                current = self._comparison_states[kind]
            return self._format_comparison_state(current)

    def _comparison_key(self, kind: str) -> tuple[tuple[object, ...], int]:
        # 只读取不可变标量配置，用于让对照接口在后台计算时也能快速返回状态。
        # 配置变更会在重建仿真时重新排队，旧任务完成后会因 key 不匹配被丢弃。
        settings = self.session.settings
        horizon_ticks = max(30, min(720, settings.max_tick))
        base_key = (
            settings.scale,
            settings.thinking_delay,
            settings.random_seed,
            settings.max_tick,
            round(float(settings.task_probability), 6),
            horizon_ticks,
        )
        if kind == "charge":
            key = ("charge", settings.dispatch_mode, *base_key)
        else:
            key = ("dispatch", settings.charge_policy, *base_key)
        return key, horizon_ticks

    def _comparison_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                kind, key, horizon_ticks = self._comparison_queue.get(timeout=0.2)
            except queue.Empty:
                continue

            with self._comparison_lock:
                current = self._comparison_states.get(kind)
                if current is None or current.get("key") != key:
                    self._comparison_queue.task_done()
                    continue
                current.update(
                    {
                        "status": "running",
                        "message": "后台正在运行同场景策略对照，不影响前端读取缓存状态。",
                        "started_at": time.time(),
                        "error": None,
                    }
                )

            try:
                # 探针仿真仍使用项目全局配置，因此后台 worker 串行执行，并在主运行锁内完成，
                # 避免与主世界推进互相污染。接口读取只返回状态，不在请求线程中执行重计算。
                with self.lock:
                    if kind == "charge":
                        result = self.session.get_charge_policy_comparison(horizon_ticks=horizon_ticks)
                    else:
                        result = self.session.get_dispatch_policy_comparison(horizon_ticks=horizon_ticks)
            except Exception as exc:  # pragma: no cover - defensive runtime path
                with self._comparison_lock:
                    current = self._comparison_states.get(kind)
                    if current is not None and current.get("key") == key:
                        current.update(
                            {
                                "status": "error",
                                "message": "后台策略对照计算失败。",
                                "completed_at": time.time(),
                                "error": str(exc),
                                "result": None,
                            }
                        )
            else:
                with self._comparison_lock:
                    current = self._comparison_states.get(kind)
                    if current is not None and current.get("key") == key:
                        current.update(
                            {
                                "status": "completed",
                                "message": "后台策略对照计算已完成。",
                                "completed_at": time.time(),
                                "error": None,
                                "result": result,
                            }
                        )
            finally:
                self._comparison_queue.task_done()

    def _format_comparison_state(self, state: dict[str, Any]) -> dict[str, object]:
        status = str(state.get("status", "queued"))
        result = state.get("result")
        meta = {
            "status": status,
            "kind": state.get("kind"),
            "message": state.get("message"),
            "horizon_ticks": state.get("horizon_ticks"),
            "requested_at": state.get("requested_at"),
            "started_at": state.get("started_at"),
            "completed_at": state.get("completed_at"),
            "error": state.get("error"),
            "background": True,
        }
        if status == "completed" and isinstance(result, dict):
            return {**result, **meta}
        return {
            **meta,
            "rows": [],
            "delta": None,
        }


class WebDashboardServer:
    def __init__(
        self,
        session: SimulationSession,
        host: str = "127.0.0.1",
        port: int = 8765,
        open_browser: bool = True,
    ):
        self.session = session
        self.host = host
        self.open_browser = open_browser
        self.runtime = DashboardRuntime(session)
        self.httpd = ThreadingHTTPServer((host, port), self._build_handler())
        self.httpd.daemon_threads = True
        self._server_thread: Optional[threading.Thread] = None
        self._closed = False

    @property
    def base_url(self) -> str:
        visible_host = self.host
        if visible_host in {"0.0.0.0", "::"}:
            visible_host = "127.0.0.1"
        return f"http://{visible_host}:{self.httpd.server_address[1]}"

    def start_background(self) -> None:
        self.runtime.start()
        if self._server_thread is not None:
            return
        self._server_thread = threading.Thread(
            target=self.httpd.serve_forever,
            name="ev-dashboard-httpd",
            daemon=True,
        )
        self._server_thread.start()
        if self.open_browser:
            self._schedule_browser_open()

    def serve_forever(self) -> None:
        self.runtime.start()
        if self.open_browser:
            self._schedule_browser_open()
        print(f"Web dashboard running at {self.base_url}")
        print("Press Ctrl+C to stop the local client server.")
        try:
            self.httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            self.close()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.httpd.shutdown()
        except Exception:
            pass
        self.httpd.server_close()
        self.runtime.close()
        if self._server_thread is not None and self._server_thread.is_alive():
            self._server_thread.join(timeout=2.0)

    def _schedule_browser_open(self) -> None:
        def _open() -> None:
            try:
                webbrowser.open_new_tab(self.base_url)
            except Exception:
                pass

        opener = threading.Timer(0.6, _open)
        opener.daemon = True
        opener.start()

    def _build_handler(self):
        runtime = self.runtime

        class Handler(BaseHTTPRequestHandler):
            server_version = "EVFleetWebDashboard/1.0"

            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                route = parsed.path

                if route in {"/", "/index.html"}:
                    self._serve_asset(ASSET_ROOT / "index.html")
                    return
                if route == "/api/state":
                    self._send_json(runtime.get_state())
                    return
                if route == "/api/charge-policy-comparison":
                    self._send_json(runtime.get_charge_policy_comparison())
                    return
                if route == "/api/dispatch-policy-comparison":
                    self._send_json(runtime.get_dispatch_policy_comparison())
                    return
                if route.startswith("/assets/"):
                    asset_name = route.removeprefix("/assets/")
                    if ".." in asset_name.replace("\\", "/"):
                        self.send_error(HTTPStatus.FORBIDDEN)
                        return
                    self._serve_asset(ASSET_ROOT / asset_name)
                    return

                self.send_error(HTTPStatus.NOT_FOUND)

            def do_POST(self) -> None:
                parsed = urlparse(self.path)
                route = parsed.path
                payload = self._read_json()

                try:
                    if route == "/api/control":
                        response = runtime.handle_control(str(payload.get("action", "")))
                    elif route == "/api/settings":
                        response = runtime.handle_settings(payload)
                    else:
                        self.send_error(HTTPStatus.NOT_FOUND)
                        return
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                    return

                self._send_json(response)

            def log_message(self, format: str, *args: object) -> None:
                return

            def _read_json(self) -> dict[str, object]:
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0:
                    return {}
                raw_body = self.rfile.read(length)
                if not raw_body:
                    return {}
                try:
                    parsed_body = json.loads(raw_body.decode("utf-8"))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSON body: {exc}") from exc
                if not isinstance(parsed_body, dict):
                    raise ValueError("JSON body must be an object")
                return parsed_body

            def _serve_asset(self, asset_path: Path) -> None:
                if not asset_path.exists() or not asset_path.is_file():
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                suffix = asset_path.suffix.lower()
                content_type = MIME_TYPES.get(suffix, "application/octet-stream")
                content = asset_path.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(content)

            def _send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
                content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(content)

        return Handler


def run_web_dashboard(
    session: SimulationSession,
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = True,
) -> None:
    server = WebDashboardServer(
        session=session,
        host=host,
        port=port,
        open_browser=open_browser,
    )
    server.serve_forever()
