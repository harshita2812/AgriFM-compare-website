# Six-Class, Five-Region Data Feasibility

**Status:** BLOCKED

## Approved target

- Classes: Wheat, Rice, Cotton, Sugarcane, Maize, other.
- Regions: Punjab, Western Uttar Pradesh, Maharashtra, Karnataka, and Bihar.

## Candidate assessment

| Source | Availability | License | Coverage | Compatibility |
|---|---|---|---|---|
| AgriFieldNet v1.0 | Locally imported | CC-BY-4.0 | Uttar Pradesh, Rajasthan, Odisha, Bihar | PARTIAL: 13 source classes include Wheat, Rice, Sugarcane, and Maize, but Cotton is absent and only four northern states are represented. |
| CropHarvest | Label archive and metadata available locally | CC-BY-SA-4.0 | Global points/polygons; exact overlap unresolved | BLOCKED: binary/generalized labels do not establish the six target classes. |
| SICKLE | Access-gated | Unverified | Cauvery Delta, Tamil Nadu | BLOCKED: insufficient region coverage and access/license not resolved. |
| Copernicus Sentinel-2 | Catalog/source available | Copernicus terms | Global | Imagery-only: independent compatible ground truth and approved AOIs are still required. |

## Missing decisions and evidence

No candidate currently satisfies all five regions and the six target classes. Exact, approved AOI geometries remain unavailable. Temporal compatibility, cloud/missing-pixel quality, and class distributions have not been established for a final held-out study.

## Feasibility decision

THE ORIGINAL SIX-CLASS, FIVE-REGION FOUNDATION-MODEL COMPARISON HAS NOT YET BEEN COMPLETED.
