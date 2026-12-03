"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { MoreHorizontal } from "lucide-react";

// Every number rendered here comes from /api/dashboard/* (report files, database, cached Open-Meteo data).

const REGION_SHORT = { punjab: "Punjab", up: "Western UP", maharashtra: "Maharashtra", karnataka: "Karnataka", bihar: "Bihar" };
const DONUT_COLORS = ["var(--af-blue)", "var(--af-teal)", "var(--af-orange)", "var(--af-purple)"];
const BAR_COLORS = ["var(--af-blue)", "var(--af-green)", "var(--af-purple)"];

function formatValue(value, display) {
  if (!Number.isFinite(value)) return "—";
  if (display === "percent") return `${(value * 100).toFixed(1)}%`;
  if (display === "integer") return value.toLocaleString("en-US");
  return value.toFixed(3);
}

function formatDelta(delta, display) {
  if (!Number.isFinite(delta)) return null;
  const sign = delta > 0 ? "+" : delta < 0 ? "−" : "±";
  const magnitude = Math.abs(delta);
  if (display === "percent") return `${sign}${(magnitude * 100).toFixed(1)} pp`;
  if (display === "integer") return `${sign}${magnitude.toLocaleString("en-US")}`;
  return `${sign}${magnitude.toFixed(3)}`;
}

function formatDay(iso) {
  const day = new Date(iso);
  return day.toLocaleDateString("en-IN", { day: "2-digit", month: "2-digit", year: "2-digit", timeZone: "Asia/Kolkata" });
}

function smoothPath(points) {
  if (points.length < 2) return "";
  let path = `M${points[0][0].toFixed(1)},${points[0][1].toFixed(1)}`;
  for (let index = 0; index < points.length - 1; index += 1) {
    const p0 = points[index - 1] || points[index];
    const p1 = points[index];
    const p2 = points[index + 1];
    const p3 = points[index + 2] || p2;
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
    const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    path += ` C${c1[0].toFixed(1)},${c1[1].toFixed(1)} ${c2[0].toFixed(1)},${c2[1].toFixed(1)} ${p2[0].toFixed(1)},${p2[1].toFixed(1)}`;
  }
  return path;
}

function Sparkline({ values, tone, label }) {
  const width = 262, height = 56;
  if (!values?.length) return null;
  const rawMin = Math.min(...values), rawMax = Math.max(...values);
  const mean = values.reduce((sum, value) => sum + value, 0) / values.length;
  const span = Math.max(rawMax - rawMin, Math.abs(mean) * 0.05) || 1;
  const min = (rawMin + rawMax) / 2 - span / 2;
  const points = values.map((value, index) => [
    4 + (index / Math.max(1, values.length - 1)) * (width - 8),
    height - 4 - ((value - min) / span) * (height - 14),
  ]);
  const line = smoothPath(points);
  const id = `spark-${tone}`;
  return <svg className="af-spark" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" role="img" aria-label={label}>
    <defs><linearGradient id={id} x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor={`var(--af-${tone})`} stopOpacity=".28" /><stop offset="100%" stopColor={`var(--af-${tone})`} stopOpacity="0" /></linearGradient></defs>
    <path d={`${line} L${points.at(-1)[0]},${height} L${points[0][0]},${height} Z`} fill={`url(#${id})`} />
    <path d={line} fill="none" stroke={`var(--af-${tone})`} strokeWidth="2.4" strokeLinecap="round" />
  </svg>;
}

function KpiCard({ kpi, tone, widget }) {
  const delta = formatDelta(kpi.delta, kpi.display);
  return <section className="af-card af-kpi" data-widget={widget} aria-label={`${kpi.title}: ${formatValue(kpi.value, kpi.display)}`}>
    <div className="af-kpi-head"><h2>{kpi.title}</h2>{delta && <span className={`af-pill ${kpi.delta < 0 ? "af-pill-down" : ""}`} title={kpi.delta_basis}>{delta}</span>}</div>
    <div className="af-kpi-value" data-testid={`kpi-${kpi.id}`}>{formatValue(kpi.value, kpi.display)}</div>
    <div className={`af-kpi-delta ${kpi.delta < 0 ? "af-down" : ""}`} title={kpi.delta_basis || undefined}>{kpi.subtitle || delta || ""}</div>
    <Sparkline values={kpi.sparkline} tone={tone} label={`${kpi.title}, ${kpi.sparkline_basis}: ${kpi.sparkline.map((value) => formatValue(value, kpi.display)).join(", ")}`} />
  </section>;
}

