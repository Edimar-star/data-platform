/* edmarod · Data / ML Lakehouse Studio v2 (Keyless Esri Maps + Custom Dropdowns + Stitch Layout) */

const state = {
  region: "all",
  yearFrom: 2020,
  yearTo: 2026,
  severity: "all",
  activeTab: "overview",
  basemap: "canvas",
  regionsData: [],
  lastSeries: [],
  map: null,
  tileLayer: null,
  hotspotLayer: null,
  charts: {},
  sqlPresets: [],
  predictTimer: null,
};

const YEARS = [2020, 2021, 2022, 2023, 2024, 2025, 2026];

const SEVERITIES = [
  { value: "all", label: "All Severities" },
  { value: "extreme", label: "Extreme (>=190 MW)" },
  { value: "high", label: "High (115–189 MW)" },
  { value: "moderate", label: "Moderate (55–114 MW)" },
  { value: "low", label: "Low (<55 MW)" },
];

const SEVERITY_COLORS = {
  extreme: "#dc2626",
  high: "#ea580c",
  moderate: "#f59e0b",
  low: "#eab308",
};

const RISK_STYLE = {
  critical: { color: "#dc2626", bg: "rgba(220,38,38,0.14)", bar: "#dc2626" },
  high: { color: "#ea580c", bg: "rgba(234,88,12,0.14)", bar: "#ea580c" },
  moderate: { color: "#d97706", bg: "rgba(217,119,6,0.14)", bar: "#f59e0b" },
  low: { color: "#15803d", bg: "rgba(21,128,61,0.14)", bar: "#16a34a" },
};

const SCENARIO_PRESETS = {
  heatwave: { temp: 39.5, humidity: 15, wind: 36, precip: 0, drought: 42, ndvi: 0.34, anomaly: -0.14, month: 8 },
  windy: { temp: 31.0, humidity: 20, wind: 54, precip: 0, drought: 22, ndvi: 0.46, anomaly: -0.07, month: 9 },
  monsoon: { temp: 22.0, humidity: 84, wind: 10, precip: 24, drought: 0, ndvi: 0.78, anomaly: 0.06, month: 4 },
};

/* 100% Keyless Esri ArcGIS Public Basemaps (zero API key watermarks!) */
const BASEMAPS = {
  canvas: {
    url: "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
    attribution: "&copy; Esri, HERE, Garmin, FAO, NOAA, USGS",
    maxZoom: 15,
  },
  satellite: {
    url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    attribution: "&copy; Esri, Maxar, Earthstar Geographics",
    maxZoom: 15,
  },
  dark: {
    url: "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
    attribution: "&copy; Esri, HERE, Garmin, OpenStreetMap contributors",
    maxZoom: 15,
  },
};

function esc(v) {
  return String(v == null ? "" : v)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function apiJson(path, options) {
  const res = await fetch(path, options);
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}

function fmtNum(n) {
  return Number(n || 0).toLocaleString("en-US");
}

function queryString(extra = {}) {
  return new URLSearchParams({
    region: state.region,
    year_from: String(state.yearFrom),
    year_to: String(state.yearTo),
    ...extra,
  }).toString();
}

/* Custom Dropdown Engine (replaces all native OS <select> controls) */
function closeAllDropdowns() {
  document.querySelectorAll(".c-dd.is-open").forEach((el) => {
    el.classList.remove("is-open");
    const btn = el.querySelector(".c-dd-btn");
    if (btn) btn.setAttribute("aria-expanded", "false");
  });
}

function renderDropdown(ddId, options, selectedValue, onSelect) {
  const root = document.getElementById(ddId);
  if (!root) return;
  const valEl = root.querySelector(".c-dd-val");
  const menu = root.querySelector(".c-dd-menu");
  const match = options.find((o) => String(o.value) === String(selectedValue)) || options[0];
  if (valEl && match) valEl.textContent = match.label;

  menu.innerHTML = options
    .map((o) => {
      const sel = String(o.value) === String(selectedValue);
      return `<button type="button" class="c-dd-opt${sel ? " is-selected" : ""}" data-val="${esc(o.value)}" role="option" aria-selected="${sel}">
        <span>${esc(o.label)}</span>${sel ? "<span>✓</span>" : ""}
      </button>`;
    })
    .join("");

  menu.querySelectorAll(".c-dd-opt").forEach((opt) => {
    opt.addEventListener("click", (e) => {
      e.stopPropagation();
      const val = opt.getAttribute("data-val");
      closeAllDropdowns();
      onSelect(val);
    });
  });
}

function initDropdownTriggers() {
  document.querySelectorAll(".c-dd").forEach((dd) => {
    const btn = dd.querySelector(".c-dd-btn");
    if (!btn) return;
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = !dd.classList.contains("is-open");
      closeAllDropdowns();
      if (willOpen) {
        dd.classList.add("is-open");
        btn.setAttribute("aria-expanded", "true");
      }
    });
  });
  document.addEventListener("click", closeAllDropdowns);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeAllDropdowns();
  });
}

