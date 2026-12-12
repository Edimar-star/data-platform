/* edmarod · Data / ML Platform interactive client */

const state = {
  region: "all",
  yearFrom: 2020,
  yearTo: 2026,
  severity: "all",
  regionsData: [],
  map: null,
  hotspotLayer: null,
  charts: {},
  sqlPresets: [],
  predictTimer: null,
};

const SEVERITY_COLORS = {
  extreme: "#ef4444",
  high: "#f97316",
  moderate: "#f59e0b",
  low: "#eab308",
};

const RISK_STYLE = {
  critical: { color: "#ef4444", bg: "rgba(239,68,68,0.16)" },
  high: { color: "#f97316", bg: "rgba(249,115,22,0.16)" },
  moderate: { color: "#f59e0b", bg: "rgba(245,158,11,0.16)" },
  low: { color: "#22c55e", bg: "rgba(34,197,94,0.16)" },
};

const SCENARIO_PRESETS = {
  heatwave: { temp: 39.5, humidity: 15, wind: 36, precip: 0, drought: 42, ndvi: 0.34, anomaly: -0.14, month: 8 },
  windy: { temp: 31.0, humidity: 20, wind: 54, precip: 0, drought: 22, ndvi: 0.46, anomaly: -0.07, month: 9 },
  monsoon: { temp: 22.0, humidity: 84, wind: 10, precip: 24, drought: 0, ndvi: 0.78, anomaly: 0.06, month: 4 },
};

async function apiJson(path, options) {
  const res = await fetch(path, options);
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || `HTTP ${res.status}`);
  }
  return data;
}

function fmtNum(n) {
  return Number(n || 0).toLocaleString("en-US");
}

function queryString(extra = {}) {
  const params = new URLSearchParams({
    region: state.region,
    year_from: String(state.yearFrom),
    year_to: String(state.yearTo),
    ...extra,
  });
  return params.toString();
}

function initTabs() {
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      const target = document.getElementById(`panel-${btn.dataset.tab}`);
      if (target) target.classList.add("active");
      if (btn.dataset.tab === "map" && state.map) {
        setTimeout(() => state.map.invalidateSize(), 60);
      }
    });
  });
}

function initMap() {
  state.map = L.map("map", { center: [12, -55], zoom: 2, minZoom: 2, worldCopyJump: true });
  L.tileLayer("https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png", {
    attribution: "&copy; OpenStreetMap &copy; CARTO",
    subdomains: "abcd",
    maxZoom: 14,
  }).addTo(state.map);
  state.hotspotLayer = L.layerGroup().addTo(state.map);
}

async function loadManifest() {
  const m = await apiJson("/api/v1/manifest");
  document.getElementById("manifest-pill").textContent =
    `${fmtNum(m.rows_total)} rows · ${m.parquet_partitions} Parquet partitions (${m.curated_size_mb} MB)`;
  document.getElementById("kpi-partitions").textContent =
    `${m.parquet_partitions} Hive partitions · ${m.curated_size_mb} MB SSD`;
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
  document.getElementById("kpi-fire-rate").textContent = `${k.fire_rate_pct ?? 0}% detection rate`;
  document.getElementById("kpi-severe").textContent = fmtNum(k.severe_fires);
  document.getElementById("kpi-max-frp").textContent = `Max FRP: ${k.max_frp_mw ?? 0} MW`;
  document.getElementById("kpi-climate").textContent = `${k.avg_temp_c ?? 0}°C / ${k.avg_humidity_pct ?? 0}%`;
  document.getElementById("kpi-ndvi").textContent = `${k.avg_ndvi ?? 0}`;
  document.getElementById("kpi-ndvi-anom").textContent = `Anomaly: ${k.avg_ndvi_anomaly >= 0 ? "+" : ""}${k.avg_ndvi_anomaly ?? 0}`;
  document.getElementById("query-latency-pill").textContent = `DuckDB Parquet: ${overview.query_ms} ms`;
  document.getElementById("ts-latency").textContent = `Query: ${tsRes.query_ms} ms`;

  state.regionsData = regionsRes.regions || [];
  populateRegionSelect(state.regionsData);
  renderRegionCards(state.regionsData);
  renderHotspots(hotspotsRes.hotspots || []);
  renderCharts(tsRes.series || [], state.regionsData);
}

function populateRegionSelect(regions) {
  const select = document.getElementById("filter-region");
  if (select.options.length > 1) return;
  regions.forEach((r) => {
    const opt = document.createElement("option");
    opt.value = r.region;
    opt.textContent = `${r.region_label} (${r.country})`;
    select.appendChild(opt);
  });
}