function GaugeCard({ kpi, widget }) {
  const delta = formatDelta(kpi.delta, kpi.display);
  const cx = 80, cy = 78, r = 62;
  const polar = (fraction) => [cx - r * Math.cos(Math.PI * fraction), cy - r * Math.sin(Math.PI * fraction)];
  const arc = (from, to) => { const [x1, y1] = polar(from); const [x2, y2] = polar(to); return `M${x1},${y1} A${r},${r} 0 0 1 ${x2},${y2}`; };
  const fraction = Math.max(0, Math.min(1, ((kpi.value ?? 0) - kpi.gauge.min) / (kpi.gauge.max - kpi.gauge.min)));
  const [nx, ny] = [cx - 54 * Math.cos(Math.PI * fraction), cy - 54 * Math.sin(Math.PI * fraction)];
  return <section className="af-card af-kpi af-kpi-gauge" data-widget={widget} aria-label={`${kpi.title}: ${formatValue(kpi.value, kpi.display)} on a 0 to 1 scale`}>
    <div className="af-kpi-head"><h2>{kpi.title}</h2></div>
    <div className="af-kpi-value" data-testid={`kpi-${kpi.id}`}>{formatValue(kpi.value, kpi.display)}</div>
    <div className={`af-kpi-delta ${kpi.delta < 0 ? "af-down" : ""}`} title={kpi.delta_basis}>{delta || ""}</div>
    <svg className="af-gauge" viewBox="0 0 160 92" role="img" aria-label={`Gauge: mIoU ${formatValue(kpi.value, kpi.display)} of 1`}>
      <path d={arc(0, 0.56)} className="af-gauge-a" />
      <path d={arc(0.585, 0.8)} className="af-gauge-b" />
      <path d={arc(0.825, 1)} className="af-gauge-c" />
      <line x1={cx} y1={cy} x2={nx} y2={ny} className="af-needle" />
      <circle cx={cx} cy={cy} r="6.5" className="af-needle-hub" />
    </svg>
  </section>;
}

