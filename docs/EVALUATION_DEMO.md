# Evaluation demo script (7 minutes)

**Start:** `powershell -ExecutionPolicy Bypass -File .\run_demo.ps1` from the repository root. It starts FastAPI (port 8000) and the Next.js production server (port 3000), then opens `http://127.0.0.1:3000`. Measured results need the asset folder (default `D:\AgriFM-assets`, change it with `-AssetRoot`). Without that folder the app still runs and says the assets weren't found.

**Rule for every number you quote:** it comes from a report JSON under `D:\AgriFM-assets\evaluations\`. Without the drive, the app uses the trimmed committed copies in `reports/evaluation/snapshots/`. The UI reads it through `/api/dashboard/overview`, `/api/evaluations/comparison` and `/api/evaluations/baseline/status`. Don't round numbers by hand. Read them off the screen or from `python scripts/summarize_benchmark.py`.

**Two result sets, never mixed:**
- **The comparison table** uses the shared **70,881-pixel** sample. Present-class macro F1: Prithvi 0.271, Spectral RF 0.266, ResNet-50 0.256, spectral linear head 0.180.
- **The 171,738-pixel all-tile Spectral RF** (run `78b3b2c8…`) is a **separate reference row** on a different sample. It is never ranked against the 70,881-pixel rows.

## 0:00–1:00 · Overview: frame the project honestly

- Click **Overview** (bar-chart icon, top of the left rail). Read the one-line scope note at the top aloud: *"AgriFieldNet 13-class baseline, not the six-class study."*
- **KPI row:** the separate **171,738-pixel reference** Spectral RF run `78b3b2c8-16bb-462a-83f5-19992881fb09` (5,551 fields).
  - Best Overall Accuracy **56.7%** (0.567 ± 0.011; 95% CI 0.555–0.579).
  - Present-class Macro-F1 **0.276** (± 0.019).
  - Labelled Fields **5,551**.
  - mIoU gauge **0.189** (± 0.010).
  - Sparklines are the five per-fold values.
  - The green deltas compare with the 70,881-pixel RF run `d998d050…` (hover a pill to see this).
  - Source: `phase3-cv-scaled\agrifieldnet_spectral_rf_report.json`.
- **Top Evaluation Runs:** the **70,881-pixel comparison table** values, Prithvi 0.271, Spectral RF 0.266 and ResNet-50 0.256. These match the Comparison page exactly.
- **Crop Class Share:** labelled-pixel share in the reference run: Wheat 40%, Mustard 24%, No crop / fallow 20%, Other 16%.
- **Temperature/Rainfall Trend:** real Open-Meteo daily values for the selected region, last 30 vs previous 30 days. Hover for dated readings, and change the region or click a map dot.
- **Recent Activity Feed:** real rows from benchmark reports, ingestion jobs, evaluation jobs and saved setups.
- **Header ring:** the share of planned six-class prerequisites that are present.
- Say: *"Accuracy is high relative to macro F1 because AgriFieldNet is dominated by Wheat, Mustard and fallow land. Macro F1 shows the minority classes are hard."*

## 1:00–3:00 · Compare: the measured comparison

- Click **Reports** (top tab) or the line-chart icon. Read the **Scope** banner: AgriFieldNet, 13 classes, frozen encoder + linear probe, not the six-class five-region study, not spatial generalisation.
- Walk through the table, top to bottom. Every row uses **the same 70,881 pixels from 5,489 fields and the same five folds**. The pipeline checked this against the RF reference report (`sample_identity_with_reference.matches = true`):
  1. Spectral RF (run `d998d050…`): the classical baseline on the same sample.
  2. Spectral bands + linear head: the same linear head with no encoder, which isolates what the encoders add.
  3. ResNet-50 ImageNet (frozen) + linear head: a conventional pretrained CNN.
  4. Prithvi-EO-2.0-300M (frozen) + linear head: the geospatial foundation model.
  5. SatMAE, CROMA: **Blocked**. Read the reason from the row; their adapters weren't built in the timebox.
- Switch **Chart metric** between Macro F1 and mIoU. The whiskers are 95% field-ID cluster-bootstrap CIs. *"If the whiskers overlap, I don't claim a winner."*
- Point at the **Provenance** column: `verified` means the API re-hashed the saved out-of-fold prediction file and it matched the SHA-256 recorded in the report.
- Open **Separate reference row — not directly comparable** under the table. It holds the 171,738-pixel all-tile RF: accuracy 0.567, present-class macro F1 0.276, mIoU 0.189.
- Numbers to quote: see [Measured results](#measured-results-to-quote) below.

## 3:00–4:30 · Evaluation card: the six-class study is blocked, by design

- Scroll down the same page to **Six-class study (Wheat, Punjab): blocked**. This is the study status, not a result.
  - **SatMAE and CROMA:** shown as *Blocked*, with their exact recorded reasons.
  - **Prithvi and ResNet-50:** blocked for six-class, with a pointer to their measured 13-class probe above.
  - **Link:** "Measured results exist only for the separate AgriFieldNet 13-class frozen-probe comparison → see the measured comparison" scrolls back up.
- Click **Check readiness & create evaluation job**. It records **11 blockers**; expand them. They are the same 11 listed in `reports/implementation/remaining_blockers.md`.
- If the latest job shows **CANCELLED**, read the note: *"Cancelled before inference by design; no model was loaded and no metrics were calculated. Real evaluations are shown on the Compare page."*

## 4:30–6:00 · Methodology: what's blocked and why

- Click **Methodology** (book icon). Scroll to **Six-class, five-region study — future work**. It lists eight owner decisions (five AOIs, Cotton handling, class schema, label source), each with a recommended default.
- Show the command at the bottom. It's the preflight that fails closed (exit 2) until those decisions are recorded. *"The six-class runner is future work. I haven't produced or estimated a six-class number."*
- Hover the **ring** in the header: it explains the six-class readiness percentage (see Q&A).

## 6:00–7:00 · Reproducibility and questions

- **Evaluation history** shows blocked and cancelled jobs with their readiness reports. No metrics are attached.
- The commands that produced the results:

```powershell
# Spectral RF baseline (already run; reused)
.\.venv\Scripts\python.exe -m ml.pipeline.run_agrifieldnet_baseline --help
# Frozen-encoder comparison (this run)
.\.venv\Scripts\python.exe -m ml.pipeline.run_frozen_probe_comparison `
  --dataset-root D:\AgriFM-assets\data\raw\agrifieldnet-competition\v1.0 `
  --asset-root D:\AgriFM-assets --output-dir D:\AgriFM-assets\evaluations\phase4-frozen-probe `
  --reference-report D:\AgriFM-assets\evaluations\phase3-cv-reduced-v2\agrifieldnet_spectral_rf_report.json `
  --max-iter 1000
