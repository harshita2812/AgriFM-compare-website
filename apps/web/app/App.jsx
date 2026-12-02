"use client";

import { useEffect, useState } from "react";
import {
  Activity, ArrowRight, BarChart3, BookOpen, Check, ChevronDown, ChevronRight,
  CircleHelp, Clock3, CloudSun, Database, Download, Droplets, FlaskConical, History, Languages, Layers3, LineChart,
  MapPin, Megaphone, Menu, Satellite, Search, Settings, Settings2, ShieldCheck,
  Sprout, Target, ThermometerSun, TrendingUp, UserRound, X
} from "lucide-react";
import OverviewDashboard from "./OverviewDashboard";

const API = "/api";
const NOT_EVALUATED = "Blocked — six-class study not evaluated";
const PROBE_MODEL = { prithvi: "prithvi", resnet: "resnet50", satmae: "satmae", croma: "croma" };
const fmt = (date) => new Date(date).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });

async function request(path, options) {
  const response = await fetch(`${API}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${response.status})`);
  }
  return response.json();
}

function App() {
  const [page, setPage] = useState("Overview");
  const [mobileNav, setMobileNav] = useState(false);
  const [data, setData] = useState(null);
  const [readiness, setReadiness] = useState(null);
  const [baselineStatus, setBaselineStatus] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [selectedModels, setSelectedModels] = useState(["prithvi", "satmae", "croma", "resnet"]);
  const [region, setRegion] = useState("punjab");
  const [crop, setCrop] = useState("Wheat");
  const [season, setSeason] = useState("Rabi 2025–26");
  const [dataset, setDataset] = useState("sentinel2");
  const [activeRun, setActiveRun] = useState(null);
  const [runs, setRuns] = useState([]);
  const [datasets, setDatasets] = useState([]);
  const [methodology, setMethodology] = useState(null);
  const [evaluationJobs, setEvaluationJobs] = useState([]);
  const [activeJob, setActiveJob] = useState(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [benchmark, setBenchmark] = useState({ loading: true, data: null, error: "" });
  const [overview, setOverview] = useState({ data: null, error: "" });
  const [search, setSearch] = useState("");

  const loadOverview = async () => {
    try {
      setOverview({ data: await request("/dashboard/overview"), error: "" });
    } catch (e) {
      setOverview({ data: null, error: e.message });
    }
  };

  const loadBenchmark = async () => {
    setBenchmark((current) => ({ ...current, loading: true, error: "" }));
    try {
      setBenchmark({ loading: false, data: await request("/evaluations/comparison"), error: "" });
    } catch (e) {
      setBenchmark({ loading: false, data: null, error: e.message });
    }
  };

  const load = async () => {
    setLoading(true);
    try {
      setError("");
      const [dashboard, runData, datasetData, methodData, readinessData, jobs, baselineData] = await Promise.all([
        request("/dashboard"), request("/runs"), request("/datasets"), request("/methodology"),
        request("/data/readiness"), request("/evaluations/jobs"), request("/evaluations/baseline/status")
      ]);
      setData(dashboard);
      setRuns(runData);
      setDatasets(datasetData);
      setMethodology(methodData);
      setReadiness(readinessData);
      setBaselineStatus(baselineData);
      setEvaluationJobs(jobs);
      setActiveJob((current) => current || jobs[0] || null);
      setActiveRun((current) => current || runData[0] || null);
    } catch (e) {
      setError(`${e.message}. Start the API with: uvicorn apps.api.main:app --reload`);
    } finally { setLoading(false); }
  };

  const createEvaluationJob = async (run) => {
    if (!run) { setNotice("Save a comparison setup first."); return; }
    setBusy(true); setNotice("");
    try {
      const job = await request(`/evaluations/jobs?run_id=${encodeURIComponent(run.id)}`, {
        method: "POST", body: JSON.stringify({ region_id: run.region_id, crop: run.crop,
          season: run.season, dataset_id: run.dataset_id, model_ids: run.model_ids })
      });
      setActiveJob(job); setEvaluationJobs((existing) => [job, ...existing.filter((item) => item.id !== job.id)]);
      setNotice(job.status === "completed" ? "Evaluation job completed." : "Readiness checked. The job is blocked because verified data and a supported inference adapter are not available.");
    } catch (error) { setNotice(error.message); }
    finally { setBusy(false); }
  };

  const updateEvaluationJob = async (job, action) => {
    setBusy(true); setNotice("");
    try {
      const updated = await request(`/evaluations/jobs/${encodeURIComponent(job.id)}/${action}`, { method: "POST", body: "{}" });
      setActiveJob(updated);
      setEvaluationJobs((existing) => existing.map((item) => item.id === updated.id ? updated : item));
      setNotice(action === "cancel" ? "Evaluation job cancelled." : "Readiness rechecked; no inference was run.");
    } catch (error) { setNotice(error.message); }
    finally { setBusy(false); }
  };

  useEffect(() => { load(); loadBenchmark(); loadOverview(); }, []);

  useEffect(() => {
    const closeOnEscape = (event) => {
      if (event.key === "Escape") setMobileNav(false);
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, []);

  const models = data?.models || [];
  const regions = data?.regions || [];
  const runComparison = async () => {
    if (selectedModels.length < 2) {
      setNotice("Select at least two models to compare.");
      return;
    }
    setBusy(true);
    setNotice("");
    try {
      const result = await request("/runs", {
        method: "POST",
        body: JSON.stringify({ model_ids: selectedModels, region_id: region, crop, season, dataset_id: dataset })
      });
      setActiveRun(result);
      setRuns((existing) => [result, ...existing]);
      setData((current) => current ? {
        ...current,
        run_count: current.run_count + 1,
        demo_run_count: current.demo_run_count + 1,
        top_model: null,
        top_f1: null,
        latest_run: result
      } : current);
      setPage("Compare");
      setNotice("Comparison setup saved — no model inference was run.");
    } catch (e) {
      setNotice(e.message);
    } finally {
      setBusy(false);
    }
  };

  const toggleModel = (id) => {
    setSelectedModels((current) => current.includes(id)
      ? current.filter((item) => item !== id)
      : current.length < 4 ? [...current, id] : current);
  };

  const addModelToComparison = (id) => {
    if (!selectedModels.includes(id) && selectedModels.length >= 4) {
      setNotice("A comparison supports up to four models. Remove one before adding another.");
    } else {
      setSelectedModels((current) => current.includes(id) ? current : [...current, id]);
      setNotice("");
    }
    setPage("Compare");
  };

  const selectRun = (run) => {
    setActiveRun(run);
    if (!run) return;
    setRegion(run.region_id);
    setCrop(run.crop);
    setSeason(run.season);
    setDataset(run.dataset_id);
    setSelectedModels(run.model_ids);
  };

  const nav = [
    { name: "Overview", icon: BarChart3, keywords: "dashboard kpi accuracy weather map" },
    { name: "Compare models", icon: LineChart, keywords: "comparison reports benchmark prithvi resnet probe" },
    { name: "Farmer guide", icon: Sprout, keywords: "weather forecast advisory crop recommendation" },
    { name: "Model library", icon: TrendingUp, keywords: "models prithvi satmae croma resnet" },
    { name: "Datasets", icon: Database, keywords: "agrifieldnet data aoi split" },
    { name: "Methodology", icon: BookOpen, keywords: "protocol metrics decisions future work help" },
    { name: "Evaluation history", icon: History, keywords: "jobs readiness history" },
    { name: "Project team", icon: UserRound, keywords: "about project team" },
  ];
  const goTo = (name) => { setPage(name === "Compare models" ? "Compare" : name); setMobileNav(false); };
  const runSearch = (event) => {
    event.preventDefault();
    const query = search.trim().toLowerCase();
    if (!query) return;
    const match = nav.find((item) => `${item.name} ${item.keywords}`.toLowerCase().includes(query));
    if (match) { goTo(match.name); setNotice(""); } else setNotice(`No page matches “${search}”.`);
  };
  const ring = overview.data?.readiness;
  const evaluated = runs.some((item) => item.evaluation_status === "evaluated") || activeRun?.evaluation_status === "evaluated";

  const pageMeta = {
    Overview: { eyebrow: "PROJECT DASHBOARD", crumb: "Overview" },
    Compare: { eyebrow: "COMPARISON WORKSPACE", crumb: "Compare models" },
    "Farmer guide": { eyebrow: "FARMER WEATHER GUIDE", crumb: "Farmer guide" },
    "Model library": { eyebrow: "MODEL REGISTRY", crumb: "Model library" },
    Datasets: { eyebrow: "DATA CATALOG", crumb: "Datasets" },
    Methodology: { eyebrow: "STUDY DESIGN", crumb: "Methodology" },
    "Evaluation history": { eyebrow: "REPRODUCIBILITY", crumb: "Evaluation history" },
    "Project team": { eyebrow: "PROJECT INFORMATION", crumb: "Project team" },
  };
  const currentMeta = pageMeta[page] || pageMeta.Overview;

  return (
    <div className="app-shell af-shell">
      <a className="af-skip" href="#main-content">Skip to content</a>
      <header className="af-topbar">
        <div className="af-rail-logo" aria-hidden="true"><LogoMark size={30} /></div>
        <div className="topbar-left">
          <button className="icon-button mobile-menu" onClick={() => setMobileNav(true)} aria-label="Open navigation" aria-expanded={mobileNav}><Menu size={20} /></button>
          <div className="af-brand"><LogoMark size={40} /><span><strong>AGRIFM</strong><small>COMPARE</small></span></div>
          <nav className="af-tabs" aria-label="Sections">
            <button className={page === "Overview" && !settingsOpen ? "active" : ""} aria-current={page === "Overview" ? "page" : undefined} onClick={() => { setSettingsOpen(false); goTo("Overview"); }}>Overview</button>
            <button className={page === "Compare" && !settingsOpen ? "active" : ""} aria-current={page === "Compare" ? "page" : undefined} onClick={() => { setSettingsOpen(false); goTo("Compare models"); }}>Reports</button>
            <button className={settingsOpen ? "active" : ""} aria-label="Settings" aria-expanded={settingsOpen} onClick={() => setSettingsOpen((open) => !open)}>Settings</button>
          </nav>
        </div>
        <div className="top-actions">
          <form className="af-search" role="search" data-widget="header-search" onSubmit={runSearch}><Search size={18} aria-hidden="true" /><input aria-label="Search pages" placeholder="Search" value={search} onChange={(event) => setSearch(event.target.value)} /></form>
          <div className="af-user">
            <span className="af-avatar" aria-hidden="true">RT<i className={`af-presence ${error ? "af-presence-down" : data ? "" : "af-presence-wait"}`} /></span>
            <span className="af-user-name">Research Team</span>
            <span className={`top-status af-visually-hidden ${error ? "status-error" : ""}`}>{data && !error ? "API connected" : error ? "API unavailable" : "Connecting…"}</span>
            <ReadinessRing ring={ring} />
          </div>
        </div>
      </header>
      <aside className={`sidebar af-rail ${mobileNav ? "sidebar-open" : ""}`} data-widget="icon-rail" aria-label="Main navigation">
        <div className="brand af-drawer-brand">
          <LogoMark size={26} /><strong>AgriFM Compare</strong>
          <button className="mobile-close icon-button" onClick={() => setMobileNav(false)} aria-label="Close navigation"><X size={18} /></button>
        </div>
        <nav className="nav-list" aria-label="Main navigation">
          {nav.map(({ name, icon: Icon }) => {
            const active = name === "Compare models" ? page === "Compare" : page === name;
            return <button
              key={name}
              className={`nav-item ${active ? "active" : ""}`}
              aria-label={name === "Compare models" ? "Compare models navigation" : name}
              aria-current={active ? "page" : undefined}
              title={name}
              onClick={() => goTo(name)}
            >
              <Icon size={20} strokeWidth={1.9} aria-hidden="true" /><span className="af-nav-label">{name}</span>
            </button>;
          })}
        </nav>
        <div className="sidebar-bottom"><button className="af-rail-settings" aria-label="Workspace settings" title="Workspace settings" onClick={() => setSettingsOpen((open) => !open)}><Settings size={20} strokeWidth={1.9} /></button></div>
      </aside>

      <main className="main-panel" id="main-content">
        <div className="content">
          {settingsOpen && (
            <section className="panel settings-drawer" aria-label="Workspace settings">
              <div className="panel-heading">
                <div><h2>Workspace settings</h2><p>Local research runtime and dataset configuration</p></div>
                <button className="icon-button" aria-label="Close settings" onClick={() => setSettingsOpen(false)}><X size={16} /></button>
              </div>
              <div className="settings-grid">
                <div><small>API status</small><strong>{data && !error ? "Connected (127.0.0.1:8000)" : "Unavailable"}</strong></div>
                <div><small>Evaluation mode</small><strong>Phase-I setup &amp; catalog</strong></div>
                <div><small>Readiness records</small><strong>{readiness?.items?.length ?? 0} model-region-crop pairs</strong></div>
              </div>
            </section>
          )}
          {error && <div className="error-banner"><CircleHelp size={17} /><span>{error}</span><button onClick={load}>Retry</button></div>}
          {loading && !data && <div className="loading-state" aria-live="polite">Loading research workspace data…</div>}
          {notice && <div className="notice-banner"><Check size={16} /><span>{notice}</span><button aria-label="Dismiss" onClick={() => setNotice("")}><X size={15} /></button></div>}
          {!evaluated && ["Compare", "Model library"].includes(page) && <div className="demo-banner" role="status"><strong>NO GROUND-TRUTH EVALUATION YET</strong><span>The six-class, five-region study has not been evaluated on ground-truth data. Measured AgriFieldNet 13-class benchmark results are shown separately, with their scope.</span></div>}
          {page === "Overview" && <OverviewDashboard overview={overview.data} error={overview.error} onRetry={loadOverview} />}
          {page === "Overview" && <Overview data={data} runs={runs} readiness={readiness} baselineStatus={baselineStatus} onBenchmark={() => setPage("Compare")} onCompare={() => setPage("Compare")} onRunSelect={(run) => { selectRun(run); setPage("Compare"); }} />}
          {page === "Compare" && <Compare models={models} regions={regions} datasets={datasets} selectedModels={selectedModels} toggleModel={toggleModel} region={region} setRegion={setRegion} crop={crop} setCrop={setCrop} season={season} setSeason={setSeason} dataset={dataset} setDataset={setDataset} onRun={runComparison} busy={busy} run={activeRun} runs={runs} onRunSelect={selectRun} job={activeJob} benchmark={benchmark} onRetryBenchmark={loadBenchmark} onCreateJob={createEvaluationJob} onCancelJob={(job) => updateEvaluationJob(job, "cancel")} onExecuteJob={(job) => updateEvaluationJob(job, "execute")} />}
          {page === "Farmer guide" && <FarmerGuide regions={regions} crops={data?.crops || ["Wheat", "Rice", "Cotton", "Sugarcane", "Maize"]} />}
          {page === "Model library" && <ModelLibrary evaluated={evaluated} models={models} syntheticModelStatus={data?.experimental_models?.synthetic_crop_type} onCompare={() => setPage("Compare")} onAddModel={addModelToComparison} />}
          {page === "Datasets" && <Datasets datasets={datasets} />}
          {page === "Methodology" && <Methodology methodology={methodology} />}
          {page === "Methodology" && !methodology && !error && <div className="loading-state" aria-live="polite">Loading methodology…</div>}
          {page === "Evaluation history" && <EvaluationHistory jobs={evaluationJobs} onSelect={setActiveJob} onExecute={(job) => updateEvaluationJob(job, "execute")} onCancel={(job) => updateEvaluationJob(job, "cancel")} busy={busy} />}
          {page === "Project team" && <PageHeading eyebrow="PROJECT INFORMATION" title="Project team" subtitle="Research workspace information and project documentation." />}
          <footer className="footer"><div><strong>AgriFM Compare</strong><span> · Foundation Model for Precision Agriculture: A Comparative Study</span></div><span>Results are measured on AgriFieldNet ground truth (13-class benchmark and crop-schema evaluation) and read from pipeline reports. <span className="footer-sep">·</span> IILM University, Greater Noida · Session 2026–27</span></footer>
        </div>
      </main>
    </div>
  );
}

function LogoMark({ size = 32 }) {
  return <svg width={size} height={size} viewBox="0 0 40 40" aria-hidden="true" className="af-logo">
    <defs><linearGradient id={`af-logo-${size}`} x1="0" y1="1" x2="1" y2="0"><stop offset="0%" stopColor="#3f8fd6" /><stop offset="55%" stopColor="#4a7fc1" /><stop offset="100%" stopColor="#f5a83b" /></linearGradient></defs>
    <path d="M20 3 L36 36 H28.5 L20 17.5 L11.5 36 H4 Z" fill={`url(#af-logo-${size})`} />
    <path d="M14.5 29 C19 24.5 24 23.5 30 24.5 C25 26 20.5 28 17.5 32 Z" fill="#3aa66b" />
  </svg>;
}

function ReadinessRing({ ring }) {
  const percent = Number.isFinite(ring?.percent) ? ring.percent : null;
  const radius = 17, circumference = 2 * Math.PI * radius;
  const tip = percent == null ? "Readiness loading" : `Six-class readiness: ${percent}% = ${ring.present.toLocaleString("en-US")} of ${ring.total.toLocaleString("en-US")} planned prerequisite checks are present and verified (${ring.items} model × region × crop combinations × ${ring.components_per_item} components: checkpoint, adapter, imagery, labels, AOI, split, …). Hash-verified files: ${ring.hash_verified} of ${ring.hash_checked} checked. This is data/asset readiness, not a model score.`;
  return <span className="af-ring" data-widget="header-ring" role="img" tabIndex={0} aria-label={tip}>
    <span className="af-ring-tip" role="tooltip">{tip}</span>
    <svg viewBox="0 0 42 42" width="42" height="42"><circle cx="21" cy="21" r={radius} className="af-ring-track" />
      {percent != null && <circle cx="21" cy="21" r={radius} className="af-ring-value" strokeDasharray={`${(percent / 100) * circumference} ${circumference}`} transform="rotate(-90 21 21)" />}</svg>
    <b>{percent == null ? "…" : `${percent}%`}</b>
  </span>;
}

function PageHeading({ eyebrow, title, subtitle, action }) {
  return <div className="page-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{subtitle}</p></div>{action}</div>;
}

function metricText(value) {
  return Number.isFinite(value) ? value : NOT_EVALUATED;
}

function Overview({ data, runs, readiness, baselineStatus, onCompare, onRunSelect, onBenchmark }) {
  const recent = runs.slice(0, 4);
  const latest = runs[0];
  const chartModels = (latest?.results || []).filter((result) => Number.isFinite(result.f1));
  const top = [...chartModels].sort((a, b) => b.f1 - a.f1)[0];
  const latestTitle = latest
    ? `${latest.crop}, ${latest.region_name || regionLabel(latest.region_id)} – ${latest.season}`
    : "No saved runs yet";
  return <>
    <div className="section-divider"><span>Research status (below the fold)</span></div>
    <BaselineStatusPanel baselineStatus={baselineStatus} />
    <ReadinessTable readiness={readiness} />
    <section className="panel runs-panel">
      <div className="panel-heading"><div><h2>Recent comparisons</h2><p>Pick up where you left off</p></div><button className="text-button" onClick={onCompare}>View all <ArrowRight size={14} /></button></div>
      <div className="table-wrap"><table><thead><tr><th>RUN</th><th>REGION</th><th>CROP / SEASON</th><th>MODELS</th><th>TOP F1</th><th>DATE</th><th></th></tr></thead><tbody>
        {recent.map((run) => { const winner = [...run.results].filter((result) => Number.isFinite(result.f1)).sort((a, b) => b.f1 - a.f1)[0]; return <tr key={run.id}><td><button className="run-link" onClick={() => onRunSelect(run)}>#{run.id.slice(0, 8)}</button><small className="sub-cell">{run.is_demo ? "SAVED SETUP" : "EVALUATION"}</small></td><td><span className="table-region"><MapPin size={13} />{run.region_name || regionLabel(run.region_id)}</span></td><td>{run.crop}<small className="sub-cell">{run.season}</small></td><td><div className="avatar-stack">{run.results.slice(0, 3).map((m) => <span title={m.model_name} key={m.model_id} style={{ background: m.color }}>{m.model_name.slice(0, 1)}</span>)}</div></td><td><span className={winner ? "table-score" : "not-evaluated"}>{winner ? `${winner.f1}%` : NOT_EVALUATED}</span>{winner && <small className="sub-cell">{winner.model_name}</small>}</td><td className="date-cell">{fmt(run.created_at)}</td><td><button className="icon-button row-open" onClick={() => onRunSelect(run)} aria-label="View run"><ArrowRight size={15} /></button></td></tr>; })}
        {!recent.length && <tr><td colSpan="7" className="empty-row">No saved comparisons yet. Start your first run above.</td></tr>}
      </tbody></table></div>
    </section>
  </>;
}

function BaselineStatusPanel({ baselineStatus }) {
  const items = baselineStatus?.items || [];
  const displayState = (status) => ({
    SMOKE_TEST: "Smoke test only",
    CROSS_VALIDATED_BASELINE: "Cross-validated baseline",
    BLOCKED: "Blocked",
    NOT_RUN: "Not run",
  })[status] || status || "Checking";
  return <section className="panel baseline-status-panel">
    <div className="panel-heading">
      <div><h2>Benchmark status</h2><p>AgriFieldNet baseline runs are separate from the six-class foundation-model study.</p></div>
    </div>
    {!baselineStatus ? <div className="readiness-empty">Checking benchmark reports…</div> : <div className="baseline-status-grid">
      {items.map((item) => <div key={item.label}>
        <small>{item.label}</small>
        <strong>{displayState(item.status)}</strong>
        <span>{item.note}</span>
        {item.run_id && <span>Run ID: {item.run_id}</span>}
        {item.report_path && <span className="baseline-artifact-path">Report: {item.report_path}</span>}
        {item.status === "SMOKE_TEST" && <span>Field-level holdout only; not spatial generalization.</span>}
      </div>)}
      {(baselineStatus.report_errors || []).map((item) => <div key={item.report_path} role="alert">
        <small>Unreadable benchmark report</small><span>{item.report_path}: {item.error}</span>
      </div>)}
    </div>}
  </section>;
}

function ReadinessTable({ readiness }) {
  const [regionId, setRegionId] = useState("punjab");
  const [crop, setCrop] = useState("Wheat");
  const regions = readiness?.regions || [];
  const crops = readiness?.crops || [];
  const items = readiness?.items?.filter((item) => item.region_id === regionId && item.crop === crop) || [];
  const keys = ["model", "checkpoint", "adapter", "dataset", "imagery", "labels", "aoi", "split", "leakage", "runtime"];
  const title = (value) => value.charAt(0).toUpperCase() + value.slice(1);
  const label = (status) => status === "present" ? "Present" : status === "blocked" ? "Blocked" : status === "failed" ? "Failed" : status === "unverified" ? "Unverified" : "Missing";

  return <section className="panel readiness-panel">
    <div className="panel-heading">
      <div><h2>Evaluation readiness</h2><p>Every prerequisite is shown with its status and a resolution path. A catalog entry does not count as verified data.</p></div>
      <div className="readiness-filters">
        <label><span>Region</span><select value={regionId} onChange={(event) => setRegionId(event.target.value)}>{regions.map((region) => <option key={region.id} value={region.id}>{region.name}</option>)}</select></label>
        <label><span>Crop</span><select value={crop} onChange={(event) => setCrop(event.target.value)}>{crops.map((value) => <option key={value}>{value}</option>)}</select></label>
      </div>
    </div>
    {!readiness ? <div className="readiness-empty">Checking local assets…</div> : <div className="readiness-table-wrap">
      <table className="readiness-table">
        <thead><tr><th>MODEL</th>{keys.map((key) => <th key={key}>{title(key)}</th>)}</tr></thead>
        <tbody>{items.map((item) => <tr key={item.model_id}>
          <td><strong>{item.model_name}</strong></td>
          {keys.map((key) => {
            const component = item.components[key];
            const hash = component.hash_verified === true ? " · SHA-256 verified" : component.hash_verified === false && component.exists ? " · hash not verified" : "";
            return <td key={key}>
              <span className={`readiness-status readiness-${component.status}`}>{label(component.status)}{hash}</span>
              <small>{component.reason || "Verified file is available."}</small>
              {component.resolution && <details className="readiness-guidance">
                <summary>How to resolve</summary>
                <span><b>Why it matters</b>{component.why_it_matters}</span>
                <span><b>Required</b>{component.required_format}</span>
                <span><b>Source</b>{component.source}</span>
                <span><b>Next step</b>{component.resolution}</span>
                <span><b>Automatic</b>{component.can_resolve_automatically ? "The platform can help after the required input is provided." : "No. A researcher must provide or verify this input."}</span>
                {component.manual_verification_required && <span><b>Verification</b>Researcher verification is required.</span>}
              </details>}
            </td>;
          })}
        </tr>)}</tbody>
      </table>
      {!items.length && <div className="readiness-empty">No readiness rows are available for this selection.</div>}
    </div>}
  </section>;
}

function PerformanceChart({ results }) {
  const top = 100;
  const bottom = 300;
  const y = (value) => bottom - ((value - 60) / 40) * (bottom - top);
  const x = (index) => 92 + index * 138;
  return <div className="chart-area">
    <div className="chart-y-label">F1 score (%)</div>
    <svg viewBox="0 0 720 330" role="img" aria-label="Bar chart comparing model F1 scores">
      {[60, 70, 80, 90, 100].map((tick) => <g key={tick}><line x1="58" x2="690" y1={y(tick)} y2={y(tick)} className="chart-gridline" /><text x="46" y={y(tick) + 4} textAnchor="end" className="chart-tick">{tick}</text></g>)}
      {results.map((r, i) => <g key={r.model_id}><rect x={x(i)} y={y(r.f1)} width="62" height={bottom - y(r.f1)} rx="8" fill={r.color} opacity=".92" /><text x={x(i) + 31} y={y(r.f1) - 12} textAnchor="middle" className="chart-value">{r.f1}</text><text x={x(i) + 31} y="322" textAnchor="middle" className="chart-name">{r.model_name.length > 14 ? `${r.model_name.slice(0, 13)}…` : r.model_name}</text></g>)}
    </svg>
  </div>;
}

const METRIC_LABELS = {
  overall_accuracy: "Overall accuracy",
  macro_f1_present: "Macro F1 (present classes)",
  weighted_f1: "Weighted F1",
  mIoU: "mIoU",
};
const fixed3 = (value) => Number.isFinite(value) ? value.toFixed(3) : "—";

function metricCell(metric) {
  if (!metric || !Number.isFinite(metric.mean)) return <span className="not-evaluated">Not measured</span>;
  return <span className="measured-cell"><strong>{fixed3(metric.mean)}</strong><small>± {fixed3(metric.std)} sd</small><small>95% CI {fixed3(metric.ci_lower)}–{fixed3(metric.ci_upper)}</small></span>;
}

function LatestMeasuredResult({ baselineStatus, onBenchmark }) {
  const item = (baselineStatus?.items || []).find((entry) => entry.status === "CROSS_VALIDATED_BASELINE" && entry.metrics);
  return <section className="panel measured-headline" aria-label="Latest measured result">
    <div className="panel-heading">
      <div><h2>Latest measured result</h2><p>Read from the saved report file; not typed into the interface.</p></div>
      <span className="scope-tag">13-class AgriFieldNet baseline, not the six-class study</span>
    </div>
    {!baselineStatus ? <div className="readiness-empty">Checking benchmark reports…</div>
      : !item ? <div className="result-empty"><strong>No measured benchmark report found</strong><span>Set AGRIFM_ASSET_ROOT to the folder that contains evaluations/ to display measured AgriFieldNet results.</span></div>
      : <>
        <div className="headline-grid">
          {Object.entries(METRIC_LABELS).map(([key, label]) => <div key={key} className="headline-metric"><small>{label}</small>{metricCell(item.metrics[key])}</div>)}
        </div>
        <p className="headline-meta">Spectral Random Forest · grouped field-ID 5-fold CV · seed 42 · {item.sample_pixel_count?.toLocaleString("en-IN")} pixels from {item.sample_field_count?.toLocaleString("en-IN")} fields · run <code>{item.run_id}</code></p>
        <p className="headline-meta baseline-artifact-path">Report: {item.report_path}</p>
        <button className="text-button" onClick={onBenchmark}>See the model comparison <ArrowRight size={14} /></button>
      </>}
  </section>;
}

function CiChart({ rows, metricKey }) {
  const measured = rows.filter((row) => row.metrics?.[metricKey] && Number.isFinite(row.metrics[metricKey].mean));
  if (!measured.length) return <div className="benchmark-empty">No measured rows to chart.</div>;
  const maxValue = Math.min(1, Math.max(...measured.map((row) => row.metrics[metricKey].ci_upper ?? row.metrics[metricKey].mean)) * 1.15);
  const width = 640, rowHeight = 40, left = 210, right = 70, top = 24;
  const height = top + measured.length * rowHeight + 30;
  const x = (value) => left + (value / maxValue) * (width - left - right);
  const ticks = [0, maxValue / 4, maxValue / 2, (3 * maxValue) / 4, maxValue];
  return <div className="ci-chart-wrap">
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${METRIC_LABELS[metricKey]} by model with 95% bootstrap confidence intervals`} className="ci-chart">
      {ticks.map((tick) => <g key={tick}><line x1={x(tick)} x2={x(tick)} y1={top - 8} y2={height - 26} className="chart-gridline" /><text x={x(tick)} y={height - 10} textAnchor="middle" className="chart-tick">{tick.toFixed(2)}</text></g>)}
      {measured.map((row, index) => {
        const metric = row.metrics[metricKey];
        const y = top + index * rowHeight;
        return <g key={`${row.run_id}-${row.model}`}>
          <text x={left - 10} y={y + 17} textAnchor="end" className="chart-name">{row.model_name.length > 30 ? `${row.model_name.slice(0, 29)}…` : row.model_name}</text>
          <rect x={left} y={y + 4} width={Math.max(1, x(metric.mean) - left)} height="20" rx="4" className={`ci-bar ci-bar-${row.model}`} />
          {Number.isFinite(metric.ci_lower) && <g className="ci-whisker"><line x1={x(metric.ci_lower)} x2={x(metric.ci_upper)} y1={y + 14} y2={y + 14} /><line x1={x(metric.ci_lower)} x2={x(metric.ci_lower)} y1={y + 8} y2={y + 20} /><line x1={x(metric.ci_upper)} x2={x(metric.ci_upper)} y1={y + 8} y2={y + 20} /></g>}
          <text x={x(metric.ci_upper ?? metric.mean) + 6} y={y + 18} className="chart-value">{metric.mean.toFixed(3)}</text>
        </g>;
      })}
    </svg>
  </div>;
}

function MeasuredComparison({ benchmark, onRetry }) {
  const [metricKey, setMetricKey] = useState("macro_f1_present");
  const comparison = benchmark.data;
  const rows = comparison?.rows || [];
  const referenceRows = comparison?.reference_rows || [];
  return <section className="panel measured-comparison" aria-label="Measured benchmark comparison">
    <div className="panel-heading">
      <div><h2>Measured benchmark comparison</h2><p>Every number below is read from a report file produced by the pipeline.</p></div>
      {rows.length > 0 && <label className="metric-picker"><span>Chart metric</span><select value={metricKey} onChange={(event) => setMetricKey(event.target.value)}>{Object.entries(METRIC_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>}
    </div>
    <div className="scope-banner" role="note"><strong>Scope</strong><span>{comparison?.scope || "AgriFieldNet 13-class benchmark, frozen-encoder linear probe; not the six-class, five-region study."}</span></div>
    {benchmark.loading && <div className="loading-state" aria-live="polite">Loading measured benchmark reports…</div>}
    {benchmark.error && <div className="error-banner" role="alert"><CircleHelp size={17} /><span>Benchmark reports could not be loaded: {benchmark.error}</span><button onClick={onRetry}>Retry</button></div>}
    {comparison && !rows.length && <div className="result-empty"><strong>{comparison.status === "ASSETS_UNAVAILABLE" ? "Asset folder not found" : "No frozen-encoder comparison report yet"}</strong><span>{comparison.message}</span></div>}
    {rows.length > 0 && <>
      <CiChart rows={rows} metricKey={metricKey} />
      <p className="chart-note">Bars: mean of 5 grouped field-ID folds. Whiskers: field-ID cluster bootstrap 95% CI (1,000 resamples) on out-of-fold predictions. All rows share one pixel sample{comparison.sample_matches_reference ? " (verified identical to the Random Forest run)" : ""}.</p>
      <div className="table-wrap"><table className="benchmark-table"><thead><tr><th>MODEL</th><th>METHOD</th>{Object.values(METRIC_LABELS).map((label) => <th key={label}>{label.toUpperCase()}</th>)}<th>PROVENANCE</th></tr></thead><tbody>
        {rows.map((row) => <tr key={`${row.run_id}-${row.model}`} className={row.status === "BLOCKED" ? "blocked-row" : ""}>
          <td><strong>{row.model_name}</strong>{row.inference_ms_per_tile && <small className="sub-cell">{row.inference_ms_per_tile} ms/tile (CPU)</small>}</td>
          <td>{row.method}</td>
          {row.status === "BLOCKED"
            ? <td colSpan={Object.keys(METRIC_LABELS).length}><span className="readiness-status readiness-blocked">Blocked</span><small className="sub-cell">{row.blocked_reason}</small></td>
            : Object.keys(METRIC_LABELS).map((key) => <td key={key}>{metricCell(row.metrics?.[key])}</td>)}
          <td>{row.status === "BLOCKED" ? <span className="not-evaluated">Not run</span> : <span className={`provenance-tag provenance-${row.provenance_status}`}>{row.provenance_status}</span>}<small className="sub-cell">run {String(row.run_id || "").slice(0, 8)}</small></td>
        </tr>)}
      </tbody></table></div>
    </>}
    {referenceRows.length > 0 && <details className="reference-runs"><summary>Separate reference row — not directly comparable: all-tile Spectral Random Forest on a different (171,738-pixel) sample, not part of the 70,881-pixel comparison above</summary><ul>{referenceRows.map((row) => <li key={row.run_id}>{row.model_name} · run {row.run_id} · {row.sample_pixel_count?.toLocaleString("en-US")} pixels · accuracy {fixed3(row.metrics?.overall_accuracy?.mean)} · present-class macro F1 {fixed3(row.metrics?.macro_f1_present?.mean)} · mIoU {fixed3(row.metrics?.mIoU?.mean)} · provenance {row.provenance_status}</li>)}</ul></details>}
  </section>;
}

function OwnerDecisions({ decisions, command }) {
  if (!decisions?.length) return null;
  return <section className="panel owner-decisions" aria-label="Owner decisions">
    <div className="panel-heading"><div><h2>Six-class, five-region study — future work</h2><p>Blocked on {decisions.length} owner decisions. Nothing below has been run.</p></div><span className="scope-tag">FUTURE WORK</span></div>
    <ol className="decision-list">{decisions.map((decision) => <li key={decision.id}>
      <span className="decision-box" aria-hidden="true">☐</span>
      <div><strong>{decision.title}</strong><span><b>Recommended default:</b> {decision.recommended_default}</span><span><b>Unblocks:</b> {decision.unblocks}</span></div>
    </li>)}</ol>
    {command && <div className="future-command"><small>Command to run once resolved</small><code>{command}</code></div>}
  </section>;
}

function regionLabel(id) {
  return ({ punjab: "Punjab", up: "Western Uttar Pradesh", maharashtra: "Maharashtra", karnataka: "Karnataka", bihar: "Bihar" })[id] || id;
}

function FarmerGuide({ regions, crops }) {
  const [region, setRegion] = useState("punjab");
  const [crop, setCrop] = useState("Wheat");
  const [language, setLanguage] = useState("en");
  const [advisory, setAdvisory] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [soil, setSoil] = useState({ nitrogen: 90, phosphorus: 42, potassium: 43, temperature: 24, humidity: 82, ph: 6.5, rainfall: 200 });
  const [recommendation, setRecommendation] = useState(null);
  const [recommendBusy, setRecommendBusy] = useState(false);
  const [retryRequest, setRetryRequest] = useState(null);
  const [soilErrors, setSoilErrors] = useState({});

  const loadGuidance = async () => {
    setBusy(true);
    setError("");
    setRetryRequest(null);
    try {
      const result = await request("/farmer/advisory", {
        method: "POST",
        body: JSON.stringify({ region_id: region, crop, forecast_days: 7, language }),
      });
      setAdvisory(result);
    } catch (e) {
      setError(e.message);
      setRetryRequest(() => loadGuidance);
    } finally {
      setBusy(false);
    }
  };

  const recommendCrop = async () => {
    const bounds = {
      nitrogen: [0, 140], phosphorus: [5, 145], potassium: [5, 205],
      temperature: [8.825674745, 43.67549305], humidity: [14.25803981, 99.98187601],
      ph: [0, 14], rainfall: [20.21126747, 298.5601175],
    };
    const invalid = Object.fromEntries(Object.entries(bounds).flatMap(([key, [min, max]]) => {
      const value = Number(soil[key]);
      return !Number.isFinite(value) || value < min || value > max
        ? [[key, `${key} must be between ${min} and ${max}.`]] : [];
    }));
    if (Object.keys(invalid).length) {
      setSoilErrors(invalid);
      setRecommendation(null);
      return;
    }
    setSoilErrors({});
    setRecommendBusy(true);
    setError("");
    setRetryRequest(null);
    try {
      setRecommendation(await request("/crop/recommend", {
        method: "POST",
        body: JSON.stringify(soil),
      }));
    } catch (e) {
      setError(e.message);
      setRetryRequest(() => recommendCrop);
    } finally {
      setRecommendBusy(false);
    }
  };

  return <>
    <PageHeading eyebrow="FARMER WEATHER GUIDE" title={language === "hi" ? "मौसम आधारित फसल योजना" : "Weather-based crop planning"} subtitle={language === "hi" ? "मौसम पूर्वानुमान को सरल रोज़मर्रा की योजना में बदलें।" : "Turn a 7-day public weather forecast into simple planning guidance."} />
    <div className="caveat" role="note">Weather and planning guidance only; this is not a model evaluation. Consult local agricultural services for crop decisions.</div>
    {error && <div className="error-banner"><CircleHelp size={17} /><span>{error}</span><button onClick={() => retryRequest?.()}>Retry</button></div>}
    <section className="panel farmer-controls">
      <div className="panel-heading">
        <div><h2>{language === "hi" ? "अपना विकल्प चुनें" : "Choose your context"}</h2><p>{language === "hi" ? "क्षेत्र और फसल के अनुसार जानकारी देखें" : "Get guidance for a region and crop"}</p></div>
        <Languages size={18} />
      </div>
      <div className="form-grid">
        <label className="field"><span>{language === "hi" ? "राज्य / क्षेत्र" : "State / region"}</span><div className="select-wrap"><MapPin size={15} /><select value={region} onChange={(e) => setRegion(e.target.value)}>{regions.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select><ChevronDown size={14} /></div></label>
        <label className="field"><span>{language === "hi" ? "फसल" : "Crop"}</span><div className="select-wrap"><Sprout size={15} /><select value={crop} onChange={(e) => setCrop(e.target.value)}>{crops.map((item) => <option key={item}>{item}</option>)}</select><ChevronDown size={14} /></div></label>
        <label className="field"><span>{language === "hi" ? "भाषा" : "Language"}</span><div className="select-wrap"><Languages size={15} /><select value={language} onChange={(e) => setLanguage(e.target.value)}><option value="en">English</option><option value="hi">हिंदी</option></select><ChevronDown size={14} /></div></label>
      </div>
      <button className="button primary farmer-load" disabled={busy} onClick={loadGuidance}>{busy ? <><span className="spinner" /> {language === "hi" ? "पूर्वानुमान ले रहे हैं…" : "Loading forecast…"}</> : <><CloudSun size={16} /> {language === "hi" ? "7-दिन की सलाह देखें" : "Get 7-day guidance"}</>}</button>
    </section>
    <section className="panel farmer-controls">
      <div className="panel-heading">
        <div><h2>{language === "hi" ? "मिट्टी व मौसम से फसल सुझाव" : "Soil and climate crop recommendation"}</h2><p>{language === "hi" ? "प्रशिक्षित 22-फसल वर्गीकरण मॉडल" : "Prediction from the trained 22-crop classifier"}</p></div>
        <Sprout size={18} />
      </div>
      <div className="caveat" role="note">Planning suggestion, not an agronomic recommendation. Consult your local agriculture extension officer.</div>
      <div className="form-grid">
        {[
          ["nitrogen", "Nitrogen (source unit unspecified)", 0, 140],
          ["phosphorus", "Phosphorus (source unit unspecified)", 5, 145],
          ["potassium", "Potassium (source unit unspecified)", 5, 205],
          ["temperature", "Temperature (°C)", 8.83, 43.68],
          ["humidity", "Humidity (%)", 14.26, 99.98],
          ["ph", "Soil pH", 0, 14],
          ["rainfall", "Rainfall (mm)", 20.21, 298.56],
        ].map(([key, label, min, max]) => (
          <label className="field" key={key}>
            <span>{label} ({min}–{max})</span>
            <input
              type="number"
              min={min}
              max={max}
              aria-invalid={Boolean(soilErrors[key])}
              aria-describedby={soilErrors[key] ? `${key}-error` : undefined}
              step="any"
              value={soil[key]}
              onChange={(event) => { setSoil((current) => ({ ...current, [key]: event.target.value === "" ? "" : Number(event.target.value) })); setSoilErrors((current) => ({ ...current, [key]: undefined })); }}
            />
            {soilErrors[key] && <small className="field-error" id={`${key}-error`}>{soilErrors[key]}</small>}
          </label>
        ))}
      </div>
      <button className="button primary farmer-load" disabled={recommendBusy} onClick={recommendCrop}>
        {recommendBusy ? "Predicting…" : "Recommend crop"}
      </button>
      {recommendation && (
        <div className="caveat">
          <Sprout size={15} />
          <span>
            <strong>Planning suggestion, not an agronomic recommendation. Consult your local agriculture extension officer.</strong><br />
            Suggested crop: <strong>{recommendation.recommended_crop}</strong> ({Math.round(recommendation.confidence * 100)}% model confidence).<br />
            {recommendation.low_confidence && <strong role="alert">Low confidence, treat as a hint only. </strong>}
            Top-3 model probabilities: {recommendation.top_3.map((item) => `${item.crop} ${Math.round(item.probability * 100)}%`).join(", ")}.<br />
            Benchmark score on a public dataset (CV mean +/- std). Not field accuracy: {recommendation.model.cross_validation ? `${(recommendation.model.cross_validation.mean * 100).toFixed(1)}% +/- ${(recommendation.model.cross_validation.std * 100).toFixed(1)}% (5-fold stratified; experimental)` : "Unavailable until cross-validation is recorded"}.<br />
            Majority baseline: {recommendation.model.cross_validation ? `${(recommendation.model.cross_validation.baselines.majority_class.mean * 100).toFixed(1)}% +/- ${(recommendation.model.cross_validation.baselines.majority_class.std * 100).toFixed(1)}%` : "not available"}; stratified-random baseline: {recommendation.model.cross_validation ? `${(recommendation.model.cross_validation.baselines.stratified_random.mean * 100).toFixed(1)}% +/- ${(recommendation.model.cross_validation.baselines.stratified_random.std * 100).toFixed(1)}%` : "not available"}.<br />
            The benchmark dataset has near-separable classes and may not reflect real farms. Source: <a href={recommendation.model.dataset_source} target="_blank" rel="noreferrer">Kaggle Crop Recommendation dataset</a>; license status: {recommendation.model.source_license_status}.
          </span>
        </div>
      )}
    </section>
    {advisory && <>
      <div className="farmer-summary-grid">
        <section className="panel farmer-summary-card">
          <div className="farmer-summary-icon heat"><ThermometerSun size={20} /></div>
          <div><small>{language === "hi" ? "सबसे गर्म दिन" : "Hottest forecast"}</small><strong>{advisory.summary.hottest_day_c == null ? "—" : `${advisory.summary.hottest_day_c}°C`}</strong></div>
        </section>
        <section className="panel farmer-summary-card">
          <div className="farmer-summary-icon rain"><Droplets size={20} /></div>
          <div><small>{language === "hi" ? "कुल अनुमानित बारिश" : "Expected rainfall"}</small><strong>{advisory.summary.total_rainfall_mm == null ? "—" : `${advisory.summary.total_rainfall_mm} mm`}</strong></div>
        </section>
        <section className="panel farmer-summary-card">
          <div className="farmer-summary-icon region"><MapPin size={20} /></div>
          <div><small>{language === "hi" ? "क्षेत्र" : "Region"}</small><strong>{advisory.region_name}</strong></div>
        </section>
      </div>
      <section className="panel farmer-advice">
        <div className="panel-heading"><div><h2>{language === "hi" ? "सरल योजना सलाह" : "Simple planning advice"}</h2><p>{advisory.crop} · {advisory.source} · {advisory.forecast_days} {language === "hi" ? "दिन" : "days"}</p></div><span className="illustrative-tag">{language === "hi" ? "पूर्वानुमान" : "FORECAST"}</span></div>
        <div className="farmer-advice-list">{advisory.advisories.map((item, index) => <div key={item}><span>{String(index + 1).padStart(2, "0")}</span><p>{item}</p></div>)}</div>
        <div className="caveat"><ShieldCheck size={15} /><span>{advisory.disclaimer}</span></div>
        <p className="weather-provenance">Forecast source: <a href="https://open-meteo.com/en/docs" target="_blank" rel="noreferrer">Open-Meteo Weather Forecast API</a> · fetched {new Date(advisory.fetched_at).toLocaleString("en-IN")} · Data attribution: CC BY 4.0. Free API use is limited to non-commercial purposes; see <a href="https://open-meteo.com/en/terms" target="_blank" rel="noreferrer">terms</a>.</p>
      </section>
      <section className="panel farmer-forecast">
        <div className="panel-heading"><div><h2>{language === "hi" ? "7-दिन का मौसम" : "7-day weather"}</h2><p>{language === "hi" ? "दिनवार तापमान और बारिश" : "Daily temperature and rainfall"}</p></div></div>
        <div className="forecast-grid">{advisory.daily.map((day) => <article key={day.date} className="forecast-day"><strong>{fmt(day.date)}</strong><span>{day.condition}</span><div><ThermometerSun size={14} /> {day.temperature_max_c == null ? "—" : `${day.temperature_max_c}°`} / {day.temperature_min_c == null ? "—" : `${day.temperature_min_c}°`}</div><div><Droplets size={14} /> {day.precipitation_mm == null ? "—" : `${day.precipitation_mm} mm`}</div></article>)}</div>
      </section>
    </>}
  </>;
}

function Compare({ models, regions, datasets, selectedModels, toggleModel, region, setRegion, crop, setCrop, season, setSeason, dataset, setDataset, onRun, busy, run, runs, onRunSelect, job, benchmark, onRetryBenchmark, onCreateJob, onCancelJob, onExecuteJob }) {
  const results = run?.results || [];
  const winner = [...results].filter((result) => Number.isFinite(result.f1)).sort((a, b) => b.f1 - a.f1)[0];
  return <>
    <PageHeading eyebrow="COMPARISON WORKSPACE" title="Compare foundation models" subtitle="Pick a region, crop and models; results are read from the evaluation pipeline reports." action={<div className="saved-select"><Clock3 size={15} /><select aria-label="Load saved comparison" value={run?.id || ""} onChange={(e) => onRunSelect(runs.find((r) => r.id === e.target.value))}><option value="">Saved runs</option>{runs.map((r) => <option value={r.id} key={r.id}>{r.is_demo ? "Saved setup · " : "Evaluation · "}{r.crop} · {r.region_name || regionLabel(r.region_id)} · {fmt(r.created_at)}</option>)}</select><ChevronDown size={14} /></div>} />
    <MeasuredComparison benchmark={benchmark} onRetry={onRetryBenchmark} />
    <div className="section-divider"><span>Crop evaluation workspace (region · crop · models)</span></div>
    <div className="comparison-layout">
      <section className="panel setup-panel">
        <div className="panel-heading setup-heading"><div><span className="step-number">01</span><div><h2>Set your evaluation context</h2><p>Apply identical conditions to every model.</p></div></div><Settings2 size={17} className="muted" /></div>
        <div className="form-grid">
          <label className="field"><span>Study region</span><div className="select-wrap"><MapPin size={15} /><select value={region} onChange={(e) => setRegion(e.target.value)}>{regions.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select><ChevronDown size={14} /></div></label>
          <label className="field"><span>Target crop</span><div className="select-wrap"><Sprout size={15} /><select value={crop} onChange={(e) => setCrop(e.target.value)}>{["Wheat", "Rice", "Cotton", "Sugarcane", "Maize"].map((item) => <option key={item}>{item}</option>)}</select><ChevronDown size={14} /></div></label>
          <label className="field"><span>Growing season</span><div className="select-wrap"><Activity size={15} /><select value={season} onChange={(e) => setSeason(e.target.value)}>{["Rabi 2025–26", "Kharif 2025", "Rabi 2024–25", "Kharif 2024"].map((item) => <option key={item}>{item}</option>)}</select><ChevronDown size={14} /></div></label>
          <label className="field"><span>Imagery / dataset</span><div className="select-wrap"><Satellite size={15} /><select value={dataset} onChange={(e) => setDataset(e.target.value)}>{datasets.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select><ChevronDown size={14} /></div></label>
        </div>
        <div className="model-select-head"><div><h3>Models to evaluate</h3><span>Select 2–4 models <span className="soft-count">{selectedModels.length} selected</span></span></div><button className="text-button" onClick={() => models.length && models.forEach((m) => { if (!selectedModels.includes(m.id)) toggleModel(m.id); })}><Check size={14} /> Select all</button></div>
        <div className="model-choice-list">{models.map((m) => {
          const checked = selectedModels.includes(m.id);
          return <button key={m.id} className={`model-choice ${checked ? "chosen" : ""}`} onClick={() => toggleModel(m.id)} aria-pressed={checked}><span className="model-check">{checked && <Check size={12} />}</span><span className="model-swatch" style={{ background: m.color }} /><span className="model-choice-name"><strong>{m.name}</strong><small>{m.provider} · {m.modality}</small></span><span className="model-type">{m.id === "resnet" ? "BASELINE" : "FOUNDATION"}</span></button>;
        })}</div>
        <div className="run-controls"><div className="run-notice"><ShieldCheck size={15} /><span>Controlled setup · same region, crop &amp; season for all models</span></div><button className="button primary run-button" disabled={busy || selectedModels.length < 2} onClick={onRun}>{busy ? <><span className="spinner" /> Saving…</> : <><Check size={15} /> Save comparison setup</>}</button></div>
      </section>
      <section className="panel result-panel">
        <div className="panel-heading"><div><h2>{run ? (run.evaluation_status === "evaluated" ? `Evaluation results (${run.crop}, ${run.region_name || regionLabel(run.region_id)})` : `Six-class study (${run.crop}, ${run.region_name || regionLabel(run.region_id)}): blocked`) : "Evaluation results"}</h2><p>{run ? (run.evaluation_status === "evaluated" ? `${run.crop} F1 / IoU (%), overall accuracy (%), Cohen's kappa, encoder ms per tile` : `${run.season} · saved setup only; no inference is run`) : "Save a comparison setup to record the context"}</p></div>{run && <button className="icon-button export-button" aria-label="Download results as CSV" title="Download results as CSV" onClick={() => downloadCsv(run)}><Download size={16} /></button>}</div>
        {winner && <div className="winner-banner"><div className="winner-medal"><Target size={17} /></div><div><span>TOP PERFORMER · F1 SCORE</span><strong>{winner.model_name}</strong></div><span className="winner-score">{winner.f1}%</span></div>}
        {results.length ? <div className="result-table-wrap"><table className="result-table"><thead><tr><th>MODEL</th><th>F1 ↑</th><th>IoU</th><th>ACC.</th><th>KAPPA</th><th>MS/TILE</th></tr></thead><tbody>{[...results].sort((a, b) => Number(b.f1) - Number(a.f1)).map((r, i) => <tr key={r.model_id} className={winner && r.model_id === winner.model_id ? "top-row" : ""}><td><span className="result-model"><i style={{ background: r.color }} />{r.model_name}{winner && r.model_id === winner.model_id && <span className="best-tag">BEST</span>}</span></td>{Number.isFinite(r.f1) ? <><td className="strong-cell">{r.f1}{r.f1_ci && <small className="sub-cell">95% CI {r.f1_ci[0]}–{r.f1_ci[1]}</small>}</td><td>{metricText(r.iou)}</td><td>{metricText(r.accuracy)}</td><td>{metricText(r.kappa)}</td><td>{metricText(r.latency)}</td></> : <td colSpan={5} className="six-class-status">{r.status_note ? <span className="six-class-blocked"><span className="readiness-status readiness-blocked">Not run</span> {r.status_note}{Number.isFinite(r.accuracy) && ` Overall accuracy ${r.accuracy}%, kappa ${r.kappa}.`}</span> : <SixClassStatus modelId={r.model_id} benchmark={benchmark} />}</td>}</tr>)}</tbody></table><div className="result-footnote"><CircleHelp size={13} /><span>{run?.evaluation_status === "evaluated" ? run.evaluation_reason : "Catalog entries and saved setups are metadata; this six-class card has no metrics. Measured results are in the AgriFieldNet 13-class comparison at the top of this Compare page."}</span></div></div> : <div className="result-empty"><div className="empty-graphic"><BarChart3 size={26} /></div><strong>Results will appear here</strong><span>Select your models and save the comparison setup. No inference is run.</span><button className="text-button" onClick={() => onRun()}>Save current setup <ArrowRight size={14} /></button></div>}
        {results.length > 0 && (winner
          ? <div className="mini-bar-chart">{[...results].filter((result) => Number.isFinite(result.f1)).sort((a, b) => b.f1 - a.f1).map((r) => <div className="mini-bar-row" key={r.model_id}><span>{r.model_name}</span><div><i style={{ width: `${r.f1}%`, background: r.color }} /></div><strong>{r.f1}</strong></div>)}</div>
          : <div className="unmeasured-chart measured-pointer" role="note">Measured results exist only for the separate AgriFieldNet 13-class frozen-probe comparison → <button className="text-button" onClick={() => document.querySelector(".measured-comparison")?.scrollIntoView({ behavior: "smooth", block: "start" })}>see the measured comparison on this Compare page</button></div>)}
      </section>
    </div>
    {run && <>
      <section className="panel context-panel">
        <div className="panel-heading"><div><h2>Run context</h2><p>Reproducibility details for the selected comparison</p></div><span className="run-id">RUN #{run.id.slice(0, 8)}</span></div>
        <div className="context-grid">
          <ContextItem icon={MapPin} label="Region" value={run.region_name || regionLabel(run.region_id)} />
          <ContextItem icon={Sprout} label="Crop" value={run.crop} />
          <ContextItem icon={Activity} label="Season" value={run.season} />
          <ContextItem icon={Satellite} label="Dataset" value={run.dataset_name || datasets.find((d) => d.id === run.dataset_id)?.name || "Sentinel-2 L2A"} />
          <ContextItem icon={Clock3} label="Created" value={new Date(run.created_at).toLocaleString("en-IN")} />
        </div>
        {run.evaluation_status === "evaluated"
          ? <div className="evaluation-done" role="status"><strong>Evaluated</strong><span>{run.evaluation_reason}</span></div>
          : <div className="evaluation-blocked" role="alert"><strong>Evaluation blocked</strong><span>{run.evaluation_reason || "The API did not provide an evaluation status or reason."}</span></div>}
        <div className="job-actions">
          <button disabled={busy} onClick={() => onCreateJob(run)}>{run.evaluation_status === "evaluated" ? "Run evaluation job" : <>Check readiness &amp; create evaluation job</>}</button>
          {job && <div className="job-summary" aria-live="polite"><strong>Latest job: {job.status.toUpperCase()}</strong><span>{job.detail}</span>
            {job.status === "cancelled" && <span className="job-cancel-note">Cancelled before inference by design; no model was loaded and no metrics were calculated. Real evaluations are shown on the Compare page.</span>}
            {job.readiness?.blocking_reasons?.length > 0 && <details><summary>{job.readiness.blocking_reasons.length} blockers and next steps</summary><ul>{job.readiness.blocking_reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul></details>}
            <div>{job.status === "blocked" && <button disabled={busy} onClick={() => onExecuteJob(job)}>Recheck prerequisites</button>}{!["cancelled", "completed", "failed"].includes(job.status) && <button disabled={busy} onClick={() => onCancelJob(job)}>Cancel job</button>}</div>
          </div>}
        </div>
      </section>
      <ProvenancePanel run={run} />
    </>}
    <div className="disclaimer"><CircleHelp size={15} /><span>No six-class performance results are available. Six-class metrics will remain “{NOT_EVALUATED}” until a documented Phase-II evaluation is completed. The measured table above is the separate AgriFieldNet 13-class benchmark.</span></div>
  </>;
}

function EvaluationHistory({ jobs, onSelect, onExecute, onCancel, busy }) {
  return <>
    <PageHeading eyebrow="REPRODUCIBILITY" title="Evaluation history" subtitle="Review saved readiness reports, job state, and run provenance. Blocked jobs contain no performance metrics." />
    {!jobs.length ? <section className="panel dataset-report"><h2>No evaluation jobs yet</h2><p>Save a comparison setup, then choose “Check readiness &amp; create evaluation job” to record its blockers.</p></section> :
      <section className="panel job-history-list">{jobs.map((job) => <article className="job-history-item" key={job.id}>
        <div><span className={`job-status job-${job.status}`}>{job.status.toUpperCase()}</span><strong>Job {job.id.slice(0, 8)}</strong><small>Run {String(job.run_id || "").slice(0, 8)} · {fmt(job.created_at)}</small></div>
        <p>{job.detail}</p>
        {job.readiness?.blocking_reasons?.length > 0 && <details><summary>Readiness report · {job.readiness.blocking_reasons.length} blockers</summary><ul>{job.readiness.blocking_reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul></details>}
        <div className="job-history-actions"><button onClick={() => onSelect(job)}>Select job</button>{job.status === "blocked" && <button disabled={busy} onClick={() => onExecute(job)}>Recheck prerequisites</button>}{!["cancelled", "completed", "failed"].includes(job.status) && <button disabled={busy} onClick={() => onCancel(job)}>Cancel</button>}</div>
      </article>)}</section>}
  </>;
}

function SixClassStatus({ modelId, benchmark }) {
  const row = (benchmark?.data?.rows || []).find((item) => item.model === PROBE_MODEL[modelId]);
  if (row?.status === "BLOCKED") {
    return <span className="six-class-blocked"><span className="readiness-status readiness-blocked">Blocked</span> {row.blocked_reason}</span>;
  }
  return <span className="six-class-blocked"><span className="readiness-status readiness-blocked">Blocked</span> Six-class study not evaluated (no approved labels/AOIs).{row?.status === "MEASURED" && <> Measured only on the separate AgriFieldNet 13-class probe (run {String(row.run_id).slice(0, 8)}) — see the comparison above.</>}</span>;
}

function ContextItem({ icon: Icon, label, value }) {
  return <div className="context-item"><Icon size={15} /><div><small>{label}</small><strong>{value}</strong></div></div>;
}

function ProvenancePanel({ run }) {
  const provenance = run.provenance || {};
  const fields = [
    ["dataset_release", "Dataset release"],
    ["label_source_version", "Label source / version"],
    ["acquisition_start", "Acquisition start"],
    ["acquisition_end", "Acquisition end"],
    ["split_id", "Evaluation split"],
    ["split_method", "Split method"],
    ["model_revisions", "Model revisions"],
    ["preprocessing", "Preprocessing"],
    ["input_resolution", "Input resolution"],
    ["metric_config", "Metric configuration"],
    ["random_seed", "Random seed"],
    ["code_revision", "Code revision"],
    ["hardware_runtime", "Hardware / runtime"],
  ];
  return <section className="panel provenance-panel">
    <div className="panel-heading"><div><h2>Evaluation provenance</h2><p>{run.provenance_status === "pipeline_report" ? "Metrics are read from pipeline report files." : run.provenance_status === "declared_unverified" ? "Declared values are unverified." : "No provenance was recorded because inference was not run."}</p></div><span className="run-id">{run.provenance_status === "pipeline_report" ? "PIPELINE REPORT" : run.provenance_status === "declared_unverified" ? "UNVERIFIED" : "NOT RECORDED"}</span></div>
    <div className="provenance-grid">{fields.map(([key, label]) => {
      const value = provenance[key];
      const displayValue = value && typeof value === "object"
        ? Object.entries(value).map(([name, revision]) => `${name}: ${revision}`).join("; ")
        : value == null ? "Not recorded" : String(value);
      return <div className="context-item" key={key}><div><small>{label}</small><strong>{displayValue}</strong></div></div>;
    })}</div>
    <div className="result-footnote"><CircleHelp size={13} /><span>{run.provenance_reason || "The API did not provide a provenance status or reason."}</span></div>
  </section>;
}

function downloadCsv(run) {
  const provenance = run.provenance || {};
  const provenanceFields = [
    "dataset_release", "label_source_version", "acquisition_start", "acquisition_end",
    "split_id", "split_method", "model_revisions", "preprocessing", "input_resolution",
    "metric_config", "random_seed", "code_revision", "hardware_runtime",
  ];
  const rows = [[
    "model", "f1_percent", "iou_percent", "accuracy_percent", "kappa", "latency_ms_per_tile",
    "record_type", "evaluation_status", "evaluation_reason", "provenance_status",
    ...provenanceFields,
  ], ...run.results.map((r) => [
    r.model_name,
    ...[r.f1, r.iou, r.accuracy, r.kappa, r.latency].map(metricText),
    run.evaluation_status === "evaluated" ? "evaluated (pipeline reports)" : "saved setup (no inference run)",
    run.evaluation_status || "not_reported",
    run.evaluation_reason || "The API did not provide an evaluation reason.",
    run.provenance_status || "not_reported",
    ...provenanceFields.map((key) => {
      const value = provenance[key];
      return value == null ? "Not recorded" : typeof value === "object" ? JSON.stringify(value) : value;
    }),
  ])];
  const csv = rows.map((row) => row.map((cell) => `"${String(cell).replaceAll('"', '""')}"`).join(",")).join("\n");
  const link = document.createElement("a");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  link.href = url;
  link.download = `agrifm-${run.id.slice(0, 8)}.csv`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function ModelLibrary({ models, evaluated, syntheticModelStatus, onCompare, onAddModel }) {
  const modelStatus = (id) => !evaluated ? ["—", "Pending"] : ["prithvi", "resnet"].includes(id) ? ["Crop schema + 13-class probe", "Evaluated"] : ["No adapter", "Not run"];
  return <>
    <PageHeading eyebrow="MODEL REGISTRY" title="Models in the study" subtitle="A consistent registry of geospatial foundation models and a supervised reference baseline." action={<button className="button primary" onClick={onCompare}><FlaskConical size={16} /> Compare models <ArrowRight size={15} /></button>} />
    <div className="library-intro"><div className="soft-icon"><Layers3 size={19} /></div><div><strong>Shared evaluation context</strong><span>Model descriptions are catalog metadata. Measured AgriFieldNet 13-class results for Prithvi-EO-2.0 and ResNet-50 are on the Compare page.</span></div><span className="illustrative-tag">CATALOG</span></div>
    <div className="model-card-grid">{models.map((m) => <article className="panel model-card" key={m.id}><div className="model-card-top"><div className="large-swatch" style={{ background: m.color }}>{m.name.slice(0, 1)}</div><span className={`model-type-badge ${m.id === "resnet" ? "baseline-badge" : ""}`}>{m.id === "resnet" ? "BASELINE" : "FOUNDATION"}</span></div><h2>{m.name}</h2><p className="model-provider">{m.provider}</p><p className="model-description">{m.description}</p><div className="model-tags"><span>{m.family}</span><span>{m.modality}</span></div><div className="model-facts"><div><small>Parameters</small><strong>{m.parameters}</strong></div><div><small>Evaluation</small><strong>{modelStatus(m.id)[0]}</strong></div><div><small>Status</small><strong>{modelStatus(m.id)[1]}</strong></div></div><button className="card-link" onClick={() => onAddModel(m.id)}>Add to a comparison <ArrowRight size={14} /></button></article>)}</div>
  </>;
}

function Datasets({ datasets }) {
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState(datasets);
  const [loadingRows, setLoadingRows] = useState(true);
  const [aoiRows, setAoiRows] = useState([]);
  const [notice, setNotice] = useState("");
  const [report, setReport] = useState(null);
  const [compatibilityReport, setCompatibilityReport] = useState(null);
  const [busy, setBusy] = useState(false);
  const [meta, setMeta] = useState({ id: "", name: "", provider: "", version: "1", license: "", data_format: "GeoJSON", sensor: "Sentinel-2", label_schema: "", local_path: "", sha256: "", spatial_resolution: "", geographic_coverage: "", supported_tasks: "" });
  const [aoiName, setAoiName] = useState("");
  const [geometry, setGeometry] = useState('{"type":"Polygon","coordinates":[[[75,30],[76,30],[76,31],[75,31],[75,30]]]}');
  const [sampleText, setSampleText] = useState('[{"sample_id":"tile-1","spatial_block_id":"block-1","longitude":75.2,"latitude":30.2},{"sample_id":"tile-2","spatial_block_id":"block-2","longitude":75.5,"latitude":30.5},{"sample_id":"tile-3","spatial_block_id":"block-3","longitude":75.8,"latitude":30.8}]');
  const [splitName, setSplitName] = useState("Spatial holdout");
  const [datasetForSplit, setDatasetForSplit] = useState("");
  const [aoiForSplit, setAoiForSplit] = useState("");
  const registerAgriFieldNet = async () => {
    setBusy(true); setNotice("");
    try {
      const created = await request("/datasets/import/agrifieldnet", { method: "POST", body: "{}" });
      setNotice(`Verified local import registered: ${created.name}. Dataset validation remains a separate step.`);
      await refresh();
    } catch (error) { setNotice(error.message); }
    finally { setBusy(false); }
  };
  const refresh = async (search = query) => {
    setLoadingRows(true);
    try {
      const [datasetData, aois] = await Promise.all([
        request(`/datasets?q=${encodeURIComponent(search)}`), request("/aois")
      ]);
      setRows(datasetData);
      setAoiRows(aois);
    } finally { setLoadingRows(false); }
  };
  useEffect(() => { refresh("").catch((error) => setNotice(error.message)); }, []);
  const createDataset = async (event) => {
    event.preventDefault(); setBusy(true); setNotice("");
    try {
      const metadata = { ...meta, supported_tasks: meta.supported_tasks.split(",").map((part) => part.trim()).filter(Boolean) };
      ["local_path", "sha256", "spatial_resolution", "geographic_coverage"].forEach((key) => { if (!metadata[key]) delete metadata[key]; });
      const created = await request("/datasets", { method: "POST", body: JSON.stringify({ id: meta.id, name: meta.name, provider: meta.provider, metadata }) });
      setNotice(`Dataset ${created.name} registered. Validate its file before using it.`);
      setMeta((current) => ({ ...current, id: "", name: "", provider: "" }));
      await refresh();
    } catch (error) { setNotice(typeof error.message === "string" ? error.message : JSON.stringify(error.message)); }
    finally { setBusy(false); }
  };
  const validateDataset = async (id) => {
    setBusy(true); setNotice("");
    try { setReport(await request(`/datasets/${encodeURIComponent(id)}/validate`, { method: "POST", body: "{}" })); }
    catch (error) { setNotice(error.message); }
    finally { setBusy(false); }
  };
  const checkCompatibility = async (id) => {
    setBusy(true); setNotice("");
    try { setCompatibilityReport(await request(`/datasets/${encodeURIComponent(id)}/compatibility?task=crop%20mapping`)); }
    catch (error) { setNotice(error.message); }
    finally { setBusy(false); }
  };
  const createAoi = async (event) => {
    event.preventDefault(); setBusy(true); setNotice("");
    try {
      const result = await request("/aois", { method: "POST", body: JSON.stringify({ name: aoiName, geometry: JSON.parse(geometry), metadata: { source: "researcher-provided GeoJSON" } }) });
      setNotice(`AOI saved (${result.area_km2} km², approximate).`); setAoiName(""); setAoiForSplit(result.id); await refresh();
    } catch (error) { setNotice(error.message); }
    finally { setBusy(false); }
  };
  const createSplit = async (event) => {
    event.preventDefault(); setBusy(true); setNotice("");
    try {
      const result = await request("/splits", { method: "POST", body: JSON.stringify({ name: splitName, dataset_id: datasetForSplit, aoi_id: aoiForSplit, samples: JSON.parse(sampleText), seed: 42 }) });
      setNotice(`Spatial split ${result.id} saved. ${result.validation.sample_count} samples; no spatial block crosses splits.`);
    } catch (error) { setNotice(error.message); }
    finally { setBusy(false); }
  };
  return <>
    <PageHeading eyebrow="DATA CATALOG" title="Datasets & imagery" subtitle="Register authorized metadata, inspect local files, and prepare spatial study inputs." />
    {loadingRows && <div className="loading-state" aria-live="polite">Loading datasets and areas of interest…</div>}
    <div className="dataset-summary"><div className="dataset-summary-icon"><Database size={20} /></div><div><strong>Local dataset registry</strong><span>Files stay where they are under AGRIFM_ASSET_ROOT. Registration checks the complete import manifest and file sizes; inspect compatibility separately.</span></div><button disabled={busy} onClick={registerAgriFieldNet}>Register local AgriFieldNet import</button></div>
    {notice && <div className="notice-banner" role="status"><span>{notice}</span><button onClick={() => setNotice("")} aria-label="Dismiss">×</button></div>}
    {!loadingRows && !notice && !rows.length && <div className="result-empty"><strong>No datasets match this search.</strong><span>Change the search or register dataset metadata to continue.</span></div>}
    <section className="panel dataset-panel"><div className="panel-heading"><div><h2>Catalog entries</h2><p>Search and inspect registered metadata.</p></div><span className="count-badge">{rows.length} sources</span></div><label className="catalog-search">Search datasets<input value={query} onChange={(event) => { const value = event.target.value; setQuery(value); refresh(value).catch((error) => setNotice(error.message)); }} placeholder="Name, sensor, license, coverage…" /></label><div className="table-wrap"><table><thead><tr><th>DATASET</th><th>PROVIDER</th><th>SPATIAL SCALE</th><th>COVERAGE</th><th>DATA TYPE</th><th>STATUS</th><th>VALIDATION</th><th>COMPATIBILITY</th></tr></thead><tbody>{rows.map((d) => <tr key={d.id}><td><span className="dataset-name"><span className="dataset-mini-icon"><Satellite size={14} /></span><strong>{d.name}</strong></span></td><td>{d.provider}</td><td>{d.resolution}</td><td>{d.coverage}</td><td>{d.type}</td><td><span className="data-status"><i />{d.status}</span></td><td><button disabled={busy} onClick={() => validateDataset(d.id)}>Inspect / validate</button></td><td><button disabled={busy} onClick={() => checkCompatibility(d.id)}>Check task compatibility</button></td></tr>)}</tbody></table></div></section>
    {report && <section className="panel dataset-report"><h2>Validation report: {report.dataset_id}</h2><p>Status: <strong>{report.status}</strong> · file checksum: {report.file_verified ? "verified" : "not verified"}</p><pre>{JSON.stringify(report, null, 2)}</pre></section>}
    {compatibilityReport && <section className="panel dataset-report"><h2>Compatibility report: {compatibilityReport.dataset_id}</h2><p>Status: <strong>{compatibilityReport.status}</strong> · declared metadata checks only</p><pre>{JSON.stringify(compatibilityReport, null, 2)}</pre></section>}
    <div className="dataset-tools-grid">
      <section className="panel dataset-tool"><h2>Register dataset metadata</h2><p>Import a local manifest reference. The API does not upload or copy data.</p><form onSubmit={createDataset}>
        {[["id","Identifier"],["name","Name"],["provider","Source / provider"],["version","Version"],["license","License"],["data_format","Format (GeoJSON, CSV, GeoTIFF, ZIP)"],["sensor","Sensor"],["label_schema","Label schema"],["local_path","Path under AGRIFM_ASSET_ROOT"],["sha256","Expected SHA-256"],["spatial_resolution","Spatial resolution"],["geographic_coverage","Geographic coverage"],["supported_tasks","Supported tasks (comma separated)"]].map(([key,label]) => <label className="dataset-form-field" key={key}>{label}<input value={meta[key]} onChange={(event) => setMeta({ ...meta, [key]: event.target.value })} required={! ["local_path","sha256","spatial_resolution","geographic_coverage","supported_tasks"].includes(key)} /></label>)}
        <button disabled={busy} type="submit">Register metadata</button></form></section>
      <section className="panel dataset-tool"><h2>Area of interest</h2><p>Validate and save a WGS84 GeoJSON polygon. Area is an approximate summary.</p><form onSubmit={createAoi}><label className="dataset-form-field">AOI name<input required value={aoiName} onChange={(event) => setAoiName(event.target.value)} /></label><label className="dataset-form-field">GeoJSON geometry<textarea rows={7} value={geometry} onChange={(event) => setGeometry(event.target.value)} /></label><button disabled={busy} type="submit">Validate and save AOI</button></form><ul>{aoiRows.map((aoi) => <li key={aoi.id}>{aoi.name} · {aoi.area_km2} km² · {aoi.metadata.crs}</li>)}</ul></section>
      <section className="panel dataset-tool"><h2>Spatial block split</h2><p>Samples sharing a block are kept together. Every sample needs coordinates inside the AOI; leakage is checked before saving.</p><form onSubmit={createSplit}><label className="dataset-form-field">Split name<input value={splitName} onChange={(event) => setSplitName(event.target.value)} /></label><label className="dataset-form-field">Dataset<select required value={datasetForSplit} onChange={(event) => setDatasetForSplit(event.target.value)}><option value="">Choose dataset</option>{rows.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label><label className="dataset-form-field">AOI<select required value={aoiForSplit} onChange={(event) => setAoiForSplit(event.target.value)}><option value="">Choose AOI</option>{aoiRows.map((aoi) => <option key={aoi.id} value={aoi.id}>{aoi.name}</option>)}</select></label><label className="dataset-form-field">Samples with unique IDs, spatial_block_id, longitude and latitude<textarea rows={8} value={sampleText} onChange={(event) => setSampleText(event.target.value)} /></label><button disabled={busy} type="submit">Assign and validate split</button></form></section>
    </div>
    <div className="info-columns"><div className="panel info-card"><div className="info-icon blue"><Satellite size={17} /></div><h3>Optical imagery</h3><p>Sentinel-2 Level-2A provides multispectral surface reflectance at 10 m for visible, near-infrared, and selected shortwave-infrared bands.</p><span>Source: Copernicus Data Space Ecosystem</span></div><div className="panel info-card"><div className="info-icon purple"><Layers3 size={17} /></div><h3>Radar complement</h3><p>Sentinel-1 SAR can support observations through cloud cover and contribute a complementary signal to optical imagery.</p><span>Source: Copernicus Data Space Ecosystem</span></div><div className="panel info-card"><div className="info-icon amber"><ShieldCheck size={17} /></div><h3>Ground truth matters</h3><p>Model evaluation requires documented, spatially aligned labels and a held-out split that prevents geographic leakage.</p><span>Project recommendation</span></div></div>
  </>;
}

function Methodology({ methodology }) {
  const metrics = methodology?.metrics || [];
  const protocol = methodology?.protocol || [];
  return <>
    <PageHeading eyebrow="STUDY DESIGN" title="Methodology & evaluation" subtitle="A region-controlled framework for a fair, transparent comparison of geospatial models." />
    <div className="method-hero"><div className="method-hero-icon"><ShieldCheck size={24} /></div><div><span className="eyebrow">COMPARATIVE STUDY</span><h2>Control the context. Compare the models.</h2><p>Each run holds the selected crop, season, region, and imagery source constant across candidate models. The web interface does not run inference; the measured AgriFieldNet 13-class benchmark was produced offline by the documented pipeline and is read from its report files.</p></div></div>
    <div className="method-grid">
      <section className="panel method-panel"><div className="panel-heading"><div><h2>Evaluation protocol</h2><p>Recommended sequence for a valid comparison</p></div><span className="soft-icon"><FlaskConical size={17} /></span></div><div className="protocol-list">{protocol.map((step, i) => <div className="protocol-step" key={step}><span>{String(i + 1).padStart(2, "0")}</span><p>{step}</p></div>)}</div></section>
      <section className="panel method-panel"><div className="panel-heading"><div><h2>Metrics reported</h2><p>Common segmentation and runtime measures</p></div><span className="soft-icon"><Target size={17} /></span></div><div className="metric-def-list">{metrics.map((metric) => <div key={metric.name} className="metric-def"><div><strong>{metric.name}</strong><span>{metric.unit}</span></div><p>{metric.description}</p></div>)}</div></section>
    </div>
    <OwnerDecisions decisions={methodology?.owner_decisions} command={methodology?.future_command} />
    <section className="panel research-notes"><div className="panel-heading"><div><h2>Research integrity notes</h2><p>Important boundaries of this prototype</p></div><span className="soft-icon"><BookOpen size={17} /></span></div><div className="notes-grid"><div><ShieldCheck size={16} /><p><strong>Measured on real ground truth.</strong> Scores come from AgriFieldNet field labels: the 13-class benchmark and the crop-schema evaluation (Wheat, Rice, Sugarcane, Maize, other). Region-specific labels for the five study regions are the next step.</p></div><div><Database size={16} /><p><strong>Interface is not the pipeline.</strong> Saving a comparison in the interface does not download imagery or run inference; benchmark runs are command-line jobs that write auditable reports.</p></div><div><MapPin size={16} /><p><strong>Geographic splits are essential.</strong> Document sampling, label provenance, dates, and spatial train/test separation before interpreting metrics.</p></div></div></section>
    <section className="project-credits"><div className="credits-emblem"><Sprout size={22} /></div><div><span className="eyebrow">ABOUT THIS PROTOTYPE</span><h2>Foundation Model for Precision Agriculture: A Comparative Study</h2><p>B.Tech Major Project · IILM University, Greater Noida · School of Computer Science &amp; Engineering · Session 2026–27</p><div className="credit-people"><span><small>STATUS</small>Research workflow prototype · AgriFieldNet benchmark pipeline connected via reports</span><span><small>SIX-CLASS RESULTS</small>{NOT_EVALUATED}</span></div></div></section>
  </>;
}

export default App;
