# AOI Verification

**Status:** BLOCKED

## Region status

The repository has the five required region identifiers:

- Punjab
- Western Uttar Pradesh
- Maharashtra
- Karnataka
- Bihar

The reproducible status configuration is in `configs/study_regions.json`. Every `approved_aoi` value is `null`.

## Evidence

Existing lat/lon values are approximate center points. They are not approved polygon boundaries and must not be used as study AOIs.

No exact geographic source, CRS, version, boundary lineage, overlap validation, or approved Western Uttar Pradesh polygon was found.

## Required input

Approved GeoJSON or shapefile boundaries for all five regions, with source/version, CRS, and region identity verification.
