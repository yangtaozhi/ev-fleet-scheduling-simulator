from typing import Any


# ===================== 全局时间配置 =====================
GLOBAL_TICK: int = 0
SIMULATION_DAY_MINUTES: int = 24 * 60
MAX_TICK: int = SIMULATION_DAY_MINUTES * 2


# ===================== 地图路网配置 =====================
CANVAS_WIDTH: int = 960
CANVAS_HEIGHT: int = 720
MIN_NODE_DISTANCE: int = 86
MIN_CS_DISTANCE: int = 150
CONNECTION_MAX_DIST: int = 250
MAX_GENERATE_ATTEMPTS: int = 500

# 补能站优先分布在外围与中腰区域，尽量避免与任务点重叠。
LOCAL_NEIGHBOR_COUNT: int = 3
GATEWAY_NEIGHBOR_COUNT: int = 2
WAREHOUSE_NEIGHBOR_COUNT: int = 5
CHARGE_NEIGHBOR_COUNT: int = 4
DISTRICT_CROSS_LINK_COUNT: int = 2
CHARGE_STATION_MIN_WAREHOUSE_DISTANCE: int = 165
CHARGE_STATION_NODE_CLEARANCE: int = 82
CHARGE_STATION_REGIONS = (
    (0.14, 0.20),
    (0.32, 0.14),
    (0.68, 0.14),
    (0.86, 0.20),
    (0.12, 0.50),
    (0.88, 0.50),
    (0.16, 0.80),
    (0.50, 0.86),
    (0.84, 0.80),
)
CHARGE_STATION_JITTER: int = 42

ROAD_TYPE_PRIORITY = {
    "local": 0,
    "collector": 1,
    "charging": 2,
    "arterial": 3,
}

DISTRICT_KIND_BASE_WEIGHTS = {
    "community": 1.00,
    "business": 1.18,
    "retail": 1.08,
    "industrial": 1.10,
    "hub": 1.25,
}

DISTRICT_KIND_LABELS = {
    "community": "社区片区",
    "business": "商务片区",
    "retail": "商业片区",
    "industrial": "工业片区",
    "hub": "物流枢纽",
}

DISTRICT_KIND_PHASE_MULTIPLIERS = {
    "deep_night": {
        "community": 0.45,
        "business": 0.30,
        "retail": 0.35,
        "industrial": 0.80,
        "hub": 0.55,
    },
    "morning_warmup": {
        "community": 1.10,
        "business": 0.95,
        "retail": 0.70,
        "industrial": 1.15,
        "hub": 1.10,
    },
    "morning_peak": {
        "community": 1.25,
        "business": 1.35,
        "retail": 0.85,
        "industrial": 1.05,
        "hub": 1.30,
    },
    "daytime_flat": {
        "community": 0.95,
        "business": 1.20,
        "retail": 1.10,
        "industrial": 1.05,
        "hub": 1.20,
    },
    "evening_peak": {
        "community": 1.15,
        "business": 0.85,
        "retail": 1.35,
        "industrial": 0.85,
        "hub": 1.15,
    },
    "night_cooldown": {
        "community": 0.80,
        "business": 0.40,
        "retail": 0.65,
        "industrial": 0.90,
        "hub": 0.85,
    },
}


# ===================== 车辆物理参数 =====================
MAX_LOAD: float = 1.0
MAX_BATTERY: float = 1000.0
INITIAL_BATTERY_RATIO: float = 0.82
SPEED: float = 5.0

# 提高耗电速度，确保中长程仿真中会真实触发补能。
C_BASE: float = 0.55
C_DRAG: float = 0.22

# 补能控制参数
R_CHARGE: float = 26.0
MAX_SLOTS: int = 2
CHARGE_TRIGGER_RATIO: float = 0.48
CHARGE_RELEASE_RATIO: float = 0.92
OPTIMAL_CHARGE_QUEUE_PENALTY_TICKS: int = 18
OPTIMAL_CHARGE_REPOSITION_WEIGHT: float = 0.75


# ===================== 任务评分参数 =====================
# 距离越短，收益折减越少；提前完成越多，奖励越高。
SCORE_BASE_REWARD_PER_TON: float = 180.0
GAMMA: float = 0.02
MIN_DISTANCE_REWARD_FACTOR: float = 0.15
ALPHA: float = 2.0
BETA: float = 3.0
PENALTY_BATTERY_DEPLETION: float = 1000.0
MISSED_TASK_PENALTY_BASE: float = 80.0
MISSED_TASK_PENALTY_PER_TON: float = 120.0


