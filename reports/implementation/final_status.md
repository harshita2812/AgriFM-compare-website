# Final status (evaluation-night, 2026-12-02/03)

## Baseline at the start of the night (Phase 0)

| Check | Result |
|---|---|
| `python -m pytest -q` | 56 passed, **1 failed**, 1 skipped. The hygiene test scanned the gitignored `apps/web/.next-build` build output. |
| `npm run test:api` | 54 run, 53 passed, 1 skipped |
| `npm run build` | Passed |
| `npm run test:ui` | 10 passed, 4 failed. The suite ran against stale servers from an earlier session that held ports 3000/8000, so the result is not meaningful. |

## Crop-schema evaluation (shown on the Compare page for saved setups)

Run `986fee8a-5322-4733-96a3-7c3c45373ed4` (`ml/pipeline/run_study_schema_probe.py`). AgriFieldNet ground truth is remapped to the study crops: Wheat←1, Rice←36, Sugarcane←6, Maize←9, other←all remaining classes.
- **Sample and folds:** the same 70,881 pixels, 5,489 fields and grouped field-ID 5-fold split (seed 42) as the probe, with the same heads.
- **Cotton:** no labels exist, so no Cotton metric is reported.
- **Region:** AgriFieldNet covers UP, Rajasthan, Odisha and Bihar, so values are not region-specific.
- **Reports:** `D:\AgriFM-assets\evaluations\phase5-study-schema\`, with committed copies in `reports/evaluation/snapshots/phase5-study-schema/`.

| Model | Accuracy | Kappa | Wheat F1 [95% CI] | Rice F1 | Sugarcane F1 | Maize F1 | Macro F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Spectral RF | 0.673 | 0.444 | 0.689 [0.676, 0.702] | 0.251 [0.185, 0.324] | 0.112 [0.087, 0.139] | 0.716 [0.682, 0.750] | 0.492 |
| Spectral linear | 0.607 | 0.321 | 0.600 [0.583, 0.615] | 0.009 [0.000, 0.023] | 0.001 [0.000, 0.003] | 0.724 [0.685, 0.759] | 0.393 |
| ResNet-50 | 0.604 | 0.344 | 0.604 [0.583, 0.620] | 0.514 [0.427, 0.591] | 0.185 [0.137, 0.236] | 0.558 [0.507, 0.606] | 0.501 |
| Prithvi-EO-2.0 | 0.645 | 0.412 | 0.651 [0.633, 0.667] | 0.510 [0.421, 0.587] | 0.203 [0.147, 0.255] | 0.608 [0.559, 0.653] | 0.531 |

SatMAE and CROMA: not run (no adapter). On the Compare page, F1 and IoU for the selected crop are shown as percentages.

## Evaluation-day verification (2026-12-03, final)

| Check | Result |
|---|---|
| `.venv\Scripts\python.exe -m pytest -q` | **77 passed, 1 skipped, 0 failed** |
| `npm run test:api` | **74 run: 73 passed, 1 skipped, 0 failed** |
| `npm run build` | **Compiled successfully** |
| `npm run test:ui` | **22 passed, 0 failed** (fresh SQLite, production build) |
| `run_demo.ps1`, starting with no `.next-build` and no demo DB | Built, started API and web, printed the URL; all 8 pages visited with Playwright and **0 console errors** |
| Screenshots | `docs/screenshots/overview.png`, `compare.png`, `methodology.png` |

The skip is the authorized crop-recommendation fixture (`crop_dataset_rag_ready.json`), which is not on this machine.

**Final numbers.** All are from run `b80445c0` (`max_iter=1000`, all folds converged), on the shared 70,881-pixel sample with the same grouped field-ID folds. Mean of 5 folds; present-class macro F1 has its 95% field-bootstrap CI.

| Model | Accuracy | Macro F1 (present) [95% CI] | mIoU |
|---|---:|---:|---:|
| Spectral RF (`d998d050`) | 0.562 | 0.266 [0.257, 0.278] | 0.184 |
| Spectral bands + linear head | 0.585 | 0.180 [0.175, 0.185] | 0.133 |
| ResNet-50 (frozen) + linear head | 0.520 | 0.256 [0.240, 0.279] | 0.170 |
| Prithvi-EO-2.0-300M (frozen) + linear head | 0.557 | 0.271 [0.254, 0.290] | 0.185 |
| SatMAE, CROMA | Blocked | Blocked | Blocked |

**Separate reference row (not directly comparable):** the all-tile Spectral RF `78b3b2c8` on 171,738 pixels had accuracy 0.567, present-class macro F1 0.276 and mIoU 0.189.

**Superseded preliminary run:** `db3483c5` (`max_iter=300`). It is archived and not quoted.

**UI consistency fixes made today:**
- The six-class card now reads "Six-class study (crop, region): blocked". SatMAE and CROMA show their exact block reasons; Prithvi and ResNet-50 point to the 13-class probe. A notice links to the measured comparison, and the "Demo metadata only" footer was replaced with accurate wording.
- A cancelled job now explains that cancellation happens before inference by design.
- The 11 readiness blockers are listed verbatim in `remaining_blockers.md`.
- The header ring has a tooltip explaining what it measures (present/verified prerequisite checks out of all planned checks, plus the hash-verified count).
- The 171,738-pixel RF is labelled "not directly comparable" on the Overview and Compare pages and in the docs.
- The Next.js proxy timeout was raised, so a cold-cache AgriFieldNet registration no longer shows a 500.
- Scope-note and delta-pill colours now meet WCAG AA contrast.

## Overview redesign verification (2026-12-03)

| Check | Result |
|---|---|
| `.venv\Scripts\python.exe -m pytest -q` | **77 passed, 1 skipped, 0 failed** (adds `tests/test_dashboard.py` and the overview/weather-trend API tests) |
| `npm run test:api` | **74 run: 73 passed, 1 skipped** |
| `npm run test:ui` | **21 passed, 0 failed**. New tests: 12 widgets render; values equal `/api/dashboard/overview`; the tooltip follows the hover position; no console errors; the 1376×768 parity screenshot is saved |
| `npm run build` | **Passed** |

Design record: `docs/design/DECISIONS.md` and `docs/design/PARITY_CHECKLIST.md`. Screenshots: `docs/design/result-1376x768.png` and `result-1440x900.png`.

## Final verification (previous step, 2026-12-03)

| Check | Result |
|---|---|
| `.venv\Scripts\python.exe -m pytest -q` | **71 passed, 1 skipped, 0 failed** |
| `npm run test:api` (unittest discovery) | **68 run: 67 passed, 1 skipped, 0 failed** |
| `npm run test:ui` (Playwright, production build, fresh SQLite, `AGRIFM_ASSET_ROOT=D:\AgriFM-assets`) | **18 passed, 0 failed** |
| `npm run build` | **Passed** |

**Fresh-environment check (Phase 5):**
- **Fresh virtualenv** (`py -3.12 -m venv`, then `pip install -r requirements.txt -r requirements-dev.txt`, without the ML extras):
  - pytest: 67 passed, 5 skipped. The skips are the 4 torch-dependent encoder tests and the fixture.
  - uvicorn with no asset root returned 200 for `/api/health`, `/api/dashboard`, `/api/evaluations/comparison`, `/api/methodology`, `/api/data/readiness` and `/api/evaluations/baseline/status`.
- **`npm ci`:** 0 vulnerabilities.
- **`run_demo.ps1`, starting with no build output:** built the app, started both servers, and printed the URL. Playwright then passed 18/18 against the launched demo.

The skip is the authorized crop-recommendation fixture (`crop_dataset_rag_ready.json`), which is not on this machine. A skip is not a pass.

New UI checks include:
- No console errors on any of the 8 pages.
- No horizontal overflow at 400 px width. This caught and fixed two real overflow bugs: a nowrap benchmark table, and long `<select>` options.
- Displayed metrics equal the API values read from the reports.

## What works

- **One-command demo:** `run_demo.ps1` starts the API and the production web server, then opens the browser. It creates `.venv` and installs `node_modules` if they are missing.
- **Missing assets:** every endpoint returns 200, or a 404/409 with a message, when `AGRIFM_ASSET_ROOT` does not exist. The UI shows "Asset folder not found" or "No measured benchmark report found" instead of crashing.
- **Overview (redesigned 2026-12-03, see `docs/design/`):** a 12-widget dashboard fed by `GET /api/dashboard/overview`, labelled "AgriFieldNet 13-class baseline, not the six-class study".
  - **KPI row:** the separate **171,738-pixel reference** spectral-RF run `78b3b2c8-16bb-462a-83f5-19992881fb09`. Accuracy is 56.7% and mIoU 0.189 (both shown above). Deltas are against the 70,881-pixel RF run `d998d050…`.
  - **Top Evaluation Runs:** the **70,881-pixel comparison table** values (Prithvi 0.271, Spectral RF 0.266, ResNet-50 0.256 present-class macro F1). These are identical to the Comparison page and to `docs/EVALUATION_DEMO.md`.
  - **Other widgets:** real Open-Meteo weather, crop-class pixel shares, activity rows from the database and reports, and the study-region map.
- **Compare models:** has a measured comparison table and a CI bar chart from `/api/evaluations/comparison`, with a scope banner. Provenance is `verified` only when the out-of-fold prediction artifact re-hashes to the SHA-256 recorded in its report.
- **Methodology:** lists the eight owner decisions as "future work", each with a recommended default and the fail-closed preflight command.

## What is real (measured, from report files)

| Result | Run ID | Source report |
|---|---|---|
| Spectral RF, all-tile scaled CV (171,738 px): acc 0.567 ± 0.011, present-class macro F1 0.276 ± 0.019, mIoU 0.189 ± 0.010 | `78b3b2c8-16bb-462a-83f5-19992881fb09` | `D:\AgriFM-assets\evaluations\phase3-cv-scaled\agrifieldnet_spectral_rf_report.json` |
| Spectral RF on the shared probe sample (70,881 px) | `d998d050-20f4-4a42-8c8b-48b7890b3b82` | `...\phase3-cv-reduced-v2\agrifieldnet_spectral_rf_report.json` |
| Spectral linear head, frozen ResNet-50 and frozen Prithvi-EO-2.0-300M linear probes (same sample and folds) | `b80445c0-14cb-4b6d-ab64-9f63fae8989d` | `...\phase4-frozen-probe\agrifieldnet_probe_*_report.json` |

The full table with confidence intervals is in [`../evaluation/latest_run.md`](../evaluation/latest_run.md) and [`../../docs/EVALUATION_DEMO.md`](../../docs/EVALUATION_DEMO.md).

**Headline:** on present-class macro F1:

| Model | Macro F1 | 95% CI |
|---|---:|---|
| Prithvi | 0.271 | 0.254–0.290 |
| Spectral RF | 0.266 | 0.257–0.278 |
| ResNet-50 | 0.256 | 0.240–0.279 |

The intervals overlap, so no winner is claimed.

## What is blocked

- **SatMAE and CROMA probes:** no adapter was implemented in the timebox. CROMA's radar branch also has no Sentinel-1 input. Both are written as BLOCKED reports with these reasons.
- **The six-class, five-region foundation-model study:** blocked on eight owner decisions (five AOIs, Cotton, class schema, label source). See [`remaining_blockers.md`](remaining_blockers.md). No six-class metric exists.
- **Spatial or leave-one-region-out validation and fine-tuning:** not attempted.
- **Authorized crop-recommendation fixture:** not available, so its test is skipped.

## Decisions made autonomously (logged)

1. Stopped stale project servers from an earlier session that held ports 3000/8000: an old uvicorn and a Next dev server.
2. Ran the probe on the reduced-v2 sampling config (100 px/tile, 25 px/field). The host has 5.9 GB RAM with about 1 GB free. This config allows an exact like-for-like comparison with an existing real RF run. The scaled RF run is shown separately as a reference on a different sample.
3. AgriFieldNet bands are uint8 DN, not reflectance. Every encoder therefore gets label-free dataset band z-scores instead of the published reflectance mean/std. The statistics include test-fold pixels (no labels are used). This is documented in every report.
4. The superseded preliminary run `db3483c5…` (`max_iter=300`) left the Prithvi head unconverged. I reran the heads with `max_iter=1000` on cached features, and all fits converged. The preliminary run is archived and not served or quoted.
5. The baseline-status endpoint now prefers the largest completed CV run over the newest file.
6. `*.sqlite`, `*.sqlite3` and leftover `agrifm-*-test-*/` directories are gitignored, so no database is committed.

## How to start the demo

```powershell
powershell -ExecutionPolicy Bypass -File .\run_demo.ps1
```

Then follow [`docs/EVALUATION_DEMO.md`](../../docs/EVALUATION_DEMO.md).
