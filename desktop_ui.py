import math
import tkinter as tk
from tkinter import font as tkfont
from tkinter import scrolledtext, ttk
from typing import Dict, Iterable, List, Tuple

import config
from app_controller import SimulationSession
from scheduler import DispatchMode


PALETTE = {
    "bg": "#f4f1ea",
    "panel": "#fffdf8",
    "panel_alt": "#f8f5ef",
    "line": "#d9d1c4",
    "text": "#22303a",
    "muted": "#6b7280",
    "accent": "#1f6f78",
    "accent_soft": "#d8ecef",
    "ok": "#2a9d8f",
    "warn": "#f4a261",
    "danger": "#e76f51",
    "road": "#d8d1c4",
    "node": "#8aa29e",
    "warehouse": "#b23a48",
    "charge": "#5c946e",
    "vehicle_idle": "#355070",
    "vehicle_moving": "#1d3557",
    "vehicle_charging": "#457b9d",
    "vehicle_queue": "#9c6644",
    "vehicle_returning": "#6d597a",
    "nav_idle": "#ece6da",
    "nav_active": "#1f6f78",
    "nav_text": "#22303a",
    "nav_text_active": "#ffffff",
    "log_bg": "#1f2937",
    "log_text": "#f8fafc",
}

MODE_LABELS = {
    DispatchMode.NEAREST_FIRST: "邻近优先",
    DispatchMode.HEAVIEST_FIRST: "重载优先",
}
MODE_VALUES = {label: value for value, label in MODE_LABELS.items()}
SCALE_VALUES = {label: value for value, label in config.SCALE_LABELS.items()}

PAGE_LABELS = {
    "overview": "总览",
    "network": "路网",
    "charging": "补能",
    "operations": "任务",
    "logs": "日志",
    "settings": "设置",
}

STATUS_COLORS = {
    config.VehicleStatus.IDLE: PALETTE["vehicle_idle"],
    config.VehicleStatus.MOVING: PALETTE["vehicle_moving"],
    config.VehicleStatus.CHARGING: PALETTE["vehicle_charging"],
    config.VehicleStatus.QUEUING: PALETTE["vehicle_queue"],
    config.VehicleStatus.RETURNING: PALETTE["vehicle_returning"],
}

TASK_COLORS = {
    config.TASK_STATUS_PENDING: PALETTE["warn"],
    config.TASK_STATUS_RUNNING: PALETTE["ok"],
    config.TASK_STATUS_COMPLETED: PALETTE["accent"],
    config.TASK_STATUS_OVERDUE: PALETTE["danger"],
}

ROAD_STYLE = {
    "local": {"color": "#d9d1c4", "width": 1.2, "dash": None},
    "collector": {"color": "#b9c7c8", "width": 2.0, "dash": None},
    "charging": {"color": "#5c946e", "width": 2.2, "dash": (3, 3)},
    "arterial": {"color": "#6f8790", "width": 3.0, "dash": None},
}


