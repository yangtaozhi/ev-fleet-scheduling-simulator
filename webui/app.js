const PAGE_TITLES = {
  overview: "运营总览",
  network: "路网监测",
  charging: "补能调度",
  operations: "任务明细",
  analytics: "运力调度",
  logs: "运行日志",
  settings: "系统配置",
};

const UI_COLORS = {
  text: "#1e2c38",
  muted: "#667684",
  teal: "#176b72",
  navy: "#253f63",
  ok: "#2f8068",
  warn: "#c9903b",
  danger: "#c85d4c",
  warehouse: "#253f63",
  station: "#4f8a68",
  normalNode: "#92a1a8",
  pendingTask: "#c9903b",
  runningTask: "#176b72",
  roadLocal: "#d2c6b6",
  roadCollector: "#aebdc2",
  roadCharging: "#4f8a68",
  roadArterial: "#657985",
};

const STRATEGY_STYLE = {
  base: {
    color: UI_COLORS.navy,
    soft: "rgba(37, 63, 99, 0.07)",
  },
  optimized: {
    color: UI_COLORS.teal,
    soft: "rgba(23, 107, 114, 0.07)",
  },
};

const REFRESH_INTERVAL_MS = 700;
const TREND_CHART_WINDOW_TICKS = 120;
const TREND_CHART_Y_HEADROOM = 1.18;

const DISPATCH_MODE_LABELS = {
  nearest_first: "邻近优先",
  heaviest_first: "重载优先",
  "Nearest-First": "邻近优先",
  "Heaviest-First": "重载优先",
  "最近任务优先": "邻近优先",
  "最大任务优先": "重载优先",
};

const SCALE_LABELS = {
  small: "小型场景",
  medium: "中型场景",
  large: "大型场景",
};

const STATUS_TONE = {
  "已完成": "ok",
  "通畅": "ok",
  "空闲": "ok",
  "执行中": "active",
  "行驶中": "active",
  "补能中": "active",
  "待分配": "warn",
  "排队中": "warn",
  "返回中": "warn",
  "超时": "danger",
  "高压": "danger",
};

const ROAD_STYLE = {
  local: { color: UI_COLORS.roadLocal, width: 1.4, dash: "" },
  collector: { color: UI_COLORS.roadCollector, width: 2.2, dash: "" },
  charging: { color: UI_COLORS.roadCharging, width: 2.2, dash: "5 5" },
  arterial: { color: UI_COLORS.roadArterial, width: 3.5, dash: "" },
};

const state = {
  activePage: "overview",
  data: null,
  lastTick: -1,
  settingsReady: false,
  inFlight: false,
  toastTimer: null,
  chargePolicyComparison: null,
  chargePolicyComparisonKey: "",
  chargePolicyComparisonInFlight: false,
  chargePolicyComparisonErrorKey: "",
  dispatchPolicyComparison: null,
  dispatchPolicyComparisonKey: "",
  dispatchPolicyComparisonInFlight: false,
  dispatchPolicyComparisonErrorKey: "",
  trendCharts: new Map(),
};

const mapRuntime = {
  controller: null,
  frame: null,
  chargeRows: [],
  districtRows: [],
  taskRows: [],
  nodeMap: new Map(),
  chargeMap: new Map(),
  taskMap: new Map(),
  vehicleDisplay: new Map(),
  previousVehicleDisplay: new Map(),
  lastFrameTime: performance.now(),
  animationId: null,
  hovered: null,
  selected: null,
  layers: {
    vehicles: true,
    busyVehiclesOnly: false,
    tasks: true,
    pendingTasksOnly: true,
    chargingStations: true,
    districtHeatmap: true,
  },
};

document.addEventListener("DOMContentLoaded", () => {
  bindNavigation();
  bindControls();
  refreshState(true);
  window.setInterval(() => refreshState(false), REFRESH_INTERVAL_MS);
});

function bindNavigation() {
  document.querySelectorAll("[data-page-target]").forEach((button) => {
    button.addEventListener("click", () => showPage(button.dataset.pageTarget));
  });
}

function bindControls() {
  const entityPanelClose = document.getElementById("entity-panel-close");
  if (entityPanelClose) {
    entityPanelClose.addEventListener("click", hideEntityDetailsPanel);
  }

  document.getElementById("action-toggle").addEventListener("click", (event) => {
    runControlAction("toggle", event.currentTarget, "运行状态已更新");
  });

  document.getElementById("action-step").addEventListener("click", (event) => {
    runControlAction("step", event.currentTarget, "运行时钟已推进 1 个 Tick");
  });

  document.getElementById("action-reset").addEventListener("click", (event) => {
    runControlAction("reset", event.currentTarget, "运行环境已重置");
  });

  document.getElementById("settings-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const submitButton = event.currentTarget.querySelector("button[type='submit']");
    const payload = {
      scale: document.getElementById("field-scale").value,
      dispatch_mode: document.getElementById("field-dispatch-mode").value,
      charge_policy: document.getElementById("field-charge-policy").value,
      thinking_delay: Number(document.getElementById("field-thinking-delay").value),
      ticks_per_cycle: Number(document.getElementById("field-ticks-per-cycle").value),
      task_probability: Number(document.getElementById("field-task-probability").value),
    };
    await runAsyncButton(submitButton, "应用中...", async () => {
      await postJson("/api/settings", payload);
      await refreshState(true);
      showToast("配置已应用，运行状态已刷新");
    });
  });
}

async function runControlAction(action, button, successMessage) {
  await runAsyncButton(button, "处理中...", async () => {
    await postJson("/api/control", { action });
    await refreshState(true);
    showToast(successMessage);
  }, { restoreText: action !== "toggle" });
}

async function runAsyncButton(button, busyText, task, options = {}) {
  const { restoreText = true } = options;
  const originalText = button ? button.textContent : "";
  if (button) {
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    button.textContent = busyText;
  }
  try {
    await task();
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    document.getElementById("sidebar-client-status").textContent = `操作失败: ${message}`;
    showToast(`操作失败: ${message}`, "danger");
  } finally {
    if (button) {
      button.disabled = false;
      button.removeAttribute("aria-busy");
      if (restoreText) {
        button.textContent = originalText;
      } else if (state.data) {
        renderHeader(state.data);
      }
    }
    if (state.data) {
      renderHeader(state.data);
    }
  }
}

function showPage(pageId) {
  const previousPage = state.activePage;
  if (previousPage === "network" && pageId !== "network") {
    stopNetworkMapAnimation();
  }
  state.activePage = pageId;
  document.querySelectorAll("[data-page]").forEach((page) => {
    page.classList.toggle("active", page.dataset.page === pageId);
  });
  document.querySelectorAll("[data-page-target]").forEach((button) => {
    button.classList.toggle("active", button.dataset.pageTarget === pageId);
  });
  document.getElementById("header-title").textContent = PAGE_TITLES[pageId] || "客户端";
  const workspace = document.querySelector(".workspace");
  if (workspace) {
    workspace.scrollTop = 0;
  }
  if (state.data) {
    renderActivePage(state.data);
  }
}

async function refreshState(force = false) {
  if (state.inFlight && !force) {
    return;
  }
  state.inFlight = true;
  try {
    const response = await fetch("/api/state", { cache: "no-store" });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    const data = await response.json();
    document.getElementById("sidebar-client-status").textContent = "本地运行服务连接正常";

    const tickChanged = data.summary.tick !== state.lastTick;
    state.data = data;
    state.lastTick = data.summary.tick;

    renderHeader(data);
    if (force || tickChanged || isRealtimeComparisonPage(state.activePage)) {
      renderActivePage(data);
    }
  } catch (error) {
    document.getElementById("sidebar-client-status").textContent = `本地运行服务连接失败: ${error.message}`;
  } finally {
    state.inFlight = false;
  }
}

function isRealtimeComparisonPage(pageId) {
  return pageId === "analytics" || pageId === "charging";
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || `HTTP ${response.status}`);
  }
  return data;
}

async function getJson(url) {
  const response = await fetch(url, { cache: "no-store" });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || `HTTP ${response.status}`);
  }
  return data;
}

function renderHeader(data) {
  const { runtime, temporal, settings } = data;
  const toggleButton = document.getElementById("action-toggle");
  const stepButton = document.getElementById("action-step");
  document.getElementById("sidebar-dispatcher-status").textContent = normalizeDispatchText(runtime.dispatcher_status);
  document.getElementById("hero-runtime").textContent = runtime.finished
    ? "已结束"
    : runtime.running
      ? "运行中"
      : "已暂停";
  document.getElementById("hero-time").textContent = temporal.display_time;
  document.getElementById("hero-phase").textContent = `${temporal.task_phase_label} / ${temporal.task_intensity_label}`;
  document.getElementById("hero-dispatch").textContent = formatStrategyPair(settings);
  toggleButton.textContent = runtime.finished ? "已结束" : runtime.running ? "暂停运行" : "继续运行";
  toggleButton.disabled = Boolean(runtime.finished);
  stepButton.disabled = Boolean(runtime.finished);
}

function formatStrategyPair(settings) {
  const dispatchLabel = normalizeDispatchLabel(settings.dispatch_mode_label || settings.dispatch_mode || "-");
  const chargingLabel = settings.charge_policy_label || settings.charge_policy || "-";
  return `${dispatchLabel} / ${chargingLabel}`;
}

function normalizeDispatchLabel(value) {
  const text = String(value ?? "-").trim();
  return DISPATCH_MODE_LABELS[text] || text;
}

function normalizeDispatchText(value) {
  return String(value ?? "-").replace(
    /Nearest-First|Heaviest-First|nearest_first|heaviest_first|最近任务优先|最大任务优先/g,
    (match) => normalizeDispatchLabel(match),
  );
}

function normalizeScaleLabel(value) {
  const text = String(value ?? "-").trim();
  return SCALE_LABELS[text] || text;
}

function normalizeScaleText(value) {
  return String(value ?? "-").replace(
    /规模=(small|medium|large)|场景规模切换为 (small|medium|large)\b/g,
    (match, initScale, changedScale) => {
      const scale = initScale || changedScale;
      return match.startsWith("规模=")
        ? `规模=${normalizeScaleLabel(scale)}`
        : `场景规模切换为 ${normalizeScaleLabel(scale)}`;
    },
  );
}

function buildComparisonKey(settings) {
  return [
    settings.scale,
    settings.dispatch_mode,
    settings.thinking_delay,
    settings.random_seed,
    settings.max_tick,
    Number(settings.task_probability || 0).toFixed(6),
  ].join("|");
}

function isComparisonCompleted(comparison) {
  return Boolean(
    comparison
    && (!comparison.status || comparison.status === "completed")
    && Array.isArray(comparison.rows)
    && comparison.rows.length > 0,
  );
}

function comparisonStatusLabel(comparison, pendingTitle) {
  if (comparison?.status === "error") {
    return {
      title: "策略对照计算异常",
      detail: comparison.error || comparison.message || "后台对照计算未能完成。",
    };
  }
  if (comparison?.status === "queued") {
    return {
      title: "策略对照已排队",
      detail: comparison.message || "后台正在等待运行同场景策略对照。",
    };
  }
  return {
    title: pendingTitle,
    detail: comparison?.message || "后台正在运行同场景策略对照，主监控数据会继续刷新。",
  };
}

async function ensureChargePolicyComparison(data) {
  if (!data || state.activePage !== "charging") {
    return;
  }
  const key = buildComparisonKey(data.settings);
  if (
    state.chargePolicyComparisonInFlight
    || (
      state.chargePolicyComparisonKey === key
      && isComparisonCompleted(state.chargePolicyComparison)
    )
  ) {
    return;
  }

  state.chargePolicyComparisonInFlight = true;
  try {
    const comparison = await getJson("/api/charge-policy-comparison");
    state.chargePolicyComparison = comparison;
    state.chargePolicyComparisonKey = key;
    state.chargePolicyComparisonErrorKey = "";
    if (state.activePage === "charging" && state.data) {
      renderCharging(state.data);
    }
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    if (state.chargePolicyComparisonErrorKey !== key) {
      showToast(`策略对照数据加载失败: ${message}`, "danger");
      state.chargePolicyComparisonErrorKey = key;
    }
  } finally {
    state.chargePolicyComparisonInFlight = false;
  }
}

async function ensureDispatchPolicyComparison(data) {
  if (!data || state.activePage !== "analytics") {
    return;
  }
  const key = buildComparisonKey(data.settings);
  if (
    state.dispatchPolicyComparisonInFlight
    || (
      state.dispatchPolicyComparisonKey === key
      && isComparisonCompleted(state.dispatchPolicyComparison)
    )
  ) {
    return;
  }

  state.dispatchPolicyComparisonInFlight = true;
  try {
    const comparison = await getJson("/api/dispatch-policy-comparison");
    state.dispatchPolicyComparison = comparison;
    state.dispatchPolicyComparisonKey = key;
    state.dispatchPolicyComparisonErrorKey = "";
    if (state.activePage === "analytics" && state.data) {
      renderAnalytics(state.data);
    }
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    if (state.dispatchPolicyComparisonErrorKey !== key) {
      showToast(`调度策略对照数据加载失败: ${message}`, "danger");
      state.dispatchPolicyComparisonErrorKey = key;
    }
  } finally {
    state.dispatchPolicyComparisonInFlight = false;
  }
}

function renderActivePage(data) {
  switch (state.activePage) {
    case "overview":
      renderOverview(data);
      break;
    case "network":
      renderNetwork(data);
      break;
    case "charging":
      renderCharging(data);
      break;
    case "operations":
      renderOperations(data);
      break;
    case "analytics":
      renderAnalytics(data);
      break;
    case "logs":
      renderLogs(data);
      break;
    case "settings":
      renderSettings(data);
      break;
    default:
      renderOverview(data);
      break;
  }
}