function refreshFilterDropdowns() {
  const regionOpts = [{ value: "all", label: "All 6 Ecosystems" }].concat(
    state.regionsData.map((r) => ({ value: r.region, label: `${r.region_label} (${r.country})` }))
  );
  renderDropdown("dd-region", regionOpts, state.region, (val) => {
    state.region = val;
    flyToRegion(val);
    refreshFilterDropdowns();
    refreshAnalytics();
  });

  const yearOpts = YEARS.map((y) => ({ value: String(y), label: String(y) }));
  renderDropdown("dd-year-from", yearOpts, String(state.yearFrom), (val) => {
    state.yearFrom = parseInt(val, 10);
    if (state.yearFrom > state.yearTo) state.yearTo = state.yearFrom;
    refreshFilterDropdowns();
    refreshAnalytics();
  });
  renderDropdown("dd-year-to", yearOpts, String(state.yearTo), (val) => {
    state.yearTo = parseInt(val, 10);
    if (state.yearTo < state.yearFrom) state.yearFrom = state.yearTo;
    refreshFilterDropdowns();
    refreshAnalytics();
  });

  renderDropdown("dd-severity", SEVERITIES, state.severity, (val) => {
    state.severity = val;
    refreshFilterDropdowns();
    refreshAnalytics();
  });
}

/* Top-level App Tabs */
function initTabs() {
  const sqlCard = document.getElementById("overview-sql-host");
  const fullSqlHost = document.getElementById("full-sql-host");
  const overviewPanel = document.getElementById("panel-overview");

  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeTab = btn.dataset.tab;
      document.querySelectorAll(".nav-tab").forEach((b) => b.classList.toggle("is-active", b === btn));
      document.querySelectorAll(".view-panel").forEach((p) => p.classList.remove("is-active"));
      const target = document.getElementById(`panel-${state.activeTab}`);
      if (target) target.classList.add("is-active");

      // Move live SQL card smoothly between Overview Studio and dedicated SQL Explorer tab
      if (state.activeTab === "sql" && sqlCard && fullSqlHost) {
        fullSqlHost.appendChild(sqlCard);
      } else if (sqlCard && overviewPanel && sqlCard.parentElement !== overviewPanel) {
        overviewPanel.appendChild(sqlCard);
      }

      if (state.activeTab === "overview" && state.map) {
        setTimeout(() => state.map.invalidateSize(), 60);
      }
      if (state.activeTab === "charts" && state.lastSeries.length) {
        setTimeout(() => renderCharts(state.lastSeries, state.regionsData), 50);
      }
    });
  });
}

/* Keyless Leaflet Map with Live Cursor Telemetry & 3 Basemap Layers */
function setBasemap(key) {
  const cfg = BASEMAPS[key] || BASEMAPS.canvas;
  state.basemap = key;
  if (state.tileLayer && state.map) {
    state.map.removeLayer(state.tileLayer);
  }
  state.tileLayer = L.tileLayer(cfg.url, {
    attribution: cfg.attribution,
    maxZoom: cfg.maxZoom,
  }).addTo(state.map);

  document.querySelectorAll("[data-basemap]").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.basemap === key);
  });
}