function WeatherTrendCard({ region, setRegion, regions }) {
  const [metric, setMetric] = useState("temperature");
  const [state, setState] = useState({ loading: true, data: null, error: "" });
  const [hover, setHover] = useState(null);
  const svgRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    const get = async (path, options) => {
      const response = await fetch(`/api${path}`, { headers: { "Content-Type": "application/json" }, ...options });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || `Request failed (${response.status})`);
      return body;
    };
    (async () => {
      setState((current) => ({ ...current, loading: true, error: "" }));
      try {
        let data = await get(`/dashboard/weather-trend?region_id=${region}&metric=${metric}`);
        if (data.status === "NOT_CACHED") {
          await get("/data/weather/history/refresh", { method: "POST", body: JSON.stringify({ region_id: region }) });
          data = await get(`/dashboard/weather-trend?region_id=${region}&metric=${metric}`);
        }
        if (!cancelled) { setState({ loading: false, data, error: "" }); setHover(null); }
      } catch (error) {
        if (!cancelled) setState({ loading: false, data: null, error: error.message });
      }
    })();
    return () => { cancelled = true; };
  }, [region, metric]);

  const data = state.data?.status === "AVAILABLE" ? state.data : null;
  const width = 760, height = 186, left = 46, right = 12, top = 10, bottom = 186;
  const all = data ? [...data.current, ...data.previous].map((point) => point.value) : [];
  const rawMax = all.length ? Math.max(...all) : 1;
  const rawMin = all.length ? Math.min(...all) : 0;
  const step = (() => { const span = Math.max(rawMax - (metric === "rainfall" ? 0 : rawMin), 1); const raw = span / 4; const mag = 10 ** Math.floor(Math.log10(raw)); return [1, 2, 2.5, 5, 10].map((m) => m * mag).find((m) => m >= raw); })();
  const yMin = metric === "rainfall" ? 0 : Math.floor(rawMin / step) * step;
  const yMax = Math.max(yMin + step, Math.ceil(rawMax / step) * step);
  const ticks = []; for (let tick = yMin; tick <= yMax + 1e-9; tick += step) ticks.push(tick);
  const x = (day) => left + ((day - 1) / 29) * (width - left - right);
  const y = (value) => bottom - ((value - yMin) / (yMax - yMin || 1)) * (bottom - top);
  const toPoints = (series) => series.map((point) => [x(point.day), y(point.value)]);
  const currentPoints = data ? toPoints(data.current) : [];
  const previousPoints = data ? toPoints(data.previous) : [];
  const latestDay = data?.current.length || null;
  const activeDay = hover ?? latestDay;
  const activeCurrent = data?.current.find((point) => point.day === activeDay);
  const activePrevious = data?.previous.find((point) => point.day === activeDay);
  const unit = data?.unit || "";
  const formatReading = (point) => point ? `${new Date(point.date).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}: ${point.value.toFixed(1)} ${unit}` : "";

  const onMove = (event) => {
    if (!data || !svgRef.current) return;
    const box = svgRef.current.getBoundingClientRect();
    const px = ((event.clientX - box.left) / box.width) * width;
    const day = Math.round(((px - left) / (width - left - right)) * 29) + 1;
    setHover(Math.max(1, Math.min(data.current.length, day)));
  };
  const onKey = (event) => {
    if (!data) return;
    if (event.key === "ArrowLeft") setHover((day) => Math.max(1, (day ?? latestDay) - 1));
    if (event.key === "ArrowRight") setHover((day) => Math.min(data.current.length, (day ?? latestDay) + 1));
  };

  return <section className="af-card af-trend" data-widget="weather-trend" aria-label="Rainfall and temperature trend">
    <div className="af-card-head">
      <h2 title={data ? `Open-Meteo daily data for ${data.region_name}, fetched ${new Date(data.fetched_at).toLocaleString("en-IN")}` : "Open-Meteo daily data"}>{metric === "rainfall" ? "Rainfall" : "Temperature"} Trend</h2>
      <div className="af-trend-controls">
        <label className="af-visually-hidden" htmlFor="af-region">Study region</label>
        <select id="af-region" value={region} onChange={(event) => setRegion(event.target.value)}>{regions.map((item) => <option key={item.id} value={item.id}>{REGION_SHORT[item.id] || item.name}</option>)}</select>
        <div className="af-toggle" role="group" aria-label="Weather metric">
          {[["temperature", "Temp"], ["rainfall", "Rain"]].map(([value, label]) => <button key={value} aria-pressed={metric === value} onClick={() => setMetric(value)}>{label}</button>)}
        </div>
      </div>
      <div className="af-legend"><span><i className="af-dot" />{data?.current_label || "Last 30 days"}</span><span><i className="af-dash" />{data?.previous_label || "Previous 30 days"}</span></div>
    </div>
    {state.loading && <div className="af-empty" aria-live="polite">Loading Open-Meteo data…</div>}
    {!state.loading && state.error && <div className="af-empty" role="alert">Weather data unavailable: {state.error}</div>}
    {!state.loading && !state.error && !data && <div className="af-empty">No cached weather yet</div>}
    {data && <div className="af-trend-chart">
      <svg ref={svgRef} viewBox={`0 0 ${width} ${height + 26}`} role="img" tabIndex={0}
        aria-label={`${data.label} in ${data.region_name}, ${data.current_label} versus ${data.previous_label} (Open-Meteo, fetched ${new Date(data.fetched_at).toLocaleString("en-IN")}). Use arrow keys to inspect days.`}
        onMouseMove={onMove} onMouseLeave={() => setHover(null)} onKeyDown={onKey}>
        <defs><linearGradient id="af-trend-fill" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="var(--af-blue)" stopOpacity=".22" /><stop offset="100%" stopColor="var(--af-blue)" stopOpacity="0" /></linearGradient></defs>
        {ticks.map((tick) => <g key={tick}><line x1={left} x2={width - right} y1={y(tick)} y2={y(tick)} className="af-grid" /><text x={left - 10} y={y(tick) + 5} textAnchor="end" className="af-axis">{`${Number.isInteger(tick) ? tick : tick.toFixed(1)}${unit === "°C" ? "°" : ""}`}</text></g>)}
        {[1, 5, 10, 15, 20, 25, 30].map((day) => <line key={`v${day}`} x1={x(day)} x2={x(day)} y1={top} y2={bottom} className="af-grid" />)}
        {[5, 10, 15, 20, 25, 30].map((day) => <text key={`t${day}`} x={x(day)} y={bottom + 22} textAnchor="middle" className="af-axis">{day}</text>)}
        {currentPoints.length > 1 && <path d={`${smoothPath(currentPoints)} L${currentPoints.at(-1)[0]},${bottom} L${currentPoints[0][0]},${bottom} Z`} fill="url(#af-trend-fill)" />}
        {previousPoints.length > 1 && <path d={smoothPath(previousPoints)} className="af-line-prev" />}
        {currentPoints.length > 1 && <path d={smoothPath(currentPoints)} className="af-line-current" />}
        {activeDay && <line x1={x(activeDay)} x2={x(activeDay)} y1={top} y2={bottom} className="af-cursor" />}
        {activeCurrent && <circle cx={x(activeDay)} cy={y(activeCurrent.value)} r="5" className="af-point" />}
        {activePrevious && <circle cx={x(activeDay)} cy={y(activePrevious.value)} r="4" className="af-point-prev" />}
      </svg>
      {activeCurrent && <div className="af-tooltip" role="status" data-testid="trend-tooltip"
        style={{ left: `${Math.min(86, Math.max(12, (x(activeDay) / width) * 100))}%`, top: `${(Math.max(top + 40, y(activeCurrent.value)) / (height + 26)) * 100}%` }}>
        {formatReading(activeCurrent)}{activePrevious && <small>Previous: {activePrevious.value.toFixed(1)} {unit}</small>}
      </div>}
    </div>}
  </section>;
}

