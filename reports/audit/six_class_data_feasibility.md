# Six-Class, Five-Region Data Feasibility

**Status: BLOCKED.** The sources reviewed do not establish independently labeled examples for all six approved classes—Wheat, Rice, Cotton, Sugarcane, Maize, and other—across Punjab, Western Uttar Pradesh, Maharashtra, Karnataka, and Bihar.

## Candidate sources

| Source | Evidence and limitations |
|---|---|
| [AgriFieldNet v1.0](https://source.coop/radiantearth/agrifieldnet-competition/) ([dataset README](https://data.source.coop/radiantearth/agrifieldnet-competition/README.md), [documentation](https://radiantearth.blob.core.windows.net/mlhub/ref_agrifieldnet_competition_v1/Documentation.pdf)) | The dataset documentation describes Sentinel-2 field-level labels and a 13-class schema. The available schema includes Wheat, Rice, Sugarcane, and Maize but not Cotton. Its listed source geography does not verify coverage in all five approved regions, particularly Western Uttar Pradesh, Punjab, Maharashtra, and Karnataka. |
| [CropHarvest](https://github.com/nasaharvest/cropharvest) ([label schema](https://raw.githubusercontent.com/nasaharvest/cropharvest/main/data/README.md), [source/license table](https://github.com/nasaharvest/cropharvest/blob/main/datasets.md), [Zenodo record](https://zenodo.org/records/7257688)) | The source documents generalized labels and heterogeneous contributing datasets/licenses. The reviewed schema and source list do not verify an independent mapping for all six approved crop classes or complete coverage of the five study regions. |
| [SICKLE](https://github.com/Depanshu-Sani/SICKLE) ([project page](https://sites.google.com/iiitd.ac.in/sickle/), [dataset README](https://raw.githubusercontent.com/Depanshu-Sani/SICKLE/main/README.md), [access request](https://docs.google.com/forms/d/e/1FAIpQLSdq7Dcj5FF1VmlKozq7XNoq006iVKrUIMTK2jReBJDuO1N2g/viewform)) | Access is gated. Its documented focus is the Cauvery Delta in Tamil Nadu; the reviewed material does not verify all five approved regions, the six-class mapping, or a dataset license that permits this study. |
| [Copernicus Sentinel-2](https://dataspace.copernicus.eu/) ([terms](https://dataspace.copernicus.eu/terms-and-conditions), [API documentation](https://documentation.dataspace.copernicus.eu/APIs.html)) | An imagery source, not crop ground truth. Exact AOIs, dates, and selected products have not been established; crop labels must come from a compatible independent source. |
| [ESA WorldCover 2021 v200](https://zenodo.org/records/7254221) | A 10 m land-cover product with generalized classes, including cropland. It does not provide verified Wheat, Rice, Cotton, Sugarcane, or Maize field labels and cannot define the approved “other” class. |
| [Dynamic World v1](https://developers.google.com/earth-engine/datasets/catalog/GOOGLE_DYNAMICWORLD_V1) | A Sentinel-2-derived land-cover prediction product with a broad crops class, not independent ground truth for the five crop types or the approved “other” class. |

## Region and class feasibility

The AgriFieldNet documentation identifies several Indian source areas, but state-level mentions do not establish usable labels inside the approved AOIs or Western Uttar Pradesh specifically. SICKLE's documented Tamil Nadu focus does not establish coverage in the five approved regions. CropHarvest's published source list contains heterogeneous sources; the reviewed material does not verify the required region-by-class matrix. Sentinel-2, WorldCover, and Dynamic World do not supply the required independent crop-specific ground truth.

No candidate therefore satisfies the required class, geography, license, and label-compatibility checks together. These findings are limited to the sources cited above; unreviewed sources are not treated as evidence.

## Feasibility decision

Exact AOIs, a compatible licensed label source, and an owner-approved schema remain prerequisites. No dataset was downloaded or relabeled for this feasibility review.

**THE ORIGINAL SIX-CLASS, FIVE-REGION FOUNDATION-MODEL COMPARISON HAS NOT YET BEEN COMPLETED.**