function renderOverview(data) {
  const { summary, temporal, runtime, charge_stats: chargeStats } = data;
  const totalTasks = Math.max(1, Number(summary.total_tasks || 0));
  const completionRate = Number(summary.completed_tasks || 0) / totalTasks;
  const backlog = Number(summary.pending_tasks || 0) + Number(summary.running_tasks || 0);
  const activeVehicles = Number(summary.moving_vehicles || 0)
    + Number(summary.charging_vehicles || 0)
    + Number(summary.queued_vehicles || 0)
    + Number(summary.returning_vehicles || 0);
  const health = getSystemHealth(data);
  const kpis = [
    { label: "系统状态", value: health.title, note: health.note, tone: health.tone },
    { label: "运行 Tick", value: `${summary.tick}/${data.settings.max_tick}`, note: "数字孪生环境持续推进，调度引擎异步返回决策结果", tone: "ok" },
    { label: "净得分", value: formatFloat(summary.total_score), note: `收益 ${formatFloat(summary.total_revenue)} / 惩罚 ${formatFloat(summary.total_penalty)}`, tone: "ok" },
    { label: "任务完成率", value: formatPercent(completionRate), note: `完成 ${summary.completed_tasks} / 总计 ${summary.total_tasks || 0}`, tone: "ok" },
    { label: "当前负荷", value: `${backlog} 单`, note: `待分配 ${summary.pending_tasks} / 执行中 ${summary.running_tasks}`, tone: backlog >= 12 ? "warn" : "ok" },
    { label: "活跃车辆", value: `${activeVehicles} 辆`, note: `行驶 ${summary.moving_vehicles} / 补能 ${summary.charging_vehicles} / 排队 ${summary.queued_vehicles}`, tone: "ok" },
    { label: "补能峰值", value: chargeStats.peak_station || "-", note: `全网补能压力占比 ${formatPercent(chargeStats.peak_share)}`, tone: chargeStats.peak_share > 0.5 ? "danger" : "ok" },
    { label: "超时任务", value: String(summary.overdue_tasks), note: summary.overdue_tasks > 0 ? "任务队列存在时效风险" : "当前无超时积压", tone: summary.overdue_tasks > 0 ? "danger" : "ok" },
  ];

  document.getElementById("overview-kpis").innerHTML = kpis.map((item) => `
    <article class="kpi-card ${escapeHtml(item.tone)}">
      <span>${escapeHtml(item.label)}</span>
      <strong>${escapeHtml(item.value)}</strong>
      <p>${escapeHtml(item.note)}</p>
    </article>
  `).join("");

  renderStatList("overview-summary", [
    ["当前时间", `${temporal.display_time} | ${temporal.day_part}`],
    ["需求态势", `${temporal.task_phase_label} / ${temporal.task_intensity_label} / 需求权重 x${Number(temporal.task_phase_weight).toFixed(2)}`],
    ["调度引擎", normalizeDispatchText(runtime.dispatcher_status)],
    ["补能网络", `活跃站点 ${chargeStats.active_station_count}/${chargeStats.station_count}，高压站点 ${chargeStats.overload_station_count} 个，平均等待 ${formatFloat(chargeStats.avg_wait_ticks)} Tick`],
  ]);

  renderTrendChart("trend-chart", data.history);
  renderLogsList("overview-logs", data.logs.slice(-10).reverse());
}

function renderNetwork(data) {
  const roadCounts = countRoadTypes(data.frame.edges || []);
  const { summary, temporal, runtime, charge_stats: chargeStats } = data;

  renderStatList("network-summary", [
    ["当前时段", `${temporal.display_time} | ${temporal.day_part} | ${temporal.task_intensity_label}`],
    ["调度状态", normalizeDispatchText(runtime.dispatcher_status)],
    ["道路层级", `主干道 ${roadCounts.arterial} / 联络道 ${roadCounts.collector} / 补能走廊 ${roadCounts.charging} / 普通道路 ${roadCounts.local}`],
    ["车辆状态", `空闲 ${summary.idle_vehicles} / 行驶 ${summary.moving_vehicles} / 返回 ${summary.returning_vehicles} / 补能 ${summary.charging_vehicles} / 排队 ${summary.queued_vehicles}`],
    ["补能压力", `峰值站点 ${chargeStats.peak_station}，占全网压力 ${formatPercent(chargeStats.peak_share)}`],
  ]);

  renderDistrictHotspots("district-hotspots", data.district_rows);
  renderDispatcherMonitor("dispatcher-monitor", runtime, data.frame, summary.tick, data.settings.thinking_delay);
  renderLogsList("network-logs", data.logs.slice(-12).reverse());
  renderNetworkMapCanvas("network-map", data.frame, data.charge_rows, data.district_rows);
  renderLegend(data.frame.districts || [], data.district_rows || []);
}

function renderCharging(data) {
  const { charge_stats: stats, charge_rows: rows, settings } = data;
  const strategyNote = settings.charge_policy === "optimal"
    ? "该策略综合距离、排队长度、在途车辆与重定位成本，重点控制单站峰值压力。"
    : "该策略以当前路网距离为主要依据，响应速度更快，但高峰期更容易形成站点集中负载。";

  renderStatList("charging-summary", [
    ["当前补能策略", settings.charge_policy_label],
    ["策略逻辑", strategyNote],
    ["活跃站点", `${stats.active_station_count}/${stats.station_count}`],
    ["排队与高压", `排队站点 ${stats.queue_station_count} 个，高压站点 ${stats.overload_station_count} 个`],
    ["峰值占比", `${stats.peak_station} / ${formatPercent(stats.peak_share)}`],
    ["平均等待", `${formatFloat(stats.avg_wait_ticks)} Tick`],
  ]);

  renderChargingChart("charging-chart", rows, stats);
  renderRealtimeStrategyPanel("strategy-comparison", getRealtimeComparisonPanel(data, "charge"), "charge");
  renderChargeTable("charging-table", rows);
}

function renderOperations(data) {
  renderTaskTable("task-table", data.task_rows, data.summary.tick);
  renderVehicleTable("vehicle-table", data.vehicle_rows);
}

function renderAnalytics(data) {
  const metrics = calculateSchedulerMetrics(data);
  renderSchedulerMetrics("scheduler-metrics", metrics);
  renderThroughputMetrics("throughput-metrics", data.summary, data.history);
  renderRealtimeStrategyPanel("dispatch-strategy-comparison", getRealtimeComparisonPanel(data, "dispatch"), "dispatch");
  renderNetworkEfficiency("network-efficiency", data);
  renderChargingMetrics("charging-metrics", data.charge_stats);
  renderSystemAlerts("system-alerts", data.summary, data.charge_stats);
}

function renderLogs(data) {
  renderLogsList("full-logs", data.logs.slice().reverse());
}

function renderSettings(data) {
  const { options, settings } = data;
  if (!state.settingsReady) {
    const scaleOptions = (options.scales || []).map((option) => {
      if (typeof option === "string") {
        return { value: option, label: normalizeScaleLabel(option) };
      }
      return { value: option.value, label: normalizeScaleLabel(option.label || option.value) };
    });
    fillSelect("field-scale", scaleOptions);
    fillSelect("field-dispatch-mode", options.dispatch_modes);
    fillSelect("field-charge-policy", options.charge_policies);
    state.settingsReady = true;
  }

  document.getElementById("field-scale").value = settings.scale;
  document.getElementById("field-dispatch-mode").value = settings.dispatch_mode;
  document.getElementById("field-charge-policy").value = settings.charge_policy;
  document.getElementById("field-thinking-delay").value = settings.thinking_delay;
  document.getElementById("field-ticks-per-cycle").value = settings.ticks_per_cycle;
  document.getElementById("field-task-probability").value = Number(settings.task_probability).toFixed(3);
}

function fillSelect(selectId, options) {
  const select = document.getElementById(selectId);
  select.innerHTML = options.map((option) => `
    <option value="${escapeHtml(option.value)}">${escapeHtml(normalizeOptionLabel(selectId, option))}</option>
  `).join("");
}

function normalizeOptionLabel(selectId, option) {
  const label = option.label || option.value;
  if (selectId === "field-dispatch-mode") {
    return normalizeDispatchLabel(label);
  }
  if (selectId === "field-scale") {
    return normalizeScaleLabel(label);
  }
  return label;
}

function renderStatList(containerId, items) {
  const container = document.getElementById(containerId);
  container.innerHTML = items.map(([label, value]) => `
    <div class="stat-item">
      <span>${escapeHtml(label)}</span>
      <strong>${escapeHtml(String(value))}</strong>
    </div>
  `).join("");
}

function renderDistrictHotspots(containerId, rows) {
  const container = document.getElementById(containerId);
  if (!rows.length) {
    container.innerHTML = `<div class="empty-state hotspot-empty">当前未形成高需求热点片区。</div>`;
    return;
  }

  container.innerHTML = rows.map((row) => `
    <div class="rank-item hotspot-card" style="--hotspot-color:${escapeHtml(row.color)}">
      <div class="hotspot-card-head">
        <span class="hotspot-kind">${escapeHtml(row.kind_label)}</span>
        <strong class="hotspot-share">${formatPercent(row.share)}</strong>
      </div>
      <div class="hotspot-card-body">
        <strong class="hotspot-district">${escapeHtml(row.district)}</strong>
        <span class="hotspot-active">${escapeHtml(row.active)} 单</span>
      </div>
      <div class="rank-bar">
        <div class="rank-bar-fill" style="width:${Math.max(8, row.share * 100)}%; background:${escapeHtml(row.color)}"></div>
      </div>
    </div>
  `).join("");
}

function renderLogsList(containerId, logs) {
  const container = document.getElementById(containerId);
  if (!logs.length) {
    container.innerHTML = `<div class="empty-state">当前暂无运行事件记录。</div>`;
    return;
  }
  container.innerHTML = logs.map((line) => `
    <div class="log-item">${escapeHtml(normalizeScaleText(line))}</div>
  `).join("");
}

function renderSimpleTable(containerId, rows, fields) {
  const container = document.getElementById(containerId);
  if (!rows.length) {
    container.innerHTML = `<tr><td colspan="${fields.length}">暂无数据</td></tr>`;
    return;
  }
  container.innerHTML = rows.map((row) => `
    <tr>${fields.map((field) => `<td>${escapeHtml(String(row[field] ?? "-"))}</td>`).join("")}</tr>
  `).join("");
}

function renderTaskTable(containerId, rows, currentTick) {
  const container = document.getElementById(containerId);
  if (!rows.length) {
    container.innerHTML = `<tr><td colspan="6">暂无任务队列数据</td></tr>`;
    return;
  }
  container.innerHTML = rows.map((row) => {
    const deadline = Number(row.deadline);
    const remaining = Number.isFinite(Number(row.remaining_tick))
      ? Number(row.remaining_tick)
      : Number.isFinite(deadline)
        ? deadline - currentTick
        : null;
    const urgency = row.urgency || taskUrgency(remaining, row.status);
    const rowClass = urgency === "overdue" || urgency === "urgent"
      ? "row-danger"
      : urgency === "watch"
        ? "row-watch"
        : "";
    const remainingText = remaining === null
      ? "-"
      : remaining < 0
        ? `超时 ${Math.abs(remaining)} Tick`
        : `${remaining} Tick`;
    return `
      <tr class="${rowClass}" data-task-row="${escapeHtml(row.task_id)}">
        <td>
          <div class="table-id-cell">
            <strong>${escapeHtml(row.task_id)}</strong>
            <span>接入 Tick ${escapeHtml(row.create_tick ?? "-")}</span>
          </div>
        </td>
        <td>${statusPill(row.status)}</td>
        <td>${escapeHtml(row.target_node_id ?? row.target)}</td>
        <td>${escapeHtml(row.weight)}</td>
        <td>${escapeHtml(row.deadline)}</td>
        <td><strong class="deadline-text ${urgency}">${escapeHtml(remainingText)}</strong></td>
      </tr>
    `;
  }).join("");
}

function renderVehicleTable(containerId, rows) {
  const container = document.getElementById(containerId);
  if (!rows.length) {
    container.innerHTML = `<tr><td colspan="5">暂无车辆运力数据</td></tr>`;
    return;
  }
  container.innerHTML = rows.map((row) => {
    const batteryRatio = Number.isFinite(Number(row.battery_ratio))
      ? Number(row.battery_ratio)
      : parseFloat(String(row.battery)) / 100;
    const battery = clamp(batteryRatio * 100, 0, 100);
    const danger = Number.isFinite(battery) && battery < 25;
    return `
      <tr class="${danger ? "row-danger" : ""}" data-vehicle-row="${escapeHtml(row.vehicle_id)}">
        <td>
          <div class="table-id-cell">
            <strong>${escapeHtml(row.vehicle_id)}</strong>
            <span>目标节点 ${escapeHtml(row.target || "-")}</span>
          </div>
        </td>
        <td>${statusPill(row.status)}</td>
        <td>
          <div class="battery-cell">
            <span>${escapeHtml(row.battery)}</span>
            <div class="battery-track"><div class="battery-fill" style="width:${clamp(battery || 0, 0, 100)}%"></div></div>
          </div>
        </td>
        <td>${escapeHtml(row.node)}</td>
        <td>${escapeHtml(row.task)}</td>
      </tr>
    `;
  }).join("");
}

function statusPill(status) {
  const text = String(status || "-");
  let className = STATUS_TONE[text] || "neutral";
  if (className === "neutral") {
    if (text.includes("完成") || text.includes("通畅") || text.includes("空闲")) className = "ok";
    if (text.includes("执行") || text.includes("行驶") || text.includes("补能")) className = "active";
    if (text.includes("待") || text.includes("排队") || text.includes("返回")) className = "warn";
    if (text.includes("超时") || text.includes("高压")) className = "danger";
  }
  return `<span class="status-pill ${className}">${escapeHtml(text)}</span>`;
}

function renderChargeTable(containerId, rows) {
  const container = document.getElementById(containerId);
  if (!rows.length) {
    container.innerHTML = `<tr><td colspan="7">暂无补能站点数据</td></tr>`;
    return;
  }

  container.innerHTML = rows.map((row) => `
    <tr>
      <td>${escapeHtml(row.station_label)}</td>
      <td>${escapeHtml(row.occupancy)}</td>
      <td>${escapeHtml(String(row.waiting))}</td>
      <td>${escapeHtml(String(row.inbound))}</td>
      <td>${escapeHtml(row.pressure_text)}</td>
      <td>${levelBadge(row.level)}</td>
      <td>${escapeHtml(row.wait_text)}</td>
    </tr>
  `).join("");
}

function renderTrendChart(containerId, history) {
  const container = document.getElementById(containerId);
  const ticks = (history?.tick || []).map((tick) => Number(tick));
  if (ticks.length < 2) {
    state.trendCharts.delete(containerId);
    container.innerHTML = `<div class="empty-state">等待更多运行 Tick 后生成趋势曲线。</div>`;
    return;
  }

  const series = [
    { key: "pending", color: UI_COLORS.pendingTask, label: "待分配" },
    { key: "running", color: UI_COLORS.ok, label: "执行中" },
    { key: "completed", color: UI_COLORS.teal, label: "已完成" },
    { key: "overdue", color: UI_COLORS.danger, label: "超时" },
  ];

  const width = 900;
  const height = 320;
  const left = 52;
  const right = 24;
  const top = 20;
  const bottom = 40;
  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;
  const lastTick = ticks[ticks.length - 1];
  const tickMax = Math.max(TREND_CHART_WINDOW_TICKS, Math.ceil(lastTick));
  const tickMin = Math.max(0, tickMax - TREND_CHART_WINDOW_TICKS);
  const visibleIndexes = getTrendVisibleIndexes(ticks, tickMin, tickMax);
  const runtime = ensureTrendChart(container, containerId, series, { width, height, left, right, top, bottom });
  const resetDetected = runtime.lastTick !== null
    && (lastTick < runtime.lastTick || ticks.length < runtime.lastHistoryLength);

  if (resetDetected) {
    runtime.yMax = 1;
  }

  const observedMax = Math.max(1, ...series.flatMap((item) => {
    const values = history[item.key] || [];
    return visibleIndexes.map((index) => Number(values[index] || 0));
  }));
  runtime.yMax = Math.max(runtime.yMax || 1, niceTrendChartMax(observedMax * TREND_CHART_Y_HEADROOM));
  runtime.lastTick = lastTick;
  runtime.lastHistoryLength = ticks.length;

  updateTrendGrid(container, {
    width,
    right,
    left,
    top,
    bottom,
    plotHeight,
    maxValue: runtime.yMax,
  });

  const scale = {
    left,
    top,
    plotWidth,
    plotHeight,
    tickMin,
    tickSpan: TREND_CHART_WINDOW_TICKS,
    maxValue: runtime.yMax,
  };

  series.forEach((item) => {
    const values = history[item.key] || [];
    const validIndexes = visibleIndexes.filter((index) => index < values.length);
    const linePath = buildStepLinePath(ticks, values, scale, validIndexes);
    const path = container.querySelector(`[data-series-path="${item.key}"]`);
    const marker = container.querySelector(`[data-series-point="${item.key}"]`);

    if (path) {
      path.setAttribute("d", linePath);
      path.style.display = linePath ? "" : "none";
    }

    if (marker && validIndexes.length) {
      const lastIndex = validIndexes[validIndexes.length - 1];
      const point = trendPointAt(ticks, values, lastIndex, scale);
      marker.setAttribute("cx", point.x.toFixed(2));
      marker.setAttribute("cy", point.y.toFixed(2));
      marker.style.display = "";
    } else if (marker) {
      marker.style.display = "none";
    }
  });

  const minLabel = container.querySelector('[data-role="tick-min"]');
  const maxLabel = container.querySelector('[data-role="tick-max"]');
  if (minLabel) minLabel.textContent = String(Math.round(tickMin));
  if (maxLabel) maxLabel.textContent = String(Math.round(tickMax));
}