function DonutCard({ share }) {
  const segments = share?.segments || [];
  const cx = 110, cy = 110, rOuter = 82, rInner = 50, rRing = 96;
  let start = -Math.PI / 2;
  const arcs = segments.map((segment, index) => {
    const end = start + segment.share * 2 * Math.PI;
    const large = end - start > Math.PI ? 1 : 0;
    const point = (radius, angle) => [cx + radius * Math.cos(angle), cy + radius * Math.sin(angle)];
    const [a, b, c, d] = [point(rOuter, start), point(rOuter, end), point(rInner, end), point(rInner, start)];
    const [e, f] = [point(rRing, start), point(rRing, end)];
    const shape = { d: `M${a} A${rOuter},${rOuter} 0 ${large} 1 ${b} L${c} A${rInner},${rInner} 0 ${large} 0 ${d} Z`,
      ring: `M${e} A${rRing},${rRing} 0 ${large} 1 ${f}`, color: DONUT_COLORS[index % DONUT_COLORS.length] };
    start = end;
    return shape;
  });
  return <section className="af-card af-donut-card" data-widget="crop-share" aria-label="AgriFieldNet crop-class share">
    <div className="af-card-head"><h2>Crop Class Share</h2><button className="af-more" aria-label="Crop share details" title={share?.basis}><MoreHorizontal size={20} /></button></div>
    {!segments.length ? <div className="af-empty">No run yet</div> : <div className="af-donut-body">
      <svg viewBox="0 0 220 220" className="af-donut" role="img" aria-label={segments.map((segment) => `${segment.label} ${segment.percent}%`).join(", ")}>
        {arcs.map((arc, index) => <path key={`r${index}`} d={arc.ring} stroke={arc.color} strokeWidth="13" fill="none" opacity=".22" />)}
        {arcs.map((arc, index) => <path key={index} d={arc.d} fill={arc.color} stroke="#fff" strokeWidth="1.5" />)}
      </svg>
      <ul className="af-donut-legend">{segments.map((segment, index) => <li key={segment.label} title={segment.label === "Other" ? `${share.other_class_count} other AgriFieldNet classes` : undefined}><i style={{ background: DONUT_COLORS[index % DONUT_COLORS.length] }} />{segment.label} <span>{segment.percent}%</span></li>)}</ul>
    </div>}
    {segments.length > 0 && <p className="af-caption">Labelled pixels, run {share.run_id.slice(0, 8)} ({share.total_pixels.toLocaleString("en-US")} px)</p>}
  </section>;
}