function initMap() {
  state.map = L.map("map", { center: [14, -52], zoom: 2, minZoom: 2, worldCopyJump: true });
  const initialTheme = document.documentElement.getAttribute("data-theme") || "light";
  setBasemap(initialTheme === "dark" ? "dark" : "canvas");
  state.hotspotLayer = L.layerGroup().addTo(state.map);

  state.map.on("mousemove", (e) => {
    const lat = e.latlng.lat;
    const lon = e.latlng.lng;
    const ns = lat >= 0 ? "N" : "S";
    const ew = lon >= 0 ? "E" : "W";
    document.getElementById("cursor-coords").textContent =
      `${Math.abs(lat).toFixed(4)}° ${ns}, ${Math.abs(lon).toFixed(4)}° ${ew} · EPSG:4326`;
  });

  document.querySelectorAll("[data-basemap]").forEach((btn) => {
    btn.addEventListener("click", () => setBasemap(btn.dataset.basemap));
  });
}

function flyToRegion(regionId) {
  if (!state.map) return;
  const match = state.regionsData.find((r) => r.region === regionId);
  if (match) {
    state.map.flyTo([match.lat, match.lon], 6, { duration: 0.7 });
    document.getElementById("map-heading").textContent = `${match.region_label} (${match.country}) — Geospatial Lakehouse`;
  } else {
    state.map.flyTo([14, -52], 2, { duration: 0.7 });
    document.getElementById("map-heading").textContent = "Global Wildfire & NDVI Geospatial Lakehouse";
  }
}

async function loadManifest() {
  const m = await apiJson("/api/v1/manifest");
  document.querySelector("#manifest-pill span").textContent =
    `${fmtNum(m.rows_total)} rows · ${m.parquet_partitions} Parquet`;
  document.getElementById("kpi-partitions").textContent =
    `${m.parquet_partitions} Hive partitions · ${m.curated_size_mb} MB zero-copy`;
}

async function refreshAnalytics() {
  const [overview, regionsRes, hotspotsRes, tsRes] = await Promise.all([
    apiJson(`/api/v1/overview?${queryString()}`),
    apiJson(`/api/v1/regions?year_from=${state.yearFrom}&year_to=${state.yearTo}`),
    apiJson(`/api/v1/hotspots?${queryString({ severity: state.severity, limit: "350" })}`),
    apiJson(`/api/v1/timeseries?${queryString()}`),
  ]);

  const k = overview.kpis || {};
  document.getElementById("kpi-obs").textContent = fmtNum(k.total_observations);
  document.getElementById("kpi-fires").textContent = fmtNum(k.total_fires);
  document.getElementById("kpi-fire-rate").textContent = `${k.fire_rate_pct ?? 0}% rate`;
  document.getElementById("kpi-severe").textContent = fmtNum(k.severe_fires);
  document.getElementById("kpi-max-frp").textContent = `Max ${k.max_frp_mw ?? 0} MW`;
  document.getElementById("kpi-climate").textContent = `${k.avg_temp_c ?? 0}°C · ${k.avg_humidity_pct ?? 0}% RH`;
  document.getElementById("kpi-ndvi").textContent = `${k.avg_ndvi ?? 0}`;
  document.getElementById("kpi-ndvi-anom").textContent =
    `Anom ${k.avg_ndvi_anomaly >= 0 ? "+" : ""}${k.avg_ndvi_anomaly ?? 0}`;
  const ndviPct = Math.max(0, Math.min(100, Math.round((Number(k.avg_ndvi) || 0) * 100)));
  document.getElementById("kpi-ndvi-fill").style.width = `${ndviPct}%`;

  document.getElementById("query-latency-pill").textContent = `DuckDB: ${overview.query_ms} ms`;
  document.getElementById("kpi-speed-sub").textContent = `DuckDB query: ${overview.query_ms} ms · Hive Parquet`;
  document.getElementById("ts-latency").textContent = `${tsRes.query_ms} ms`;

  state.regionsData = regionsRes.regions || [];
  state.lastSeries = tsRes.series || [];
  refreshFilterDropdowns();
  renderRegionCards(state.regionsData);
  renderHotspots(hotspotsRes.hotspots || []);
  renderCharts(state.lastSeries, state.regionsData);
}