function ensureTrendChart(container, containerId, series, dimensions) {
  const { width, height, left, right, top, bottom } = dimensions;
  let runtime = state.trendCharts.get(containerId);
  const existingSvg = container.querySelector(".trend-chart-svg");

  if (!runtime || !existingSvg) {
    const paths = series.map((item) => `
      <path data-series-path="${item.key}" fill="none" stroke="${item.color}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" opacity="0.95" />
      <circle data-series-point="${item.key}" r="4" fill="${item.color}" />
    `).join("");
    const legend = series.map((item, index) => `
      <g transform="translate(${left + index * 144}, ${height - 12})">
        <line x1="0" y1="0" x2="22" y2="0" stroke="${item.color}" stroke-width="4" />
        <text x="30" y="4" fill="${UI_COLORS.text}" font-size="12">${item.label}</text>
      </g>
    `).join("");

    container.innerHTML = `
      <svg class="trend-chart-svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" aria-label="任务流转趋势图">
        <g data-role="grid"></g>
        <line x1="${left}" y1="${top}" x2="${left}" y2="${height - bottom}" stroke="#988a78" />
        <line x1="${left}" y1="${height - bottom}" x2="${width - right}" y2="${height - bottom}" stroke="#988a78" />
        <g data-role="series">${paths}</g>
        <text data-role="tick-min" x="${left}" y="${height - 18}" fill="${UI_COLORS.muted}" font-size="11"></text>
        <text data-role="tick-max" x="${width - right}" y="${height - 18}" text-anchor="end" fill="${UI_COLORS.muted}" font-size="11"></text>
        <g data-role="legend">${legend}</g>
      </svg>
    `;
    runtime = { yMax: 1, lastTick: null, lastHistoryLength: 0 };
    state.trendCharts.set(containerId, runtime);
  }

  return runtime;
}

function updateTrendGrid(container, scale) {
  const grid = container.querySelector('[data-role="grid"]');
  if (!grid) {
    return;
  }

  grid.innerHTML = Array.from({ length: 5 }, (_, index) => {
    const value = scale.maxValue * index / 4;
    const y = scale.top + scale.plotHeight - scale.plotHeight * index / 4;
    return `
      <line x1="${scale.left}" y1="${y}" x2="${scale.width - scale.right}" y2="${y}" stroke="#d7d0c4" stroke-dasharray="4 6" />
      <text x="${scale.left - 8}" y="${y + 4}" text-anchor="end" fill="${UI_COLORS.muted}" font-size="11">${value.toFixed(0)}</text>
    `;
  }).join("");
}

function getTrendVisibleIndexes(ticks, tickMin, tickMax) {
  const indexes = [];
  let previousIndex = -1;
  ticks.forEach((tick, index) => {
    if (tick < tickMin) {
      previousIndex = index;
    } else if (tick <= tickMax) {
      indexes.push(index);
    }
  });

  if (previousIndex >= 0) {
    indexes.unshift(previousIndex);
  }
  return indexes;
}

function niceTrendChartMax(value) {
  const safeValue = Math.max(1, Number(value) || 1);
  const exponent = Math.floor(Math.log10(safeValue));
  const base = 10 ** exponent;
  const fraction = safeValue / base;
  const niceFraction = fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 5 ? 5 : 10;
  return niceFraction * base;
}

function buildStepLinePath(ticks, values, scale, indexes) {
  if (!indexes.length || !values.length) {
    return "";
  }

  const points = indexes.map((index) => trendPointAt(ticks, values, index, scale));
  return points.slice(1).reduce((path, point) => (
    `${path} H ${point.x.toFixed(2)} V ${point.y.toFixed(2)}`
  ), `M ${points[0].x.toFixed(2)} ${points[0].y.toFixed(2)}`);
}

function trendPointAt(ticks, values, index, scale) {
  const value = Number(values[index] || 0);
  const ratio = Math.min(1, Math.max(0, (Number(ticks[index] || 0) - scale.tickMin) / scale.tickSpan));
  const x = scale.left + ratio * scale.plotWidth;
  const y = scale.top + scale.plotHeight - (value / scale.maxValue) * scale.plotHeight;
  return { x, y };
}

function renderChargingChart(containerId, rows, stats = {}) {
  const container = document.getElementById(containerId);
  if (!rows.length) {
    container.innerHTML = `<div class="empty-state">当前暂无补能站点数据。</div>`;
    return;
  }

  const maxLoad = Math.max(1, ...rows.map((row) => Number(row.charging) + Number(row.waiting) + Number(row.inbound)));
  container.innerHTML = `
    <div class="pressure-board">
      <div class="pressure-stats">
        <div class="stat"><span class="stat-label">活跃站点</span><strong>${escapeHtml(stats.active_station_count ?? "-")}/${escapeHtml(stats.station_count ?? "-")}</strong></div>
        <div class="stat"><span class="stat-label">峰值压力</span><strong>${escapeHtml(stats.peak_station || "-")}</strong></div>
        <div class="stat"><span class="stat-label">平均等待</span><strong>${formatFloat(stats.avg_wait_ticks)} Tick</strong></div>
      </div>
      <div class="pressure-legend">
        <span class="pressure-legend-item"><span class="pressure-dot" style="background:${UI_COLORS.ok}"></span>补能中</span>
        <span class="pressure-legend-item"><span class="pressure-dot" style="background:${UI_COLORS.warn}"></span>排队中</span>
        <span class="pressure-legend-item"><span class="pressure-dot" style="background:${UI_COLORS.navy}"></span>在途中</span>
      </div>
      ${rows.map((row) => renderPressureRow(row, maxLoad)).join("")}
    </div>
  `;
}

function renderPressureRow(row, maxLoad) {
  const charging = Number(row.charging);
  const waiting = Number(row.waiting);
  const inbound = Number(row.inbound);
  const chargingWidth = charging / maxLoad * 100;
  const waitingWidth = waiting / maxLoad * 100;
  const inboundWidth = inbound / maxLoad * 100;
  return `
    <div class="pressure-row">
      <div class="pressure-name">${escapeHtml(row.station_label)}</div>
      <div class="pressure-track">
        <div class="pressure-stack">
          <div class="pressure-segment charging" style="width:${chargingWidth}%"></div>
          <div class="pressure-segment waiting" style="width:${waitingWidth}%"></div>
          <div class="pressure-segment inbound" style="width:${inboundWidth}%"></div>
        </div>
      </div>
      <div class="pressure-meta">
        <strong>${escapeHtml(`${charging}/${waiting}/${inbound}`)}</strong>
        <span>负载 ${escapeHtml(row.pressure_text)} · ${escapeHtml(row.level)}</span>
      </div>
    </div>
  `;
}

function renderDispatcherMonitor(containerId, runtime, frame, currentTick, thinkingDelay = 3) {
  const container = document.getElementById(containerId);
  if (!container) {
    return;
  }
  const statusText = normalizeDispatchText(runtime.dispatcher_status || "");
  const parts = statusText.split("|").map((part) => part.trim());
  const strategy = parts[0] || "Unknown";
  const stage = parts[1] || "空闲";
  const detail = parts[2] || "";
  const isThinking = stage.includes("求解") || stage.includes("思考");
  const remainingTicks = isThinking ? Number((detail.match(/\d+/) || [0])[0]) : 0;
  const totalDelay = Math.max(1, Number(thinkingDelay || 3));
  const progressPercent = isThinking
    ? clamp((totalDelay - remainingTicks) / totalDelay * 100, 6, 100)
    : 100;
  const jobs = frame.recent_dispatch_jobs || frame.dispatch_jobs || [];
  const latest = jobs[jobs.length - 1];
  const latestApplied = latest ? Number(latest.applied || 0) : 0;
  const latestRejected = latest ? Number(latest.rejected || 0) : 0;
  const latestSolveMs = latest ? Number(latest.solve_time_ms || 0).toFixed(2) : "暂无";
  const stateTone = isThinking ? "thinking" : "idle";
  const stateLabel = isThinking ? "求解中" : "空闲";
  const progressLabel = isThinking
    ? `预计 ${remainingTicks} Tick 后完成求解`
    : "调度引擎空闲，等待新的状态切片";

  container.innerHTML = `
    <div class="dispatcher-monitor ${stateTone}">
      <div class="monitor-header">
        <div class="monitor-title-line">
          <span class="strategy-badge">${escapeHtml(strategy)}</span>
        </div>
        <span class="monitor-state-label ${stateTone}">${escapeHtml(stateLabel)}</span>
      </div>
      <div class="thinking-progress">
        <div class="progress-meta-line">
          <span>求解进度</span>
          <strong>${Math.round(progressPercent)}%</strong>
        </div>
        <div class="progress-bar">
          <div class="progress-fill" style="width:${progressPercent}%"></div>
        </div>
        <p class="progress-text">${escapeHtml(progressLabel)}</p>
      </div>
      <div class="monitor-metrics">
        <div class="monitor-metric"><span>当前 Tick</span><strong>${escapeHtml(currentTick)}</strong></div>
        <div class="monitor-metric"><span>近期分配</span><strong>${latest ? `${latestApplied} 成功 / ${latestRejected} 过期` : "暂无"}</strong></div>
        <div class="monitor-metric"><span>求解耗时</span><strong>${latest ? `${latestSolveMs} ms` : latestSolveMs}</strong></div>
      </div>
      <div class="recent-jobs">
        <div class="recent-jobs-head">
          <h4>求解结果</h4>
          <span>${jobs.length ? `共 ${jobs.length} 条` : "暂无记录"}</span>
        </div>
        <ul>${renderDispatcherJobsList(jobs)}</ul>
      </div>
    </div>
  `;
}

function renderDispatcherJobsList(jobs) {
  if (!jobs.length) {
    return `<li class="empty">暂无调度求解记录</li>`;
  }
  return jobs.slice().reverse().map((job) => {
    const applied = Number(job.applied || 0);
    const rejected = Number(job.rejected || 0);
    const tone = rejected > 0 ? "failed" : "success";
    const resultLabel = rejected > 0 ? "过期" : "成功";
    const resultCount = rejected > 0 ? rejected : applied;
    return `
      <li class="job-item ${tone}">
        <span class="job-id">Job #${escapeHtml(job.job_id)}</span>
        <span class="job-time">Tick ${escapeHtml(job.tick)}</span>
        <span class="job-result ${tone}">${escapeHtml(resultLabel)} <strong>${escapeHtml(resultCount)}</strong></span>
      </li>
    `;
  }).join("");
}

function renderStrategyComparison(containerId, currentPolicy, stats, comparison) {
  const container = document.getElementById(containerId);
  if (!container) {
    return;
  }
  const strategies = {
    nearest: {
      policy: "nearest",
      name: "最近充电站",
      short: "以车辆到站路网距离作为主要分配依据",
      color: STRATEGY_STYLE.base.color,
      softColor: STRATEGY_STYLE.base.soft,
      advantages: ["适用于低负载、站点服务半径相对均衡的运行场景", "决策链路短，可降低单次补能分配的计算成本", "车辆位置与站点分布匹配度较高时具备良好的响应效率"],
      disadvantages: ["高峰期可能将补能需求持续集中到局部站点", "对排队长度和在途车辆缺少前瞻性约束", "当站点压力离散度升高时，需要触发策略切换或人工关注"],
    },
    optimal: {
      policy: "optimal",
      name: "最优充电站",
      short: "综合距离、排队、占用与在途负载进行分配",
      color: STRATEGY_STYLE.optimized.color,
      softColor: STRATEGY_STYLE.optimized.soft,
      advantages: ["适用于任务密度高、站点压力波动明显的运行场景", "能够抑制单站峰值负载并改善全网压力分布", "适合中长窗口运行下的补能资源均衡调度"],
      disadvantages: ["依赖站点占用、排队和在途车辆等实时数据质量", "部分车辆可能产生额外重定位距离", "策略权重需要结合场景规模与站点容量进行校准"],
    },
  };
  const current = strategies[currentPolicy] || strategies.nearest;
  const otherKey = currentPolicy === "optimal" ? "nearest" : "optimal";
  const other = strategies[otherKey];
  const comparisonReady = isComparisonCompleted(comparison);
  const comparisonRows = new Map((comparisonReady ? comparison.rows : []).map((row) => [row.policy, row]));
  container.innerHTML = `
    ${comparisonReady ? "" : renderComparisonLoading(comparison)}
    <div class="strategy-comparison">
      ${renderStrategyCard(current, true, stats, comparisonRows.get(currentPolicy))}
      ${renderStrategyCard(other, false, stats, comparisonRows.get(otherKey))}
    </div>
    ${comparisonReady ? renderComparisonDelta(comparison) : ""}
  `;
}

function renderComparisonLoading(comparison = null) {
  const status = comparisonStatusLabel(comparison, "补能策略后台对照计算中");
  return `
    <div class="comparison-proof">
      <strong>${escapeHtml(status.title)}</strong>
      <span>${escapeHtml(status.detail)}</span>
    </div>
  `;
}

function renderStrategyCard(strategy, isCurrent, stats, comparisonRow = null) {
  const snapshot = comparisonRow || {
    total_score: 0,
    completed_tasks: 0,
    overdue_tasks: 0,
    avg_wait_ticks: stats.avg_wait_ticks,
    peak_share: stats.peak_share,
    overload_station_count: stats.overload_station_count,
    applied_assignments: 0,
    rejected_assignments: 0,
  };
  return `
    <article class="strategy-card ${isCurrent ? "current" : ""}" style="--strategy-color:${strategy.color}; --strategy-soft:${strategy.softColor}">
      <div class="card-header">
        <h4>${escapeHtml(strategy.name)}</h4>
        ${isCurrent ? `<span class="badge ok">当前策略</span>` : `<span class="badge neutral">配置页修改</span>`}
      </div>
      <p class="description">${escapeHtml(strategy.short)}</p>
      <div class="strategy-snapshot">
        <span>对照净得分</span><strong>${formatFloat(snapshot.total_score)}</strong>
        <span>完成 / 超时</span><strong>${escapeHtml(snapshot.completed_tasks)} / ${escapeHtml(snapshot.overdue_tasks)}</strong>
        <span>平均等待</span><strong>${formatFloat(snapshot.avg_wait_ticks)} Tick</strong>
        <span>峰值占比</span><strong>${formatPercent(snapshot.peak_share)}</strong>
        <span>高压站点</span><strong>${escapeHtml(snapshot.overload_station_count)} 个</strong>
        <span>分配结果</span><strong>${escapeHtml(snapshot.applied_assignments)} 下发 / ${escapeHtml(snapshot.rejected_assignments)} 过期</strong>
      </div>
      <div class="pros-cons">
        <div class="pros"><h5>适用特征</h5><ul>${strategy.advantages.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul></div>
        <div class="cons"><h5>运行关注</h5><ul>${strategy.disadvantages.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul></div>
      </div>
    </article>
  `;
}