# Print the table straight from the reports
.\.venv\Scripts\python.exe scripts\summarize_benchmark.py
```

## Measured results to quote

Status: AVAILABLE · probe run `b80445c0-14cb-4b6d-ab64-9f63fae8989d` · sample identical to RF reference: True

| Model | Method | Accuracy | Macro F1 (present) | Weighted F1 | mIoU | Provenance | Run ID |
|---|---|---:|---:|---:|---:|---|---|
| Spectral bands (10) + Random Forest | random forest on 10 spectral bands | 0.562 ± 0.015 [0.551, 0.573] | 0.266 ± 0.008 [0.257, 0.278] | 0.575 ± 0.014 [0.563, 0.586] | 0.184 ± 0.008 [0.178, 0.193] | verified | `d998d050-20f4-4a42-8c8b-48b7890b3b82` |
| Spectral bands (10) + linear head | linear probe (no encoder) | 0.585 ± 0.010 [0.571, 0.599] | 0.180 ± 0.003 [0.175, 0.185] | 0.519 ± 0.009 [0.503, 0.535] | 0.133 ± 0.004 [0.129, 0.138] | verified | `b80445c0-14cb-4b6d-ab64-9f63fae8989d` |
| ResNet-50 ImageNet (frozen) + linear head | frozen encoder + linear probe | 0.520 ± 0.009 [0.506, 0.533] | 0.256 ± 0.016 [0.240, 0.279] | 0.516 ± 0.011 [0.501, 0.529] | 0.170 ± 0.009 [0.159, 0.185] | verified | `b80445c0-14cb-4b6d-ab64-9f63fae8989d` |
| Prithvi-EO-2.0-300M (frozen) + linear head | frozen encoder + linear probe | 0.557 ± 0.007 [0.544, 0.572] | 0.271 ± 0.012 [0.254, 0.290] | 0.555 ± 0.007 [0.540, 0.569] | 0.185 ± 0.009 [0.172, 0.196] | verified | `b80445c0-14cb-4b6d-ab64-9f63fae8989d` |
| SatMAE ViT-Base | frozen encoder + linear probe | Blocked | Blocked | Blocked | Blocked | not run | `b80445c0-14cb-4b6d-ab64-9f63fae8989d` |
| CROMA base | frozen encoder + linear probe | Blocked | Blocked | Blocked | Blocked | not run | `b80445c0-14cb-4b6d-ab64-9f63fae8989d` |

Cells: mean ± sample SD over 5 grouped field-ID folds [field-ID cluster bootstrap 95% CI].
- ResNet-50 ImageNet (frozen) + linear head: 195.24 ms per 256×256 tile (CPU, batch 1)
- Prithvi-EO-2.0-300M (frozen) + linear head: 2086.13 ms per 256×256 tile (CPU, batch 1)
- SatMAE ViT-Base blocked: Not run: no SatMAE group-channel ViT adapter was implemented within the evaluation-night timebox. The checkpoint is pinned and present, but its fMoW-Sentinel band grouping and normalisation have not been reconciled with AgriFieldNet uint8 bands.
- CROMA base blocked: Not run: no CROMA adapter was implemented within the timebox, and AgriFieldNet provides no Sentinel-1 SAR for CROMA's paired radar/optical encoder (the optical-only branch was not attempted).
- Separate reference row (171,738-pixel sample, not part of the 70,881-pixel comparison): Spectral bands (10) + Random Forest run `78b3b2c8-16bb-462a-83f5-19992881fb09`: accuracy 0.567 ± 0.011 [0.555, 0.579]

Output of `python scripts/summarize_benchmark.py`. Every value is read verbatim from the report JSONs in `D:\AgriFM-assets\evaluations\phase4-frozen-probe\` (probe run `b80445c0-14cb-4b6d-ab64-9f63fae8989d`) and `D:\AgriFM-assets\evaluations\phase3-cv-reduced-v2\` (RF run `d998d050-20f4-4a42-8c8b-48b7890b3b82`).

**How to say it (the honest reading):**
- On present-class macro F1 the confidence intervals of the spectral RF (0.266), ResNet-50 probe (0.256) and Prithvi probe (0.271) **overlap**, so **no model is a clear winner**.
- Prithvi has the highest point estimate on macro F1 and mIoU, but the difference is within noise.
- The spectral linear head has the highest accuracy (0.585) but the lowest macro F1 (0.180). It predicts the majority classes well and the minority classes poorly, which is why macro F1 is the headline metric.
- The frozen ImageNet ResNet-50 is below the spectral RF on accuracy (0.520 vs 0.562), and its macro-F1 interval overlaps.
- Prithvi costs about 10× ResNet-50's CPU time per tile (2,086 ms vs 195 ms).

**Convergence:** all linear heads converged with `max_iter=1000` (Prithvi needed 510–573 iterations). The superseded preliminary run (`db3483c5…`, `max_iter=300`) left the Prithvi head unconverged. It is archived in `phase4-frozen-probe\archive-maxiter300-db3483c5\`, the API does not show it, and none of its numbers are quoted.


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

## Q&A cheat sheet

**Why 13 classes and not your six?**
AgriFieldNet is the only licensed, field-labelled crop dataset we have locally. Its classes are AgriFieldNet's own (Wheat, Mustard, Lentil, …, Rice), and it covers parts of UP, Rajasthan, Odisha and Bihar. That doesn't match our six classes or five regions, and there's no Cotton. So it's a separate benchmark, and I never present it as the six-class study.

**Why a frozen encoder with a linear probe instead of fine-tuning?**
It's CPU only: 8 cores and 5.9 GB RAM, with no GPU. A linear probe on frozen features is the standard, cheap way to measure representation quality. It needs one forward pass per tile, and every model gets the identical head (StandardScaler + multinomial logistic regression, C = 1.0, not tuned). So any difference comes from the representation, not from tuning. Fine-tuning would probably raise all the numbers, and it's future work.

**Why grouped CV by field ID?**
Pixels from one field are highly correlated. A random pixel split would put the same field in train and test and inflate the scores. Grouping by field ID guarantees no field appears on both sides (`field_kfold`, seed 42). It's still *field-level*, not spatial: neighbouring fields can be in different folds. The reports record a centroid-distance diagnostic and say explicitly that spatial generalisation is NOT supported.

**What leakage controls are there?**
- Grouped field-ID folds, with fold overlap checked.
- The linear head and scaler are fitted on training folds only.
- C is fixed, so there's no tuning on test folds.
- The bootstrap resamples fields, not pixels.
- Checkpoints are SHA-256 verified at runtime and loaded with strict key matching, so random weights can't slip in.

Two limitations I state openly:
1. Input normalisation uses label-free band statistics over all sampled pixels, including test-fold pixels.
2. Encoder features come from 16×16 (ResNet) or ~18×18 px (Prithvi) receptive cells. Those can overlap a neighbouring field, so the context isn't strictly field-isolated.

**Why no six-class result?**
Eight owner decisions are unresolved: five AOI boundaries, Cotton handling, the class schema and the label source. Without approved AOIs and licensed six-class labels there's nothing honest to evaluate. The Methodology page lists each decision with a recommended default and the command that runs once they're resolved.

**Why are SatMAE and CROMA blocked?**
Their checkpoints are pinned and present, but I didn't build their adapters in the timebox. SatMAE needs its fMoW-Sentinel band grouping reconciled with our bands. CROMA is a paired radar/optical model, and AgriFieldNet has no Sentinel-1. They're marked BLOCKED with the exact reason, not given made-up numbers.

**Why do overlapping confidence intervals mean there is no clear winner?**
The whiskers are 95% field-ID cluster-bootstrap intervals on out-of-fold predictions. Present-class macro F1:

| Model | Macro F1 | 95% CI |
|---|---:|---|
| Prithvi | 0.271 | 0.254–0.290 |
| Spectral RF | 0.266 | 0.257–0.278 |
| ResNet-50 | 0.256 | 0.240–0.279 |

These intervals overlap heavily, so the observed ordering could change with a different sample of fields. I report Prithvi as the highest point estimate, not as the best model. The only clear separation is that the spectral linear head (0.180, CI 0.175–0.185) is worse on macro F1, even though it has the highest accuracy (0.585).

**Why do the 70,881-pixel and 171,738-pixel numbers differ?**
They are two different samples.
- The 171,738-pixel all-tile RF run (`78b3b2c8`: accuracy 0.567, macro F1 0.276, mIoU 0.189) used up to 1,000 px per tile and 100 px per field.
- The comparison table uses 100 px per tile and 25 px per field: 70,881 pixels from 5,489 fields. That kept frozen-encoder features in memory on a 5.9 GB CPU machine.

Every model in the table uses the identical 70,881-pixel sample and folds, verified by the pipeline. So the 171,738-pixel run is a separate reference row and is not directly comparable. Even for the same Random Forest, the scores differ slightly between the two samples: 0.562 vs 0.567 accuracy.

**What is the percentage in the header ring?**
It is the readiness of the six-class study, not a model score. In this demo it reads **27%**: 300 of 1,100 planned prerequisite checks are present and verified. The 1,100 checks are 100 model × region × crop combinations × 11 components (checkpoint, adapter, imagery, labels, AOI, split, leakage, runtime, …). For hash-checked files, 200 of 400 checks are verified. The percentage rises (e.g. to 37%) once the local AgriFieldNet import is registered on the Datasets page, because the dataset check then passes. Hover the ring to see the live numbers.

**Why does the job say CANCELLED?**
That is the intended outcome. A six-class evaluation job is a readiness check: it records the 11 blockers and stops before inference. Cancelling it closes the job without loading any model or computing any metric. The only real evaluations are the AgriFieldNet 13-class runs on the Compare page.

**Is Prithvi used correctly?**
- Its HLS bands B02, B03, B04, B05 (NIR-narrow), B06 and B07 (SWIR) are mapped to Sentinel-2 B02, B03, B04, B8A, B11 and B12.
- It runs on a single time step, using the first temporal slice of its positional embedding.
- Tiles are resized 256→224.
- One caveat: AgriFieldNet bands are 8-bit rescaled, not reflectance. So I standardise each band with dataset statistics instead of Prithvi's published reflectance mean/std. The radiometric match isn't verified, and that may handicap Prithvi.

**Limitations**
- It's a 13-class benchmark, not the target task.
- The validation is field-level, not spatial.
- It uses a single date with no temporal stack.
- Inputs are 8-bit, not reflectance.
- Only a linear probe was run, with no fine-tuning.
- It was CPU-constrained, so the reduced sample of 100 px per tile and 25 px per field was used.
- Two of the three foundation models (SatMAE, CROMA) are blocked.

**Future work**
- Resolve the eight decisions.
- Acquire licensed six-class labels and aligned Sentinel-2 time series for the five AOIs.
- Build a spatial-block, leave-one-region-out split.
- Add the SatMAE and CROMA adapters.
- Train segmentation heads (and fine-tune if a GPU is available).
- Report with the spatial-block bootstrap.
