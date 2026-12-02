# Overview redesign: decisions log (2026-12-03)

Reference: [`reference-dashboard.jpg`](reference-dashboard.jpg), the "Aurora Analytics" dashboard at 1376×768. The user supplied it as an attachment in the request, and it was copied here before work started.

## Data decisions (every number comes from the API)

1. **Overview endpoint.** `GET /api/dashboard/overview` aggregates the data from these sources:
   - the CV-baseline report JSONs;
   - the frozen-probe comparison (`build_comparison`);
   - the `ingestion_jobs`, `evaluation_jobs` and `runs` tables;
   - asset readiness (`build_readiness`);
   - the regions table.

   The frontend formats values only. It never types numbers in.
2. **Report source.** It reads `AGRIFM_ASSET_ROOT/evaluations` when present. Otherwise it reads the committed trimmed copies in `reports/evaluation/snapshots/`, produced by `scripts/snapshot_reports.py`. These copy values verbatim and record the full report's SHA-256. Without the asset drive, provenance shows `verified` only if the prediction artifacts are still reachable.
3. **KPI row.**
   - **Source run:** the largest completed CV baseline, the all-tile **171,738-pixel** spectral-RF run `78b3b2c8…`, as the spec asked.
   - **Labelling:** it is labelled in the scope note as a *separate reference run*.
   - **Deltas:** against the 70,881-pixel RF run `d998d050…`, as the spec asked. Accuracy is shown in percentage points; F1 and mIoU as absolute differences. The comparison basis is in each pill's tooltip and in the scope note.
4. **Model ranking.** "Top Campaigns" became **Top Evaluation Runs**. It uses only the **70,881-pixel** comparison rows, so its values (0.271 / 0.266 / 0.256) match the Comparison page and the docs exactly. Three decimals are shown because 0.271 and 0.266 both round to 0.27.
5. **Crop Class Share donut.**
   - "User Acquisition by Channel" became this widget.
   - **Basis:** the share of **labelled sampled pixels** (held-out support summed over the 5 folds of the reference run). Per-field class counts are not stored in the reports, so a field-count share would have to be recomputed from the raw rasters.
   - **Grouping:** top 3 named classes plus "Other". Largest-remainder rounding makes the percentages sum to 100.
6. **Temperature / Rainfall Trend.**
   - "Sales Performance" became this widget.
   - **Source:** Open-Meteo daily data (Forecast API with `past_days=61`), cached as a `weather_history` asset through the existing ingestion path.
   - **Windows:** "Current month vs previous month" was changed to **last 30 vs previous 30 observed days**. On 3 December the current month has only 3 days, which would leave the chart nearly empty.
   - **Interaction:** a region select and a Temp/Rain toggle were added, as the spec asked.
7. **Recent Activity Feed.**
   - **Rows:** benchmark-report completions plus DB rows. Pinned-asset SHA-256 checks are summarised as one row, because the database records them once per region.
   - **Excluded:** the seeded example setup (`seed-2026`), because it is not a user action.
   - **Status mapping:** ready/completed → Completed, running → Active, queued → Pending, blocked/failed/cancelled → **Blocked** (new grey-red pill).
8. **Geographic Reach.**
   - **Map:** an India map instead of a world map, from the vendored Natural Earth 1:10m **India point-of-view** admin-0 edition (public domain). It is clipped to 60–100°E and 5–38°N and simplified to 30 KB, so the app makes no network call.
   - **Dots:** the five region reference centre points from the `regions` table. `configs/study_regions.json` has no coordinates, and these points are not approved AOIs.
   - **Bubbles:** equal size, because no per-region labelled coverage exists.
   - **Selection:** the pulsing circle marks the selected region, and clicking a dot selects it.
9. **Header ring.** It shows the share of planned six-class prerequisite components (model × region × crop × component) whose status is `present`, from `build_readiness`.
10. **User chip.** It says "Research Team" with initials "RT", following the no-personal-names rule.
11. **Banners.** The amber "no ground-truth evaluation" banner was removed from the Overview only, because everything shown there is measured or real. It stays on Compare and Model library. The research-scope note "AgriFieldNet 13-class baseline, not the six-class study" sits above the KPI row.

## Layout decisions

12. **Icon rail.** It has **8 icons, not 6**, so every existing page stays reachable and the existing keyboard and test order is kept: Overview, Compare, Farmer guide, Model library, Datasets, Methodology, Evaluation history, Project team. The settings gear is pinned at the bottom. Icons are lucide BarChart3, LineChart, Sprout (leaf), TrendingUp, Database, BookOpen, History and UserRound. Each has an aria-label and a tooltip.
13. **Top tabs.** Overview → Overview; **Reports** → the measured Comparison page; Settings → the workspace settings panel. Search navigates to the first page whose name or keywords match.
14. **API status.** "API connected" is kept as visually hidden text, shown visually as a presence dot on the avatar. It is still announced to screen readers and checked by tests.
15. **Scope note.** The one-line note above the KPI row moves the rows about 10 px lower than in the reference. It is required by the data rule.
16. **Old Overview panels.** Benchmark status, the readiness matrix and recent saved setups are kept below the fold, under the 12-widget dashboard.
17. **Date format.** DD/MM/YY (Indian convention) instead of the reference's MM/DD/YY.
18. **Fonts and dependencies.** Inter is self-hosted through `@fontsource/inter`, so it works offline. Charts are hand-written inline SVG with no chart library.