function renderRegionCards(regions) {
  const container = document.getElementById("region-cards");
  container.innerHTML = "";
  regions.forEach((r) => {
    const div = document.createElement("div");
    div.className = `region-item${state.region === r.region ? " selected" : ""}`;
    div.innerHTML = `
      <div class="region-item-head">
        <span>${r.region_label}</span>
        <span class="text-amber">${r.fire_rate_pct}% fires</span>
      </div>
      <div class="region-item-meta">
        <span>${r.country} · ${r.biome}</span>
        <span>NDVI ${r.avg_ndvi}</span>
      </div>
      <div class="region-item-meta">
        <span>${fmtNum(r.fire_detections)} detections (${fmtNum(r.severe_fires)} severe)</span>
        <span>${r.avg_temp_c}°C</span>
      </div>
    `;
    div.addEventListener("click", () => {
      state.region = state.region === r.region ? "all" : r.region;
      document.getElementById("filter-region").value = state.region;
      if (state.region !== "all") {
        state.map.flyTo([r.lat, r.lon], 6, { duration: 0.7 });
      } else {
        state.map.flyTo([12, -55], 2, { duration: 0.7 });
      }
      refreshAnalytics();
    });
    container.appendChild(div);
  });
}

function renderHotspots(hotspots) {
  state.hotspotLayer.clearLayers();
  hotspots.forEach((h) => {
    const color = SEVERITY_COLORS[h.severity] || "#f59e0b";
    const radius = h.severity === "extreme" ? 7 : h.severity === "high" ? 5.5 : 4;
    const marker = L.circleMarker([h.lat, h.lon], {
      radius,
      color,
      fillColor: color,
      fillOpacity: 0.72,
      weight: 1,
    });
    marker.bindPopup(`
      <strong>${h.region_label}</strong> (${h.observed_date})<br/>
      Severity: <strong style="color:${color}">${h.severity.toUpperCase()}</strong> · FRP: <b>${h.frp_mw} MW</b><br/>
      Temp: ${h.temp_c}°C · RH: ${h.humidity_pct}% · Wind: ${h.wind_kmh} km/h<br/>
      Drought: ${h.drought_days}d · NDVI: ${h.ndvi}
    `);
    marker.addTo(state.hotspotLayer);
  });
}

function renderCharts(series, regions) {
  const labels = series.map((s) => s.period);
  const fires = series.map((s) => s.fires);
  const temps = series.map((s) => s.avg_temp_c);
  const ndvi = series.map((s) => s.avg_ndvi);
  const precip = series.map((s) => s.avg_precip_mm);

  const commonScale = {
    ticks: { color: "#6b7280", maxTicksLimit: 10 },
    grid: { color: "rgba(107,114,128,0.14)" },
  };

  if (state.charts.firesTemp) state.charts.firesTemp.destroy();
  state.charts.firesTemp = new Chart(document.getElementById("chart-fires-temp"), {
    type: "bar",
    data: {
      labels,
      datasets: [
        { label: "Fire Detections", data: fires, backgroundColor: "rgba(194,65,12,0.65)", yAxisID: "y" },
        { label: "Avg Temp (°C)", data: temps, type: "line", borderColor: "#1e3a5f", tension: 0.3, pointRadius: 0, yAxisID: "y1" },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: "#1f2937" } } },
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
        { label: "Mean NDVI", data: ndvi, borderColor: "#059669", backgroundColor: "rgba(5,150,105,0.12)", fill: true, tension: 0.3, pointRadius: 0, yAxisID: "y" },
        { label: "Avg Precip (mm/d)", data: precip, type: "bar", backgroundColor: "rgba(30,58,95,0.45)", yAxisID: "y1" },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: "#1f2937" } } },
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
        { label: "Fire Rate (%)", data: regions.map((r) => r.fire_rate_pct), backgroundColor: "rgba(194,65,12,0.75)", yAxisID: "y" },
        { label: "Mean NDVI", data: regions.map((r) => r.avg_ndvi), backgroundColor: "rgba(5,150,105,0.75)", yAxisID: "y1" },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: "#1f2937" } } },
      scales: {
        x: commonScale,
        y: { ...commonScale, position: "left" },
        y1: { ...commonScale, position: "right", min: 0, max: 1, grid: { drawOnChartArea: false } },
      },
    },
  });
}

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
  document.getElementById("val-temp").textContent = v.temp_c.toFixed(1);
  document.getElementById("val-humidity").textContent = v.humidity_pct.toFixed(1);
  document.getElementById("val-wind").textContent = v.wind_kmh.toFixed(1);
  document.getElementById("val-precip").textContent = v.precip_mm.toFixed(1);
  document.getElementById("val-drought").textContent = String(v.drought_days);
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
  const circle = document.getElementById("risk-score-circle");
  circle.style.borderColor = style.color;
  circle.style.color = style.color;
  document.getElementById("risk-score-val").textContent = res.risk_score.toFixed(1);

  const badge = document.getElementById("risk-level-badge");
  badge.textContent = `${res.risk_level} risk`;
  badge.style.color = style.color;
  badge.style.background = style.bg;

  document.getElementById("risk-prob-text").textContent =
    `Ignition probability: ${(res.probability * 100).toFixed(1)}% (alert threshold: ${(res.decision_threshold * 100).toFixed(0)}%)`;
  document.getElementById("infer-latency").textContent = `Inference: ${res.inference_ms} ms`;

  const container = document.getElementById("factor-bars");
  container.innerHTML = "";
  const maxImpact = Math.max(10, ...res.factors.map((f) => Math.abs(f.impact_pts)));
  res.factors.forEach((f) => {
    const pct = Math.min(100, (Math.abs(f.impact_pts) / maxImpact) * 100);
    const barColor = f.impact_pts >= 0 ? "#ef4444" : "#22c55e";
    const sign = f.impact_pts > 0 ? "+" : "";
    const row = document.createElement("div");
    row.className = "factor-row";
    row.innerHTML = `
      <span>${f.label}</span>
      <div class="bar-track"><div class="bar-fill" style="width:${pct}%;background:${barColor};"></div></div>
      <strong style="color:${barColor};text-align:right;">${sign}${f.impact_pts} pts</strong>
    `;
    container.appendChild(row);
  });
}