function renderRegionCards(regions) {
  const container = document.getElementById("region-cards");
  container.innerHTML = "";
  regions.forEach((r) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `eco-tile${state.region === r.region ? " is-selected" : ""}`;
    btn.innerHTML = `
      <div class="eco-tile-top">
        <span>${esc(r.region_label)}</span>
        <span class="eco-tile-rate">${r.fire_rate_pct}%</span>
      </div>
      <div class="eco-tile-sub">
        <span>${esc(r.country)} · NDVI ${r.avg_ndvi}</span>
        <span>${r.avg_temp_c}°C</span>
      </div>
    `;
    btn.addEventListener("click", () => {
      state.region = state.region === r.region ? "all" : r.region;
      flyToRegion(state.region);
      refreshFilterDropdowns();
      refreshAnalytics();
    });
    container.appendChild(btn);
  });
}

function renderHotspots(hotspots) {
  state.hotspotLayer.clearLayers();
  document.getElementById("hotspot-count-label").textContent = `${hotspots.length} hotspots plotted`;
  hotspots.forEach((h) => {
    const color = SEVERITY_COLORS[h.severity] || "#f59e0b";
    const radius = h.severity === "extreme" ? 7.5 : h.severity === "high" ? 5.8 : 4.2;
    const marker = L.circleMarker([h.lat, h.lon], {
      radius,
      color: "#ffffff",
      fillColor: color,
      fillOpacity: 0.86,
      weight: 1.2,
    });
    marker.bindPopup(`
      <div style="font-family:'Plus Jakarta Sans',sans-serif;font-size:12px;line-height:1.45;">
        <strong>${esc(h.region_label)}</strong> (${esc(h.observed_date)})<br/>
        Severity: <strong style="color:${color}">${esc(h.severity).toUpperCase()}</strong> · FRP: <b>${h.frp_mw} MW</b><br/>
        Temp: ${h.temp_c}°C · RH: ${h.humidity_pct}% · Wind: ${h.wind_kmh} km/h<br/>
        Drought: ${h.drought_days}d · NDVI: ${h.ndvi}
      </div>
    `);
    marker.addTo(state.hotspotLayer);
  });
}

function renderCharts(series, regions) {
  const isDark = document.documentElement.getAttribute("data-theme") === "dark";
  const tickColor = isDark ? "#8aa0bd" : "#64748b";
  const gridColor = isDark ? "rgba(148,163,184,0.12)" : "rgba(100,116,139,0.14)";
  const legendColor = isDark ? "#e2e8f0" : "#1e293b";

  const labels = series.map((s) => s.period);
  const fires = series.map((s) => s.fires);
  const temps = series.map((s) => s.avg_temp_c);
  const ndvi = series.map((s) => s.avg_ndvi);
  const precip = series.map((s) => s.avg_precip_mm);

  const commonScale = { ticks: { color: tickColor, maxTicksLimit: 10 }, grid: { color: gridColor } };

  if (state.charts.firesTemp) state.charts.firesTemp.destroy();
  state.charts.firesTemp = new Chart(document.getElementById("chart-fires-temp"), {
    type: "bar",
    data: {
      labels,
      datasets: [
        { label: "Fire Detections", data: fires, backgroundColor: "rgba(234,88,12,0.72)", yAxisID: "y" },
        { label: "Avg Temp (°C)", data: temps, type: "line", borderColor: isDark ? "#38bdf8" : "#0369a1", tension: 0.3, pointRadius: 0, yAxisID: "y1" },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: legendColor } } },
      scales: {
        x: commonScale,
        y: { ...commonScale, position: "left" },
        y1: { ...commonScale, position: "right", grid: { drawOnChartArea: false } },
      },
    },
  });

  if (state.charts.ndviPrecip) state.charts.ndviPrecip.destroy();
  state.charts.ndviPrecip = new Chart(document.getElementById("chart-ndvi-precip"), {
    type: "line",
    data: {
      labels,
      datasets: [
        { label: "Mean NDVI", data: ndvi, borderColor: isDark ? "#34d399" : "#15803d", backgroundColor: isDark ? "rgba(52,211,153,0.14)" : "rgba(21,128,61,0.12)", fill: true, tension: 0.3, pointRadius: 0, yAxisID: "y" },
        { label: "Avg Precip (mm/d)", data: precip, type: "bar", backgroundColor: isDark ? "rgba(56,189,248,0.42)" : "rgba(3,105,161,0.42)", yAxisID: "y1" },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: legendColor } } },
      scales: {
        x: commonScale,
        y: { ...commonScale, position: "left", min: 0, max: 1 },
        y1: { ...commonScale, position: "right", grid: { drawOnChartArea: false } },
      },
    },
  });

  if (state.charts.regions) state.charts.regions.destroy();
  state.charts.regions = new Chart(document.getElementById("chart-regions"), {
    type: "bar",
    data: {
      labels: regions.map((r) => r.region_label),
      datasets: [
        { label: "Fire Rate (%)", data: regions.map((r) => r.fire_rate_pct), backgroundColor: "rgba(234,88,12,0.78)", yAxisID: "y" },
        { label: "Mean NDVI", data: regions.map((r) => r.avg_ndvi), backgroundColor: isDark ? "rgba(52,211,153,0.78)" : "rgba(21,128,61,0.78)", yAxisID: "y1" },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: legendColor } } },
      scales: {
        x: commonScale,
        y: { ...commonScale, position: "left" },
        y1: { ...commonScale, position: "right", min: 0, max: 1, grid: { drawOnChartArea: false } },
      },
    },
  });
}

