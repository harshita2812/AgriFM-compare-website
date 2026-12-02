import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";

test("all primary sections, help, About disclaimer, and no-upload/no-PII boundary", async ({ page }) => {
  await page.goto("/");
  // The Overview shows only measured/real data, so the six-class "not evaluated" banner is not shown there.
  await expect(page.locator(".demo-banner")).toHaveCount(0);
  await expect(page.locator(".af-scope")).toContainText("AgriFieldNet 13-class baseline, not the six-class study");
  await expect(page.getByRole("heading", { name: "Evaluation readiness" })).toBeVisible();
  await expect(page.locator(".baseline-status-panel")).toContainText("smoke test");
  await expect(page.locator(".baseline-status-panel")).toContainText("cross-validated baseline");
  await expect(page.locator(".baseline-status-panel")).toContainText("Blocked");
  await expect(page.locator(".readiness-table tbody tr")).toHaveCount(4);

  const nav = page.locator(".nav-item");
  await nav.nth(3).click();
  await expect(page.getByRole("status")).toContainText("NO GROUND-TRUTH EVALUATION YET");
  await expect(page.getByRole("heading", { name: "Models in the study" })).toBeVisible();
  await expect(page.getByText("Not evaluated", { exact: true }).first()).toBeVisible();
  await expect(page.locator(".library-intro + .caveat")).toContainText("synthetic data, not validated");
  await expect(page.locator(".library-intro + .caveat")).toContainText("Excluded from model comparisons");

  await nav.nth(4).click();
  await expect(page.getByRole("status")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Datasets & imagery" })).toBeVisible();
  // Researcher datasets can be present in addition to the six seeded references.
  expect(await page.locator(".dataset-panel tbody tr").count()).toBeGreaterThanOrEqual(6);
  await expect(page.locator(".dataset-panel")).toContainText("Metadata only");
  await expect(page.locator(".dataset-panel")).toContainText("SICKLE (reference)");
  await expect(page.locator(".dataset-panel")).toContainText("Reference");
  await expect(page.locator(".dataset-panel")).toContainText("priors, not observations");
  await expect(page.locator(".dataset-panel")).not.toContainText("Ready");

  await nav.nth(5).click();
  await expect(page.getByRole("status")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Methodology & evaluation" })).toBeVisible();
  await expect(page.getByText("Seeded performance scores exist")).toHaveCount(0);
  await expect(page.getByText("used here as the primary ranking metric")).toHaveCount(0);
  await expect(page.getByText("ABOUT THIS PROTOTYPE")).toBeVisible();
  await expect(page.locator("footer")).toContainText("no validated performance results");
  await expect(page.locator(".credit-people")).not.toContainText("TEAM");
  await expect(page.locator(".credit-people")).not.toContainText("PROJECT GUIDE");
  await expect(page.locator('input[type="file"]')).toHaveCount(0);

  await page.getByRole("button", { name: "Methodology" }).click();
  await expect(page.getByRole("status")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Methodology & evaluation" })).toBeVisible();
  await nav.nth(1).click();
  await expect(page.getByRole("status")).toContainText("NO GROUND-TRUTH EVALUATION YET");
  await expect(page.getByRole("heading", { name: "Compare foundation models" })).toBeVisible();
  await page.locator(".nav-item").nth(3).click();
  await expect(page.getByRole("status")).toContainText("NO GROUND-TRUTH EVALUATION YET");
  await page.getByRole("button", { name: "Compare models", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Compare foundation models" })).toBeVisible();
  await nav.nth(0).click();
  await expect(page.locator(".demo-banner")).toHaveCount(0);
  await expect(page.locator('[data-widget="kpi-accuracy"]')).toBeVisible();
});

test("farmer guide loads planning guidance and Hindi copy", async ({ page }) => {
  await page.route("**/api/farmer/advisory", (route) => route.fulfill({
    json: {
      region_id: "punjab",
      region_name: "Punjab",
      crop: "Wheat",
      language: "hi",
      source: "Open-Meteo",
      asset_id: "fixture-weather",
      fetched_at: "2026-11-19T00:00:00+00:00",
      forecast_days: 7,
      summary: { hottest_day_c: 30, total_rainfall_mm: 12 },
      advisories: ["यह एक परीक्षण पूर्वानुमान सलाह है।", "सुबह सिंचाई की योजना बनाएं।", "स्थानीय कृषि अधिकारी से सलाह लें।"],
      disclaimer: "यह सार्वजनिक मौसम पूर्वानुमान पर आधारित योजना सहायता है, प्रमाणित कृषि सलाह नहीं।",
      daily: [
        { date: "2026-11-19", temperature_max_c: 30, temperature_min_c: 18, precipitation_mm: 2, condition: "Light rain" },
      ],
    },
  }));
  await page.goto("/");
  await page.locator(".nav-item").nth(2).click();
  await expect(page.getByRole("heading", { name: "Weather-based crop planning" })).toBeVisible();
  await expect(page.locator(".content > .caveat")).toContainText("not a model evaluation");
  await page.getByLabel("Language").selectOption("hi");
  await expect(page.getByRole("heading", { name: "मौसम आधारित फसल योजना" })).toBeVisible();
  await page.getByRole("button", { name: "7-दिन की सलाह देखें" }).click();
  await expect(page.locator(".farmer-advice")).toContainText("यह एक परीक्षण पूर्वानुमान सलाह है");
  await expect(page.locator(".farmer-advice")).toContainText("प्रमाणित कृषि सलाह नहीं");
});

test("crop recommendation validates ranges and discloses CV baselines and low confidence", async ({ page }) => {
  await page.route("**/api/crop/recommend", (route) => route.fulfill({ json: {
    available: true, recommended_crop: "rice", confidence: 0.59, low_confidence: true,
    top_3: [{ crop: "rice", probability: 0.59 }, { crop: "maize", probability: 0.23 }, { crop: "wheat", probability: 0.18 }],
    model: { type: "RandomForestClassifier", source_license_status: "declared_unverified", dataset_source: "https://www.kaggle.com/datasets/atharvaingle/crop-recommendation-dataset", cross_validation: { mean: 0.9955, std: 0.0028, baselines: { majority_class: { mean: 0.0455, std: 0 }, stratified_random: { mean: 0.0523, std: 0 } } } },
  } }));
  await page.goto("/");
  await page.locator(".nav-item").filter({ hasText: "Farmer guide" }).click();
  const nitrogen = page.getByLabel("Nitrogen (source unit unspecified) (0–140)");
  await nitrogen.fill("141");
  await page.getByRole("button", { name: "Recommend crop" }).click();
  await expect(page.locator("#nitrogen-error")).toContainText("between 0 and 140");
  await expect(page.locator(".farmer-controls .caveat").first()).toContainText("not an agronomic recommendation");
  await nitrogen.fill("90");
  await page.getByRole("button", { name: "Recommend crop" }).click();
  const cropResult = page.locator(".farmer-controls .caveat").nth(1);
  await expect(cropResult).toContainText("Low confidence, treat as a hint only");
  await expect(cropResult).toContainText("Benchmark score on a public dataset (CV mean +/- std). Not field accuracy");
  await expect(cropResult).toContainText("Majority baseline");
  await expect(cropResult).toContainText("near-separable classes");
});

test("overview entry points reach the comparison workspace", async ({ page }) => {
  await page.goto("/");
  for (const name of ["Reports", "View all"]) {
    await page.getByRole("button", { name, exact: true }).click();
    await expect(page.getByRole("heading", { name: "Compare foundation models" })).toBeVisible();
    await page.locator(".nav-item").nth(0).click();
  }
});

test("model library add actions select the model in the comparison workspace", async ({ page }) => {
  await page.goto("/");
  const nav = page.locator(".nav-item");
  await nav.nth(1).click();
  await expect(page.locator(".model-choice")).toHaveCount(4);
  for (const choice of await page.locator(".model-choice").all()) {
    if (await choice.getAttribute("aria-pressed") === "true") await choice.click();
  }
  await expect(page.locator('.model-choice[aria-pressed="true"]')).toHaveCount(0);

  await nav.nth(3).click();
  await expect(page.locator(".model-card")).toHaveCount(4);
  for (let index = 0; index < 4; index += 1) {
    await page.locator(".model-card").nth(index).getByRole("button", { name: "Add to a comparison" }).click();
    await expect(page.locator(".model-choice").nth(index)).toHaveAttribute("aria-pressed", "true");
    if (index < 3) await nav.nth(3).click();
  }
});

test("comparison controls save context only, show the blocked six-class card, and export a truthful CSV", async ({ page }) => {
  await page.goto("/");
  await page.locator(".nav-item").nth(1).click();
  await expect(page.locator(".model-choice")).toHaveCount(4);
  await page.getByLabel("Study region").selectOption("maharashtra");
  await page.getByLabel("Target crop").selectOption("Rice");
  await page.getByLabel("Growing season").selectOption("Kharif 2025");
  await page.getByLabel("Imagery / dataset").selectOption("s1s2");

  for (let index = 1; index < 4; index += 1) await page.locator(".model-choice").nth(index).click();
  await expect(page.getByRole("button", { name: "Save comparison setup" })).toBeDisabled();
  await page.getByRole("button", { name: "Select all" }).click();
  await expect(page.locator('.model-choice[aria-pressed="true"]')).toHaveCount(4);
  await page.getByRole("button", { name: "Save comparison setup" }).click();

  await expect(page.getByText("Comparison setup saved — no model inference was run.")).toBeVisible();
  await expect(page.locator(".result-table tbody tr")).toHaveCount(4);
  await expect(page.locator(".result-panel h2")).toContainText("Six-class study (Rice, Maharashtra): blocked");
  await expect(page.locator(".result-table")).not.toContainText("Not yet evaluated");
  const comparison = await (await page.request.get("http://127.0.0.1:8000/api/evaluations/comparison")).json();
  for (const blocked of comparison.rows.filter((row) => row.status === "BLOCKED")) {
    // SatMAE and CROMA show their exact recorded block reason in the six-class card.
    const name = blocked.model === "satmae" ? "SatMAE" : "CROMA";
    await expect(page.locator(".result-table tr").filter({ hasText: name })).toContainText(blocked.blocked_reason);
  }
  await expect(page.locator(".result-table tr").filter({ hasText: "Prithvi" })).toContainText("separate AgriFieldNet 13-class probe");
  await expect(page.locator(".result-footnote").first()).toContainText("Measured results are in the AgriFieldNet 13-class comparison");
  await expect(page.getByRole("status")).toContainText("NO GROUND-TRUTH EVALUATION YET");
  await expect(page.locator(".winner-banner")).toHaveCount(0);
  await expect(page.locator(".mini-bar-chart")).toHaveCount(0);
  await expect(page.locator(".unmeasured-chart")).toContainText("Measured results exist only for the separate AgriFieldNet 13-class frozen-probe comparison");
  await expect(page.locator(".context-panel")).toContainText("Maharashtra");
  await expect(page.locator(".context-panel")).toContainText("Evaluation blocked");
  await expect(page.locator(".context-panel")).toContainText("task-compatible five-crop ground-truth labels");
  await expect(page.locator(".provenance-panel")).toContainText("No provenance was recorded because inference was not run");

  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Download results as CSV" }).click(),
  ]);
  expect(download.suggestedFilename()).toMatch(/^agrifm-.+\.csv$/);
  const contents = await readFile(await download.path(), "utf8");
  expect(contents).toContain('"Blocked — six-class study not evaluated"');
  expect(contents).toContain('"is_demo"');
  expect(contents).toContain('"true"');
  expect(contents).toContain('"evaluation_status"');
  expect(contents).toContain('"provenance_status"');

  await page.locator(".saved-select select").selectOption({ index: 1 });
  await expect(page.getByLabel("Study region")).toHaveValue("maharashtra");
  await expect(page.getByLabel("Target crop")).toHaveValue("Rice");
  await page.locator(".saved-select select").selectOption({ index: await page.locator(".saved-select option").count() - 1 });
  await expect(page.getByLabel("Study region")).toHaveValue("punjab");
  await expect(page.getByLabel("Target crop")).toHaveValue("Wheat");
  await page.getByRole("button", { name: "Dismiss" }).click();
  await expect(page.getByText("Comparison complete — the run is saved to history.")).toHaveCount(0);

  const provenanceResponse = await page.request.post("http://127.0.0.1:8000/api/runs", {
    data: {
      region_id: "punjab",
      crop: "Wheat",
      dataset_id: "sentinel2",
      model_ids: ["prithvi", "satmae"],
      provenance: {
        dataset_release: "fixture-release",
        model_revisions: { prithvi: "fixture-revision" },
      },
    },
  });
  expect(provenanceResponse.ok()).toBeTruthy();
  const provenanceRun = await provenanceResponse.json();
  await page.reload();
  await page.locator(".nav-item").nth(1).click();
  await page.locator(".saved-select select").selectOption(provenanceRun.id);
  await expect(page.locator(".provenance-panel")).toContainText("Declared values are unverified");
  await expect(page.locator(".provenance-panel")).toContainText("fixture-release");
  await expect(page.locator(".provenance-panel")).toContainText("prithvi: fixture-revision");

  const [provenanceDownload] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Download results as CSV" }).click(),
  ]);
  const provenanceCsv = await readFile(await provenanceDownload.path(), "utf8");
  expect(provenanceCsv).toContain('"fixture-release"');
});

test("dataset metadata, AOIs, and leakage-safe splits use the live APIs", async ({ page }) => {
  await page.goto("/");
  await page.locator(".nav-item").nth(4).click();
  const suffix = Date.now().toString();
  const datasetId = `ui-local-${suffix}`;
  await page.getByLabel("Identifier").fill(datasetId);
  await page.getByLabel("Name", { exact: true }).fill("UI local dataset metadata");
  await page.getByLabel("Source / provider").fill("Researcher provided");
  await page.getByLabel("License").fill("CC BY 4.0");
  await page.getByLabel("Label schema").fill("researcher-defined-v1");
  await page.getByRole("button", { name: "Register metadata" }).click();
  await expect(page.locator(".notice-banner")).toContainText("registered");
  await expect(page.locator(".dataset-panel")).toContainText("UI local dataset metadata");

  await page.getByLabel("AOI name").fill(`UI AOI ${suffix}`);
  await page.getByLabel("GeoJSON geometry").fill('{"type":"Polygon","coordinates":[[[75,30],[76,30],[76,31],[75,31],[75,30]]]}');
  await page.getByRole("button", { name: "Validate and save AOI" }).click();
  await expect(page.locator(".notice-banner")).toContainText("AOI saved");
  const splitForm = page.locator(".dataset-tool").nth(2);
  await splitForm.locator("select").nth(0).selectOption(datasetId);
  await splitForm.locator("select").nth(1).selectOption({ label: `UI AOI ${suffix}` });
  await page.getByLabel(/Samples with unique IDs/).fill('[{"sample_id":"ui-1","spatial_block_id":"ui-a","longitude":75.2,"latitude":30.2},{"sample_id":"ui-2","spatial_block_id":"ui-b","longitude":75.5,"latitude":30.5},{"sample_id":"ui-3","spatial_block_id":"ui-c","longitude":75.8,"latitude":30.8}]');
  await page.getByRole("button", { name: "Assign and validate split" }).click();
  await expect(page.locator(".notice-banner")).toContainText("no spatial block crosses splits");
});

test("evaluation job readiness, cancellation, and history are connected", async ({ page }) => {
  await page.goto("/");
  await page.locator(".nav-item").nth(1).click();
  await page.getByRole("button", { name: "Save comparison setup" }).click();
  await page.getByRole("button", { name: "Check readiness & create evaluation job" }).click();
  await expect(page.locator(".job-summary")).toContainText("Latest job: BLOCKED");
  await expect(page.locator(".job-summary")).toContainText("ground-truth labels");
  await page.locator(".nav-item").filter({ hasText: "Evaluation history" }).click();
  await expect(page.getByRole("heading", { name: "Evaluation history" })).toBeVisible();
  await expect(page.locator(".job-history-list")).toContainText("BLOCKED");
  const latest = page.locator(".job-history-item").first();
  await latest.getByRole("button", { name: "Cancel" }).click();
  await expect(latest.locator(".job-status")).toContainText("CANCELLED");
  await page.locator(".nav-item").nth(1).click();
  const summary = page.locator(".job-summary");
  await expect(summary).toContainText("Latest job: CANCELLED");
  await expect(summary).toContainText("Cancelled before inference by design; no model was loaded and no metrics were calculated.");
  const blockerSummary = await summary.locator("details summary").textContent();
  const count = Number(blockerSummary.match(/\d+/)[0]);
  await summary.locator("details summary").click();
  await expect(summary.locator("details li")).toHaveCount(count);
});

test("header readiness ring explains what the percentage measures", async ({ page }) => {
  const overview = await (await page.request.get("http://127.0.0.1:8000/api/dashboard/overview")).json();
  await page.goto("/");
  const ring = page.locator('[data-widget="header-ring"]');
  await ring.hover();
  const tip = ring.locator(".af-ring-tip");
  await expect(tip).toBeVisible();
  await expect(tip).toContainText(`${overview.readiness.present.toLocaleString("en-US")} of ${overview.readiness.total.toLocaleString("en-US")} planned prerequisite checks`);
  await expect(tip).toContainText("not a model score");
});

test("empty results state can save a context-only setup", async ({ page }) => {
  await page.route("**/api/runs", (route) => route.request().method() === "GET"
    ? route.fulfill({ json: [] })
    : route.continue());
  await page.goto("/");
  await page.locator(".nav-item").nth(1).click();
  await expect(page.getByText("Results will appear here")).toBeVisible();
  await page.getByRole("button", { name: "Save current setup" }).click();
  await expect(page.getByText("Comparison setup saved — no model inference was run.")).toBeVisible();
  await expect(page.locator(".result-table tbody tr")).toHaveCount(4);
});

test("comparison API errors are visible and do not leave the run button stuck", async ({ page }) => {
  await page.route("**/api/runs", (route) => route.request().method() === "POST"
    ? route.fulfill({ status: 503, json: { detail: "Comparison service unavailable" } })
    : route.continue());
  await page.goto("/");
  await page.locator(".nav-item").nth(1).click();
  await page.getByRole("button", { name: "Save comparison setup" }).click();
  await expect(page.locator(".notice-banner")).toContainText("Comparison service unavailable");
  await expect(page.getByRole("button", { name: "Save comparison setup" })).toBeEnabled();
  await page.getByRole("button", { name: "Dismiss" }).click();
  await expect(page.locator(".notice-banner")).toHaveCount(0);
});

test("overview history controls open the selected run and comparison view-all action", async ({ page }) => {
  await page.goto("/");
  const firstRun = page.locator(".run-link").first();
  await expect(firstRun).toBeVisible();
  await firstRun.click();
  await expect(page.getByRole("heading", { name: "Compare foundation models" })).toBeVisible();
  await page.locator(".nav-item").nth(0).click();
  await page.getByRole("button", { name: "View run" }).first().click();
  await expect(page.getByRole("heading", { name: "Compare foundation models" })).toBeVisible();
  await page.locator(".nav-item").nth(0).click();
  await page.getByRole("button", { name: "View all" }).click();
  await expect(page.getByRole("heading", { name: "Compare foundation models" })).toBeVisible();
});

test("responsive navigation fits target widths, has visible focus, scrolls vertically, and closes with Escape", async ({ page }) => {
  for (const width of [390, 768, 1280]) {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/");
    const sidebar = page.locator(".sidebar");
    if (width <= 1024) {
      await expect.poll(() => sidebar.evaluate((el) => el.getBoundingClientRect().right)).toBeLessThanOrEqual(0);
      await page.getByRole("button", { name: "Open navigation" }).click();
      await expect(sidebar).toHaveClass(/sidebar-open/);
    }
    for (const item of ["Overview", "Compare models", "Farmer guide", "Model library", "Datasets", "Methodology", "Evaluation history", "Project team"]) await expect(sidebar).toContainText(item);
    expect(await sidebar.evaluate((el) => el.scrollWidth)).toBeLessThanOrEqual(await sidebar.evaluate((el) => el.clientWidth));
    const workspaceTitle = page.locator(".af-brand strong");
    expect(await workspaceTitle.evaluate((el) => el.scrollWidth)).toBeLessThanOrEqual(await workspaceTitle.evaluate((el) => el.clientWidth));
    expect(await page.locator("body").evaluate((el) => el.scrollWidth)).toBeLessThanOrEqual(await page.locator("body").evaluate((el) => el.clientWidth));
    // Check contrast on the fully loaded dashboard, not on the loading state.
    await expect(page.getByTestId("kpi-accuracy")).toBeVisible({ timeout: 20000 });
    const contrastFailures = await page.evaluate(() => {
      const parse = (value) => value.match(/[\d.]+/g).map(Number);
      const luminance = (rgb) => rgb.map((v) => { const c = v / 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; }).reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
      const ratio = (a, b) => { const x = luminance(a), y = luminance(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
      const selectors = [".nav-item", ".af-tabs button", ".af-brand strong", ".af-user-name", ".af-scope", ".af-card h2", ".af-kpi-value", ".af-kpi-delta", ".af-pill", ".af-legend", ".af-donut-legend li", ".af-bar-label", ".af-bar-value", ".af-caption", ".af-table th", ".af-table td", ".af-status", ".demo-banner", ".page-heading h1", ".page-heading p", ".panel-heading h2", ".panel-heading p"];
      const background = (el) => {
        const chain = []; for (let node = el; node; node = node.parentElement) chain.unshift(node);
        let result = parse(getComputedStyle(document.documentElement).backgroundColor).slice(0, 3);
        for (const node of chain) {
          const color = parse(getComputedStyle(node).backgroundColor);
          if (color.length < 3) continue;
          const alpha = color[3] ?? 1;
          result = result.map((channel, index) => color[index] * alpha + channel * (1 - alpha));
        }
        return result;
      };
      return selectors.flatMap((selector) => [...document.querySelectorAll(selector)].filter((el) => el.getClientRects().length).flatMap((el) => {
        const style = getComputedStyle(el);
        const value = ratio(parse(style.color).slice(0, 3), background(el));
        return value < 4.5 ? [`${selector}: ${value.toFixed(2)}:1`] : [];
      }));
    });
    expect(contrastFailures).toEqual([]);
    await page.keyboard.press("Tab");
    expect(await page.evaluate(() => { const css = getComputedStyle(document.activeElement); return css.outlineStyle !== "none" && parseFloat(css.outlineWidth) >= 2; })).toBeTruthy();
    if (width <= 1024) {
      await page.keyboard.press("Escape");
      await expect(sidebar).not.toHaveClass(/sidebar-open/);
    }
  }
});

test("retry recovers after a transient dashboard API failure", async ({ page }) => {
  await page.route("**/api/dashboard", (route) => route.abort());
  await page.goto("/");
  await expect(page.locator(".top-status")).toContainText("API unavailable");
  await page.unroute("**/api/dashboard");
  await page.getByRole("button", { name: "Retry" }).first().click();
  await expect(page.locator(".error-banner")).toHaveCount(0);
  await expect(page.locator(".top-status")).toContainText("API connected");
});

test("Datasets page registers only the complete local AgriFieldNet import", async ({ page }) => {
  test.setTimeout(300000);
  await page.goto("/");
  await page.locator(".nav-item").filter({ hasText: "Datasets" }).click();
  await page.getByRole("button", { name: "Register local AgriFieldNet import" }).click();
  // Registration checks every file in the 17,644-object import manifest on disk, which can take minutes.
  await expect(page.locator(".notice-banner")).toContainText("Verified local import registered", { timeout: 240000 });
  await expect(page.locator(".dataset-panel tbody")).toContainText("AgriFieldNet Competition v1.0");
});

test("measured AgriFieldNet comparison shows report values, CIs, scope banner and blocked models", async ({ page }) => {
  const comparison = await (await page.request.get("http://127.0.0.1:8000/api/evaluations/comparison")).json();
  test.skip(comparison.status !== "AVAILABLE", `No frozen-probe report under AGRIFM_ASSET_ROOT (status ${comparison.status}).`);
  await page.goto("/");
  await page.locator(".nav-item").nth(1).click();
  const panel = page.locator(".measured-comparison");
  await expect(panel.locator(".scope-banner")).toContainText("NOT the six-class, five-region study");
  await expect(panel.locator(".benchmark-table tbody tr")).toHaveCount(comparison.rows.length);
  for (const row of comparison.rows) {
    const tableRow = panel.locator(".benchmark-table tbody tr").filter({ hasText: row.model_name });
    if (row.status === "BLOCKED") {
      await expect(tableRow).toContainText("Blocked");
      await expect(tableRow).toContainText("Not run");
    } else {
      // Every displayed number must equal the value in the report-backed API response.
      await expect(tableRow).toContainText(row.metrics.macro_f1_present.mean.toFixed(3));
      await expect(tableRow).toContainText(row.metrics.overall_accuracy.ci_lower.toFixed(3));
      await expect(tableRow).toContainText(row.provenance_status);
    }
  }
  await expect(panel.locator("svg.ci-chart .ci-whisker")).toHaveCount(comparison.rows.filter((row) => row.status !== "BLOCKED").length);
  await panel.getByLabel("Chart metric").selectOption("mIoU");
  await expect(panel.locator("svg.ci-chart")).toHaveAttribute("aria-label", /mIoU/);
});

const API_ORIGIN = "http://127.0.0.1:8000";
const WIDGETS = ["header-search", "header-ring", "icon-rail", "kpi-accuracy", "kpi-macro_f1", "kpi-fields", "kpi-miou",
  "weather-trend", "crop-share", "top-runs", "activity-feed", "geo-reach"];
const fmtValue = (value, display) => display === "percent" ? `${(value * 100).toFixed(1)}%`
  : display === "integer" ? value.toLocaleString("en-US") : value.toFixed(3);

test("dashboard renders all 12 widgets", async ({ page }) => {
  await page.goto("/");
  for (const widget of WIDGETS) await expect(page.locator(`[data-widget="${widget}"]`), widget).toBeVisible();
  await expect(page.locator("[data-widget]")).toHaveCount(WIDGETS.length);
});

test("dashboard values equal the overview API response", async ({ page }) => {
  const overview = await (await page.request.get(`${API_ORIGIN}/api/dashboard/overview`)).json();
  await page.goto("/");
  expect(overview.kpis).toHaveLength(4);
  for (const kpi of overview.kpis) {
    await expect(page.getByTestId(`kpi-${kpi.id}`)).toHaveText(fmtValue(kpi.value, kpi.display));
  }
  await expect(page.locator('[data-widget="header-ring"]')).toContainText(`${overview.readiness.percent}%`);
  const legend = page.locator(".af-donut-legend li");
  await expect(legend).toHaveCount(overview.crop_share.segments.length);
  for (const [index, segment] of overview.crop_share.segments.entries()) {
    await expect(legend.nth(index)).toContainText(`${segment.label} ${segment.percent}%`);
  }
  await expect(page.getByTestId("top-run-value")).toHaveText(overview.top_runs.items.map((item) => item.value.toFixed(3)));
  const rows = page.locator(".af-table tbody tr");
  await expect(rows).toHaveCount(overview.activity.length);
  for (const [index, row] of overview.activity.entries()) {
    await expect(rows.nth(index).locator("td").nth(0)).toHaveText(row.item);
    await expect(rows.nth(index).locator(".af-status")).toHaveText(row.status);
  }
  await expect(page.locator(".af-city")).toHaveCount(overview.regions.length);
});

test("weather trend tooltip follows the hover position and shows a real dated reading", async ({ page }) => {
  await page.goto("/");
  const tooltip = page.getByTestId("trend-tooltip");
  await expect(tooltip).toBeVisible({ timeout: 30000 });
  const trend = await (await page.request.get(`${API_ORIGIN}/api/dashboard/weather-trend?region_id=punjab&metric=temperature`)).json();
  expect(trend.status).toBe("AVAILABLE");
  const chart = page.locator('[data-widget="weather-trend"] svg');
  const box = await chart.boundingBox();
  // Day 1 sits at the left edge of the plot area (x = 46 of a 760-unit viewBox).
  await page.mouse.move(box.x + box.width * (48 / 760), box.y + box.height / 2);
  const first = trend.current[0];
  const label = new Date(first.date).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
  await expect(tooltip).toContainText(`${label}: ${first.value.toFixed(1)} ${trend.unit}`);
  await page.getByRole("button", { name: "Rain", exact: true }).click();
  await expect(tooltip).toContainText("mm");
});

test("dashboard has no console errors and saves the 1376x768 parity screenshot", async ({ page }) => {
  const errors = [];
  page.on("console", (message) => { if (message.type() === "error") errors.push(message.text()); });
  page.on("pageerror", (error) => errors.push(error.message));
  await page.setViewportSize({ width: 1376, height: 768 });
  await page.goto("/");
  await expect(page.getByTestId("trend-tooltip")).toBeVisible({ timeout: 30000 });
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: "docs/design/result-1376x768.png" });
  expect(errors).toEqual([]);
});

test("methodology lists the eight owner decisions as future work", async ({ page }) => {
  await page.goto("/");
  await page.locator(".nav-item").filter({ hasText: "Methodology" }).click();
  const decisions = page.locator(".owner-decisions");
  await expect(decisions).toContainText("FUTURE WORK");
  await expect(decisions.locator(".decision-list li")).toHaveCount(8);
  await expect(decisions.locator(".future-command code")).toContainText("research_evaluation");
});

test("every page renders without console errors and without horizontal overflow at phone width", async ({ page }) => {
  const errors = [];
  page.on("console", (message) => { if (message.type() === "error") errors.push(message.text()); });
  page.on("pageerror", (error) => errors.push(error.message));
  await page.setViewportSize({ width: 400, height: 860 });
  await page.goto("/");
  await expect(page.locator(".top-status")).toContainText("API connected");
  for (let index = 0; index < 8; index += 1) {
    await page.getByRole("button", { name: "Open navigation" }).click();
    await page.locator(".nav-item").nth(index).click();
    await page.waitForLoadState("networkidle");
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, `page ${index} overflows horizontally`).toBeLessThanOrEqual(1);
  }
  expect(errors).toEqual([]);
});
