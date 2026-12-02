from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
import rasterio
from rasterio.windows import Window
from rasterio.warp import transform_bounds
from scipy.spatial import cKDTree


def build_spatial_block_dry_run(
    raster_paths: list[Path],
    block_pixels: int = 64,
    buffer_pixels: int = 16,
    seed: int = 42,
) -> dict[str, Any]:
    if block_pixels < 1 or buffer_pixels < 0:
        raise ValueError("block_pixels must be positive and buffer_pixels non-negative.")
    chips = []
    max_half_diagonal = 0.0
    max_buffer_meters = 0.0
    for path in raster_paths:
        with rasterio.open(path) as raster:
            if raster.crs is None:
                raise ValueError(f"Spatial-block dry run requires a CRS: {path}")
            rows = range(0, raster.height, block_pixels)
            cols = range(0, raster.width, block_pixels)
            pixel_size = max(abs(value) for value in raster.res)
            buffer_meters = buffer_pixels * pixel_size
            max_buffer_meters = max(max_buffer_meters, buffer_meters)
            for row_start in rows:
                for col_start in cols:
                    height = min(block_pixels, raster.height - row_start)
                    width = min(block_pixels, raster.width - col_start)
                    window = Window(col_start, row_start, width, height)
                    bounds = raster.window_bounds(window)
                    tile_id = path.stem
                    block_id = f"{tile_id}:r{row_start // block_pixels}:c{col_start // block_pixels}"
                    projected_bounds = transform_bounds(
                        raster.crs, "EPSG:6933", *bounds, densify_pts=21,
                    )
                    xmin, ymin, xmax, ymax = projected_bounds
                    half_diagonal = math.hypot(xmax - xmin, ymax - ymin) / 2
                    max_half_diagonal = max(max_half_diagonal, half_diagonal)
                    chips.append({
                        "chip_id": block_id,
                        "tile_id": tile_id,
                        "row": row_start // block_pixels,
                        "column": col_start // block_pixels,
                        "width": width,
                        "height": height,
                        "bounds": [float(value) for value in bounds],
                        "crs": raster.crs.to_string() if raster.crs else None,
                        "projected_bounds": [float(value) for value in projected_bounds],
                        "buffer_meters": float(buffer_meters),
                        "center": [(xmin + xmax) / 2, (ymin + ymax) / 2],
                        "half_diagonal": half_diagonal,
                    })
    chip_ids = [chip["chip_id"] for chip in chips]
    if len(chip_ids) != len(set(chip_ids)):
        raise ValueError("Duplicate chip IDs detected.")

    test_chips = []
    train_chips = []
    for chip in chips:
        score = int.from_bytes(
            hashlib.sha256(
                f"{seed}\0{chip['chip_id']}".encode("utf-8")
            ).digest()[:8],
            "big",
        )
        if score % 5 == 0:
            test_chips.append(chip)
        else:
            train_chips.append(chip)

    test_centers = np.asarray([chip["center"] for chip in test_chips], dtype=np.float64)
    test_tree = cKDTree(test_centers) if len(test_centers) else None
    excluded_by_buffer = []
    minimum_separation = None
    for chip in train_chips:
        nearby_test_indexes = []
        if test_tree is not None:
            nearby_test_indexes = test_tree.query_ball_point(
                chip["center"], max_buffer_meters + 2 * max_half_diagonal,
            )
            nearby_test_indexes.append(int(test_tree.query(chip["center"], k=1)[1]))
        xmin, ymin, xmax, ymax = chip["projected_bounds"]
        nearest = None
        conflicts = False
        for test_index in nearby_test_indexes:
            test_chip = test_chips[test_index]
            test_xmin, test_ymin, test_xmax, test_ymax = test_chip["projected_bounds"]
            dx = max(0.0, xmin - test_xmax, test_xmin - xmax)
            dy = max(0.0, ymin - test_ymax, test_ymin - ymax)
            distance = math.hypot(dx, dy)
            nearest = distance if nearest is None else min(nearest, distance)
            required_buffer = max(chip["buffer_meters"], test_chip["buffer_meters"])
            if distance <= required_buffer:
                conflicts = True
        if conflicts:
            excluded_by_buffer.append(chip)
        else:
            if nearest is not None:
                minimum_separation = nearest if minimum_separation is None else min(minimum_separation, nearest)
    excluded_ids = {chip["chip_id"] for chip in excluded_by_buffer}
    train_chips = [chip for chip in train_chips if chip["chip_id"] not in excluded_ids]
    train_ids = {chip["chip_id"] for chip in train_chips}
    test_ids = {chip["chip_id"] for chip in test_chips}
    train_test_overlap = len(train_ids & test_ids)
    buffer_violations = 0
    geometric_overlaps = 0
    for chip in train_chips:
        nearby_test_indexes = (
            test_tree.query_ball_point(chip["center"], max_buffer_meters + 2 * max_half_diagonal)
            if test_tree is not None else []
        )
        xmin, ymin, xmax, ymax = chip["projected_bounds"]
        for test_index in nearby_test_indexes:
            test_chip = test_chips[test_index]
            test_xmin, test_ymin, test_xmax, test_ymax = test_chip["projected_bounds"]
            dx = max(0.0, xmin - test_xmax, test_xmin - xmax)
            dy = max(0.0, ymin - test_ymax, test_ymin - ymax)
            distance = math.hypot(dx, dy)
            if distance == 0:
                geometric_overlaps += 1
            if distance <= max(chip["buffer_meters"], test_chip["buffer_meters"]):
                buffer_violations += 1
    return {
        "schema_version": 1,
        "status": "MECHANISM_DRY_RUN",
        "scope": "AgriFieldNet raster mechanism test only; not the research split",
        "seed": seed,
        "block_pixels": block_pixels,
        "buffer_pixels": buffer_pixels,
        "buffer_definition": "Minimum Euclidean distance between projected block bounds in EPSG:6933; adjacent/overlapping blocks are excluded.",
        "maximum_requested_buffer_meters": max_buffer_meters,
        "chip_count": len(chips),
        "train_count": len(train_chips),
        "test_count": len(test_chips),
        "excluded_by_buffer_count": len(excluded_by_buffer),
        "duplicate_chip_ids": len(chip_ids) - len(set(chip_ids)),
        "train_test_overlap": train_test_overlap,
        "geometric_train_test_overlap_count": geometric_overlaps,
        "buffer_violation_count": buffer_violations,
        "minimum_retained_train_test_distance_meters": minimum_separation,
        "leakage_detected": bool(train_test_overlap or geometric_overlaps or buffer_violations),
        "train_chip_ids": sorted(chip["chip_id"] for chip in train_chips),
        "test_chip_ids": sorted(chip["chip_id"] for chip in test_chips),
        "stable_block_id_example": chips[0]["chip_id"] if chips else None,
        "provenance": {
            "raster_count": len(raster_paths),
            "raster_paths": [str(path.resolve()) for path in raster_paths],
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the spatial-block mechanism test on AgriFieldNet rasters.")
    parser.add_argument("dataset_root", type=Path)
    parser.add_argument("--output", type=Path, default=Path("reports/evaluation/spatial_blocks_mechanism_dry_run.json"))
    parser.add_argument("--block-pixels", type=int, default=64)
    parser.add_argument("--buffer-pixels", type=int, default=16)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    dataset_root = args.dataset_root.expanduser().resolve()
    manifest_path = dataset_root / "import-manifest.json"
    if not manifest_path.is_file():
        parser.error(f"AgriFieldNet import manifest is missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    source = manifest.get("source") or {}
    inventory = manifest.get("inventory") or {}
    if source.get("license") != "CC-BY-4.0":
        parser.error("AgriFieldNet import manifest does not verify CC-BY-4.0.")
    if not isinstance(inventory.get("total_bytes"), int) or inventory["total_bytes"] <= 0:
        parser.error("AgriFieldNet import manifest does not report a positive inventory size.")

    raster_paths = sorted(
        path for path in (dataset_root / "source").rglob("*")
        if path.is_file() and path.name.lower().endswith(("_b02_10m.tif", "_b02_10m.tiff"))
    )
    if not raster_paths:
        parser.error(f"No Sentinel-2 B02 rasters found under {dataset_root / 'source'}.")
    report = build_spatial_block_dry_run(
        raster_paths,
        block_pixels=args.block_pixels,
        buffer_pixels=args.buffer_pixels,
        seed=args.seed,
    )
    report.update({
        "run_id": str(uuid4()),
        "dataset": "AgriFieldNet Competition v1.0",
        "dataset_license": source["license"],
        "dataset_inventory_bytes": inventory["total_bytes"],
        "dataset_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
    })
    output_path = args.output.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    report["artifact_path"] = str(output_path)
    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report["artifact_sha256"] = hashlib.sha256(output_path.read_bytes()).hexdigest()
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