function TopRunsCard({ topRuns }) {
  const items = topRuns?.items || [];
  const max = Math.max(...items.map((item) => item.value), 0) || 1;
  return <section className="af-card af-bars-card" data-widget="top-runs" aria-label="Top evaluation runs by present-class macro F1">
    <div className="af-card-head"><h2>Top Evaluation Runs</h2><button className="af-more" aria-label="Top runs details" title={`Ranked by ${topRuns?.metric_label}; shared ${topRuns?.sample_pixels?.toLocaleString("en-US")}-pixel sample`}><MoreHorizontal size={20} /></button></div>
    {!items.length ? <div className="af-empty">No run yet</div> : <ul className="af-bars">{items.map((item, index) => <li key={`${item.run_id}-${item.label}`} title={`${item.label}: ${item.value.toFixed(3)} (95% CI ${item.ci_lower.toFixed(3)}–${item.ci_upper.toFixed(3)})`}>
      <span className="af-bar-label">{item.short_label}</span>
      <span className="af-bar-track"><i style={{ width: `${(item.value / max) * 100}%`, background: BAR_COLORS[index % BAR_COLORS.length] }} /></span>
      <span className="af-bar-value" data-testid="top-run-value">{item.value.toFixed(3)}</span>
    </li>)}</ul>}
    {items.length > 0 && <p className="af-caption">Present-class macro F1 · shared {topRuns.sample_pixels.toLocaleString("en-US")}-px sample · 5-fold mean</p>}
  </section>;
}

function ActivityCard({ activity }) {
  const rows = activity || [];
  return <section className="af-card af-activity" data-widget="activity-feed" aria-label="Recent activity feed">
    <div className="af-card-head"><h2>Recent Activity Feed</h2><button className="af-more" aria-label="Activity details" title="From benchmark reports, ingestion jobs, evaluation jobs and saved setups"><MoreHorizontal size={20} /></button></div>
    {!rows.length ? <div className="af-empty">No activity yet</div> : <table className="af-table"><thead><tr><th>Item</th><th>Model/Task</th><th>Status</th><th>Date</th></tr></thead><tbody>
      {rows.map((row) => <tr key={`${row.source}-${row.id}`}><td title={row.item}>{row.item}</td><td title={row.task}>{row.task}</td><td><span className={`af-status af-status-${row.status.toLowerCase()}`}>{row.status}</span></td><td>{formatDay(row.date)}</td></tr>)}
    </tbody></table>}
  </section>;
}