function renderComparisonDelta(comparison) {
  if (!comparison?.delta) {
    return "";
  }
  const delta = comparison.delta;
  const waitTone = Number(delta.avg_wait_ticks) <= 0 ? "ok" : "warn";
  const pressureTone = Number(delta.peak_share) <= 0 ? "ok" : "warn";
  return `
      <div class="comparison-delta">
      <div><span>最优充电站相对最近充电站净得分</span><strong>${formatSigned(delta.score, 1)}</strong></div>
      <div><span>完成任务差异</span><strong>${formatSigned(delta.completed_tasks, 0)} 单</strong></div>
      <div><span>超时任务差异</span><strong>${formatSigned(delta.overdue_tasks, 0)} 单</strong></div>
      <div class="${waitTone}"><span>平均等待变化</span><strong>${formatSigned(delta.avg_wait_ticks, 1)} Tick</strong></div>
      <div class="${pressureTone}"><span>峰值压力变化</span><strong>${formatSignedPercent(delta.peak_share)}</strong></div>
    </div>
  `;
}

function getRealtimeComparisonPanel(data, kind) {
  if (!data) {
    return null;
  }
  const fromBundle = data.strategy_comparison?.[kind];
  if (fromBundle?.primary && fromBundle?.comparison) {
    return fromBundle;
  }
  const aliasKey = kind === "charge" ? "charge_strategy_comparison" : "dispatch_strategy_comparison";
  const fromAlias = data[aliasKey];
  if (fromAlias?.primary && fromAlias?.comparison) {
    return fromAlias;
  }
  return null;
}

function renderRealtimeStrategyPanel(containerId, panel, kind) {
  const container = document.getElementById(containerId);
  if (!container) {
    return;
  }
  if (!panel?.primary || !panel?.comparison) {
    container.innerHTML = `
      <div class="comparison-compact-empty">
        <strong>实时策略对比数据正在初始化</strong>
        <span>仿真运行、暂停或单步推进后，后台影子策略结果会在这里自动刷新。</span>
      </div>
    `;
    return;
  }

  const primary = panel.primary;
  const comparison = panel.comparison;
  const rows = getCompactComparisonRows(panel);
  const summary = summarizeCompactWinners(rows);

  container.innerHTML = `
    <div class="comparison-compact">
      ${renderCompactStatusBar(panel, summary)}
      ${renderCompactStrategyPair(primary, comparison)}
      ${renderCompactMetricRows(rows)}
    </div>
  `;
}

function getCompactComparisonRows(panel) {
  const metricKeys = [
    "total_revenue",
    "completed_tasks",
    "overdue_tasks",
    "avg_path_length",
    "avg_completion_time",
    "avg_charge_count",
    "avg_charge_wait_time",
    "vehicle_utilization",
  ];
  const deltaRows = new Map((Array.isArray(panel.deltas) ? panel.deltas : []).map((row) => [row.key, row]));
  const primaryMetrics = panel.primary?.metrics || {};
  const comparisonMetrics = panel.comparison?.metrics || {};
  return metricKeys.map((key) => {
    const deltaRow = deltaRows.get(key);
    const meta = realtimeMetricMeta(key);
    const primary = Number(deltaRow?.primary ?? primaryMetrics[key] ?? 0);
    const comparison = Number(deltaRow?.comparison ?? comparisonMetrics[key] ?? 0);
    return {
      key,
      label: deltaRow?.label || meta.label,
      unit: deltaRow?.unit ?? meta.unit,
      primary,
      comparison,
      delta: Number(deltaRow?.delta ?? comparison - primary),
      winner: deltaRow?.winner || "tie",
    };
  });
}

function summarizeCompactWinners(rows) {
  const summary = rows.reduce((acc, row) => {
    if (row.winner === "primary") {
      acc.primary += 1;
    } else if (row.winner === "comparison") {
      acc.comparison += 1;
    } else {
      acc.tie += 1;
    }
    return acc;
  }, { primary: 0, comparison: 0, tie: 0 });
  if (summary.primary > summary.comparison) {
    return { tone: "primary", label: `主策略领先 ${summary.primary} 项` };
  }
  if (summary.comparison > summary.primary) {
    return { tone: "comparison", label: `对比策略领先 ${summary.comparison} 项` };
  }
  return { tone: "tie", label: "整体基本持平" };
}

function renderCompactStatusBar(panel, summary) {
  return `
    <div class="comparison-compact-head">
      <div class="comparison-status-bar">
        <span class="status-item">自动影子对比中</span>
        <span class="status-item">Tick ${escapeHtml(panel.tick ?? "-")}</span>
        <span class="status-item status-result ${escapeHtml(summary.tone)}">${escapeHtml(summary.label)}</span>
      </div>
    </div>
  `;
}

function renderCompactStrategyPair(primary, comparison) {
  return `
    <div class="comparison-policy-pair">
      ${renderCompactPolicyCard("主策略", primary, "当前运行", "primary")}
      ${renderCompactPolicyCard("对比策略", comparison, "后台影子模拟", "comparison")}
    </div>
  `;
}

function renderCompactPolicyCard(title, lane, status, side) {
  return `
    <section class="comparison-policy-card ${escapeHtml(side)}">
      <div class="policy-card-top">
        <div>
          <span class="policy-role">${escapeHtml(title)}</span>
          <strong>${escapeHtml(status)}</strong>
        </div>
      </div>
      <div class="policy-lines">
        <div><span>运力策略</span><strong>${escapeHtml(lane.dispatch_policy_label || "-")}</strong></div>
        <div><span>补能策略</span><strong>${escapeHtml(lane.charge_policy_label || "-")}</strong></div>
      </div>
    </section>
  `;
}

function renderCompactMetricRows(rows) {
  if (!rows.length) {
    return `
      <div class="comparison-compact-empty">
        <strong>暂无可展示的指标差值</strong>
        <span>等待后端返回策略对比指标后会自动更新。</span>
      </div>
    `;
  }
  return `
    <div class="comparison-metric-table" role="table" aria-label="策略对比表格">
      <div class="comparison-metric-row head" role="row">
        <span role="columnheader">指标</span>
        <span role="columnheader">主策略</span>
        <span role="columnheader">对比策略</span>
        <span role="columnheader">差值</span>
        <span role="columnheader">优势</span>
      </div>
      ${rows.map(renderCompactMetricRow).join("")}
    </div>
  `;
}

function renderCompactMetricRow(row) {
  const tone = row.winner === "comparison" ? "comparison" : row.winner === "primary" ? "primary" : "tie";
  const winnerLabel = row.winner === "comparison" ? "对比占优" : row.winner === "primary" ? "主策略占优" : "持平";
  return `
    <div class="comparison-metric-row ${tone}" role="row">
      <span class="metric-name" role="cell">${escapeHtml(row.label)}</span>
      <strong class="metric-value ${row.winner === "primary" ? "winner" : ""}" role="cell">${formatRealtimeMetric(row.key, row.primary, row.unit)}</strong>
      <strong class="metric-value ${row.winner === "comparison" ? "winner" : ""}" role="cell">${formatRealtimeMetric(row.key, row.comparison, row.unit)}</strong>
      <strong class="metric-delta-value" role="cell">${formatRealtimeDelta(row)}</strong>
      <span class="metric-winner" role="cell">${escapeHtml(winnerLabel)}</span>
    </div>
  `;
}

function renderRealtimeProgressStrip(panel, kind) {
  const primary = panel.primary || {};
  const comparison = panel.comparison || {};
  const primaryMetrics = primary.metrics || {};
  const comparisonMetrics = comparison.metrics || {};
  const primaryTasks = Number(primaryMetrics.pending_tasks || 0) + Number(primaryMetrics.running_tasks || 0) + Number(primaryMetrics.completed_tasks || 0) + Number(primaryMetrics.overdue_tasks || 0);
  const comparisonTasks = Number(comparisonMetrics.pending_tasks || 0) + Number(comparisonMetrics.running_tasks || 0) + Number(comparisonMetrics.completed_tasks || 0) + Number(comparisonMetrics.overdue_tasks || 0);
  const focusText = kind === "charge"
    ? "补能策略差异通常在车辆触发补能或站点排队后放大"
    : "运力策略差异通常在任务积压或车辆选择冲突后放大";
  return `
    <div class="comparison-progress-strip">
      <div><span>当前 Tick</span><strong>${escapeHtml(panel.tick ?? "-")}</strong></div>
      <div><span>主策略任务量</span><strong>${Math.round(primaryTasks)} 单</strong></div>
      <div><span>对比策略任务量</span><strong>${Math.round(comparisonTasks)} 单</strong></div>
      <div><span>实时说明</span><strong>${escapeHtml(focusText)}</strong></div>
    </div>
  `;
}

function renderNoDeltaNotice(kind) {
  const text = kind === "charge"
    ? "当前阶段两种补能策略暂未产生可见差值。通常需要车辆开始补能、排队或站点压力变化后，等待时间和补能次数才会拉开。"
    : "当前阶段两种运力调度策略暂未产生可见差值。任务完成、车辆分配路径或超时情况发生后，收益和效率差异会自动更新。";
  return `
    <div class="comparison-zero-note">
      <strong>当前差值暂为 0</strong>
      <span>${escapeHtml(text)}</span>
    </div>
  `;
}

function renderRealtimeStrategyCard(roleLabel, lane, metricKeys, isCurrent, focusLabel) {
  const metrics = lane.metrics || {};
  const rows = metricKeys.map((key) => {
    const meta = realtimeMetricMeta(key);
    return `<span>${escapeHtml(meta.label)}</span><strong>${formatRealtimeMetric(key, metrics[key], meta.unit)}</strong>`;
  }).join("");
  return `
    <article class="strategy-card ${isCurrent ? "current" : ""}">
      <div class="card-header">
        <h4>${escapeHtml(roleLabel)}</h4>
        <span class="badge ${isCurrent ? "ok" : "neutral"}">${isCurrent ? "当前运行" : "后台对比"}</span>
      </div>
      <div class="strategy-policy-stack">
        <div><span>${escapeHtml(focusLabel)}</span><strong>${escapeHtml(focusLabel === "补能策略" ? lane.charge_policy_label || "-" : lane.dispatch_policy_label || "-")}</strong></div>
        <div><span>运力 / 补能组合</span><strong>${escapeHtml(lane.dispatch_policy_label || "-")} / ${escapeHtml(lane.charge_policy_label || "-")}</strong></div>
      </div>
      <div class="strategy-snapshot realtime">
        ${rows}
      </div>
    </article>
  `;
}

function renderRealtimeDeltaCard(row) {
  const tone = row.winner === "comparison" ? "ok" : row.winner === "primary" ? "warn" : "neutral";
  const winnerLabel = row.winner === "comparison" ? "对比策略占优" : row.winner === "primary" ? "主策略占优" : "两侧持平";
  return `
    <article class="comparison-delta-card ${tone}">
      <span>${escapeHtml(row.label)}</span>
      <strong>${formatRealtimeDelta(row)}</strong>
      <small>${escapeHtml(winnerLabel)}</small>
    </article>
  `;
}

function renderRealtimeMetricMatrix(deltas = []) {
  if (!Array.isArray(deltas) || !deltas.length) {
    return `<div class="comparison-empty"><span>暂无可展示的指标差值。</span></div>`;
  }
  return `
    <div class="metric-comparison-board">
      ${deltas.map((row) => {
        const tone = row.winner === "comparison" ? "ok" : row.winner === "primary" ? "warn" : "neutral";
        const winnerLabel = row.winner === "comparison" ? "对比策略" : row.winner === "primary" ? "主策略" : "持平";
        return `
          <article class="metric-compare-card ${tone}">
            <header>
              <span>${escapeHtml(row.label)}</span>
              <strong>${escapeHtml(winnerLabel)}</strong>
            </header>
            <div class="metric-compare-values">
              <div><span>主策略</span><strong>${formatRealtimeMetric(row.key, row.primary, row.unit)}</strong></div>
              <div><span>对比策略</span><strong>${formatRealtimeMetric(row.key, row.comparison, row.unit)}</strong></div>
            </div>
            <footer>
              <span>差值</span>
              <strong>${formatRealtimeDelta(row)}</strong>
            </footer>
          </article>
        `;
      }).join("")}
    </div>
  `;
}

function renderRealtimeDeltaTable(deltas = []) {
  if (!Array.isArray(deltas) || !deltas.length) {
    return "";
  }
  return `
    <div class="table-shell realtime-delta-table">
      <table class="data-table">
        <thead>
          <tr>
            <th>指标</th>
            <th>当前策略</th>
            <th>对比策略</th>
            <th>差值</th>
            <th>优势</th>
          </tr>
        </thead>
        <tbody>
          ${deltas.map((row) => {
            const tone = row.winner === "comparison" ? "ok" : row.winner === "primary" ? "warn" : "neutral";
            const winnerLabel = row.winner === "comparison" ? "对比策略" : row.winner === "primary" ? "当前策略" : "持平";
            return `
              <tr class="${tone === "ok" ? "row-watch" : ""}">
                <td>${escapeHtml(row.label)}</td>
                <td>${formatRealtimeMetric(row.key, row.primary, row.unit)}</td>
                <td>${formatRealtimeMetric(row.key, row.comparison, row.unit)}</td>
                <td class="${tone}">${formatRealtimeDelta(row)}</td>
                <td><span class="badge ${tone}">${escapeHtml(winnerLabel)}</span></td>
              </tr>
            `;
          }).join("")}
        </tbody>
      </table>
    </div>
  `;
}

