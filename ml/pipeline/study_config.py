from __future__ import annotations

STUDY_REGIONS = (
    {"id": "punjab", "name": "Punjab", "state": "Punjab", "approved_aoi": None,
     "status": "pending_exact_geometry", "missing": "Approved district/boundary geometry"},
    {"id": "up", "name": "Western Uttar Pradesh", "state": "Uttar Pradesh", "approved_aoi": None,
     "status": "pending_exact_geometry", "missing": "Approved Western UP boundary; previous center point is unapproved"},
    {"id": "maharashtra", "name": "Maharashtra", "state": "Maharashtra", "approved_aoi": None,
     "status": "pending_exact_geometry", "missing": "Approved district/boundary geometry"},
    {"id": "karnataka", "name": "Karnataka", "state": "Karnataka", "approved_aoi": None,
     "status": "pending_exact_geometry", "missing": "Approved district/boundary geometry"},
    {"id": "bihar", "name": "Bihar", "state": "Bihar", "approved_aoi": None,
     "status": "pending_exact_geometry", "missing": "Approved district/boundary geometry"},
)

APPROVED_PRIMARY_TASK = {
    "name": "five-region-six-class-crop-segmentation",
    "classes": ["Wheat", "Rice", "Cotton", "Sugarcane", "Maize", "other"],
    "regions": [region["id"] for region in STUDY_REGIONS],
    "status": "blocked_missing_compatible_labels_and_approved_aois",
}