/* ML Risk Predictor */
function readSliderInputs() {
  return {
    temp_c: parseFloat(document.getElementById("in-temp").value),
    humidity_pct: parseFloat(document.getElementById("in-humidity").value),
    wind_kmh: parseFloat(document.getElementById("in-wind").value),
    precip_mm: parseFloat(document.getElementById("in-precip").value),
    drought_days: parseInt(document.getElementById("in-drought").value, 10),
    ndvi: parseFloat(document.getElementById("in-ndvi").value),
    ndvi_anomaly: parseFloat(document.getElementById("in-anomaly").value),
    month: parseInt(document.getElementById("in-month").value, 10),
  };
}

function syncSliderLabels() {
  const v = readSliderInputs();
  document.getElementById("val-temp").textContent = `${v.temp_c.toFixed(1)} °C`;
  document.getElementById("val-humidity").textContent = `${Math.round(v.humidity_pct)} %`;
  document.getElementById("val-wind").textContent = `${Math.round(v.wind_kmh)} km/h`;
  document.getElementById("val-precip").textContent = `${v.precip_mm.toFixed(1)} mm`;
  document.getElementById("val-drought").textContent = `${v.drought_days} d`;
  document.getElementById("val-ndvi").textContent = v.ndvi.toFixed(2);
  document.getElementById("val-anomaly").textContent = (v.ndvi_anomaly >= 0 ? "+" : "") + v.ndvi_anomaly.toFixed(2);
  document.getElementById("val-month").textContent = String(v.month);
}

function setSliders(p) {
  document.getElementById("in-temp").value = p.temp;
  document.getElementById("in-humidity").value = p.humidity;
  document.getElementById("in-wind").value = p.wind;
  document.getElementById("in-precip").value = p.precip;
  document.getElementById("in-drought").value = p.drought;
  document.getElementById("in-ndvi").value = p.ndvi;
  document.getElementById("in-anomaly").value = p.anomaly;
  document.getElementById("in-month").value = p.month;
  syncSliderLabels();
  runPrediction();
}