# ===================== 任务属性 =====================
TASK_ID_COUNTER: int = 0
MIN_TASK_WEIGHT: float = 0.001
TASK_WEIGHT_GENERATION_UNIT: str = "kg"
TASK_WEIGHT_TO_INTERNAL_SCALE: float = 0.001
TASK_WEIGHT_MEAN: float = 40.0
TASK_WEIGHT_STD: float = 20.0
TASK_WEIGHT_MIN: float = 10.0
TASK_WEIGHT_MAX: float = 150.0

# 兼容旧代码：内部仍使用“吨”作为载重单位。
WEIGHT_MEAN: float = TASK_WEIGHT_MEAN * TASK_WEIGHT_TO_INTERNAL_SCALE
WEIGHT_STD: float = TASK_WEIGHT_STD * TASK_WEIGHT_TO_INTERNAL_SCALE
SPLIT_THRESHOLD: float = 1.0

# 任务时限公式
DEADLINE_PER_PIXEL: float = 0.8
SAFE_MARGIN: int = 25


# ===================== 时间与任务涌现配置 =====================
TASK_TIME_PHASES = {
    "deep_night": (0, 300),
    "morning_warmup": (300, 420),
    "morning_peak": (420, 540),
    "daytime_flat": (540, 1020),
    "evening_peak": (1020, 1200),
    "night_cooldown": (1200, 1440),
}

TASK_PHASE_WEIGHT_VALUES = {
    "deep_night": 0.22,
    "morning_warmup": 0.90,
    "morning_peak": 3.80,
    "daytime_flat": 1.55,
    "evening_peak": 3.40,
    "night_cooldown": 0.75,
}

TASK_PHASE_LABELS = {
    "deep_night": "深夜低谷",
    "morning_warmup": "清晨预热",
    "morning_peak": "早高峰",
    "daytime_flat": "白天平峰",
    "evening_peak": "晚高峰",
    "night_cooldown": "夜间回落",
}

TASK_PHASE_INTENSITY_LABELS = {
    "deep_night": "低谷期",
    "morning_warmup": "升温期",
    "morning_peak": "高峰期",
    "daytime_flat": "平峰期",
    "evening_peak": "高峰期",
    "night_cooldown": "回落期",
}

TASK_PHASE_DAY_PARTS = {
    "deep_night": "深夜",
    "morning_warmup": "清晨",
    "morning_peak": "早晨",
    "daytime_flat": "白天",
    "evening_peak": "傍晚",
    "night_cooldown": "夜间",
}

TASK_PHASE_DESCRIPTIONS = {
    "deep_night": "夜间订单稀疏，主要是零散补货任务。",
    "morning_warmup": "城市开始苏醒，任务需求逐步升温。",
    "morning_peak": "通勤与生鲜配送叠加，任务快速涌现。",
    "daytime_flat": "白天订单稳定，是主力配送区间。",
    "evening_peak": "晚高峰与商超补货叠加，需求再次抬升。",
    "night_cooldown": "夜间需求回落，仍有少量补货与返仓任务。",
}

# 兼容旧命名
TIME_WEIGHTS = TASK_TIME_PHASES
TIME_WEIGHT_VALUES = TASK_PHASE_WEIGHT_VALUES

NODE_DEGREE_CATEGORIES = {
    "high": (8, float("inf")),
    "medium": (4, 8),
    "low": (0, 4),
}
NODE_WEIGHT_VALUES = {
    "high": 3.0,
    "medium": 1.5,
    "low": 0.3,
}

BASE_TASK_PROB: float = 0.020
MAX_TASKS_PER_TICK: int = 4


# ===================== 异步调度保护机制 =====================
IDLE_RELOCATION_TICKS: int = 8
SNAPSHOT_REFRESH_NEW_TASKS: int = 2
SNAPSHOT_REFRESH_NEW_IDLE_VEHICLES: int = 2
MAX_SNAPSHOT_REFRESH_PER_JOB: int = 2
REJECTION_COOLDOWN_TICKS: int = 6
TASK_REJECTION_PRIORITY_WEIGHT: float = 35.0
HIGH_REJECTION_WINDOW: int = 5
HIGH_REJECTION_RATE: float = 0.35
MIN_ADAPTIVE_THINKING_DELAY: int = 1