class DashboardApp(tk.Tk):
    """多页面调度监控应用。"""

    def __init__(self, session: SimulationSession):
        super().__init__()
        self.session = session
        self._after_id: str | None = None
        self._refresh_pending = False
        self.current_page = "overview"
        self.page_frames: Dict[str, ttk.Frame] = {}
        self.nav_buttons: Dict[str, tk.Button] = {}

        self.title("新能源物流车队协同调度系统")
        self.geometry("1600x980")
        self.minsize(1320, 860)
        self.configure(bg=PALETTE["bg"])
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.font_family = self._pick_font_family()
        self._build_style()
        self._build_variables()
        self._build_layout()
        self._bind_events()

        self.after(60, self._ui_loop)
        self.after(120, self.refresh_all)

    def _pick_font_family(self) -> str:
        families = set(tkfont.families())
        for family in ("Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "SimHei", "Arial"):
            if family in families:
                return family
        return "TkDefaultFont"

    def _build_style(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        default_font = (self.font_family, 11)
        heading_font = (self.font_family, 11, "bold")

        self.option_add("*Font", default_font)
        style.configure(".", background=PALETTE["panel"], foreground=PALETTE["text"], fieldbackground=PALETTE["panel"])
        style.configure("App.TFrame", background=PALETTE["bg"])
        style.configure("Panel.TFrame", background=PALETTE["panel"], relief="flat")
        style.configure("PanelAlt.TFrame", background=PALETTE["panel_alt"], relief="flat")
        style.configure("Title.TLabel", background=PALETTE["bg"], foreground=PALETTE["text"], font=(self.font_family, 21, "bold"))
        style.configure("Subtitle.TLabel", background=PALETTE["bg"], foreground=PALETTE["muted"], font=(self.font_family, 10))
        style.configure("Section.TLabel", background=PALETTE["panel"], foreground=PALETTE["text"], font=(self.font_family, 13, "bold"))
        style.configure("PanelAltTitle.TLabel", background=PALETTE["panel_alt"], foreground=PALETTE["text"], font=(self.font_family, 13, "bold"))
        style.configure("Value.TLabel", background=PALETTE["panel"], foreground=PALETTE["text"], font=(self.font_family, 14, "bold"))
        style.configure("HeroValue.TLabel", background=PALETTE["panel"], foreground=PALETTE["text"], font=(self.font_family, 20, "bold"))
        style.configure("HeroNote.TLabel", background=PALETTE["panel"], foreground=PALETTE["muted"], font=(self.font_family, 11))
        style.configure("Muted.TLabel", background=PALETTE["panel"], foreground=PALETTE["muted"], font=(self.font_family, 10))
        style.configure("PanelMuted.TLabel", background=PALETTE["panel_alt"], foreground=PALETTE["muted"], font=(self.font_family, 10))
        style.configure("Primary.TButton", padding=(12, 8), font=heading_font)
        style.configure("Treeview", font=default_font, rowheight=28, borderwidth=0)
        style.configure("Treeview.Heading", font=heading_font)
        style.configure("Card.TLabelframe", background=PALETTE["panel"], bordercolor=PALETTE["line"], relief="solid")
        style.configure("Card.TLabelframe.Label", background=PALETTE["panel"], foreground=PALETTE["muted"], font=(self.font_family, 10))

    def _build_variables(self) -> None:
        self.mode_var = tk.StringVar(value=MODE_LABELS[self.session.settings.dispatch_mode])
        self.charge_policy_var = tk.StringVar(value=config.CHARGE_POLICY_LABELS[self.session.settings.charge_policy])
        self.scale_var = tk.StringVar(value=config.label_scale(self.session.settings.scale))
        self.delay_var = tk.IntVar(value=self.session.settings.thinking_delay)
        self.speed_var = tk.IntVar(value=self.session.settings.ticks_per_cycle)
        self.probability_var = tk.StringVar(value=f"{self.session.settings.task_probability:.3f}")

        self.header_status_var = tk.StringVar()
        self.footer_status_var = tk.StringVar()
        self.run_button_text = tk.StringVar()

        self.overview_title_var = tk.StringVar()
        self.overview_note_var = tk.StringVar()
        self.overview_health_var = tk.StringVar()
        self.charge_preview_var = tk.StringVar()

        self.map_time_title_var = tk.StringVar()
        self.map_time_phase_var = tk.StringVar()
        self.map_time_note_var = tk.StringVar()
        self.network_summary_var = tk.StringVar()
        self.network_health_var = tk.StringVar()

        self.charge_detail_var = tk.StringVar()
        self.charge_live_var = tk.StringVar()
        self.charge_strategy_var = tk.StringVar()
        self.operations_summary_var = tk.StringVar()
        self.log_page_note_var = tk.StringVar()
        self.settings_note_var = tk.StringVar()

    def _build_layout(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        header = ttk.Frame(self, style="App.TFrame", padding=(18, 16, 18, 8))
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="新能源物流车队协同调度系统", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header, textvariable=self.header_status_var, style="Subtitle.TLabel").grid(row=1, column=0, sticky="w", pady=(4, 0))

        self._build_navbar()

        page_container = ttk.Frame(self, style="App.TFrame", padding=(18, 0, 18, 12))
        page_container.grid(row=2, column=0, sticky="nsew")
        page_container.rowconfigure(0, weight=1)
        page_container.columnconfigure(0, weight=1)
        self.page_container = page_container

        self._build_pages()
        self._build_footer()

        self.page_frames[self.current_page].tkraise()
        self._update_nav_styles()

    def _build_navbar(self) -> None:
        nav = ttk.Frame(self, style="App.TFrame", padding=(18, 0, 18, 10))
        nav.grid(row=1, column=0, sticky="ew")
        nav.columnconfigure(0, weight=1)

        inner = ttk.Frame(nav, style="Panel.TFrame", padding=8)
        inner.grid(row=0, column=0, sticky="ew")

        for index, (page_id, label) in enumerate(PAGE_LABELS.items()):
            button = tk.Button(
                inner,
                text=label,
                command=lambda target=page_id: self._show_page(target),
                relief="flat",
                bd=0,
                padx=18,
                pady=10,
                cursor="hand2",
                font=(self.font_family, 11, "bold"),
                highlightthickness=0,
            )
            button.grid(row=0, column=index, padx=(0, 8))
            self.nav_buttons[page_id] = button

    def _build_pages(self) -> None:
        self._build_overview_page()
        self._build_network_page()
        self._build_charging_page()
        self._build_operations_page()
        self._build_logs_page()
        self._build_settings_page()

    def _build_overview_page(self) -> None:
        frame = ttk.Frame(self.page_container, style="App.TFrame")
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=7)
        frame.columnconfigure(1, weight=5)
        frame.rowconfigure(0, weight=1)
        self.page_frames["overview"] = frame

        left = ttk.Frame(frame, style="App.TFrame")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(2, weight=1)

        hero = ttk.Frame(left, style="Panel.TFrame", padding=(16, 14))
        hero.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        hero.columnconfigure(0, weight=1)
        ttk.Label(hero, text="首页总览", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(hero, textvariable=self.overview_title_var, style="HeroValue.TLabel").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Label(hero, textvariable=self.overview_note_var, style="HeroNote.TLabel", wraplength=760, justify="left").grid(
            row=2,
            column=0,
            sticky="w",
            pady=(6, 0),
        )

        self.kpi_frame = ttk.Frame(left, style="App.TFrame")
        self.kpi_frame.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        for index in range(5):
            self.kpi_frame.columnconfigure(index, weight=1)
        self.kpi_cards: Dict[str, Dict[str, ttk.Label]] = {}
        card_titles = [
            ("tick", "物理 Tick"),
            ("task_phase", "当前时段"),
            ("revenue", "累计收益"),
            ("penalty", "累计惩罚"),
            ("score", "净得分"),
            ("pending", "待分配任务"),
            ("running", "执行中任务"),
            ("completed", "已完成任务"),
            ("overdue", "超时任务"),
            ("charging", "补能负荷"),
        ]
        for index, (key, title) in enumerate(card_titles):
            row = index // 5
            column = index % 5
            card = ttk.LabelFrame(self.kpi_frame, text=title, style="Card.TLabelframe", padding=(10, 8))
            card.grid(row=row, column=column, sticky="nsew", padx=(0 if column == 0 else 8, 0), pady=(0 if row == 0 else 8, 0))
            value_label = ttk.Label(card, text="--", style="Value.TLabel")
            value_label.grid(row=0, column=0, sticky="w")
            note_label = ttk.Label(card, text="", style="Muted.TLabel", wraplength=170, justify="left")
            note_label.grid(row=1, column=0, sticky="w", pady=(4, 0))
            self.kpi_cards[key] = {"value": value_label, "note": note_label}

        trend_panel = ttk.Frame(left, style="Panel.TFrame", padding=10)
        trend_panel.grid(row=2, column=0, sticky="nsew")
        trend_panel.columnconfigure(0, weight=1)
        trend_panel.rowconfigure(1, weight=1)
        ttk.Label(trend_panel, text="任务流转趋势", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.overview_trend_canvas = tk.Canvas(
            trend_panel,
            bg=PALETTE["panel_alt"],
            highlightthickness=1,
            highlightbackground=PALETTE["line"],
        )
        self.overview_trend_canvas.grid(row=1, column=0, sticky="nsew")

        right = ttk.Frame(frame, style="App.TFrame")
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        right.rowconfigure(2, weight=1)

        charge_panel = ttk.Frame(right, style="Panel.TFrame", padding=10)
        charge_panel.grid(row=0, column=0, sticky="nsew", pady=(0, 12))
        charge_panel.columnconfigure(0, weight=1)
        charge_panel.rowconfigure(1, weight=1)
        ttk.Label(charge_panel, text="补能压力预览", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        self.overview_charge_canvas = tk.Canvas(
            charge_panel,
            bg=PALETTE["panel_alt"],
            highlightthickness=1,
            highlightbackground=PALETTE["line"],
            height=250,
        )
        self.overview_charge_canvas.grid(row=1, column=0, sticky="nsew", pady=(8, 8))
        ttk.Label(charge_panel, textvariable=self.charge_preview_var, style="Muted.TLabel", wraplength=460, justify="left").grid(
            row=2,
            column=0,
            sticky="w",
        )

        event_panel = ttk.Frame(right, style="Panel.TFrame", padding=10)
        event_panel.grid(row=1, column=0, sticky="nsew", pady=(0, 12))
        event_panel.columnconfigure(0, weight=1)
        event_panel.rowconfigure(1, weight=1)
        ttk.Label(event_panel, text="最近事件", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.overview_log_text = self._build_readonly_text(event_panel, height=10, background=PALETTE["panel_alt"], foreground=PALETTE["text"])
        self.overview_log_text.grid(row=1, column=0, sticky="nsew")

        quick_panel = ttk.Frame(right, style="Panel.TFrame", padding=10)
        quick_panel.grid(row=2, column=0, sticky="nsew")
        quick_panel.columnconfigure(0, weight=1)
        quick_panel.columnconfigure(1, weight=1)
        ttk.Label(quick_panel, text="快捷入口", style="Section.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        ttk.Label(quick_panel, textvariable=self.overview_health_var, style="Muted.TLabel", wraplength=460, justify="left").grid(
            row=1,
            column=0,
            columnspan=2,
            sticky="w",
            pady=(0, 10),
        )
        self._build_quick_nav_button(quick_panel, "查看路网大图", "network", 2, 0)
        self._build_quick_nav_button(quick_panel, "查看补能策略", "charging", 2, 1)
        self._build_quick_nav_button(quick_panel, "查看任务明细", "operations", 3, 0)
        self._build_quick_nav_button(quick_panel, "查看异步日志", "logs", 3, 1)

    def _build_network_page(self) -> None:
        frame = ttk.Frame(self.page_container, style="App.TFrame")
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=5)
        frame.columnconfigure(1, weight=3)
        frame.rowconfigure(0, weight=1)
        self.page_frames["network"] = frame

        map_panel = ttk.Frame(frame, style="Panel.TFrame", padding=10)
        map_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        map_panel.columnconfigure(0, weight=1)
        map_panel.rowconfigure(2, weight=1)
        ttk.Label(map_panel, text="路网与车辆态势", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))

        meta = ttk.Frame(map_panel, style="PanelAlt.TFrame", padding=(12, 10))
        meta.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        meta.columnconfigure(0, weight=3)
        meta.columnconfigure(1, weight=2)

        time_panel = ttk.Frame(meta, style="PanelAlt.TFrame")
        time_panel.grid(row=0, column=0, sticky="ew", padx=(0, 12))
        time_panel.columnconfigure(0, weight=1)
        ttk.Label(time_panel, textvariable=self.map_time_title_var, style="PanelAltTitle.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(time_panel, textvariable=self.map_time_phase_var, style="PanelAltTitle.TLabel").grid(row=1, column=0, sticky="w", pady=(4, 0))
        ttk.Label(time_panel, textvariable=self.map_time_note_var, style="PanelMuted.TLabel", wraplength=520, justify="left").grid(
            row=2,
            column=0,
            sticky="w",
            pady=(4, 0),
        )

        legend_panel = ttk.Frame(meta, style="PanelAlt.TFrame")
        legend_panel.grid(row=0, column=1, sticky="e")
        self._build_map_legend_panel(legend_panel)

        self.map_canvas = tk.Canvas(
            map_panel,
            bg=PALETTE["panel_alt"],
            highlightthickness=1,
            highlightbackground=PALETTE["line"],
        )
        self.map_canvas.grid(row=2, column=0, sticky="nsew")

        side = ttk.Frame(frame, style="App.TFrame")
        side.grid(row=0, column=1, sticky="nsew")
        side.columnconfigure(0, weight=1)
        side.rowconfigure(2, weight=1)
        side.rowconfigure(3, weight=1)

        summary_panel = ttk.Frame(side, style="Panel.TFrame", padding=10)
        summary_panel.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        summary_panel.columnconfigure(0, weight=1)
        ttk.Label(summary_panel, text="路网摘要", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        ttk.Label(summary_panel, textvariable=self.network_summary_var, style="Muted.TLabel", wraplength=420, justify="left").grid(row=1, column=0, sticky="w")

        health_panel = ttk.Frame(side, style="Panel.TFrame", padding=10)
        health_panel.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        health_panel.columnconfigure(0, weight=1)
        ttk.Label(health_panel, text="运行健康度", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        ttk.Label(health_panel, textvariable=self.network_health_var, style="Muted.TLabel", wraplength=420, justify="left").grid(row=1, column=0, sticky="w")

        hotspot_panel = ttk.Frame(side, style="Panel.TFrame", padding=10)
        hotspot_panel.grid(row=2, column=0, sticky="nsew", pady=(0, 12))
        hotspot_panel.columnconfigure(0, weight=1)
        hotspot_panel.rowconfigure(1, weight=1)
        ttk.Label(hotspot_panel, text="片区热度排行", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.network_hotspot_canvas = tk.Canvas(
            hotspot_panel,
            bg=PALETTE["panel_alt"],
            highlightthickness=1,
            highlightbackground=PALETTE["line"],
            height=230,
        )
        self.network_hotspot_canvas.grid(row=1, column=0, sticky="nsew")

        network_log_panel = ttk.Frame(side, style="Panel.TFrame", padding=10)
        network_log_panel.grid(row=3, column=0, sticky="nsew")
        network_log_panel.columnconfigure(0, weight=1)
        network_log_panel.rowconfigure(1, weight=1)
        ttk.Label(network_log_panel, text="现场事件", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.network_log_text = self._build_readonly_text(network_log_panel, height=14, background=PALETTE["panel_alt"], foreground=PALETTE["text"])
        self.network_log_text.grid(row=1, column=0, sticky="nsew")

    def _build_charging_page(self) -> None:
        frame = ttk.Frame(self.page_container, style="App.TFrame")
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=5)
        frame.columnconfigure(1, weight=4)
        frame.rowconfigure(0, weight=1)
        self.page_frames["charging"] = frame

        left = ttk.Frame(frame, style="Panel.TFrame", padding=10)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(1, weight=1)
        ttk.Label(left, text="补能站压力大盘", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.charge_detail_canvas = tk.Canvas(
            left,
            bg=PALETTE["panel_alt"],
            highlightthickness=1,
            highlightbackground=PALETTE["line"],
        )
        self.charge_detail_canvas.grid(row=1, column=0, sticky="nsew")
        ttk.Label(left, textvariable=self.charge_detail_var, style="Muted.TLabel", wraplength=640, justify="left").grid(
            row=2,
            column=0,
            sticky="w",
            pady=(10, 0),
        )

        right = ttk.Frame(frame, style="App.TFrame")
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(2, weight=1)

        compare_panel = ttk.Frame(right, style="Panel.TFrame", padding=10)
        compare_panel.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        compare_panel.columnconfigure(0, weight=1)
        compare_panel.rowconfigure(2, weight=1)
        ttk.Label(compare_panel, text="策略解释与分流效果", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        ttk.Label(
            compare_panel,
            textvariable=self.charge_strategy_var,
            style="Muted.TLabel",
            wraplength=460,
            justify="left",
        ).grid(row=1, column=0, sticky="w")
        self.charge_mix_canvas = tk.Canvas(
            compare_panel,
            bg=PALETTE["panel_alt"],
            highlightthickness=1,
            highlightbackground=PALETTE["line"],
            height=210,
        )
        self.charge_mix_canvas.grid(row=2, column=0, sticky="nsew", pady=(10, 0))

        live_panel = ttk.Frame(right, style="Panel.TFrame", padding=10)
        live_panel.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        live_panel.columnconfigure(0, weight=1)
        ttk.Label(live_panel, text="当前补能调度观察", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.charge_observe_label = ttk.Label(live_panel, textvariable=self.charge_live_var, style="Muted.TLabel", wraplength=460, justify="left")
        self.charge_observe_label.grid(row=1, column=0, sticky="w")

        tree_panel = ttk.Frame(right, style="Panel.TFrame", padding=10)
        tree_panel.grid(row=2, column=0, sticky="nsew")
        tree_panel.columnconfigure(0, weight=1)
        tree_panel.rowconfigure(1, weight=1)
        ttk.Label(tree_panel, text="站点明细", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        charge_wrapper, self.charge_tree = self._build_tree(
            tree_panel,
            columns=("station", "occupancy", "queue", "inbound", "pressure", "level", "wait"),
            headings=("站点", "占用", "排队", "在途", "压力", "等级", "预计等待"),
            widths=(80, 82, 64, 64, 72, 72, 100),
        )
        charge_wrapper.grid(row=1, column=0, sticky="nsew")

    def _build_operations_page(self) -> None:
        frame = ttk.Frame(self.page_container, style="App.TFrame")
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        self.page_frames["operations"] = frame

        summary_panel = ttk.Frame(frame, style="Panel.TFrame", padding=10)
        summary_panel.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        summary_panel.columnconfigure(0, weight=1)
        ttk.Label(summary_panel, text="任务与车辆明细", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        ttk.Label(summary_panel, textvariable=self.operations_summary_var, style="Muted.TLabel", wraplength=1100, justify="left").grid(row=1, column=0, sticky="w")

        content = ttk.Frame(frame, style="App.TFrame")
        content.grid(row=1, column=0, sticky="nsew")
        content.columnconfigure(0, weight=1)
        content.columnconfigure(1, weight=1)
        content.rowconfigure(0, weight=1)

        task_panel = ttk.Frame(content, style="Panel.TFrame", padding=10)
        task_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        task_panel.columnconfigure(0, weight=1)
        task_panel.rowconfigure(1, weight=1)
        ttk.Label(task_panel, text="任务队列", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        task_wrapper, self.task_tree = self._build_tree(
            task_panel,
            columns=("task_id", "status", "target", "weight", "deadline"),
            headings=("任务", "状态", "节点", "重量", "截止 Tick"),
            widths=(80, 100, 70, 90, 100),
        )
        task_wrapper.grid(row=1, column=0, sticky="nsew")

        vehicle_panel = ttk.Frame(content, style="Panel.TFrame", padding=10)
        vehicle_panel.grid(row=0, column=1, sticky="nsew")
        vehicle_panel.columnconfigure(0, weight=1)
        vehicle_panel.rowconfigure(1, weight=1)
        ttk.Label(vehicle_panel, text="车辆状态", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        vehicle_wrapper, self.vehicle_tree = self._build_tree(
            vehicle_panel,
            columns=("vehicle_id", "status", "battery", "node", "task"),
            headings=("车辆", "状态", "电量", "节点", "任务"),
            widths=(80, 100, 90, 70, 80),
        )
        vehicle_wrapper.grid(row=1, column=0, sticky="nsew")

    def _build_logs_page(self) -> None:
        frame = ttk.Frame(self.page_container, style="App.TFrame")
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=5)
        frame.columnconfigure(1, weight=3)
        frame.rowconfigure(0, weight=1)
        self.page_frames["logs"] = frame

        log_panel = ttk.Frame(frame, style="Panel.TFrame", padding=10)
        log_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        log_panel.columnconfigure(0, weight=1)
        log_panel.rowconfigure(1, weight=1)
        ttk.Label(log_panel, text="异步事件日志", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.log_text = scrolledtext.ScrolledText(
            log_panel,
            wrap="word",
            height=20,
            bg=PALETTE["log_bg"],
            fg=PALETTE["log_text"],
            insertbackground=PALETTE["log_text"],
            relief="flat",
            borderwidth=0,
            padx=12,
            pady=10,
            font=(self.font_family, 10),
        )
        self.log_text.grid(row=1, column=0, sticky="nsew")
        self.log_text.config(state="disabled")

        right = ttk.Frame(frame, style="App.TFrame")
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)

        explain_panel = ttk.Frame(right, style="Panel.TFrame", padding=10)
        explain_panel.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        explain_panel.columnconfigure(0, weight=1)
        ttk.Label(explain_panel, text="异步机制说明", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        ttk.Label(
            explain_panel,
            text=(
                "1. 物理世界每个 Tick 持续推进，不等待调度器。\n"
                "2. 新任务出现后，系统只把状态切片送去云端大脑求解。\n"
                "3. thinking_delay 期间，车辆继续按照旧计划移动、耗电和补能。\n"
                "4. 求解结果返回后，再异步下发任务分配。"
            ),
            style="Muted.TLabel",
            wraplength=420,
            justify="left",
        ).grid(row=1, column=0, sticky="w")

        state_panel = ttk.Frame(right, style="Panel.TFrame", padding=10)
        state_panel.grid(row=1, column=0, sticky="nsew")
        state_panel.columnconfigure(0, weight=1)
        ttk.Label(state_panel, text="当前日志观察", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        ttk.Label(state_panel, textvariable=self.log_page_note_var, style="Muted.TLabel", wraplength=420, justify="left").grid(row=1, column=0, sticky="w")

    def _build_settings_page(self) -> None:
        frame = ttk.Frame(self.page_container, style="App.TFrame")
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        self.page_frames["settings"] = frame

        note_panel = ttk.Frame(frame, style="Panel.TFrame", padding=10)
        note_panel.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        note_panel.columnconfigure(0, weight=1)
        ttk.Label(note_panel, text="参数设置", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        ttk.Label(note_panel, textvariable=self.settings_note_var, style="Muted.TLabel", wraplength=1100, justify="left").grid(row=1, column=0, sticky="w")

        content = ttk.Frame(frame, style="Panel.TFrame", padding=14)
        content.grid(row=1, column=0, sticky="nsew")
        for column in range(2):
            content.columnconfigure(column, weight=1)

        mode_card = ttk.LabelFrame(content, text="调度策略", style="Card.TLabelframe", padding=(12, 10))
        mode_card.grid(row=0, column=0, sticky="ew", padx=(0, 12), pady=(0, 12))
        self.mode_box = ttk.Combobox(mode_card, state="readonly", values=list(MODE_VALUES.keys()), textvariable=self.mode_var, width=18)
        self.mode_box.grid(row=0, column=0, sticky="w")

        charge_card = ttk.LabelFrame(content, text="补能策略", style="Card.TLabelframe", padding=(12, 10))
        charge_card.grid(row=0, column=1, sticky="ew", pady=(0, 12))
        self.charge_policy_box = ttk.Combobox(
            charge_card,
            state="readonly",
            values=list(config.CHARGE_POLICY_LABELS.values()),
            textvariable=self.charge_policy_var,
            width=18,
        )
        self.charge_policy_box.grid(row=0, column=0, sticky="w")

        scale_card = ttk.LabelFrame(content, text="场景规模", style="Card.TLabelframe", padding=(12, 10))
        scale_card.grid(row=1, column=0, sticky="ew", padx=(0, 12), pady=(0, 12))
        self.scale_box = ttk.Combobox(scale_card, state="readonly", values=list(SCALE_VALUES.keys()), textvariable=self.scale_var, width=18)
        self.scale_box.grid(row=0, column=0, sticky="w")

        prob_card = ttk.LabelFrame(content, text="任务概率", style="Card.TLabelframe", padding=(12, 10))
        prob_card.grid(row=1, column=1, sticky="ew", pady=(0, 12))
        self.probability_box = ttk.Combobox(
            prob_card,
            state="readonly",
            values=["0.015", "0.030", "0.050", "0.100", "0.150", "0.200"],
            textvariable=self.probability_var,
            width=18,
        )
        self.probability_box.grid(row=0, column=0, sticky="w")

        delay_card = ttk.LabelFrame(content, text="算法延迟", style="Card.TLabelframe", padding=(12, 10))
        delay_card.grid(row=2, column=0, sticky="ew", padx=(0, 12), pady=(0, 12))
        self.delay_box = ttk.Spinbox(delay_card, from_=0, to=10, textvariable=self.delay_var, width=8, justify="center")
        self.delay_box.grid(row=0, column=0, sticky="w")

        speed_card = ttk.LabelFrame(content, text="每次推进 Tick", style="Card.TLabelframe", padding=(12, 10))
        speed_card.grid(row=2, column=1, sticky="ew", pady=(0, 12))
        self.speed_box = ttk.Spinbox(speed_card, from_=1, to=10, textvariable=self.speed_var, width=8, justify="center")
        self.speed_box.grid(row=0, column=0, sticky="w")

        action_panel = ttk.Frame(content, style="Panel.TFrame")
        action_panel.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        action_panel.columnconfigure(0, weight=1)
        ttk.Button(action_panel, text="应用参数", style="Primary.TButton", command=self._apply_settings).grid(row=0, column=0, sticky="w")

    def _build_footer(self) -> None:
        footer = ttk.Frame(self, style="Panel.TFrame", padding=(18, 12))
        footer.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 18))
        footer.columnconfigure(4, weight=1)

        self.run_button = ttk.Button(footer, textvariable=self.run_button_text, style="Primary.TButton", command=self._toggle_run)
        self.run_button.grid(row=0, column=0, padx=(0, 8))
        ttk.Button(footer, text="单步执行", command=self._step_once).grid(row=0, column=1, padx=8)
        ttk.Button(footer, text="重置系统", command=self._reset_session).grid(row=0, column=2, padx=8)

        ttk.Label(footer, textvariable=self.footer_status_var, style="Muted.TLabel").grid(row=0, column=4, sticky="w", padx=(18, 0))
        ttk.Label(
            footer,
            text="快捷键：空格 开始/暂停 | 右方向键 单步 | R 重置 | Q 退出",
            style="Muted.TLabel",
        ).grid(row=0, column=5, sticky="e")

    def _build_tree(
        self,
        parent: ttk.Frame,
        columns: Tuple[str, ...],
        headings: Tuple[str, ...],
        widths: Tuple[int, ...],
    ) -> tuple[ttk.Frame, ttk.Treeview]:
        wrapper = ttk.Frame(parent, style="Panel.TFrame")
        wrapper.columnconfigure(0, weight=1)
        wrapper.rowconfigure(0, weight=1)

        tree = ttk.Treeview(wrapper, columns=columns, show="headings", selectmode="browse")
        tree.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(wrapper, orient="vertical", command=tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        tree.configure(yscrollcommand=scrollbar.set)

        for column, heading, width in zip(columns, headings, widths):
            tree.heading(column, text=heading)
            tree.column(column, width=width, anchor="center", stretch=True)

        return wrapper, tree

    def _build_map_legend_panel(self, parent: ttk.Frame) -> None:
        legend_items = [
            ("仓库", PALETTE["warehouse"]),
            ("补能站", PALETTE["charge"]),
            ("待分配任务", TASK_COLORS[config.TASK_STATUS_PENDING]),
            ("执行中任务", TASK_COLORS[config.TASK_STATUS_RUNNING]),
            ("超时任务", TASK_COLORS[config.TASK_STATUS_OVERDUE]),
            ("空闲车辆", STATUS_COLORS[config.VehicleStatus.IDLE]),
            ("行驶车辆", STATUS_COLORS[config.VehicleStatus.MOVING]),
            ("补能车辆", STATUS_COLORS[config.VehicleStatus.CHARGING]),
        ]
        for index, (text, color) in enumerate(legend_items):
            item = ttk.Frame(parent, style="PanelAlt.TFrame")
            item.grid(row=index // 2, column=index % 2, sticky="w", padx=(0, 10), pady=(0, 4))
            swatch = tk.Canvas(item, width=14, height=14, bg=PALETTE["panel_alt"], highlightthickness=0, bd=0)
            swatch.grid(row=0, column=0, padx=(0, 6))
            swatch.create_rectangle(1, 1, 13, 13, fill=color, outline=color)
            ttk.Label(item, text=text, style="PanelMuted.TLabel").grid(row=0, column=1, sticky="w")

        road_frame = ttk.Frame(parent, style="PanelAlt.TFrame")
        road_frame.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Label(road_frame, text="道路层级", style="PanelMuted.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 10))
        road_items = [
            ("主干道", "arterial"),
            ("联络道", "collector"),
            ("补能走廊", "charging"),
        ]
        for index, (text, road_type) in enumerate(road_items, start=1):
            style = ROAD_STYLE[road_type]
            swatch = tk.Canvas(road_frame, width=32, height=12, bg=PALETTE["panel_alt"], highlightthickness=0, bd=0)
            swatch.grid(row=0, column=index * 2 - 1, padx=(0, 4))
            dash = style["dash"] if style["dash"] is not None else ()
            swatch.create_line(2, 6, 30, 6, fill=style["color"], width=style["width"], dash=dash)
            ttk.Label(road_frame, text=text, style="PanelMuted.TLabel").grid(row=0, column=index * 2, sticky="w", padx=(0, 10))

    def _build_readonly_text(self, parent: ttk.Frame, height: int, background: str, foreground: str) -> tk.Text:
        text = tk.Text(
            parent,
            wrap="word",
            height=height,
            bg=background,
            fg=foreground,
            relief="flat",
            borderwidth=0,
            padx=10,
            pady=8,
            font=(self.font_family, 10),
        )
        text.config(state="disabled")
        return text

    def _build_quick_nav_button(self, parent: ttk.Frame, text: str, page_id: str, row: int, column: int) -> None:
        ttk.Button(parent, text=text, command=lambda target=page_id: self._show_page(target)).grid(
            row=row,
            column=column,
            sticky="ew",
            padx=(0 if column == 0 else 6, 0 if column == 1 else 6),
            pady=(0, 8),
        )

    def _bind_events(self) -> None:
        self.bind("<space>", lambda _event: self._toggle_run())
        self.bind("<Right>", lambda _event: self._step_once())
        self.bind("<r>", lambda _event: self._reset_session())
        self.bind("<R>", lambda _event: self._reset_session())
        self.bind("<q>", lambda _event: self._on_close())
        self.bind("<Q>", lambda _event: self._on_close())
        self.overview_trend_canvas.bind("<Configure>", lambda _event: self._schedule_refresh())
        self.overview_charge_canvas.bind("<Configure>", lambda _event: self._schedule_refresh())
        self.map_canvas.bind("<Configure>", lambda _event: self._schedule_refresh())
        self.network_hotspot_canvas.bind("<Configure>", lambda _event: self._schedule_refresh())
        self.charge_detail_canvas.bind("<Configure>", lambda _event: self._schedule_refresh())
        self.charge_mix_canvas.bind("<Configure>", lambda _event: self._schedule_refresh())

    def run(self) -> None:
        self.mainloop()

    def refresh_all(self) -> None:
        self._refresh_header()
        self._refresh_footer()
        self._refresh_overview()
        self._refresh_network_page()
        self._refresh_charging_page()
        self._refresh_operations_page()
        self._refresh_logs()
        self._refresh_settings_page()
        self._refresh_run_button()
        self._refresh_pending = False

    def _refresh_header(self) -> None:
        summary = self.session.get_summary()
        temporal = self.session.get_temporal_profile()
        state_text = "运行中" if self.session.running else "已结束" if self.session.finished else "已暂停"
        self.header_status_var.set(
            f"状态：{state_text}  |  Tick：{summary.tick}/{self.session.settings.max_tick}  |  "
            f"时间：{temporal['display_time']}  |  "
            f"任务态势：{temporal['task_phase_label']} / {temporal['task_intensity_label']}  |  "
            f"调度：{self.session.dispatcher.mode_label}  |  "
            f"补能：{config.CHARGE_POLICY_LABELS[self.session.settings.charge_policy]}  |  "
            f"算法延迟：{self.session.settings.thinking_delay} Tick"
        )

    def _refresh_footer(self) -> None:
        summary = self.session.get_summary()
        self.footer_status_var.set(
            f"当前页：{PAGE_LABELS[self.current_page]}  |  "
            f"算法状态：{self.session.dispatcher.get_status_line(summary.tick)}"
        )

    def _refresh_overview(self) -> None:
        summary = self.session.get_summary()
        temporal = self.session.get_temporal_profile()
        charge_summary = self._draw_charge_pressure(self.overview_charge_canvas, compact=True)
        self._draw_trend_chart(self.overview_trend_canvas)

        self.overview_title_var.set(
            f"{temporal['display_time']} | {temporal['day_part']} | {temporal['task_phase_label']}"
        )
        self.overview_note_var.set(
            f"调度 {self.session.dispatcher.mode_label} | 补能 {config.CHARGE_POLICY_LABELS[self.session.settings.charge_policy]} | "
            f"{config.CHARGE_POLICY_DESCRIPTIONS[self.session.settings.charge_policy]} 当前异步状态："
            f"{self.session.dispatcher.get_status_line(summary.tick)}"
        )
        self.overview_health_var.set(
            f"已完成 {summary.completed_tasks}，超时 {summary.overdue_tasks}，"
            f"空闲车辆 {summary.idle_vehicles}，行驶车辆 {summary.moving_vehicles}，"
            f"补能/排队 {summary.charging_vehicles}/{summary.queued_vehicles}。"
        )
        self.charge_preview_var.set(charge_summary)

        self._refresh_kpis()
        self._update_text_widget(self.overview_log_text, self.session.get_recent_logs(10))

    def _refresh_network_page(self) -> None:
        summary = self.session.get_summary()
        temporal = self.session.get_temporal_profile()
        district_count = len(getattr(self.session.world, "city_districts", []))
        charge_count = len(self.session.world.network.get_all_nodes_by_type("charge"))
        edge_counts: Dict[str, int] = {}
        for road_type in self.session.world.network.edge_types.values():
            edge_counts[road_type] = edge_counts.get(road_type, 0) + 1
        self.map_time_title_var.set(f"{temporal['display_time']} | {temporal['day_part']}")
        self.map_time_phase_var.set(
            f"任务态势：{temporal['task_phase_label']} / {temporal['task_intensity_label']} x{temporal['task_phase_weight']:.2f}"
        )
        self.map_time_note_var.set(str(temporal["task_phase_description"]))

        hotspot_text = self._district_task_snapshot()
        self.network_summary_var.set(
            f"当前调度策略：{self.session.dispatcher.mode_label}\n"
            f"当前补能策略：{config.CHARGE_POLICY_LABELS[self.session.settings.charge_policy]}\n"
            f"城市片区：{district_count} 个，补能站：{charge_count} 个\n"
            f"主干道 {edge_counts.get('arterial', 0)} | 联络道 {edge_counts.get('collector', 0)} | 补能走廊 {edge_counts.get('charging', 0)}\n"
            f"当前时段：{temporal['task_phase_label']}，权重系数 x{temporal['task_phase_weight']:.2f}\n"
            f"片区热点：{hotspot_text}\n"
            f"当前异步状态：{self.session.dispatcher.get_status_line(summary.tick)}"
        )
        self.network_health_var.set(
            f"任务：待分配 {summary.pending_tasks} / 执行中 {summary.running_tasks} / 已完成 {summary.completed_tasks} / 超时 {summary.overdue_tasks}\n"
            f"车辆：空闲 {summary.idle_vehicles} / 行驶 {summary.moving_vehicles} / 补能 {summary.charging_vehicles} / 排队 {summary.queued_vehicles} / 返回 {summary.returning_vehicles}"
        )

        self._draw_world_map(self.map_canvas)
        self._draw_hotspot_chart(self.network_hotspot_canvas)
        self._update_text_widget(self.network_log_text, self.session.get_recent_logs(12))

    def _refresh_charging_page(self) -> None:
        summary = self.session.get_summary()
        charge_summary = self._draw_charge_pressure(self.charge_detail_canvas, compact=False)
        rows = self.session.get_charge_station_rows()
        stats = self.session.get_charge_network_stats()
        busiest = rows[0]["station_label"] if rows else "-"
        policy_label = config.CHARGE_POLICY_LABELS[self.session.settings.charge_policy]
        if self.session.settings.charge_policy == config.ChargePolicy.OPTIMAL:
            strategy_text = (
                "负载均衡补能综合距离、排队长度、在途车辆和重定位成本，引导补能需求在站点间均衡分布，"
                "降低单站峰值压力与持续排队风险。"
            )
        else:
            strategy_text = (
                "最近站点补能以车辆到站距离为主要依据，能够快速完成补能决策；高峰期需关注单站车辆集中接入，"
                "避免排队规模和压力峰值被持续放大。"
            )
        self.charge_strategy_var.set(
            f"{policy_label}\n{strategy_text}"
        )
        self.charge_detail_var.set(
            f"{charge_summary}\n"
            f"当前共有 {len(rows)} 个补能站，补能中 {summary.charging_vehicles} 辆，排队中 {summary.queued_vehicles} 辆。"
            f" 压力最高站点：{busiest}，占全网压力 {stats['peak_share']:.0%}。"
        )
        self.charge_live_var.set(
            f"当前活跃站点 {stats['active_station_count']}/{stats['station_count']}，"
            f"排队站点 {stats['queue_station_count']} 个，高压站点 {stats['overload_station_count']} 个。\n"
            f"平均等待 {stats['avg_wait_ticks']:.1f} Tick，压力标准差 {stats['pressure_std']:.2f}，"
            f"当前补能需求总量 {stats['charge_demand_count']}。"
        )
        self._draw_charge_mix_chart(self.charge_mix_canvas)
        self._fill_tree(
            self.charge_tree,
            [
                {
                    "station": str(row["station_label"]),
                    "occupancy": str(row["occupancy"]),
                    "queue": str(row["waiting"]),
                    "inbound": str(row["inbound"]),
                    "pressure": str(row["pressure_text"]),
                    "level": self._pressure_level_text(float(row["pressure_score"])),
                    "wait": str(row["wait_text"]),
                }
                for row in rows
            ],
        )

    def _refresh_operations_page(self) -> None:
        summary = self.session.get_summary()
        self.operations_summary_var.set(
            f"当前任务总数 {summary.total_tasks}。此页专门用于查看任务和车辆，不再与地图和补能图抢空间。"
        )
        self._fill_tree(self.task_tree, self.session.get_task_rows())
        self._fill_tree(self.vehicle_tree, self.session.get_vehicle_rows())

    def _refresh_logs(self) -> None:
        summary = self.session.get_summary()
        lines = self.session.get_recent_logs(26)
        self._update_text_widget(self.log_text, lines)
        self.log_page_note_var.set(
            f"最近日志窗口显示 {len(lines)} 条事件。当前 Tick {summary.tick}，"
            f"调度器状态为 {self.session.dispatcher.get_status_line(summary.tick)}。"
        )

    def _refresh_settings_page(self) -> None:
        self.settings_note_var.set(
            "这里单独管理配置参数，避免主界面长期挤占空间。修改调度策略、补能策略、规模、任务概率或算法延迟后，"
            "点击“应用参数”会按新配置重建仿真。"
        )

    def _refresh_kpis(self) -> None:
        summary = self.session.get_summary()
        temporal = self.session.get_temporal_profile()
        charging_load = summary.charging_vehicles + summary.queued_vehicles
        values = {
            "tick": (f"{summary.tick}/{self.session.settings.max_tick}", "物理世界持续推进，不因求解阻塞"),
            "task_phase": (
                temporal["task_phase_label"],
                f"{temporal['display_time']} | {temporal['task_intensity_label']} x{temporal['task_phase_weight']:.2f}",
            ),
            "revenue": (f"{summary.total_revenue:.1f}", "任务基础收益 + 提前完成奖励"),
            "penalty": (
                f"{summary.total_penalty:.1f}",
                f"漏单 {summary.missed_task_penalty:.1f} / 迟到 {summary.late_delivery_penalty:.1f}",
            ),
            "score": (f"{summary.total_score:.1f}", "累计收益 - 累计惩罚"),
            "pending": (str(summary.pending_tasks), "等待云端调度"),
            "running": (str(summary.running_tasks), "车辆正在执行配送"),
            "completed": (str(summary.completed_tasks), "已顺利完成的任务"),
            "overdue": (str(summary.overdue_tasks), "已触发超时惩罚"),
            "charging": (str(charging_load), f"补能中 {summary.charging_vehicles} / 排队中 {summary.queued_vehicles}"),
        }
        for key, (value, note) in values.items():
            self.kpi_cards[key]["value"].config(text=value)
            self.kpi_cards[key]["note"].config(text=note)

    def _draw_world_map(self, canvas: tk.Canvas) -> None:
        canvas.delete("all")
        width = max(canvas.winfo_width(), 700)
        height = max(canvas.winfo_height(), 560)
        pad_x = 36
        pad_y = 32
        plot_width = width - 2 * pad_x
        plot_height = height - 2 * pad_y
        canvas.create_rectangle(0, 0, width, height, fill=PALETTE["panel_alt"], outline="")

        world = self.session.world
        charge_rows = {int(row["station_id"]): row for row in self.session.get_charge_station_rows()}
        if not world.network.node_positions:
            return

        x_values = [position[0] for position in world.network.node_positions.values()]
        y_values = [position[1] for position in world.network.node_positions.values()]
        min_x = min(x_values)
        max_x = max(x_values)
        min_y = min(y_values)
        max_y = max(y_values)
        span_x = max(1.0, max_x - min_x)
        span_y = max(1.0, max_y - min_y)
        scale = min(plot_width / span_x, plot_height / span_y)
        offset_x = pad_x + (plot_width - span_x * scale) / 2 - min_x * scale
        offset_y = pad_y + (plot_height - span_y * scale) / 2 - min_y * scale

        def project(x: float, y: float) -> Tuple[float, float]:
            return (
                offset_x + x * scale,
                offset_y + y * scale,
            )

        self._draw_district_backgrounds(canvas, project, scale)

        edge_items: List[Tuple[int, int, str]] = []
        for node_u, neighbors in world.network.adj_list.items():
            for node_v in neighbors:
                if node_u >= node_v:
                    continue
                edge_items.append((node_u, node_v, world.network.get_edge_type(node_u, node_v)))

        edge_order = {"local": 0, "collector": 1, "charging": 2, "arterial": 3}
        edge_items.sort(key=lambda item: edge_order.get(item[2], 0))

        for node_u, node_v, road_type in edge_items:
            x1_raw, y1_raw = world.network.node_positions[node_u]
            x2_raw, y2_raw = world.network.node_positions[node_v]
            x1, y1 = project(x1_raw, y1_raw)
            x2, y2 = project(x2_raw, y2_raw)
            style = ROAD_STYLE.get(road_type, ROAD_STYLE["local"])
            dash = style["dash"] if style["dash"] is not None else ()
            canvas.create_line(x1, y1, x2, y2, fill=style["color"], width=style["width"], dash=dash)

        active_tasks_by_node: Dict[int, List[str]] = {}
        for task in world.get_all_tasks():
            if task.status in {config.TASK_STATUS_PENDING, config.TASK_STATUS_RUNNING, config.TASK_STATUS_OVERDUE}:
                active_tasks_by_node.setdefault(task.target_node_id, []).append(task.status)

        for node_id, (x_raw, y_raw) in world.network.node_positions.items():
            x, y = project(x_raw, y_raw)
            node_type = world.network.get_node_type(node_id)

            if node_type == "warehouse":
                points = (x, y - 24, x - 22, y + 20, x + 22, y + 20)
                canvas.create_polygon(points, fill=PALETTE["warehouse"], outline="white", width=2)
                canvas.create_text(x, y + 6, text="仓库", fill="white", font=(self.font_family, 10, "bold"))
                continue

            if node_type == "charge":
                charge_row = charge_rows.get(node_id, {})
                pressure_score = float(charge_row.get("pressure_score", 0.0))
                level_text = self._pressure_level_text(pressure_score)
                halo_color = self._pressure_level_color(pressure_score)
                halo_size = 24 + min(16, pressure_score * 2.0)
                waiting = int(charge_row.get("waiting", 0))
                inbound = int(charge_row.get("inbound", 0))
                charging = int(charge_row.get("charging", 0))

                canvas.create_oval(
                    x - halo_size,
                    y - halo_size,
                    x + halo_size,
                    y + halo_size,
                    outline=halo_color,
                    width=3,
                )
                if pressure_score >= 4.0:
                    canvas.create_oval(
                        x - halo_size - 6,
                        y - halo_size - 6,
                        x + halo_size + 6,
                        y + halo_size + 6,
                        outline=halo_color,
                        width=1,
                    )
                canvas.create_rectangle(x - 16, y - 16, x + 16, y + 16, fill=PALETTE["charge"], outline="white", width=2)
                canvas.create_text(x, y - 1, text="C", fill="white", font=(self.font_family, 11, "bold"))
                callout_lines = [
                    f"CS{node_id}  {level_text}",
                    f"{charging}/{config.MAX_SLOTS}  Q{waiting}  I{inbound}",
                ]
                self._draw_map_callout(
                    canvas,
                    x,
                    y,
                    width,
                    height,
                    halo_color,
                    callout_lines,
                )
                continue

            task_statuses = active_tasks_by_node.get(node_id, [])
            if config.TASK_STATUS_OVERDUE in task_statuses:
                color = TASK_COLORS[config.TASK_STATUS_OVERDUE]
            elif config.TASK_STATUS_RUNNING in task_statuses:
                color = TASK_COLORS[config.TASK_STATUS_RUNNING]
            elif config.TASK_STATUS_PENDING in task_statuses:
                color = TASK_COLORS[config.TASK_STATUS_PENDING]
            else:
                color = PALETTE["node"]

            is_active = bool(task_statuses)
            radius = 12 if is_active else 7
            outline_width = 2 if is_active else 1
            canvas.create_oval(x - radius, y - radius, x + radius, y + radius, fill=color, outline="white", width=outline_width)
            if is_active:
                canvas.create_text(x, y, text=f"{node_id}", fill="white", font=(self.font_family, 9, "bold"))
            elif world.network.get_node_degree(node_id) >= 6:
                canvas.create_text(
                    x,
                    y + 16,
                    text=f"N{node_id}",
                    fill=PALETTE["muted"],
                    font=(self.font_family, 7, "bold"),
                )
            if task_statuses:
                badge_color = color
                canvas.create_oval(x + 8, y - 18, x + 24, y - 2, fill=badge_color, outline="white", width=1)
                canvas.create_text(x + 16, y - 10, text=str(len(task_statuses)), fill="white", font=(self.font_family, 7, "bold"))

        vehicle_positions = self._build_vehicle_display_positions(project)

        for vehicle in world.get_all_vehicles():
            if vehicle.path:
                route_points: List[float] = []
                px, py = vehicle_positions.get(vehicle.vehicle_id, project(*world.get_vehicle_position(vehicle.vehicle_id)))
                route_points.extend([px, py])
                for node_id in vehicle.path[1:]:
                    x_raw, y_raw = world.network.node_positions[node_id]
                    px, py = project(x_raw, y_raw)
                    route_points.extend([px, py])
                if len(route_points) >= 4:
                    canvas.create_line(
                        *route_points,
                        fill=STATUS_COLORS.get(vehicle.status, PALETTE["vehicle_idle"]),
                        width=2,
                        dash=(5, 3),
                    )

        for vehicle in world.get_all_vehicles():
            x, y = vehicle_positions.get(vehicle.vehicle_id, project(*world.get_vehicle_position(vehicle.vehicle_id)))
            color = STATUS_COLORS.get(vehicle.status, PALETTE["vehicle_idle"])
            battery_pct = vehicle.battery / config.MAX_BATTERY * 100
            outline = PALETTE["danger"] if battery_pct < 30 else "white"
            canvas.create_oval(x - 12, y - 12, x + 12, y + 12, fill=color, outline=outline, width=2)
            canvas.create_text(
                x,
                y,
                text=f"V{vehicle.vehicle_id}",
                fill="white",
                font=(self.font_family, 7, "bold"),
            )
            show_battery_badge = (
                vehicle.status != config.VehicleStatus.IDLE
                or vehicle.assigned_task is not None
                or battery_pct < 55
            )
            if show_battery_badge:
                badge_x1, badge_y1 = x - 16, y + 14
                badge_x2, badge_y2 = x + 16, y + 26
                canvas.create_rectangle(badge_x1, badge_y1, badge_x2, badge_y2, fill=PALETTE["panel"], outline=color, width=1)
                canvas.create_text(
                    x,
                    y + 20,
                    text=f"{battery_pct:.0f}%",
                    fill=PALETTE["text"],
                    font=(self.font_family, 7, "bold"),
                )

    def _draw_district_backgrounds(
        self,
        canvas: tk.Canvas,
        project,
        scale: float,
    ) -> None:
        districts = getattr(self.session.world, "city_districts", [])
        for district in districts:
            center_x, center_y = district["center"]
            px, py = project(float(center_x), float(center_y))
            radius_x = float(district["radius_x"]) * scale
            radius_y = float(district["radius_y"]) * scale
            fill_color = str(district.get("color", PALETTE["accent_soft"]))
            canvas.create_oval(
                px - radius_x,
                py - radius_y,
                px + radius_x,
                py + radius_y,
                fill=fill_color,
                outline="",
            )
            text_id = canvas.create_text(
                px - radius_x + 14,
                py - radius_y + 14,
                text=str(district["name"]),
                fill=PALETTE["muted"],
                anchor="nw",
                font=(self.font_family, 9, "bold"),
            )
            bbox = canvas.bbox(text_id)
            if bbox is not None:
                rect_id = canvas.create_rectangle(
                    bbox[0] - 4,
                    bbox[1] - 2,
                    bbox[2] + 4,
                    bbox[3] + 2,
                    fill=PALETTE["panel"],
                    outline="",
                )
                canvas.tag_lower(rect_id, text_id)

    def _draw_map_callout(
        self,
        canvas: tk.Canvas,
        x: float,
        y: float,
        width: float,
        height: float,
        outline_color: str,
        lines: List[str],
    ) -> None:
        label_x, label_y, anchor, direction = self._map_callout_anchor(x, y, width, height)
        text_items: List[int] = []
        text_gap = 12
        start_y = label_y - (len(lines) - 1) * text_gap / 2

        for index, line in enumerate(lines):
            text_items.append(
                canvas.create_text(
                    label_x,
                    start_y + index * text_gap,
                    text=line,
                    anchor=anchor,
                    fill=PALETTE["text"],
                    font=(self.font_family, 8, "bold" if index == 0 else "normal"),
                )
            )

        bboxes = [canvas.bbox(item_id) for item_id in text_items]
        valid_boxes = [bbox for bbox in bboxes if bbox is not None]
        if not valid_boxes:
            return
        left = min(bbox[0] for bbox in valid_boxes)
        top = min(bbox[1] for bbox in valid_boxes)
        right = max(bbox[2] for bbox in valid_boxes)
        bottom = max(bbox[3] for bbox in valid_boxes)
        rect_id = canvas.create_rectangle(
            left - 5,
            top - 3,
            right + 5,
            bottom + 3,
            fill=PALETTE["panel"],
            outline=outline_color,
            width=1,
        )
        for text_item in text_items:
            canvas.tag_raise(text_item, rect_id)

        connector_end_x = (left - 5) if anchor == "w" else (right + 5)
        connector_end_y = (top + bottom) / 2
        canvas.create_line(
            x + direction * 16,
            y,
            connector_end_x,
            connector_end_y,
            fill=outline_color,
            width=1,
        )

    def _map_callout_anchor(self, x: float, y: float, width: float, height: float) -> Tuple[float, float, str, int]:
        horizontal = 1 if x < width * 0.56 else -1
        vertical = -1 if y > height * 0.62 else 1
        label_x = x + horizontal * 34
        label_y = y + vertical * 14
        anchor = "w" if horizontal > 0 else "e"
        return label_x, label_y, anchor, horizontal

    def _build_vehicle_display_positions(self, project) -> Dict[int, Tuple[float, float]]:
        world = self.session.world
        grouped: Dict[Tuple[str, int], List[object]] = {}
        display_positions: Dict[int, Tuple[float, float]] = {}

        for vehicle in world.get_all_vehicles():
            should_group = vehicle.edge_progress <= 0.0
            if should_group:
                grouped.setdefault(("node", vehicle.current_node_id), []).append(vehicle)
            else:
                display_positions[vehicle.vehicle_id] = project(*world.get_vehicle_position(vehicle.vehicle_id))

        for (_group_type, node_id), vehicles in grouped.items():
            base_x, base_y = project(*world.network.node_positions[node_id])
            node_type = world.network.get_node_type(node_id)
            if len(vehicles) == 1 and node_type == "normal":
                display_positions[vehicles[0].vehicle_id] = (base_x, base_y)
                continue

            if node_type == "charge":
                radius = 34
            elif node_type == "warehouse":
                radius = 28
            else:
                radius = 20

            offsets = self._radial_offsets(len(vehicles), radius)
            for vehicle, (dx, dy) in zip(sorted(vehicles, key=lambda item: item.vehicle_id), offsets):
                display_positions[vehicle.vehicle_id] = (base_x + dx, base_y + dy)

        return display_positions

    def _radial_offsets(self, count: int, radius: float) -> List[Tuple[float, float]]:
        if count <= 1:
            return [(0.0, 0.0)]
        offsets: List[Tuple[float, float]] = []
        for index in range(count):
            angle = (math.tau / count) * index - math.pi / 2
            offsets.append((math.cos(angle) * radius, math.sin(angle) * radius))
        return offsets

    def _draw_trend_chart(self, canvas: tk.Canvas) -> None:
        canvas.delete("all")
        width = max(canvas.winfo_width(), 440)
        height = max(canvas.winfo_height(), 260)
        canvas.create_rectangle(0, 0, width, height, fill=PALETTE["panel_alt"], outline="")

        ticks = list(self.session.history["tick"])
        pending = list(self.session.history["pending"])
        running = list(self.session.history["running"])
        completed = list(self.session.history["completed"])
        overdue = list(self.session.history["overdue"])

        if len(ticks) < 2:
            canvas.create_text(
                width / 2,
                height / 2,
                text="等待更多 Tick 数据后显示任务流转趋势",
                fill=PALETTE["muted"],
                font=(self.font_family, 11),
            )
            return

        left, top, right, bottom = 48, 24, width - 18, height - 42
        canvas.create_line(left, bottom, right, bottom, fill=PALETTE["line"], width=1)
        canvas.create_line(left, top, left, bottom, fill=PALETTE["line"], width=1)

        max_y = max(1, *(pending + running + completed + overdue))
        min_tick = ticks[0]
        max_tick = ticks[-1]
        tick_span = max(1, max_tick - min_tick)

        for index in range(5):
            y_value = max_y * index / 4
            y = bottom - (bottom - top) * index / 4
            canvas.create_line(left, y, right, y, fill=PALETTE["line"], dash=(2, 4))
            canvas.create_text(left - 10, y, text=f"{y_value:.0f}", anchor="e", fill=PALETTE["muted"], font=(self.font_family, 9))

        canvas.create_text(left, bottom + 18, text=str(min_tick), anchor="w", fill=PALETTE["muted"], font=(self.font_family, 9))
        canvas.create_text(right, bottom + 18, text=str(max_tick), anchor="e", fill=PALETTE["muted"], font=(self.font_family, 9))

        self._draw_series(canvas, ticks, pending, min_tick, tick_span, max_y, left, top, right, bottom, TASK_COLORS[config.TASK_STATUS_PENDING])
        self._draw_series(canvas, ticks, running, min_tick, tick_span, max_y, left, top, right, bottom, TASK_COLORS[config.TASK_STATUS_RUNNING])
        self._draw_series(canvas, ticks, completed, min_tick, tick_span, max_y, left, top, right, bottom, TASK_COLORS[config.TASK_STATUS_COMPLETED])
        self._draw_series(canvas, ticks, overdue, min_tick, tick_span, max_y, left, top, right, bottom, TASK_COLORS[config.TASK_STATUS_OVERDUE])

        legend = [
            ("待分配", TASK_COLORS[config.TASK_STATUS_PENDING]),
            ("执行中", TASK_COLORS[config.TASK_STATUS_RUNNING]),
            ("已完成", TASK_COLORS[config.TASK_STATUS_COMPLETED]),
            ("超时", TASK_COLORS[config.TASK_STATUS_OVERDUE]),
        ]
        x = left
        for text, color in legend:
            canvas.create_line(x, top - 10, x + 18, top - 10, fill=color, width=3)
            canvas.create_text(x + 24, top - 10, text=text, anchor="w", fill=PALETTE["text"], font=(self.font_family, 9))
            x += 84

    def _draw_charge_pressure(self, canvas: tk.Canvas, compact: bool) -> str:
        canvas.delete("all")
        width = max(canvas.winfo_width(), 320)
        height = max(canvas.winfo_height(), 240)
        canvas.create_rectangle(0, 0, width, height, fill=PALETTE["panel_alt"], outline="")

        rows = self.session.get_charge_station_rows()
        if not rows:
            canvas.create_text(
                width / 2,
                height / 2,
                text="当前场景暂无补能站数据",
                fill=PALETTE["muted"],
                font=(self.font_family, 11),
            )
            return "当前场景暂无补能站数据。"

        max_pressure = max(1.0, max(float(row["pressure_score"]) for row in rows))
        top = 24
        bar_left = 92
        bar_right = width - 18
        row_gap = 58 if compact else 72

        for index, row in enumerate(rows):
            y = top + index * row_gap
            pressure = float(row["pressure_score"])
            level = self._pressure_level_text(pressure)
            color = self._pressure_level_color(pressure)
            ratio = pressure / max_pressure
            fill_right = bar_left + ratio * max(40, bar_right - bar_left)

            canvas.create_text(18, y - 12, text=str(row["station_label"]), anchor="w", fill=PALETTE["text"], font=(self.font_family, 10, "bold"))
            canvas.create_text(18, y + 10, text=level, anchor="w", fill=color, font=(self.font_family, 9, "bold"))
            canvas.create_rectangle(bar_left, y - 12, bar_right, y + 12, fill="#e7e1d5", outline="")
            canvas.create_rectangle(bar_left, y - 12, fill_right, y + 12, fill=color, outline="")

            text_color = "white" if ratio > 0.32 else PALETTE["text"]
            canvas.create_text(
                bar_left + 6,
                y,
                text=f"压力 {row['pressure_text']}",
                anchor="w",
                fill=text_color,
                font=(self.font_family, 9, "bold"),
            )
            if compact:
                detail_text = f"充{row['occupancy']} | 队{row['waiting']} | 来{row['inbound']} | 等待 {row['wait_text']}"
            else:
                detail_text = f"补能 {row['occupancy']} | 排队 {row['waiting']} | 在途 {row['inbound']} | 预计等待 {row['wait_text']}"
            canvas.create_text(
                bar_left,
                y + 24,
                text=detail_text,
                anchor="w",
                fill=PALETTE["muted"],
                font=(self.font_family, 9),
            )

        top_row = rows[0]
        if self.session.settings.charge_policy == config.ChargePolicy.OPTIMAL:
            strategy_phrase = "最优策略会综合距离、排队长度和在途压力，优先绕开高压站。"
        else:
            strategy_phrase = "最近策略只看距离，拥堵时更容易把车辆继续压到同一站点。"
        return (
            f"当前策略：{config.CHARGE_POLICY_LABELS[self.session.settings.charge_policy]}。"
            f"{strategy_phrase} 最拥堵站点：{top_row['station_label']}（{self._pressure_level_text(float(top_row['pressure_score']))}，"
            f"排队 {top_row['waiting']}，在途 {top_row['inbound']}）。"
        )

    def _draw_hotspot_chart(self, canvas: tk.Canvas) -> None:
        canvas.delete("all")
        width = max(canvas.winfo_width(), 320)
        height = max(canvas.winfo_height(), 220)
        canvas.create_rectangle(0, 0, width, height, fill=PALETTE["panel_alt"], outline="")

        rows = self.session.get_district_rows()
        if not rows:
            canvas.create_text(
                width / 2,
                height / 2,
                text="当前没有活跃任务热点",
                fill=PALETTE["muted"],
                font=(self.font_family, 11),
            )
            return

        max_active = max(1, max(int(row["active"]) for row in rows))
        top = 22
        row_gap = max(28, min(42, (height - 32) // max(1, len(rows))))
        bar_left = 128
        bar_right = width - 20

        for index, row in enumerate(rows):
            y = top + index * row_gap
            color = str(row["color"])
            ratio = int(row["active"]) / max_active
            fill_right = bar_left + ratio * max(50, bar_right - bar_left)
            canvas.create_text(
                16,
                y - 8,
                text=str(row["district"]),
                anchor="w",
                fill=PALETTE["text"],
                font=(self.font_family, 10, "bold"),
            )
            canvas.create_text(
                16,
                y + 10,
                text=f"{row['kind_label']} | 运行 {row['running']} | 超时 {row['overdue']}",
                anchor="w",
                fill=PALETTE["muted"],
                font=(self.font_family, 8),
            )
            canvas.create_rectangle(bar_left, y - 10, bar_right, y + 10, fill="#ebe5d8", outline="")
            canvas.create_rectangle(bar_left, y - 10, fill_right, y + 10, fill=color, outline="")
            canvas.create_text(
                bar_right,
                y,
                text=f"{int(row['active'])} 单 | 占比 {float(row['share']):.0%}",
                anchor="e",
                fill=PALETTE["text"],
                font=(self.font_family, 8, "bold"),
            )

    def _draw_charge_mix_chart(self, canvas: tk.Canvas) -> None:
        canvas.delete("all")
        width = max(canvas.winfo_width(), 320)
        height = max(canvas.winfo_height(), 210)
        canvas.create_rectangle(0, 0, width, height, fill=PALETTE["panel_alt"], outline="")

        rows = self.session.get_charge_station_rows()
        if not rows:
            canvas.create_text(
                width / 2,
                height / 2,
                text="当前没有补能站数据",
                fill=PALETTE["muted"],
                font=(self.font_family, 11),
            )
            return

        stats = self.session.get_charge_network_stats()
        legend_items = [
            ("补能中", PALETTE["ok"]),
            ("排队中", PALETTE["warn"]),
            ("在途中", PALETTE["vehicle_moving"]),
        ]
        x = 14
        for text, color in legend_items:
            canvas.create_rectangle(x, 12, x + 10, 22, fill=color, outline=color)
            canvas.create_text(x + 16, 17, text=text, anchor="w", fill=PALETTE["muted"], font=(self.font_family, 8))
            x += 84

        canvas.create_text(
            width - 16,
            17,
            text=f"峰值占比 {stats['peak_share']:.0%}",
            anchor="e",
            fill=PALETTE["text"],
            font=(self.font_family, 9, "bold"),
        )

        max_load = max(1, max(int(row["charging"]) + int(row["waiting"]) + int(row["inbound"]) for row in rows))
        top = 48
        row_gap = max(24, min(34, (height - 64) // max(1, len(rows))))
        bar_left = 88
        bar_right = width - 20

        for index, row in enumerate(rows):
            y = top + index * row_gap
            charging = int(row["charging"])
            waiting = int(row["waiting"])
            inbound = int(row["inbound"])
            total = max(1, charging + waiting + inbound)
            width_span = max(40, bar_right - bar_left)
            charging_right = bar_left + width_span * charging / max_load
            waiting_right = charging_right + width_span * waiting / max_load
            inbound_right = waiting_right + width_span * inbound / max_load

            canvas.create_text(
                14,
                y,
                text=str(row["station_label"]),
                anchor="w",
                fill=PALETTE["text"],
                font=(self.font_family, 9, "bold"),
            )
            canvas.create_rectangle(bar_left, y - 9, bar_right, y + 9, fill="#ebe5d8", outline="")
            if charging > 0:
                canvas.create_rectangle(bar_left, y - 9, charging_right, y + 9, fill=PALETTE["ok"], outline="")
            if waiting > 0:
                canvas.create_rectangle(charging_right, y - 9, waiting_right, y + 9, fill=PALETTE["warn"], outline="")
            if inbound > 0:
                canvas.create_rectangle(waiting_right, y - 9, inbound_right, y + 9, fill=PALETTE["vehicle_moving"], outline="")
            canvas.create_text(
                bar_right,
                y,
                text=f"{charging}/{waiting}/{inbound}  压力 {row['pressure_text']}",
                anchor="e",
                fill=PALETTE["text"],
                font=(self.font_family, 8, "bold"),
            )

    def _draw_series(
        self,
        canvas: tk.Canvas,
        ticks: Iterable[int],
        values: Iterable[int],
        min_tick: int,
        tick_span: int,
        max_y: int,
        left: int,
        top: int,
        right: int,
        bottom: int,
        color: str,
    ) -> None:
        tick_list = list(ticks)
        value_list = list(values)
        points: List[float] = []
        width = right - left
        height = bottom - top
        for tick, value in zip(tick_list, value_list):
            x = left + (tick - min_tick) / tick_span * width
            y = bottom - (value / max_y) * height
            points.extend([x, y])

        if len(points) >= 4:
            canvas.create_line(*points, fill=color, width=2.4, smooth=True)
        if points:
            x_last, y_last = points[-2], points[-1]
            canvas.create_oval(x_last - 3, y_last - 3, x_last + 3, y_last + 3, fill=color, outline=color)

    def _fill_tree(self, tree: ttk.Treeview, rows: List[Dict[str, str]]) -> None:
        tree.delete(*tree.get_children())
        for row in rows:
            values = [row[column] for column in tree["columns"]]
            tree.insert("", "end", values=values)

    def _update_text_widget(self, widget: tk.Text, lines: List[str]) -> None:
        widget.config(state="normal")
        widget.delete("1.0", "end")
        widget.insert("end", "\n".join(lines))
        widget.see("end")
        widget.config(state="disabled")

    def _district_task_snapshot(self) -> str:
        world = self.session.world
        counts: Dict[str, int] = {}
        for task in world.get_all_tasks():
            if task.status not in {config.TASK_STATUS_PENDING, config.TASK_STATUS_RUNNING, config.TASK_STATUS_OVERDUE}:
                continue
            district_name = world.network.get_node_region_name(task.target_node_id) or "其他片区"
            counts[district_name] = counts.get(district_name, 0) + 1

        if not counts:
            return "当前没有活跃任务"

        top_items = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:3]
        return "；".join(f"{name} {count}单" for name, count in top_items)

    def _pressure_level_text(self, pressure_score: float) -> str:
        if pressure_score >= 8.0:
            return "高压"
        if pressure_score >= 4.0:
            return "中压"
        return "通畅"

    def _pressure_level_color(self, pressure_score: float) -> str:
        if pressure_score >= 8.0:
            return PALETTE["danger"]
        if pressure_score >= 4.0:
            return PALETTE["warn"]
        return PALETTE["ok"]

    def _show_page(self, page_id: str) -> None:
        if page_id not in self.page_frames:
            return
        self.current_page = page_id
        self.page_frames[page_id].tkraise()
        self._update_nav_styles()
        self._schedule_refresh()

    def _update_nav_styles(self) -> None:
        for page_id, button in self.nav_buttons.items():
            active = page_id == self.current_page
            button.configure(
                bg=PALETTE["nav_active"] if active else PALETTE["nav_idle"],
                fg=PALETTE["nav_text_active"] if active else PALETTE["nav_text"],
                activebackground=PALETTE["nav_active"] if active else PALETTE["nav_idle"],
                activeforeground=PALETTE["nav_text_active"] if active else PALETTE["nav_text"],
            )

    def _refresh_run_button(self) -> None:
        if self.session.finished:
            self.run_button_text.set("仿真已结束")
            self.run_button.state(["disabled"])
            return
        self.run_button.state(["!disabled"])
        self.run_button_text.set("暂停运行" if self.session.running else "继续运行")

    def _toggle_run(self) -> None:
        self.session.toggle_running()
        self.refresh_all()

    def _step_once(self) -> None:
        self.session.pause()
        self.session.step_once()
        self.refresh_all()

    def _reset_session(self) -> None:
        was_running = self.session.running
        self.session.settings.auto_start = was_running
        self.session.reset(note="手动重置仿真。")
        self._sync_setting_widgets()
        self.refresh_all()

    def _apply_settings(self) -> None:
        target_mode = MODE_VALUES[self.mode_var.get()]
        target_charge_policy = next(
            policy
            for policy, label in config.CHARGE_POLICY_LABELS.items()
            if label == self.charge_policy_var.get()
        )
        target_scale = SCALE_VALUES.get(self.scale_var.get(), self.scale_var.get())
        target_delay = max(0, int(self.delay_var.get()))
        target_speed = max(1, int(self.speed_var.get()))
        target_probability = min(1.0, max(0.0, float(self.probability_var.get())))

        settings_changed = (
            target_mode != self.session.settings.dispatch_mode
            or target_charge_policy != self.session.settings.charge_policy
            or target_scale != self.session.settings.scale
            or target_delay != self.session.settings.thinking_delay
            or abs(target_probability - self.session.settings.task_probability) > 1e-9
        )
        was_running = self.session.running
        self.session.settings.ticks_per_cycle = target_speed

        if settings_changed:
            self.session.settings.dispatch_mode = target_mode
            self.session.settings.charge_policy = target_charge_policy
            self.session.settings.scale = target_scale
            self.session.settings.thinking_delay = target_delay
            self.session.settings.task_probability = target_probability
            self.session.settings.auto_start = was_running
            self.session.reset(note="参数已更新，仿真已按新配置重建。")
        else:
            self.session.set_ticks_per_cycle(target_speed)
            self.session.add_log(f"显示推进速度调整为每次 {target_speed} Tick。")

        self.refresh_all()

    def _sync_setting_widgets(self) -> None:
        self.mode_var.set(MODE_LABELS[self.session.settings.dispatch_mode])
        self.charge_policy_var.set(config.CHARGE_POLICY_LABELS[self.session.settings.charge_policy])
        self.scale_var.set(config.label_scale(self.session.settings.scale))
        self.delay_var.set(self.session.settings.thinking_delay)
        self.speed_var.set(self.session.settings.ticks_per_cycle)
        self.probability_var.set(f"{self.session.settings.task_probability:.3f}")

    def _ui_loop(self) -> None:
        if self.session.running and not self.session.finished:
            self.session.advance_ticks(self.session.settings.ticks_per_cycle)
            self.refresh_all()
        elif self._refresh_pending:
            self.refresh_all()

        self._after_id = self.after(80, self._ui_loop)

    def _schedule_refresh(self) -> None:
        self._refresh_pending = True

    def _on_close(self) -> None:
        if self._after_id is not None:
            self.after_cancel(self._after_id)
            self._after_id = None
        self.session.close()
        self.destroy()