async function runPrediction() {
  const payload = readSliderInputs();
  const res = await apiJson("/api/v1/predict", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  const style = RISK_STYLE[res.risk_level] || RISK_STYLE.moderate;
  const probBig = document.getElementById("risk-prob-big");
  probBig.textContent = res.probability.toFixed(2);
  probBig.style.color = style.color;

  const badge = document.getElementById("risk-level-badge");
  badge.textContent = res.risk_level;
  badge.style.color = style.color;
  badge.style.background = style.bg;

  document.getElementById("risk-prob-text").textContent =
    `${(res.probability * 100).toFixed(1)}% ignition likelihood`;

  const meter = document.getElementById("risk-meter-fill");
  meter.style.width = `${Math.max(4, Math.min(100, Math.round(res.probability * 100)))}%`;
  meter.style.background = style.bar;

  document.getElementById("infer-latency").textContent = `${res.inference_ms} ms`;

  const container = document.getElementById("factor-bars");
  container.innerHTML = "";
  const topFactors = (res.factors || []).slice(0, 4);
  const maxImpact = Math.max(10, ...topFactors.map((f) => Math.abs(f.impact_pts)));
  topFactors.forEach((f) => {
    const pct = Math.min(100, (Math.abs(f.impact_pts) / maxImpact) * 100);
    const barColor = f.impact_pts >= 0 ? "#ea580c" : "#15803d";
    const sign = f.impact_pts > 0 ? "+" : "";
    const row = document.createElement("div");
    row.className = "factor-row";
    row.innerHTML = `
      <span>${esc(f.label)}</span>
      <div class="bar-track"><div class="bar-fill" style="width:${pct}%;background:${barColor};"></div></div>
      <strong class="mono" style="color:${barColor};text-align:right;">${sign}${f.impact_pts}</strong>
    `;
    container.appendChild(row);
  });
}

async function loadModelCard() {
  const mc = await apiJson("/api/v1/model/card");
  document.getElementById("mc-name").textContent = mc.model_name;
  document.getElementById("ml-badge").textContent = `HGB · AUC ${mc.metrics.roc_auc.toFixed(3)}`;
  document.getElementById("mc-split").textContent =
    `${mc.algorithm} · ${mc.validation_strategy} (${fmtNum(mc.train_rows)} train / ${fmtNum(mc.test_rows)} test rows)`;

  const m = mc.metrics;
  const cm = mc.confusion_matrix;
  const stats = [
    ["ROC-AUC", m.roc_auc.toFixed(4)],
    ["PR-AUC", m.pr_auc.toFixed(4)],
    ["F1 Score", m.f1.toFixed(4)],
    ["Precision", m.precision.toFixed(4)],
    ["Recall", m.recall.toFixed(4)],
    ["Brier Score", m.brier_score.toFixed(4)],
    ["True Positives", fmtNum(cm.tp)],
    ["False Positives", fmtNum(cm.fp)],
    ["False Negatives", fmtNum(cm.fn)],
  ];
  document.getElementById("mc-metrics").innerHTML = stats
    .map(([k, v]) => `<div class="mc-stat"><span>${k}</span><strong>${v}</strong></div>`)
    .join("");

  const maxImp = Math.max(0.05, ...mc.feature_importance.map((f) => f.importance));
  document.getElementById("mc-importance").innerHTML = mc.feature_importance
    .slice(0, 7)
    .map((f) => {
      const pct = Math.min(100, (f.importance / maxImp) * 100);
      return `
        <div class="factor-row">
          <span>${esc(f.label)}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${pct}%;background:var(--brand);"></div></div>
          <strong class="mono" style="text-align:right;">${(f.importance * 100).toFixed(1)}%</strong>
        </div>
      `;
    })
    .join("");
}

/* DuckDB SQL Explorer */
async function initSqlExplorer() {
  const data = await apiJson("/api/v1/sql/presets");
  state.sqlPresets = data.presets || [];

  const presetWrap = document.getElementById("sql-presets");
  presetWrap.innerHTML = "";
  state.sqlPresets.forEach((p, idx) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chip-btn";
    btn.textContent = p.title;
    btn.title = p.description;
    btn.addEventListener("click", () => {
      document.getElementById("sql-input").value = p.sql;
      executeSql();
    });
    presetWrap.appendChild(btn);
    if (idx === 0) document.getElementById("sql-input").value = p.sql;
  });

  const tablesWrap = document.getElementById("sql-tables");
  tablesWrap.innerHTML = (data.tables || [])
    .map((t) => `<span class="schema-pill" title="${esc(t.columns.join(", "))}">Table: <code>${esc(t.table)}</code> (${t.columns.length} cols)</span>`)
    .join("");

  document.getElementById("btn-run-sql").addEventListener("click", executeSql);
  document.getElementById("sql-input").addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      executeSql();
    }
  });
  await executeSql();
}