function renderRealtimeLineChart(history, key, title, primaryLabel, comparisonLabel) {
  const primary = history?.primary || {};
  const comparison = history?.comparison || {};
  const primaryValues = primary[key] || [];
  const comparisonValues = comparison[key] || [];
  const length = Math.min(primaryValues.length, comparisonValues.length);
  if (length < 2) {
    return `<div class="chart-card realtime-chart"><div class="empty-state">趋势数据积累中。</div></div>`;
  }

  const width = 360;
  const height = 150;
  const padding = 22;
  const visiblePrimary = primaryValues.slice(-80);
  const visibleComparison = comparisonValues.slice(-80);
  const values = [...visiblePrimary, ...visibleComparison].map(Number);
  const minValue = Math.min(...values);
  const maxValue = Math.max(...values);
  const range = Math.max(1, maxValue - minValue);
  const points = (series) => series.map((value, index) => {
    const x = padding + (index / Math.max(1, series.length - 1)) * (width - padding * 2);
    const y = height - padding - ((Number(value) - minValue) / range) * (height - padding * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");

  return `
    <div class="chart-card realtime-chart">
      <div class="chart-title-row">
        <strong>${escapeHtml(title)}</strong>
        <span>${escapeHtml(primaryLabel)} / ${escapeHtml(comparisonLabel)}</span>
      </div>
      <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${escapeHtml(title)}">
        <polyline class="line-primary" points="${points(visiblePrimary)}"></polyline>
        <polyline class="line-comparison" points="${points(visibleComparison)}"></polyline>
      </svg>
    </div>
  `;
}

function renderRealtimeDeltaBars(deltas = []) {
  const rows = (deltas || []).slice(0, 6);
  if (!rows.length) {
    return `<div class="chart-card realtime-bars"><div class="empty-state">暂无差值数据。</div></div>`;
  }
  const maxAbs = Math.max(1, ...rows.map((row) => Math.abs(Number(row.delta || 0))));
  return `
    <div class="chart-card realtime-bars">
      <div class="chart-title-row">
        <strong>指标差值</strong>
        <span>对比策略 - 当前策略</span>
      </div>
      ${rows.map((row) => {
        const width = Math.max(4, Math.abs(Number(row.delta || 0)) / maxAbs * 100);
        const tone = row.winner === "comparison" ? "ok" : row.winner === "primary" ? "warn" : "neutral";
        return `
          <div class="delta-bar-row">
            <span>${escapeHtml(row.label)}</span>
            <div class="delta-bar-track"><i class="${tone}" style="width:${width}%"></i></div>
            <strong>${formatRealtimeDelta(row)}</strong>
          </div>
        `;
      }).join("")}
    </div>
  `;
}

function realtimeMetricMeta(key) {
  const meta = {
    total_revenue: ["总收益", "分"],
    total_score: ["净得分", "分"],
    completed_tasks: ["完成任务数", "单"],
    overdue_tasks: ["超时任务数", "单"],
    avg_path_length: ["平均路径长度", "px"],
    avg_wait_time: ["平均等待时间", "Tick"],
    avg_completion_time: ["平均完成时间", "Tick"],
    avg_charge_count: ["充电次数", "次/车"],
    total_energy_consumption: ["总耗电量", "电量"],
    total_vehicle_distance: ["总行驶距离", "px"],
    vehicle_utilization: ["车辆利用率", "%"],
    avg_charge_wait_time: ["平均充电等待时间", "Tick"],
    avg_charge_service_time: ["平均补能耗时", "Tick"],
    vehicle_idle_time: ["车辆空闲时间", "Tick/车"],
    battery_failed_tasks: ["缺电失败任务数", "单"],
  };
  const [label, unit] = meta[key] || [key, ""];
  return { label, unit };
}

function formatRealtimeMetric(key, value, unit = "") {
  const number = Number(value || 0);
  if (key === "vehicle_utilization" || unit === "%") {
    return formatPercent(number);
  }
  if (["completed_tasks", "overdue_tasks", "battery_failed_tasks"].includes(key)) {
    return `${Math.round(number)}${unit ? ` ${unit}` : ""}`;
  }
  return `${formatFloat(number)}${unit ? ` ${unit}` : ""}`;
}

function formatRealtimeDelta(row) {
  const unit = row.unit || "";
  if (row.key === "vehicle_utilization" || unit === "%") {
    return formatSignedPercent(row.delta);
  }
  const digits = ["completed_tasks", "overdue_tasks", "battery_failed_tasks"].includes(row.key) ? 0 : 1;
  return `${formatSigned(row.delta, digits)}${unit ? ` ${unit}` : ""}`;
}

function renderDispatchStrategyComparison(containerId, currentPolicy, currentMetrics, altMetrics) {
  const container = document.getElementById(containerId);
  if (!container) {
    return;
  }
  const strategies = {
    nearest_first: {
      policy: "nearest_first",
      name: "邻近优先",
      short: "优先匹配距离任务节点更近的可用车辆。",
      color: STRATEGY_STYLE.base.color,
      softColor: STRATEGY_STYLE.base.soft,
      advantages: ["适用于任务点分布均衡、车辆覆盖半径较充分的运行场景", "能够缩短单次任务响应路径，降低局部派车距离", "策略逻辑清晰，适合低至中等负荷下的快速调度"],
      disadvantages: ["高峰期可能优先消耗局部运力，导致后续任务覆盖能力下降", "对重载、高价值或高惩罚任务缺少收益优先约束", "需要结合超时率和状态过期数判断是否发生局部短视分配"],
    },
    heaviest_first: {
      policy: "heaviest_first",
      name: "重载优先",
      short: "优先处理载重更高的任务，再匹配可行车辆。",
      color: STRATEGY_STYLE.optimized.color,
      softColor: STRATEGY_STYLE.optimized.soft,
      advantages: ["适用于任务重量差异明显、收益质量需要优先保障的运行场景", "能够提升重载任务的处理优先级，降低高价值订单滞留风险", "在车辆资源紧张时有助于形成更明确的任务排序规则"],
      disadvantages: ["可能牺牲部分近距轻载任务的响应速度", "高载重任务集中出现时，需要关注车辆电量和可行性约束", "需要结合完成率、超时率和空驶距离综合评估策略收益"],
    },
  };
  const current = strategies[currentPolicy] || strategies.nearest_first;
  const otherKey = currentPolicy === "heaviest_first" ? "nearest_first" : "heaviest_first";
  const other = strategies[otherKey];
  container.innerHTML = `
    <div class="strategy-comparison">
      ${renderDispatchStrategyCard(current, true, currentMetrics, null)}
      ${renderDispatchStrategyCard(other, false, altMetrics, null)}
    </div>
    ${renderDispatchComparisonDeltaRealtime(currentMetrics, altMetrics, currentPolicy, otherKey)}
  `;
}

function renderDispatchComparisonLoading(comparison = null) {
  const status = comparisonStatusLabel(comparison, "调度策略后台对照计算中");
  return `
    <div class="comparison-proof">
      <strong>${escapeHtml(status.title)}</strong>
      <span>${escapeHtml(status.detail)}</span>
    </div>
  `;
}

function renderDispatchStrategyCard(strategy, isCurrent, metrics, comparisonRow = null) {
  const applied = Number(metrics.applied || 0);
  const rejected = Number(metrics.rejected || 0);
  const snapshot = comparisonRow || {
    total_score: 0,  // Not available in real-time
    completed_tasks: 0,
    overdue_tasks: 0,
    success_rate: metrics.successRate || 0,
    avg_solve_time_ms: metrics.avgSolveTimeMs || 0,
    applied_assignments: applied,
    rejected_assignments: rejected,
  };
  return `
    <article class="strategy-card ${isCurrent ? "current" : ""}" style="--strategy-color:${strategy.color}; --strategy-soft:${strategy.softColor}">
      <div class="card-header">
        <h4>${escapeHtml(strategy.name)}</h4>
        ${isCurrent ? `<span class="badge ok">当前策略</span>` : `<span class="badge neutral">配置页修改</span>`}
      </div>
      <p class="description">${escapeHtml(strategy.short)}</p>
      <div class="strategy-snapshot">
        <span>调度成功率</span><strong>${formatPercent(snapshot.success_rate)}</strong>
        <span>平均耗时</span><strong>${formatFloat(snapshot.avg_solve_time_ms)} ms</strong>
        <span>求解次数</span><strong>${escapeHtml(metrics.totalJobs ?? "-")} 次</strong>
        <span>分配结果</span><strong>${escapeHtml(snapshot.applied_assignments)} 下发 / ${escapeHtml(snapshot.rejected_assignments)} 过期</strong>
      </div>
      <div class="pros-cons">
        <div class="pros"><h5>适用特征</h5><ul>${strategy.advantages.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul></div>
        <div class="cons"><h5>运行关注</h5><ul>${strategy.disadvantages.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul></div>
      </div>
    </article>
  `;
}

function renderDispatchComparisonDeltaRealtime(currentMetrics, altMetrics, currentPolicy, altPolicy) {
  const currentSuccess = currentMetrics.successRate || 0;
  const altSuccess = altMetrics.successRate || 0;
  const currentTime = currentMetrics.avgSolveTimeMs || 0;
  const altTime = altMetrics.avgSolveTimeMs || 0;
  const currentApplied = currentMetrics.applied || 0;
  const altApplied = altMetrics.applied || 0;
  const currentRejected = currentMetrics.rejected || 0;
  const altRejected = altMetrics.rejected || 0;

  const successDelta = altSuccess - currentSuccess;
  const timeDelta = altTime - currentTime;
  const appliedDelta = altApplied - currentApplied;
  const rejectedDelta = altRejected - currentRejected;

  const successTone = successDelta >= 0 ? "ok" : "warn";
  const timeTone = timeDelta <= 0 ? "ok" : "warn";
  const appliedTone = appliedDelta >= 0 ? "ok" : "warn";
  const rejectedTone = rejectedDelta <= 0 ? "ok" : "warn";

  const currentName = currentPolicy === "heaviest_first" ? "重载优先" : "邻近优先";
  const altName = altPolicy === "heaviest_first" ? "重载优先" : "邻近优先";

  return `
    <div class="comparison-delta">
      <div><span>${altName}相对${currentName}调度成功率</span><strong class="${successTone}">${formatSignedPercent(successDelta)}</strong></div>
      <div><span>平均耗时差异</span><strong class="${timeTone}">${formatSigned(timeDelta, 2)} ms</strong></div>
      <div><span>成功分配差异</span><strong class="${appliedTone}">${formatSigned(appliedDelta, 0)} 条</strong></div>
      <div><span>过期分配差异</span><strong class="${rejectedTone}">${formatSigned(rejectedDelta, 0)} 条</strong></div>
    </div>
  `;
}

async function switchChargingPolicy(newPolicy, button = null) {
  await runAsyncButton(button, "切换中...", async () => {
    await postJson("/api/settings", {
      scale: state.data.settings.scale,
      dispatch_mode: state.data.settings.dispatch_mode,
      charge_policy: newPolicy,
      thinking_delay: state.data.settings.thinking_delay,
      ticks_per_cycle: state.data.settings.ticks_per_cycle,
      task_probability: state.data.settings.task_probability,
    });
    await refreshState(true);
    showToast(`补能策略已切换为 ${newPolicy === "optimal" ? "最优充电站" : "最近充电站"}`);
  });
}

async function switchDispatchPolicy(newPolicy, button = null) {
  await runAsyncButton(button, "切换中...", async () => {
    await postJson("/api/settings", {
      scale: state.data.settings.scale,
      dispatch_mode: newPolicy,
      charge_policy: state.data.settings.charge_policy,
      thinking_delay: state.data.settings.thinking_delay,
      ticks_per_cycle: state.data.settings.ticks_per_cycle,
      task_probability: state.data.settings.task_probability,
    });
    await refreshState(true);
    showToast(`调度策略已切换为 ${newPolicy === "heaviest_first" ? "重载优先" : "邻近优先"}`);
  });
}

function calculateSchedulerMetrics(data) {
  const metrics = data.scheduler_metrics || data.frame || {};
  const jobs = metrics.dispatch_jobs || [];
  const applied = jobs.reduce((total, job) => total + Number(job.applied || 0), 0);
  const rejected = jobs.reduce((total, job) => total + Number(job.rejected || 0), 0);
  return {
    totalJobs: jobs.length,
    avgSolveTimeMs: Number(metrics.avg_solve_time_ms || 0),
    maxSolveTimeMs: Number(metrics.max_solve_time_ms || 0),
    successRate: applied / Math.max(1, applied + rejected),
    applied,
    rejected,
  };
}

function renderSchedulerMetrics(containerId, metrics) {
  const container = document.getElementById(containerId);
  container.innerHTML = `
    <div class="metrics-grid">
      ${metricCard("近期求解", metrics.totalJobs, "次")}
      ${metricCard("窗口平均耗时", metrics.avgSolveTimeMs.toFixed(2), "ms")}
      ${metricCard("窗口最长耗时", metrics.maxSolveTimeMs.toFixed(2), "ms")}
      ${metricCard("窗口成功率", (metrics.successRate * 100).toFixed(1), "%")}
    </div>
    <div class="reason-list">
      ${reasonBar("成功分配", metrics.applied, metrics.applied + metrics.rejected, UI_COLORS.ok)}
      ${reasonBar("状态过期", metrics.rejected, metrics.applied + metrics.rejected, UI_COLORS.danger)}
    </div>
  `;
}

function renderThroughputMetrics(containerId, summary, history) {
  const container = document.getElementById(containerId);
  const ticks = history.tick || [];
  const lastIndex = Math.max(0, ticks.length - 1);
  const windowStart = Math.max(0, ticks.length - 60);
  const windowTickSpan = Math.max(1, Number(ticks[lastIndex] || 0) - Number(ticks[windowStart] || 0));
  const totalAt = (index) => (
    Number(history.pending?.[index] || 0)
    + Number(history.running?.[index] || 0)
    + Number(history.completed?.[index] || 0)
    + Number(history.overdue?.[index] || 0)
  );
  const windowGenerated = totalAt(lastIndex) - totalAt(windowStart);
  const windowCompleted = Number(history.completed?.[lastIndex] || 0) - Number(history.completed?.[windowStart] || 0);
  const currentTick = Math.max(1, Number(summary.tick || ticks[lastIndex] || 1));
  const total = Number(summary.total_tasks || totalAt(lastIndex));
  const completeRate = Number(summary.completed_tasks || 0) / Math.max(1, total);
  container.innerHTML = `
    <div class="metrics-grid">
      ${metricCard("近期生成速率", (windowGenerated / windowTickSpan).toFixed(3), "单/Tick")}
      ${metricCard("近期完成速率", (windowCompleted / windowTickSpan).toFixed(3), "单/Tick")}
      ${metricCard("累计生成速率", (total / currentTick).toFixed(3), "单/Tick")}
      ${metricCard("累计完成速率", (Number(summary.completed_tasks || 0) / currentTick).toFixed(3), "单/Tick")}
      ${metricCard("待分配积压", summary.pending_tasks, "单")}
      ${metricCard("完成率", (completeRate * 100).toFixed(1), "%")}
    </div>
  `;
}

function renderNetworkEfficiency(containerId, data) {
  const container = document.getElementById(containerId);
  const summary = data.summary;
  const vehicles = data.frame.vehicles || [];
  const activeVehicles = summary.moving_vehicles + summary.charging_vehicles + summary.queued_vehicles + summary.returning_vehicles;
  const avgBattery = vehicles.reduce((total, vehicle) => total + Number(vehicle.battery_ratio || 0), 0) / Math.max(1, vehicles.length);
  const overdueRate = summary.overdue_tasks / Math.max(1, summary.total_tasks);
  container.innerHTML = `
    <div class="metrics-grid">
      ${metricCard("活跃车辆", activeVehicles, "辆")}
      ${metricCard("平均电量", (avgBattery * 100).toFixed(1), "%")}
      ${metricCard("超时率", (overdueRate * 100).toFixed(1), "%")}
      ${metricCard("净得分", formatFloat(summary.total_score), "分")}
    </div>
  `;
}

function renderChargingMetrics(containerId, stats) {
  const container = document.getElementById(containerId);
  container.innerHTML = `
    <div class="metrics-grid">
      ${metricCard("活跃站点", `${stats.active_station_count}/${stats.station_count}`, "站")}
      ${metricCard("高压站点", stats.overload_station_count, "站")}
      ${metricCard("平均等待", formatFloat(stats.avg_wait_ticks), "Tick")}
      ${metricCard("压力标准差", formatFloat(stats.pressure_std), "")}
    </div>
  `;
}

function renderSystemAlerts(containerId, summary, chargeStats) {
  const container = document.getElementById(containerId);
  const alerts = [];
  if (summary.pending_tasks >= 12) {
    alerts.push(["warning", "任务积压", `待分配任务 ${summary.pending_tasks} 个，调度负荷正在上升。`, "建议降低任务生成概率或提升车辆规模。"]);
  }
  if (chargeStats.peak_share > 0.5) {
    alerts.push(["warning", "补能压力不均", `${chargeStats.peak_station} 占全网补能压力 ${formatPercent(chargeStats.peak_share)}。`, "建议切换至负载均衡补能评估分流效果。"]);
  }
  if (summary.overdue_tasks > 0) {
    alerts.push(["danger", "出现超时任务", `当前累计超时 ${summary.overdue_tasks} 单。`, "建议在任务队列中优先核查临期与超时订单。"]);
  }
  if (!alerts.length) {
    alerts.push(["success", "系统运行正常", "任务队列、车辆运力与补能网络均处于可控区间。", "可进行策略对照以评估不同运行条件下的调度表现。"]);
  }
  container.innerHTML = `<div class="alerts-list">${alerts.map(([level, title, message, action]) => `
    <article class="alert alert-${level}">
      <span class="alert-icon">${level === "success" ? "OK" : level === "danger" ? "!" : "i"}</span>
      <div class="alert-content">
        <h5>${escapeHtml(title)}</h5>
        <p>${escapeHtml(message)}</p>
        <p class="alert-action">${escapeHtml(action)}</p>
      </div>
    </article>
  `).join("")}</div>`;
}

function metricCard(label, value, unit) {
  return `
    <div class="metric-card">
      <span class="metric-label">${escapeHtml(label)}</span>
      <strong class="metric-value">${escapeHtml(value)}</strong>
      <span class="metric-unit">${escapeHtml(unit)}</span>
    </div>
  `;
}

function reasonBar(label, value, total, color) {
  const percent = total > 0 ? value / total * 100 : 0;
  return `
    <div class="reason-item">
      <span class="reason-name">${escapeHtml(label)}</span>
      <div class="reason-bar"><div class="reason-fill" style="width:${percent}%; background:${color}"></div></div>
      <span class="reason-percent">${percent.toFixed(0)}%</span>
    </div>
  `;
}

function renderNetworkMapCanvas(containerId, frame, chargeRows, districtRows = []) {
  const container = document.getElementById(containerId);
  const nodes = frame.nodes || [];
  if (!nodes.length) {
    container.innerHTML = `<div class="empty-state">路网尚未生成。</div>`;
    return;
  }

  if (!container.dataset.canvasReady) {
    container.dataset.canvasReady = "true";
    container.innerHTML = `
      <div class="map-toolbar" aria-label="地图控制">
        <button class="map-tool-btn" data-map-action="zoom-out" title="缩小">-</button>
        <button class="map-tool-btn" data-map-action="zoom-in" title="放大">+</button>
        <button class="map-tool-btn" data-map-action="reset" title="重置视图">重置</button>
        <label><input type="checkbox" data-map-layer="vehicles" checked> 车辆</label>
        <label><input type="checkbox" data-map-layer="busyVehiclesOnly"> 忙碌车辆</label>
        <label><input type="checkbox" data-map-layer="tasks" checked> 任务</label>
        <label><input type="checkbox" data-map-layer="pendingTasksOnly" checked> 待分配</label>
        <label><input type="checkbox" data-map-layer="chargingStations" checked> 补能站</label>
        <label><input type="checkbox" data-map-layer="districtHeatmap" checked> 区域热度</label>
      </div>
      <canvas class="network-map-canvas" width="960" height="720" aria-label="城市路网交互地图"></canvas>
    `;

    const canvas = container.querySelector("canvas");
    mapRuntime.controller = new MapController(canvas);
    bindMapUi(container, canvas);
  }

  mapRuntime.frame = frame;
  mapRuntime.chargeRows = chargeRows || [];
  mapRuntime.districtRows = districtRows || [];
  mapRuntime.taskRows = frame.tasks || [];
  mapRuntime.nodeMap = new Map(nodes.map((node) => [node.node_id, node]));
  mapRuntime.chargeMap = new Map(mapRuntime.chargeRows.map((row) => [row.station_id, row]));
  mapRuntime.taskMap = buildTaskNodeMap(mapRuntime.taskRows);
  mapRuntime.bounds = computeBounds(nodes, frame.districts || []);
  mapRuntime.controller.setBounds(mapRuntime.bounds);
  prepareVehicleAnimation(frame);

  startNetworkMapAnimation();
}

function startNetworkMapAnimation() {
  if (mapRuntime.animationId || state.activePage !== "network") {
    return;
  }
  mapRuntime.lastFrameTime = performance.now();
  mapRuntime.animationId = requestAnimationFrame(drawNetworkMapFrame);
}

function stopNetworkMapAnimation() {
  if (mapRuntime.animationId) {
    cancelAnimationFrame(mapRuntime.animationId);
    mapRuntime.animationId = null;
  }
  hideMapTooltip();
}

function bindMapUi(container, canvas) {
  container.querySelectorAll("[data-map-action]").forEach((button) => {
    button.addEventListener("click", () => {
      const action = button.dataset.mapAction;
      if (action === "zoom-in") {
        mapRuntime.controller.zoomBy(1.18);
      } else if (action === "zoom-out") {
        mapRuntime.controller.zoomBy(0.84);
      } else if (action === "reset") {
        mapRuntime.controller.resetView();
      }
    });
  });

  container.querySelectorAll("[data-map-layer]").forEach((input) => {
    input.addEventListener("change", () => {
      mapRuntime.layers[input.dataset.mapLayer] = input.checked;
    });
  });

  canvas.addEventListener("mousemove", (event) => {
    onCanvasMouseMove(event, mapRuntime.frame, mapRuntime.controller.zoomLevel, mapRuntime.controller.panX, mapRuntime.controller.panY);
  });
  canvas.addEventListener("mouseleave", hideMapTooltip);
  canvas.addEventListener("click", (event) => {
    onCanvasClick(event, mapRuntime.frame, mapRuntime.controller.zoomLevel, mapRuntime.controller.panX, mapRuntime.controller.panY);
  });
}

function drawNetworkMapFrame(timestamp) {
  const controller = mapRuntime.controller;
  const frame = mapRuntime.frame;
  if (state.activePage !== "network") {
    mapRuntime.animationId = null;
    return;
  }
  if (!controller || !frame) {
    mapRuntime.animationId = requestAnimationFrame(drawNetworkMapFrame);
    return;
  }

  const deltaTime = Math.min(48, timestamp - mapRuntime.lastFrameTime);
  mapRuntime.lastFrameTime = timestamp;

  const canvas = controller.canvasElement;
  const ctx = controller.resizeForDpi();
  ctx.clearRect(0, 0, controller.viewWidth, controller.viewHeight);
  ctx.save();
  ctx.translate(controller.panX, controller.panY);
  ctx.scale(controller.zoomLevel, controller.zoomLevel);

  const nodes = frame.nodes || [];
  const edges = frame.edges || [];
  const districts = frame.districts || [];
  const vehicles = frame.vehicles || [];
  const taskRows = frame.tasks || mapRuntime.taskRows || [];

  if (mapRuntime.layers.districtHeatmap) {
    drawCanvasDistricts(ctx, districts, mapRuntime.bounds, mapRuntime.districtRows);
  }
  drawCanvasRoads(ctx, edges, mapRuntime.nodeMap);
  drawCanvasNodes(ctx, nodes);
  if (mapRuntime.layers.chargingStations) {
    drawCanvasChargeStations(ctx, nodes, mapRuntime.chargeMap);
  }
  if (mapRuntime.layers.tasks) {
    drawCanvasTasks(ctx, taskRows, mapRuntime.nodeMap, mapRuntime.layers.pendingTasksOnly);
  }
  if (mapRuntime.layers.vehicles) {
    drawCanvasVehicles(ctx, vehicles, deltaTime, mapRuntime.layers.busyVehiclesOnly);
  }
  drawDispatchArrows(ctx, frame.last_instructions || []);
  drawCanvasSelection(ctx);
  ctx.restore();

  drawCanvasHud(ctx, controller);
  mapRuntime.animationId = requestAnimationFrame(drawNetworkMapFrame);
}

function drawCanvasRoads(ctx, edges, nodeMap) {
  edges.forEach((edge) => {
    const source = nodeMap.get(edge.u);
    const target = nodeMap.get(edge.v);
    if (!source || !target) {
      return;
    }
    const style = ROAD_STYLE[edge.road_type] || ROAD_STYLE.local;
    ctx.save();
    ctx.strokeStyle = style.color;
    ctx.lineWidth = style.width;
    ctx.globalAlpha = 0.92;
    ctx.lineCap = "round";
    ctx.setLineDash(style.dash ? [5, 5] : []);
    ctx.beginPath();
    ctx.moveTo(source.x, source.y);
    ctx.lineTo(target.x, target.y);
    ctx.stroke();
    ctx.restore();
  });
}

function drawCanvasNodes(ctx, nodes) {
  nodes.forEach((node) => {
    const type = getNodeType(node);
    if (type === "charge") {
      return;
    }
    ctx.save();
    if (type === "warehouse") {
      ctx.fillStyle = UI_COLORS.warehouse;
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.arc(node.x, node.y, 12, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    } else {
      const activeCount = Number(node.active_task_count || 0);
      ctx.fillStyle = activeCount > 0 ? UI_COLORS.pendingTask : UI_COLORS.normalNode;
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.arc(node.x, node.y, activeCount > 0 ? 7.5 : 6, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
    ctx.restore();
  });
}

function drawCanvasChargeStations(ctx, nodes, chargeMap) {
  nodes.forEach((node) => {
    if (getNodeType(node) !== "charge") {
      return;
    }
    const pressure = chargeMap.get(node.node_id) || {};
    const pressureScore = Number(pressure.pressure_score || pressure.waiting || 0);
    const ringRadius = 15 + Math.min(10, pressureScore * 1.2);
    ctx.save();
    ctx.strokeStyle = pressureScore >= 8 ? UI_COLORS.danger : pressureScore >= 4 ? UI_COLORS.warn : UI_COLORS.station;
    ctx.lineWidth = 2.4;
    ctx.globalAlpha = 0.82;
    ctx.beginPath();
    ctx.arc(node.x, node.y, ringRadius, 0, Math.PI * 2);
    ctx.stroke();
    ctx.globalAlpha = 1;
    ctx.fillStyle = UI_COLORS.station;
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.rect(node.x - 10, node.y - 10, 20, 20);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#ffffff";
    ctx.font = "700 11px Microsoft YaHei UI, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("C", node.x, node.y + 0.5);
    ctx.restore();
  });
}

function drawCanvasTasks(ctx, taskRows, nodeMap, pendingOnly) {
  taskRows.forEach((task) => {
    if (!isActiveMapTask(task)) {
      return;
    }
    if (pendingOnly && !isPendingTask(task)) {
      return;
    }
    const nodeId = getTaskNodeId(task);
    const node = nodeMap.get(nodeId);
    if (!node) {
      return;
    }
    ctx.save();
    ctx.fillStyle = isPendingTask(task) ? UI_COLORS.pendingTask : UI_COLORS.runningTask;
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.arc(node.x + 11, node.y - 11, 7.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.restore();
  });
}

function drawCanvasVehicles(ctx, vehicles, deltaTime, busyOnly) {
  vehicles.forEach((vehicle) => {
    if (busyOnly && isIdleVehicle(vehicle)) {
      return;
    }
    const edge = findVehicleEdge(vehicle, mapRuntime.frame);
    const pose = updateVehiclePosition(vehicle.vehicle_id, vehicle, edge, deltaTime);
    const lowBattery = Number(vehicle.battery_ratio || 0) < 0.3;
    ctx.save();
    ctx.translate(pose.x, pose.y);
    ctx.rotate(pose.angle);
    ctx.fillStyle = canvasVehicleColor(vehicle.status);
    ctx.strokeStyle = lowBattery ? UI_COLORS.danger : "#ffffff";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(10, 0);
    ctx.lineTo(-7, -6);
    ctx.lineTo(-4, 0);
    ctx.lineTo(-7, 6);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    if (String(vehicle.status).toUpperCase().includes("MOVING")) {
      ctx.strokeStyle = "rgba(47, 128, 104, 0.48)";
      ctx.lineWidth = 1.7;
      ctx.beginPath();
      ctx.moveTo(-15, 0);
      ctx.lineTo(-25, 0);
      ctx.stroke();
    }
    ctx.restore();
  });
}

function drawDispatchArrows(ctx, instructions) {
  if (!instructions.length) {
    return;
  }
  instructions.forEach((instruction) => drawDispatchArrow(ctx, instruction, mapRuntime.frame, mapRuntime.controller.zoomLevel));
}

function drawDispatchArrow(ctx, instruction, frame, zoomLevel) {
  const vehicle = (frame.vehicles || []).find((item) => item.vehicle_id === instruction.vehicle_id);
  const task = (frame.tasks || []).find((item) => String(item.task_id) === String(instruction.task_id));
  const taskNode = task ? mapRuntime.nodeMap.get(task.target_node_id) : null;
  const vehiclePoint = vehicle ? (mapRuntime.vehicleDisplay.get(vehicle.vehicle_id) || vehicle) : null;
  if (!vehiclePoint || !taskNode) {
    return;
  }

  const fromX = vehiclePoint.x;
  const fromY = vehiclePoint.y;
  const toX = taskNode.x;
  const toY = taskNode.y;
  const angle = Math.atan2(toY - fromY, toX - fromX);
  ctx.save();
  ctx.strokeStyle = instruction.status === "rejected" ? UI_COLORS.danger : UI_COLORS.ok;
  ctx.fillStyle = ctx.strokeStyle;
  ctx.lineWidth = 2 / Math.max(0.8, zoomLevel);
  ctx.setLineDash([7, 6]);
  ctx.globalAlpha = 0.78;
  ctx.beginPath();
  ctx.moveTo(fromX, fromY);
  ctx.lineTo(toX, toY);
  ctx.stroke();
  ctx.setLineDash([]);
  ctx.beginPath();
  ctx.moveTo(toX, toY);
  ctx.lineTo(toX - 13 * Math.cos(angle - Math.PI / 6), toY - 13 * Math.sin(angle - Math.PI / 6));
  ctx.lineTo(toX - 13 * Math.cos(angle + Math.PI / 6), toY - 13 * Math.sin(angle + Math.PI / 6));
  ctx.closePath();
  ctx.fill();
  ctx.globalAlpha = 1;
  ctx.font = "700 11px Microsoft YaHei UI, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "bottom";
  ctx.fillText(`V${instruction.vehicle_id}->T${instruction.task_id}`, (fromX + toX) / 2, (fromY + toY) / 2 - 5);
  ctx.restore();
}

function drawCanvasDistricts(ctx, districts, bounds, districtRows) {
  if (!districts.length) {
    return;
  }
  const hotspotMap = new Map(districtRows.map((row, index) => [String(row.district), { ...row, rank: index + 1 }]));
  buildDistrictPolygons(districts, bounds).forEach((polygon, index) => {
    const district = districts[index];
    const hotspot = hotspotMap.get(String(district.name));
    const path = polygonToPath2D(polygon);
    ctx.save();
    ctx.fillStyle = district.color || "#d8e4d9";
    ctx.globalAlpha = hotspot ? Math.min(0.34, 0.18 + Number(hotspot.share || 0) * 0.4) : 0.11;
    ctx.fill(path);
    ctx.globalAlpha = hotspot ? 0.44 : 0.2;
    ctx.strokeStyle = district.color || UI_COLORS.normalNode;
    ctx.lineWidth = hotspot ? 2.2 : 1.2;
    ctx.stroke(path);
    ctx.restore();
  });
}

function drawCanvasSelection(ctx) {
  const selected = mapRuntime.selected;
  if (!selected) {
    return;
  }
  const point = getEntityWorldPoint(selected);
  if (!point) {
    return;
  }
  ctx.save();
  ctx.strokeStyle = UI_COLORS.text;
  ctx.lineWidth = 2;
  ctx.setLineDash([6, 5]);
  ctx.beginPath();
  ctx.arc(point.x, point.y, selected.type === "vehicle" ? 17 : 14, 0, Math.PI * 2);
  ctx.stroke();
  ctx.restore();
}

function drawCanvasHud(ctx, controller) {
  ctx.save();
  ctx.fillStyle = "rgba(255, 253, 249, 0.86)";
  ctx.strokeStyle = "rgba(221, 207, 184, 0.9)";
  ctx.lineWidth = 1;
  roundRect(ctx, controller.viewWidth - 112, 14, 92, 34, 10);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = UI_COLORS.muted;
  ctx.font = "700 12px Microsoft YaHei UI, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(`${Math.round(controller.zoomLevel * 100)}%`, controller.viewWidth - 66, 31);
  ctx.restore();
}

function updateVehiclePosition(vehicleId, vehicle, edge, deltaTime) {
  const current = mapRuntime.vehicleDisplay.get(vehicleId) || {
    x: Number(vehicle.x || 0),
    y: Number(vehicle.y || 0),
    angle: 0,
  };
  let targetX = Number(vehicle.x || current.x);
  let targetY = Number(vehicle.y || current.y);
  let angle = current.angle || 0;

  if (edge) {
    const source = mapRuntime.nodeMap.get(edge.u);
    const target = mapRuntime.nodeMap.get(edge.v);
    if (source && target) {
      const progress = Number.isFinite(Number(vehicle.edge_progress_ratio))
        ? clamp(Number(vehicle.edge_progress_ratio), 0, 1)
        : normalizeProgress(vehicle.edge_progress ?? vehicle.progress ?? vehicle.road_progress ?? 0);
      targetX = source.x + (target.x - source.x) * progress;
      targetY = source.y + (target.y - source.y) * progress;
      angle = Math.atan2(target.y - source.y, target.x - source.x);
    }
  } else {
    angle = Math.atan2(targetY - current.y, targetX - current.x) || current.angle || 0;
  }

  const smoothing = 1 - Math.exp(-Math.max(1, deltaTime) / 110);
  const next = {
    x: current.x + (targetX - current.x) * smoothing,
    y: current.y + (targetY - current.y) * smoothing,
    angle,
  };
  mapRuntime.vehicleDisplay.set(vehicleId, next);
  return next;
}

function prepareVehicleAnimation(frame) {
  const vehicles = frame.vehicles || [];
  const displayPositions = buildVehicleDisplayPositions(frame.nodes || [], vehicles);
  vehicles.forEach((vehicle) => {
    const offsetPosition = displayPositions.get(vehicle.vehicle_id);
    if (offsetPosition && !findVehicleEdge(vehicle, frame)) {
      vehicle.x = offsetPosition.x;
      vehicle.y = offsetPosition.y;
    }
    if (!mapRuntime.vehicleDisplay.has(vehicle.vehicle_id)) {
      mapRuntime.vehicleDisplay.set(vehicle.vehicle_id, {
        x: Number(vehicle.x || 0),
        y: Number(vehicle.y || 0),
        angle: 0,
      });
    }
  });
}

function onCanvasMouseMove(event, frame, zoomLevel, panX, panY) {
  if (!frame) {
    return;
  }
  const controller = mapRuntime.controller;
  const point = controller.eventToWorld(event);
  const hit = hitTest(point.x, point.y, frame);
  mapRuntime.hovered = hit;
  controller.canvasElement.style.cursor = hit ? "pointer" : controller.isDragging ? "grabbing" : "grab";
  if (hit) {
    showMapTooltip(event.clientX, event.clientY, buildTooltipContent(hit));
  } else {
    hideMapTooltip();
  }
}

function onCanvasClick(event, frame, zoomLevel, panX, panY) {
  if (!frame || mapRuntime.controller.wasDraggingRecently()) {
    return;
  }
  const point = mapRuntime.controller.eventToWorld(event);
  const hit = hitTest(point.x, point.y, frame);
  mapRuntime.selected = hit;
  if (!hit) {
    hideEntityDetailsPanel();
    return;
  }
  if (hit.type === "vehicle") {
    showVehicleDetailsPanel(hit.data);
  } else if (hit.type === "task" || hit.type === "node" || hit.type === "station") {
    showTaskDetailsPanel(hit.data);
  }
}

function hitTest(worldX, worldY, frame) {
  const vehicles = frame.vehicles || [];
  for (let index = vehicles.length - 1; index >= 0; index -= 1) {
    const vehicle = vehicles[index];
    const pose = mapRuntime.vehicleDisplay.get(vehicle.vehicle_id) || vehicle;
    if (Math.hypot(worldX - pose.x, worldY - pose.y) <= 13 / mapRuntime.controller.zoomLevel + 6) {
      return { type: "vehicle", id: vehicle.vehicle_id, data: vehicle };
    }
  }

  const taskRows = frame.tasks || mapRuntime.taskRows || [];
  for (let index = taskRows.length - 1; index >= 0; index -= 1) {
    const task = taskRows[index];
    if (!isActiveMapTask(task)) {
      continue;
    }
    const node = mapRuntime.nodeMap.get(getTaskNodeId(task));
    if (node && Math.hypot(worldX - node.x, worldY - node.y) <= 15) {
      return { type: "task", id: task.task_id, data: task };
    }
  }

  const nodes = frame.nodes || [];
  for (let index = nodes.length - 1; index >= 0; index -= 1) {
    const node = nodes[index];
    const radius = getNodeType(node) === "charge" ? 15 : getNodeType(node) === "warehouse" ? 14 : 9;
    if (Math.hypot(worldX - node.x, worldY - node.y) <= radius) {
      return {
        type: getNodeType(node) === "charge" ? "station" : "node",
        id: node.node_id,
        data: node,
      };
    }
  }
  return null;
}

class MapController {
  constructor(canvasElement, initialZoom = 1.0) {
    this.canvasElement = canvasElement;
    this.zoomLevel = initialZoom;
    this.panX = 0;
    this.panY = 0;
    this.minZoom = 0.5;
    this.maxZoom = 3.0;
    this.viewWidth = 960;
    this.viewHeight = 720;
    this.bounds = null;
    this.boundsSignature = "";
    this.isDragging = false;
    this.dragStart = null;
    this.lastDragAt = 0;
    this.bindEvents();
  }

  bindEvents() {
    this.canvasElement.addEventListener("wheel", (event) => this.handleMouseWheel(event), { passive: false });
    this.canvasElement.addEventListener("mousedown", (event) => {
      this.isDragging = true;
      this.dragStart = { x: event.clientX, y: event.clientY, panX: this.panX, panY: this.panY };
      this.canvasElement.style.cursor = "grabbing";
    });
    window.addEventListener("mousemove", (event) => {
      if (!this.isDragging || !this.dragStart) {
        return;
      }
      this.handleMouseDrag(this.dragStart.x, this.dragStart.y, event.clientX, event.clientY);
      this.lastDragAt = performance.now();
    });
    window.addEventListener("mouseup", () => {
      this.isDragging = false;
      this.dragStart = null;
      this.canvasElement.style.cursor = "grab";
    });
    window.addEventListener("resize", () => this.resetView());
  }

  setBounds(bounds) {
    const nextSignature = buildBoundsSignature(bounds);
    const shouldReset = this.boundsSignature !== nextSignature;
    this.bounds = bounds;
    this.boundsSignature = nextSignature;
    if (shouldReset) {
      this.resetView();
    }
  }

  syncViewSize() {
    const rect = this.canvasElement.getBoundingClientRect();
    this.viewWidth = rect.width || 960;
    this.viewHeight = rect.height || 720;
  }

  resizeForDpi() {
    this.syncViewSize();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const width = Math.round(this.viewWidth * dpr);
    const height = Math.round(this.viewHeight * dpr);
    if (this.canvasElement.width !== width || this.canvasElement.height !== height) {
      this.canvasElement.width = width;
      this.canvasElement.height = height;
    }
    const ctx = this.canvasElement.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return ctx;
  }

  handleMouseWheel(event) {
    event.preventDefault();
    const rect = this.canvasElement.getBoundingClientRect();
    const mouseX = event.clientX - rect.left;
    const mouseY = event.clientY - rect.top;
    const worldBefore = this.screenToWorld(mouseX, mouseY);
    const zoomFactor = event.deltaY < 0 ? 1.12 : 0.89;
    this.zoomLevel = clamp(this.zoomLevel * zoomFactor, this.minZoom, this.maxZoom);
    this.panX = mouseX - worldBefore.x * this.zoomLevel;
    this.panY = mouseY - worldBefore.y * this.zoomLevel;
  }

  handleMouseDrag(startX, startY, currentX, currentY) {
    if (!this.dragStart) {
      return;
    }
    this.panX = this.dragStart.panX + currentX - startX;
    this.panY = this.dragStart.panY + currentY - startY;
  }

  zoomBy(factor) {
    const centerX = this.viewWidth / 2;
    const centerY = this.viewHeight / 2;
    const worldBefore = this.screenToWorld(centerX, centerY);
    this.zoomLevel = clamp(this.zoomLevel * factor, this.minZoom, this.maxZoom);
    this.panX = centerX - worldBefore.x * this.zoomLevel;
    this.panY = centerY - worldBefore.y * this.zoomLevel;
  }

  resetView() {
    this.syncViewSize();
    this.zoomLevel = 1.0;
    this.panX = 0;
    this.panY = 0;
    if (!this.bounds) {
      return;
    }
    const scaleX = this.viewWidth / this.bounds.width;
    const scaleY = this.viewHeight / this.bounds.height;
    this.zoomLevel = clamp(Math.min(scaleX, scaleY) * 0.92, this.minZoom, this.maxZoom);
    this.panX = (this.viewWidth - this.bounds.width * this.zoomLevel) / 2 - this.bounds.minX * this.zoomLevel;
    this.panY = (this.viewHeight - this.bounds.height * this.zoomLevel) / 2 - this.bounds.minY * this.zoomLevel;
  }

  screenToWorld(x, y) {
    return {
      x: (x - this.panX) / this.zoomLevel,
      y: (y - this.panY) / this.zoomLevel,
    };
  }

  eventToWorld(event) {
    const rect = this.canvasElement.getBoundingClientRect();
    return this.screenToWorld(event.clientX - rect.left, event.clientY - rect.top);
  }

  wasDraggingRecently() {
    return performance.now() - this.lastDragAt < 120;
  }
}

function showMapTooltip(clientX, clientY, html) {
  const tooltip = document.getElementById("map-tooltip");
  if (!tooltip) {
    return;
  }
  tooltip.innerHTML = html;
  tooltip.classList.remove("hidden");
  tooltip.style.left = `${clientX + 14}px`;
  tooltip.style.top = `${clientY + 14}px`;
}

function hideMapTooltip() {
  const tooltip = document.getElementById("map-tooltip");
  if (tooltip) {
    tooltip.classList.add("hidden");
  }
}

function buildTooltipContent(hit) {
  if (hit.type === "vehicle") {
    const vehicle = hit.data;
    const pose = mapRuntime.vehicleDisplay.get(vehicle.vehicle_id) || vehicle;
    const batteryRatio = Number(vehicle.battery_ratio ?? normalizeBattery(vehicle.battery));
    return `
      <strong>车辆 #${escapeHtml(vehicle.vehicle_id)}</strong>
      <span>状态：${escapeHtml(vehicle.status || "-")}</span>
      <span>电量：${escapeHtml(vehicle.battery ?? "-")} (${Math.round(batteryRatio * 100)}%)</span>
      <span>当前位置：${escapeHtml(buildVehicleRoadText(vehicle))}</span>
      <span>执行任务：${escapeHtml(vehicle.task_id ? `任务 #${vehicle.task_id}` : "未绑定")}</span>
      <span>坐标：${pose.x.toFixed(0)}, ${pose.y.toFixed(0)}</span>
    `;
  }
  if (hit.type === "task") {
    const task = hit.data;
    return `
      <strong>任务 #${escapeHtml(task.task_id ?? "-")}</strong>
      <span>状态：${escapeHtml(task.status || "-")}</span>
      <span>重量：${escapeHtml(task.weight || "-")}</span>
      <span>时效截止：Tick ${escapeHtml(task.deadline ?? "-")}</span>
      <span>目标节点：${escapeHtml(getTaskNodeId(task) ?? "-")}</span>
    `;
  }
  const node = hit.data;
  return `
    <strong>${hit.type === "station" ? "补能站点" : "路网节点"} #${escapeHtml(node.node_id)}</strong>
    <span>类型：${escapeHtml(getNodeType(node))}</span>
    <span>坐标：${Number(node.x).toFixed(0)}, ${Number(node.y).toFixed(0)}</span>
  `;
}

function showVehicleDetailsPanel(vehicle) {
  const panel = document.getElementById("entity-details-panel");
  const title = document.getElementById("entity-panel-title");
  const content = document.getElementById("entity-panel-content");
  if (!panel || !title || !content) {
    return;
  }
  const batteryRatio = Number(vehicle.battery_ratio ?? normalizeBattery(vehicle.battery));
  title.textContent = `车辆运力详情 #${vehicle.vehicle_id}`;
  content.innerHTML = `
    <div class="detail-grid">
      <span>ID</span><strong>${escapeHtml(vehicle.vehicle_id)}</strong>
      <span>当前状态</span><strong>${escapeHtml(vehicle.status || "-")}</strong>
      <span>电量</span><strong>${escapeHtml(vehicle.battery ?? "-")} (${Math.round(batteryRatio * 100)}%)</strong>
      <span>载重</span><strong>${escapeHtml(vehicle.load ?? vehicle.cargo ?? "0")}</strong>
      <span>执行任务</span><strong>${escapeHtml(vehicle.task_id ? `任务 #${vehicle.task_id}` : "未绑定")}</strong>
      <span>当前位置</span><strong>${escapeHtml(buildVehicleRoadText(vehicle))}</strong>
    </div>
  `;
  panel.classList.remove("hidden");
}

function showTaskDetailsPanel(entity) {
  const panel = document.getElementById("entity-details-panel");
  const title = document.getElementById("entity-panel-title");
  const content = document.getElementById("entity-panel-content");
  if (!panel || !title || !content) {
    return;
  }

  if (entity && entity.task_id !== undefined) {
    title.textContent = `任务详情 #${entity.task_id}`;
    const candidates = findCandidateVehicles(entity).slice(0, 5);
    content.innerHTML = `
      <div class="detail-grid">
        <span>任务 ID</span><strong>${escapeHtml(entity.task_id)}</strong>
        <span>状态</span><strong>${escapeHtml(entity.status || "-")}</strong>
        <span>目标节点</span><strong>${escapeHtml(getTaskNodeId(entity) ?? "-")}</strong>
        <span>重量</span><strong>${escapeHtml(entity.weight || "-")}</strong>
        <span>时效截止</span><strong>Tick ${escapeHtml(entity.deadline ?? "-")}</strong>
      </div>
      <h4>候选运力</h4>
      <div class="candidate-list">
        ${candidates.map((vehicle) => `<span>车辆 #${escapeHtml(vehicle.vehicle_id)} · ${escapeHtml(vehicle.status || "-")} · ${escapeHtml(vehicle.battery || "-")}</span>`).join("") || "<span>暂无候选运力</span>"}
      </div>
    `;
  } else {
    title.textContent = `${getNodeType(entity) === "charge" ? "补能站点" : "路网节点"}详情 #${entity.node_id}`;
    content.innerHTML = `
      <div class="detail-grid">
        <span>节点 ID</span><strong>${escapeHtml(entity.node_id)}</strong>
        <span>类型</span><strong>${escapeHtml(getNodeType(entity))}</strong>
        <span>坐标</span><strong>${Number(entity.x).toFixed(0)}, ${Number(entity.y).toFixed(0)}</strong>
        <span>活跃任务</span><strong>${escapeHtml(entity.active_task_count || 0)}</strong>
      </div>
    `;
  }
  panel.classList.remove("hidden");
}

function hideEntityDetailsPanel() {
  const panel = document.getElementById("entity-details-panel");
  if (panel) {
    panel.classList.add("hidden");
  }
}

function findVehicleEdge(vehicle, frame) {
  if (vehicle.edge && vehicle.edge.u !== undefined && vehicle.edge.v !== undefined) {
    return vehicle.edge;
  }
  if (vehicle.current_node_id !== undefined && vehicle.next_node_id !== undefined && vehicle.next_node_id !== null) {
    return { u: vehicle.current_node_id, v: vehicle.next_node_id };
  }
  if (vehicle.edge_u !== undefined && vehicle.edge_v !== undefined) {
    return { u: vehicle.edge_u, v: vehicle.edge_v };
  }
  if (vehicle.from_node_id !== undefined && vehicle.to_node_id !== undefined) {
    return { u: vehicle.from_node_id, v: vehicle.to_node_id };
  }
  const nodeId = vehicle.current_node_id ?? vehicle.node_id;
  const targetId = vehicle.target_node_id;
  if (nodeId !== undefined && targetId !== undefined && nodeId !== targetId) {
    return { u: nodeId, v: targetId };
  }
  return null;
}

function buildTaskNodeMap(taskRows) {
  const taskMap = new Map();
  taskRows.forEach((task) => {
    const nodeId = getTaskNodeId(task);
    if (nodeId !== undefined && nodeId !== null) {
      taskMap.set(task.task_id, nodeId);
    }
  });
  return taskMap;
}

function getTaskNodeId(task) {
  const value = task.target_node_id ?? task.target ?? task.node_id ?? task.node;
  const numericValue = Number(value);
  return Number.isFinite(numericValue) ? numericValue : value;
}

function getNodeType(node) {
  return node.node_type || node.type || "task";
}

function isPendingTask(task) {
  const text = String(task.status || "").toLowerCase();
  return text.includes("pending") || text.includes("待") || text.includes("未") || text.includes("分配");
}

function isActiveMapTask(task) {
  const text = String(task.status || "");
  return !text.includes("已完成");
}

function isIdleVehicle(vehicle) {
  const text = String(vehicle.status || "").toUpperCase();
  return text.includes("IDLE") || String(vehicle.status || "").includes("闲");
}

function canvasVehicleColor(status) {
  const text = String(status || "").toUpperCase();
  if (text.includes("MOVING") || String(status).includes("行")) return UI_COLORS.ok;
  if (text.includes("CHARGING") || String(status).includes("充") || String(status).includes("补能")) return UI_COLORS.teal;
  if (text.includes("RETURNING") || String(status).includes("返")) return UI_COLORS.warn;
  if (text.includes("QUEUING") || String(status).includes("排")) return UI_COLORS.danger;
  return UI_COLORS.muted;
}

function normalizeProgress(value) {
  const number = Number(value || 0);
  if (number > 1) {
    return clamp(number / 100, 0, 1);
  }
  return clamp(number, 0, 1);
}

function normalizeBattery(value) {
  const number = Number(value || 0);
  if (number > 1) {
    return clamp(number / 1000, 0, 1);
  }
  return clamp(number, 0, 1);
}

function buildVehicleRoadText(vehicle) {
  const progress = vehicle.edge_progress ?? vehicle.progress ?? vehicle.road_progress;
  if (progress !== undefined) {
    return `道路进度 ${Math.round(normalizeProgress(progress) * 100)}%`;
  }
  return `节点 ${vehicle.current_node_id ?? vehicle.node_id ?? "-"}`;
}

function getEntityWorldPoint(entity) {
  if (entity.type === "vehicle") {
    return mapRuntime.vehicleDisplay.get(entity.id) || entity.data;
  }
  if (entity.type === "task") {
    return mapRuntime.nodeMap.get(getTaskNodeId(entity.data));
  }
  return entity.data;
}

function findCandidateVehicles(task) {
  const vehicles = state.data?.vehicle_rows || [];
  return vehicles
    .slice()
    .sort((left, right) => String(left.status).localeCompare(String(right.status)));
}

function polygonToPath2D(polygon) {
  const path = new Path2D();
  if (!polygon.length) {
    return path;
  }
  path.moveTo(polygon[0].x, polygon[0].y);
  polygon.slice(1).forEach((point) => path.lineTo(point.x, point.y));
  path.closePath();
  return path;
}

function roundRect(ctx, x, y, width, height, radius) {
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.arcTo(x + width, y, x + width, y + height, radius);
  ctx.arcTo(x + width, y + height, x, y + height, radius);
  ctx.arcTo(x, y + height, x, y, radius);
  ctx.arcTo(x, y, x + width, y, radius);
  ctx.closePath();
}

function renderLegend() {
  const container = document.getElementById("network-legend");
  const items = [
    ["主干道", UI_COLORS.roadArterial, "道路"],
    ["联络道", UI_COLORS.roadCollector, "道路"],
    ["补能走廊", UI_COLORS.roadCharging, "虚线道路"],
    ["普通道路", UI_COLORS.roadLocal, "道路"],
    ["仓库", UI_COLORS.warehouse, "节点"],
    ["补能站点", UI_COLORS.station, "站点"],
    ["高压站点", UI_COLORS.danger, "压力环"],
    ["普通节点", UI_COLORS.normalNode, "节点"],
    ["待分配任务", UI_COLORS.pendingTask, "任务"],
    ["执行中任务", UI_COLORS.runningTask, "任务"],
    ["行驶车辆", UI_COLORS.ok, "车辆"],
    ["补能车辆", UI_COLORS.teal, "车辆"],
    ["排队车辆", UI_COLORS.danger, "车辆"],
  ];
  const districts = arguments[0] || [];
  const districtRows = arguments[1] || [];
  const hotspotMap = new Map(
    districtRows.map((row, index) => [String(row.district), { ...row, rank: index + 1 }]),
  );
  districts.forEach((district) => {
    const hotspot = hotspotMap.get(String(district.name));
    items.push([
      String(district.name),
      district.color,
      hotspot ? `热点${hotspot.rank} · ${hotspot.active}单` : "常规热度",
    ]);
  });
  container.innerHTML = items.map(([label, color, note]) => `
    <div class="legend-pill">
      <span class="legend-swatch" style="background:${color}"></span>
      <span>${escapeHtml(label)}</span>
      ${note ? `<small>${escapeHtml(note)}</small>` : ""}
    </div>
  `).join("");
}

function computeBounds(nodes, districts) {
  const xs = nodes.map((node) => node.x);
  const ys = nodes.map((node) => node.y);
  districts.forEach((district) => {
    xs.push(district.center_x - district.radius_x, district.center_x + district.radius_x);
    ys.push(district.center_y - district.radius_y, district.center_y + district.radius_y);
  });
  const padding = 36;
  const minX = Math.min(...xs) - padding;
  const maxX = Math.max(...xs) + padding;
  const minY = Math.min(...ys) - padding;
  const maxY = Math.max(...ys) + padding;
  return {
    minX,
    minY,
    width: maxX - minX,
    height: maxY - minY,
  };
}

function buildDistrictPolygons(districts, bounds) {
  const outer = [
    { x: bounds.minX, y: bounds.minY },
    { x: bounds.minX + bounds.width, y: bounds.minY },
    { x: bounds.minX + bounds.width, y: bounds.minY + bounds.height },
    { x: bounds.minX, y: bounds.minY + bounds.height },
  ];

  return districts.map((district, index) => {
    let polygon = outer.map((point) => ({ ...point }));
    const centerA = { x: district.center_x, y: district.center_y };

    districts.forEach((other, otherIndex) => {
      if (index === otherIndex) {
        return;
      }
      const centerB = { x: other.center_x, y: other.center_y };
      polygon = clipPolygonByBisector(polygon, centerA, centerB);
    });

    return polygon;
  });
}

function clipPolygonByBisector(polygon, centerA, centerB) {
  if (!polygon.length) {
    return polygon;
  }

  const result = [];
  let previous = polygon[polygon.length - 1];
  let previousValue = signedDistanceToBisector(previous, centerA, centerB);

  polygon.forEach((current) => {
    const currentValue = signedDistanceToBisector(current, centerA, centerB);
    const previousInside = previousValue <= 0;
    const currentInside = currentValue <= 0;

    if (currentInside !== previousInside) {
      const intersection = intersectSegmentWithBisector(previous, current, previousValue, currentValue);
      if (intersection) {
        result.push(intersection);
      }
    }

    if (currentInside) {
      result.push(current);
    }

    previous = current;
    previousValue = currentValue;
  });

  return result;
}

function signedDistanceToBisector(point, centerA, centerB) {
  return (
    2 * point.x * (centerB.x - centerA.x) +
    2 * point.y * (centerB.y - centerA.y) +
    centerA.x * centerA.x +
    centerA.y * centerA.y -
    centerB.x * centerB.x -
    centerB.y * centerB.y
  );
}

function intersectSegmentWithBisector(start, end, startValue, endValue) {
  const denominator = startValue - endValue;
  if (Math.abs(denominator) < 1e-9) {
    return null;
  }
  const ratio = startValue / denominator;
  return {
    x: start.x + (end.x - start.x) * ratio,
    y: start.y + (end.y - start.y) * ratio,
  };
}

function countRoadTypes(edges) {
  const counts = { local: 0, collector: 0, charging: 0, arterial: 0 };
  edges.forEach((edge) => {
    counts[edge.road_type] = (counts[edge.road_type] || 0) + 1;
  });
  return counts;
}

function buildVehicleDisplayPositions(nodes, vehicles) {
  const nodeMap = new Map(nodes.map((node) => [node.node_id, node]));
  const positions = new Map();
  const grouped = new Map();

  vehicles.forEach((vehicle) => {
    const node = nodeMap.get(vehicle.current_node_id);
    const anchored = node && Math.hypot(vehicle.x - node.x, vehicle.y - node.y) < 1.8;
    if (!anchored) {
      positions.set(vehicle.vehicle_id, { x: vehicle.x, y: vehicle.y });
      return;
    }

    const groupKey = `node-${node.node_id}`;
    if (!grouped.has(groupKey)) {
      grouped.set(groupKey, { node, vehicles: [] });
    }
    grouped.get(groupKey).vehicles.push(vehicle);
  });

  grouped.forEach(({ node, vehicles: groupedVehicles }) => {
    const radius = node.node_type === "charge" ? 24 : node.node_type === "warehouse" ? 20 : 14;
    const offsets = radialOffsets(groupedVehicles.length, radius);
    groupedVehicles
      .slice()
      .sort((left, right) => left.vehicle_id - right.vehicle_id)
      .forEach((vehicle, index) => {
        positions.set(vehicle.vehicle_id, {
          x: node.x + offsets[index].x,
          y: node.y + offsets[index].y,
        });
      });
  });

  return positions;
}

function radialOffsets(count, radius) {
  if (count <= 1) {
    return [{ x: 0, y: 0 }];
  }
  return Array.from({ length: count }, (_, index) => {
    const angle = (Math.PI * 2 * index / count) - Math.PI / 2;
    return {
      x: Math.cos(angle) * radius,
      y: Math.sin(angle) * radius,
    };
  });
}

function buildBoundsSignature(bounds) {
  if (!bounds) {
    return "";
  }
  return [bounds.minX, bounds.minY, bounds.width, bounds.height]
    .map((value) => Math.round(Number(value) * 10) / 10)
    .join(":");
}

function getSystemHealth(data) {
  const summary = data.summary || {};
  const chargeStats = data.charge_stats || {};
  const pending = Number(summary.pending_tasks || 0);
  const overdue = Number(summary.overdue_tasks || 0);
  const peakShare = Number(chargeStats.peak_share || 0);

  if (overdue > 0) {
    return {
      title: "存在风险",
      tone: "danger",
      note: `已有 ${overdue} 个超时任务`,
    };
  }
  if (pending >= 12 || peakShare > 0.5) {
    return {
      title: "高负荷",
      tone: "warn",
      note: `待分配 ${pending} 单，峰值压力 ${formatPercent(peakShare)}`,
    };
  }
  return {
    title: "运行平稳",
    tone: "ok",
    note: "任务、车辆与补能网络均处于可控区间",
  };
}

function taskUrgency(remaining, status) {
  if (String(status).includes("完成")) {
    return "done";
  }
  if (remaining === null) {
    return "normal";
  }
  if (remaining < 0 || String(status).includes("超时")) {
    return "overdue";
  }
  if (remaining <= 8) {
    return "urgent";
  }
  if (remaining <= 20) {
    return "watch";
  }
  return "normal";
}

function showToast(message, tone = "success") {
  const container = document.getElementById("toast-container");
  if (!container) {
    return;
  }
  container.innerHTML = `<div class="toast toast-${escapeHtml(tone)}">${escapeHtml(message)}</div>`;
  window.clearTimeout(state.toastTimer);
  state.toastTimer = window.setTimeout(() => {
    container.innerHTML = "";
  }, 2600);
}

function clamp(value, min, max) {
  return Math.max(min, Math.min(max, value));
}

function levelBadge(level) {
  const text = String(level || "");
  const className = text.includes("高")
    ? "danger"
    : text.includes("中")
      ? "warn"
      : "ok";
  return `<span class="badge ${className}">${escapeHtml(text)}</span>`;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function svgEscape(value) {
  return escapeHtml(value);
}

function formatFloat(value) {
  return Number(value || 0).toFixed(1);
}

function formatSigned(value, digits = 1) {
  const number = Number(value || 0);
  const sign = number > 0 ? "+" : "";
  return `${sign}${number.toFixed(digits)}`;
}

function formatPercent(value) {
  return `${Math.round(Number(value || 0) * 100)}%`;
}

function formatSignedPercent(value) {
  const number = Number(value || 0) * 100;
  const sign = number > 0 ? "+" : "";
  return `${sign}${number.toFixed(0)}%`;
}