# ===================== 状态常量 =====================
TASK_STATUS_PENDING = "待分配"
TASK_STATUS_RUNNING = "执行中"
TASK_STATUS_COMPLETED = "已完成"
TASK_STATUS_OVERDUE = "超时"


class VehicleStatus:
    IDLE = "空闲"
    MOVING = "行驶中"
    CHARGING = "补能中"
    RETURNING = "返回中"
    QUEUING = "排队中"


class ChargePolicy:
    NEAREST = "nearest"
    OPTIMAL = "optimal"


SCALE_LABELS = {
    "small": "小型场景",
    "medium": "中型场景",
    "large": "大型场景",
}

TASK_STATUS_LABELS = {
    TASK_STATUS_PENDING: "待分配",
    TASK_STATUS_RUNNING: "执行中",
    TASK_STATUS_COMPLETED: "已完成",
    TASK_STATUS_OVERDUE: "超时",
}

VEHICLE_STATUS_LABELS = {
    VehicleStatus.IDLE: "空闲",
    VehicleStatus.MOVING: "行驶中",
    VehicleStatus.CHARGING: "补能中",
    VehicleStatus.RETURNING: "返回中",
    VehicleStatus.QUEUING: "排队中",
}

CHARGE_POLICY_LABELS = {
    ChargePolicy.NEAREST: "最近站点补能",
    ChargePolicy.OPTIMAL: "负载均衡补能",
}

CHARGE_POLICY_DESCRIPTIONS = {
    ChargePolicy.NEAREST: "最近站点补能以车辆当前位置到站距离为主要依据，优先接入最近可用补能站点。",
    ChargePolicy.OPTIMAL: "负载均衡补能综合距离、排队长度、占用槽位和重定位成本，选择全网负载更均衡的补能站点。",
}


def get_day_index(tick: int) -> int:
    return tick // SIMULATION_DAY_MINUTES + 1


def get_minute_of_day(tick: int) -> int:
    return tick % SIMULATION_DAY_MINUTES


def format_clock(minute_of_day: int) -> str:
    hours = minute_of_day // 60
    minutes = minute_of_day % 60
    return f"{hours:02d}:{minutes:02d}"


def format_sim_time(tick: int) -> str:
    return f"Day {get_day_index(tick)} {format_clock(get_minute_of_day(tick))}"


def get_task_phase_key(tick: int) -> str:
    minute_of_day = get_minute_of_day(tick)
    for phase_key, (start_minute, end_minute) in TASK_TIME_PHASES.items():
        if start_minute <= minute_of_day < end_minute:
            return phase_key
    return "night_cooldown"


def get_task_phase_weight(tick: int) -> float:
    return TASK_PHASE_WEIGHT_VALUES[get_task_phase_key(tick)]


def get_task_phase_label(tick: int) -> str:
    return TASK_PHASE_LABELS[get_task_phase_key(tick)]


def get_task_phase_intensity_label(tick: int) -> str:
    return TASK_PHASE_INTENSITY_LABELS[get_task_phase_key(tick)]


def get_day_part_label(tick: int) -> str:
    return TASK_PHASE_DAY_PARTS[get_task_phase_key(tick)]


def get_task_phase_description(tick: int) -> str:
    return TASK_PHASE_DESCRIPTIONS[get_task_phase_key(tick)]


def label_task_status(status: str) -> str:
    return TASK_STATUS_LABELS.get(status, status)


def label_vehicle_status(status: str) -> str:
    return VEHICLE_STATUS_LABELS.get(status, status)


def label_scale(scale: str) -> str:
    return SCALE_LABELS.get(scale, scale)


def get_temporal_profile(tick: int) -> dict[str, Any]:
    phase_key = get_task_phase_key(tick)
    minute_of_day = get_minute_of_day(tick)
    return {
        "tick": tick,
        "day_index": get_day_index(tick),
        "minute_of_day": minute_of_day,
        "clock": format_clock(minute_of_day),
        "display_time": format_sim_time(tick),
        "day_part": TASK_PHASE_DAY_PARTS[phase_key],
        "task_phase_key": phase_key,
        "task_phase_label": TASK_PHASE_LABELS[phase_key],
        "task_intensity_label": TASK_PHASE_INTENSITY_LABELS[phase_key],
        "task_phase_weight": TASK_PHASE_WEIGHT_VALUES[phase_key],
        "task_phase_description": TASK_PHASE_DESCRIPTIONS[phase_key],
    }
