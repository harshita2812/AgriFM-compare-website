# Visual parity checklist: reference vs result

- **Reference:** [`reference-dashboard.jpg`](reference-dashboard.jpg), 1376×768.
- **Result:** [`result-1376x768.png`](result-1376x768.png), saved by the Playwright parity test, plus [`result-1440x900.png`](result-1440x900.png).

## Visual-diff passes

Four passes were run; each viewed the reference and the result side by side.

**Pass 1: mismatches found**
- Brand sat 105 px right of the reference (`space-between` spacing).
- Two KPI titles wrapped onto two lines.
- KPI delta text wrapped into the sparkline.
- Trend chart letterboxed (aspect ratio), leaving a 125 px left gap.
- Tooltip clipped at the card edge.
- Source caption overlapped the x-axis.
- Donut legend clipped.
- Activity columns truncated.
- Map too small.
- Indian number grouping (1,71,738) inconsistent with the docs.

**Pass 2: mismatches found**
- KPI title still ellipsised.
- Fold sparklines exaggerated tiny differences (1,110 vs 1,111 fields).
- Only 3 y-axis ticks; the reference has 5.
- Donut legend touched the card edge.
- Activity labels too long.

**Pass 3: mismatches found**
- Activity task text and dates truncated at 1376 px.
- At 1440 px the trend SVG grew taller and clipped the x-axis labels.

**Pass 4:** no remaining mismatches beyond the documented deviations below.

## Checklist (final state)

| Element | Reference | Result | Status |
|---|---|---|---|
| Page background / card / border / radius | #f3f6fb / white / #dbe3ef / 12px | same CSS tokens (`--af-*` in `dashboard-theme.css`) | ✅ |
| Font | Inter 400/500/600/700 | Inter, self-hosted through `@fontsource/inter` | ✅ |
| Top bar | white, ~60 px, 1 px bottom border | 60 px, 1 px `--af-border` | ✅ |
| Rail logo cell | 68 px, gradient "A" | 68 px, gradient "A" mark with a leaf | ✅ |
| Brand | logo + two-line AURORA/ANALYTICS at x≈100 | logo + AGRIFM/COMPARE at x≈104 | ✅ |
| Tabs | Overview active (dark text, 2 px underline), Reports, Settings | same; x positions within 12 px | ✅ |
| Search | rounded box with magnifier, "Search" placeholder | same, 272×36 | ✅ |
| User chip | avatar, name, green ring with % | "RT" avatar, "Research Team", green readiness ring | ✅ (see deviation 1) |
| Icon rail | 68 px, active light-blue square, gear at bottom | same | ✅ (see deviation 2) |
| KPI cards | 4 equal cards, 154 px tall | 4 equal cards, 154 px tall | ✅ |
| KPI content | title, green pill, bold ~34 px value, delta, sparkline with gradient (blue/green/purple) | same | ✅ |
| Gauge card | segmented grey-blue arc, dark needle | same, scaled 0–1 | ✅ |
| Trend card | 794:445 split with donut; legend top-right; y labels; grid; x 5…30; area fill; tooltip pill; dotted cursor; highlighted point | same, plus a highlighted previous-period point | ✅ |
| Donut | 4 segments (blue/teal/orange/purple), lighter outer ring, legend with dots and % | same | ✅ |
| "…" menus | top-right of donut, row-3 cards | present, with descriptive tooltips | ✅ |
| Bars card | 3 rounded bars blue/green/purple, value labels at right | same | ✅ |
| Activity table | 4 columns, header band, status pills (green/orange/blue) | same, plus a Blocked pill | ✅ |
| Map card | light-grey map, blue dots, large translucent pulsing circle | same (India) | ✅ (see deviation 3) |
| Row gaps | 18 px | 18 px | ✅ |
| Focus rings / contrast | not shown in the reference | 2 px focus ring; all checked text ≥ 4.5:1 (Playwright contrast check) | ✅ |
| Console errors | — | none (Playwright) | ✅ |

## Intentional deviations

1. **User label.** It reads "Research Team", not a personal name (repository rule). Because it is longer, the search box sits about 66 px further left.
2. **Icon rail.** It has 8 icons, not 6, so every existing page stays reachable.
3. **Map.** It shows India (Natural Earth India point of view) instead of the world. The study regions are Indian.
4. **Widget names follow the agriculture-research data:**
   - Sales Performance → Temperature/Rainfall Trend.
   - User Acquisition → Crop Class Share.
   - Top Campaigns → Top Evaluation Runs.
5. **Extra controls and labels:**
   - The trend card has a region select and a Temp/Rain toggle.
   - The tooltip has a second line showing the previous-period value.
   - Cards carry small source captions.
6. **Scope note.** A one-line note above the KPI row shifts the rows about 10 px down. The data rule requires it.
7. **Formats:**
   - Dates are DD/MM/YY.
   - Bar values have 3 decimals, because the close runs round to the same 2-decimal value.