function GeoCard({ regions, selected, onSelect }) {
  const [geo, setGeo] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    fetch("/geo/south-asia-ne10m-ind.geojson").then((response) => response.ok ? response.json() : Promise.reject(new Error(`HTTP ${response.status}`)))
      .then(setGeo).catch((e) => setError(e.message));
  }, []);
  // Equirectangular projection with a cos(22°N) aspect correction, fitted to the card.
  const [lonMin, lonMax, latMin, latMax] = [58, 104, 6, 37.5];
  const scale = 12, cosLat = Math.cos((22 * Math.PI) / 180);
  const width = (lonMax - lonMin) * cosLat * scale, height = (latMax - latMin) * scale;
  const project = ([lon, lat]) => [(lon - lonMin) * cosLat * scale, (latMax - lat) * scale];
  const paths = useMemo(() => (geo?.features || []).map((feature) => {
    const polygons = feature.geometry.type === "Polygon" ? [feature.geometry.coordinates] : feature.geometry.coordinates;
    const d = polygons.map((polygon) => polygon.map((ring) => `M${ring.map((point) => project(point).map((v) => v.toFixed(1)).join(",")).join("L")}Z`).join("")).join("");
    return { d, focus: feature.properties.focus, name: feature.properties.name };
  }), [geo]);
  return <section className="af-card af-geo" data-widget="geo-reach" aria-label="Study regions map">
    <div className="af-card-head"><h2>Geographic Reach</h2><button className="af-more" aria-label="Map details" title="Reference centre points from the regions table (not approved AOIs). Natural Earth 1:10m, India point of view. Equal bubble size: no per-region labelled coverage exists."><MoreHorizontal size={20} /></button></div>
    {error ? <div className="af-empty" role="alert">Map unavailable: {error}</div> : <svg className="af-map" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Map of the five study regions; selected: ${regions.find((region) => region.id === selected)?.name}`}>
      {paths.map((path) => <path key={path.name} d={path.d} className={path.focus ? "af-land-focus" : "af-land"} />)}
      {regions.map((region) => { const [px, py] = project([region.lon, region.lat]); const isSelected = region.id === selected; return <g key={region.id}>
        {isSelected && <circle cx={px} cy={py} r="40" className="af-pulse" />}
        {isSelected && <circle cx={px} cy={py} r="24" className="af-pulse-core" />}
        <circle cx={px} cy={py} r={isSelected ? 10 : 8} className="af-city" tabIndex={0} role="button" aria-label={`Select ${region.name}`}
          onClick={() => onSelect(region.id)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") onSelect(region.id); }}><title>{region.name}</title></circle>
      </g>; })}
    </svg>}
  </section>;
}

export default function OverviewDashboard({ overview, error, onRetry }) {
  const [region, setRegion] = useState("punjab");
  if (error) return <div className="af-card af-empty-page" role="alert">Overview data unavailable: {error} <button onClick={onRetry}>Retry</button></div>;
  if (!overview) return <div className="loading-state" aria-live="polite">Loading overview…</div>;
  const kpis = Object.fromEntries((overview.kpis || []).map((kpi) => [kpi.id, kpi]));
  const tones = { accuracy: "blue", macro_f1: "green", fields: "purple" };
  return <div className="af-dashboard">
    <p className="af-scope" role="note"><strong>{overview.scope_label}.</strong>{overview.kpi_run && <> KPIs: separate Spectral RF reference run {overview.kpi_run.run_id.slice(0, 8)} ({overview.kpi_run.sample_pixels.toLocaleString("en-US")} px; not directly comparable with the comparison table), Δ vs run {overview.kpis?.[0]?.delta_basis?.match(/run (\w+)/)?.[1] || "—"}. Model ranking: shared {overview.top_runs?.sample_pixels?.toLocaleString("en-US")}-px comparison.</>}</p>
    <div className="af-row af-row-kpi">
      {["accuracy", "macro_f1", "fields"].map((id) => kpis[id]
        ? <KpiCard key={id} kpi={kpis[id]} tone={tones[id]} widget={`kpi-${id}`} />
        : <section key={id} className="af-card af-kpi" data-widget={`kpi-${id}`}><div className="af-empty">No run yet</div></section>)}
      {kpis.miou ? <GaugeCard kpi={kpis.miou} widget="kpi-miou" /> : <section className="af-card af-kpi" data-widget="kpi-miou"><div className="af-empty">No run yet</div></section>}
    </div>
    <div className="af-row af-row-2">
      <WeatherTrendCard region={region} setRegion={setRegion} regions={overview.regions || []} />
      <DonutCard share={overview.crop_share} />
    </div>
    <div className="af-row af-row-3">
      <TopRunsCard topRuns={overview.top_runs} />
      <ActivityCard activity={overview.activity} />
      <GeoCard regions={overview.regions || []} selected={region} onSelect={setRegion} />
    </div>
  </div>;
}