async function loadModelCard() {
  const mc = await apiJson("/api/v1/model/card");
  document.getElementById("mc-name").textContent = mc.model_name;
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
          <span>${f.label}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${pct}%;background:#38bdf8;"></div></div>
          <strong style="text-align:right;">${(f.importance * 100).toFixed(1)}%</strong>
        </div>
      `;
    })
    .join("");
}

async function initSqlExplorer() {
  const data = await apiJson("/api/v1/sql/presets");
  state.sqlPresets = data.presets || [];

  const presetWrap = document.getElementById("sql-presets");
  presetWrap.innerHTML = "";
  state.sqlPresets.forEach((p, idx) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn-chip";
    btn.textContent = p.title;
    btn.title = p.description;
    btn.addEventListener("click", () => {
      document.getElementById("sql-input").value = p.sql;
      executeSql();
    });
    presetWrap.appendChild(btn);
    if (idx === 0) {
      document.getElementById("sql-input").value = p.sql;
    }
  });

  const tablesWrap = document.getElementById("sql-tables");
  tablesWrap.innerHTML = (data.tables || [])
    .map((t) => `<span class="schema-pill" title="${t.columns.join(", ")}">Table: <code>${t.table}</code> (${t.columns.length} cols)</span>`)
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
      : `${res.row_count} rows returned · read_only sandbox`;

    const thead = document.querySelector("#sql-table thead");
    const tbody = document.querySelector("#sql-table tbody");
    thead.innerHTML = `<tr>${res.columns.map((c) => `<th>${c}</th>`).join("")}</tr>`;
    tbody.innerHTML = res.rows
      .map((row) => `<tr>${row.map((v) => `<td>${v === null ? "NULL" : String(v)}</td>`).join("")}</tr>`)
      .join("");
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("hidden");
    document.getElementById("sql-latency").textContent = "Blocked / Error";
  }
}

function wireControls() {
  document.getElementById("filter-region").addEventListener("change", (e) => {
    state.region = e.target.value;
    const match = state.regionsData.find((r) => r.region === state.region);
    if (match) state.map.flyTo([match.lat, match.lon], 6, { duration: 0.7 });
    else state.map.flyTo([12, -55], 2, { duration: 0.7 });
    refreshAnalytics();
  });
  document.getElementById("filter-year-from").addEventListener("change", (e) => {
    state.yearFrom = parseInt(e.target.value, 10);
    if (state.yearFrom > state.yearTo) {
      state.yearTo = state.yearFrom;
      document.getElementById("filter-year-to").value = String(state.yearTo);
    }
    refreshAnalytics();
  });
  document.getElementById("filter-year-to").addEventListener("change", (e) => {
    state.yearTo = parseInt(e.target.value, 10);
    if (state.yearTo < state.yearFrom) {
      state.yearFrom = state.yearTo;
      document.getElementById("filter-year-from").value = String(state.yearFrom);
    }
    refreshAnalytics();
  });
  document.getElementById("filter-severity").addEventListener("change", (e) => {
    state.severity = e.target.value;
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
    note.textContent = "Fetching current weather from Open-Meteo...";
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
}

async function bootstrap() {
  initTabs();
  initMap();
  wireControls();
  syncSliderLabels();
  await loadManifest();
  await Promise.all([refreshAnalytics(), loadModelCard(), runPrediction(), initSqlExplorer()]);
}

bootstrap().catch((err) => {
  console.error("Bootstrap error:", err);
  document.getElementById("manifest-pill").textContent = `Error: ${err.message}`;
});
