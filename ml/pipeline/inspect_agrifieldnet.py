"""Validate downloaded AgriFieldNet raster structure without altering source files."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import rasterio


EXPECTED_BANDS = {"B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B09", "B11", "B12"}
BAND_PATTERN = re.compile(r"_(B(?:0[1-9]|1[12]|8A))_10m\.tif{1,2}$", re.IGNORECASE)


def inspect_dataset(root: Path) -> dict[str, Any]:
    manifest_path = root / "import-manifest.json"
    if not manifest_path.is_file():
        raise ValueError("Import manifest is missing; wait for a complete, integrity-checked import.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    objects = manifest.get("objects")
    if not isinstance(objects, list) or len(objects) != manifest.get("inventory", {}).get("object_count"):
        raise ValueError("Import manifest object count does not match the public inventory.")

    profiles: Counter[tuple[Any, ...]] = Counter()
    source_groups: dict[str, set[str]] = defaultdict(set)
    label_values: Counter[int] = Counter()
    training_label_files = 0
    training_field_id_files = 0
    test_field_id_files = 0
    raster_count = 0
    unreadable: list[str] = []
    misaligned_labels: list[str] = []
    source_profile_by_group: dict[str, tuple[Any, ...]] = {}
    source_profile_by_tile: dict[str, tuple[Any, ...]] = {}
    training_label_profiles: dict[str, tuple[Any, ...]] = {}
    training_field_profiles: dict[str, tuple[Any, ...]] = {}
    verified_manifest_rasters = [item for item in objects if item["relative_path"].lower().endswith((".tif", ".tiff"))]

    for item in verified_manifest_rasters:
        relative = Path(item["relative_path"])
        path = root / relative
        try:
            with rasterio.open(path) as raster:
                profile = (raster.width, raster.height, raster.count, raster.crs.to_string() if raster.crs else None,
                           tuple(float(x) for x in raster.res), tuple(raster.dtypes), raster.nodata,
                           tuple(float(x) for x in raster.transform))
                if raster.width <= 0 or raster.height <= 0 or raster.count <= 0 or raster.crs is None:
                    raise ValueError("empty dimensions, band count, or CRS")
                raster_count += 1
                profiles[profile[:7]] += 1
                if relative.parts[0] == "source":
                    match = BAND_PATTERN.search(path.name)
                    if not match:
                        unreadable.append(f"Unexpected source band filename: {relative.as_posix()}")
                    else:
                        group = relative.parent.as_posix()
                        source_groups[group].add(match.group(1).upper())
                        old_profile = source_profile_by_group.setdefault(group, profile)
                        if old_profile[:2] != profile[:2] or old_profile[3:5] != profile[3:5] or old_profile[7] != profile[7]:
                            misaligned_labels.append(f"Source bands differ in grid within {group}.")
                        tile_id = re.search(r"([0-9a-f]{5})$", relative.parent.name, re.IGNORECASE)
                        if tile_id:
                            source_profile_by_tile.setdefault(tile_id.group(1).lower(), profile)
                elif relative.parts[0] == "train_labels" and "_field_ids" in path.name.casefold():
                    training_field_id_files += 1
                    tile_id = re.search(r"([0-9a-f]{5})_field_ids\.tif{1,2}$", path.name, re.IGNORECASE)
                    if tile_id:
                        training_field_profiles[tile_id.group(1).lower()] = profile
                elif relative.parts[0] == "train_labels" and "_labels_train_" in path.name.casefold():
                    training_label_files += 1
                    tile_id = re.search(r"_labels_train_([0-9a-f]{5})\.tif{1,2}$", path.name, re.IGNORECASE)
                    if tile_id:
                        training_label_profiles[tile_id.group(1).lower()] = profile
                    values, counts = np.unique(raster.read(1), return_counts=True)
                    label_values.update({int(value): int(count) for value, count in zip(values, counts)})
                elif relative.parts[0] == "test_labels" and "field" in path.name.casefold():
                    test_field_id_files += 1
        except Exception as error:
            unreadable.append(f"{relative.as_posix()}: {type(error).__name__}: {error}")

    incomplete_band_groups = {
        group: sorted(EXPECTED_BANDS - bands) for group, bands in source_groups.items() if bands != EXPECTED_BANDS
    }
    class_ids = set(range(37))
    unexpected_label_ids = sorted(set(label_values) - class_ids)
    for tile_id, class_profile in training_label_profiles.items():
        field_profile = training_field_profiles.get(tile_id)
        source_profile = source_profile_by_tile.get(tile_id)
        grid = lambda value: (value[0], value[1], value[3], value[4], value[7])
        if field_profile is None or grid(class_profile) != grid(field_profile):
            misaligned_labels.append(f"Training class mask and field-ID raster are missing or misaligned for tile {tile_id}.")
        if source_profile is None or grid(class_profile) != grid(source_profile):
            misaligned_labels.append(f"Training labels and source imagery are missing or misaligned for tile {tile_id}.")
    valid = bool(raster_count) and not unreadable and not incomplete_band_groups and not misaligned_labels and not unexpected_label_ids
    return {
        "dataset_id": manifest.get("dataset_id"),
        "valid_structure": valid,
        "inventory_objects": len(objects),
        "raster_objects": len(verified_manifest_rasters),
        "readable_rasters": raster_count,
        "source_tiles": len(source_groups),
        "expected_source_bands_per_tile": sorted(EXPECTED_BANDS),
        "incomplete_source_band_groups": incomplete_band_groups,
        "raster_profiles": [
            {"width": p[0], "height": p[1], "bands": p[2], "crs": p[3], "resolution": p[4],
             "dtypes": p[5], "nodata": p[6], "file_count": count}
            for p, count in profiles.most_common()
        ],
        "training_label_files_read": training_label_files,
        "training_field_id_files": training_field_id_files,
        "training_mask_pixel_counts_by_id": dict(sorted(label_values.items())),
        "unexpected_training_label_ids": unexpected_label_ids,
        "test_field_id_files": test_field_id_files,
        "grid_alignment_issues": misaligned_labels,
        "read_errors": unreadable,
        "ground_truth_caution": "Only *_labels_train_* rasters are class masks; *_field_ids rasters are grouping IDs. Test field ID rasters do not provide test class truth.",
        "notes": [
            "A valid raster inventory does not itself establish that the benchmark split is spatially independent.",
            "The raster profile summary is grouped by complete geospatial metadata; class 0/no-data pixels are retained in counts.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset_root", type=Path, help="Imported AgriFieldNet v1.0 directory")
    parser.add_argument("--output", type=Path, help="Optional JSON report path")
    args = parser.parse_args()
    report = inspect_dataset(args.dataset_root.expanduser().resolve())
    serialized = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output:
        args.output.write_text(serialized, encoding="utf-8")
    print(serialized)
    if not report["valid_structure"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