async function executeSql() {
  const sql = document.getElementById("sql-input").value;
  const errBox = document.getElementById("sql-error");
  errBox.classList.add("hidden");
  try {
    const res = await apiJson("/api/v1/sql", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sql }),
    });
    document.getElementById("sql-latency").textContent = `${res.row_count} rows · ${res.execution_ms} ms`;
    document.getElementById("sql-status").textContent = res.truncated
      ? `Showing first ${res.max_rows} rows (capped)`
      : `${res.row_count} rows returned · read_only DuckDB sandbox`;

    const thead = document.querySelector("#sql-table thead");
    const tbody = document.querySelector("#sql-table tbody");
    thead.innerHTML = `<tr>${res.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr>`;
    tbody.innerHTML = res.rows
      .map((row) => `<tr>${row.map((v) => `<td>${v === null ? "NULL" : esc(v)}</td>`).join("")}</tr>`)
      .join("");
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("hidden");
    document.getElementById("sql-latency").textContent = "Blocked / Error";
  }
}

/* Controls & Theme Toggle */
function wireControls() {
  document.getElementById("btn-reset-filters").addEventListener("click", () => {
    state.region = "all";
    state.yearFrom = 2020;
    state.yearTo = 2026;
    state.severity = "all";
    flyToRegion("all");
    refreshFilterDropdowns();
    refreshAnalytics();
  });

  document.querySelectorAll("#predict-form input[type='range']").forEach((el) => {
    el.addEventListener("input", () => {
      syncSliderLabels();
      clearTimeout(state.predictTimer);
      state.predictTimer = setTimeout(runPrediction, 80);
    });
  });

  document.querySelectorAll("[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = SCENARIO_PRESETS[btn.dataset.preset];
      if (p) {
        document.getElementById("live-weather-note").textContent = "";
        setSliders(p);
      }
    });
  });

  document.getElementById("btn-live-weather").addEventListener("click", async () => {
    const targetRegion = state.region !== "all" ? state.region : "california_sierra";
    const note = document.getElementById("live-weather-note");
    note.textContent = "Fetching live weather from Open-Meteo...";
    try {
      const w = await apiJson(`/api/v1/live-weather/${targetRegion}`);
      note.textContent = `Loaded ${w.source} for ${w.region_label} (${w.lat}, ${w.lon})`;
      setSliders({
        temp: w.temp_c,
        humidity: w.humidity_pct,
        wind: w.wind_kmh,
        precip: w.precip_mm,
        drought: w.drought_days,
        ndvi: w.ndvi,
        anomaly: w.ndvi_anomaly,
        month: w.month,
      });
    } catch (err) {
      note.textContent = `Could not fetch live weather: ${err.message}`;
    }
  });

  function syncThemeBtn() {
    const cur = document.documentElement.getAttribute("data-theme") || "light";
    document.getElementById("btn-theme").textContent = cur === "dark" ? "☀ Light" : "☾ Dark";
  }
  document.getElementById("btn-theme").addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme") || "light";
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try { localStorage.setItem("edmarod-data-theme", next); } catch (e) {}
    syncThemeBtn();
    if (state.basemap !== "satellite") {
      setBasemap(next === "dark" ? "dark" : "canvas");
    }
    if (state.lastSeries.length) renderCharts(state.lastSeries, state.regionsData);
  });
  syncThemeBtn();
}

async function bootstrap() {
  initDropdownTriggers();
  initTabs();
  initMap();
  wireControls();
  syncSliderLabels();
  refreshFilterDropdowns();
  await loadManifest();
  await Promise.all([refreshAnalytics(), loadModelCard(), runPrediction(), initSqlExplorer()]);
}

bootstrap().catch((err) => {
  console.error("Bootstrap error:", err);
  const pill = document.querySelector("#manifest-pill span");
  if (pill) pill.textContent = `Error: ${err.message}`;
});
