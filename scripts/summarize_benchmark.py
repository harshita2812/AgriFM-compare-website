"""Print the measured AgriFieldNet comparison as Markdown, read verbatim from report JSON files.

Usage:  python scripts/summarize_benchmark.py [--asset-root D:\\AgriFM-assets]

Docs must quote numbers from this output (or the report files), never retype or round by hand.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import apps.api.main  # noqa: E402,F401  -- routers import main first
from apps.api.routers.evaluations import build_comparison  # noqa: E402

LABELS = (("overall_accuracy", "Accuracy"), ("macro_f1_present", "Macro F1 (present)"),
          ("weighted_f1", "Weighted F1"), ("mIoU", "mIoU"))


def cell(metric: dict | None) -> str:
    if not metric or metric.get("mean") is None:
        return "—"
    return f"{metric['mean']:.3f} ± {metric['std']:.3f} [{metric['ci_lower']:.3f}, {metric['ci_upper']:.3f}]"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--asset-root", type=Path, default=Path(os.environ.get("AGRIFM_ASSET_ROOT", "D:/AgriFM-assets")))
    args = parser.parse_args()
    result = build_comparison(args.asset_root.resolve())
    print(f"Status: {result['status']} · probe run `{result.get('probe_run_id')}` · "
          f"sample identical to RF reference: {result.get('sample_matches_reference')}\n")
    print("| Model | Method | " + " | ".join(label for _, label in LABELS) + " | Provenance | Run ID |")
    print("|---|---|" + "---:|" * len(LABELS) + "---|---|")
    for row in result["rows"]:
        if row["status"] == "BLOCKED":
            metrics = " | ".join("Blocked" for _ in LABELS)
            provenance = "not run"
        else:
            metrics = " | ".join(cell(row["metrics"].get(key)) for key, _ in LABELS)
            provenance = row["provenance_status"]
        print(f"| {row['model_name']} | {row['method']} | {metrics} | {provenance} | `{row['run_id']}` |")
    print("\nCells: mean ± sample SD over 5 grouped field-ID folds [field-ID cluster bootstrap 95% CI].")
    for row in result["rows"]:
        if row.get("inference_ms_per_tile"):
            print(f"- {row['model_name']}: {row['inference_ms_per_tile']} ms per 256×256 tile (CPU, batch 1)")
        if row["status"] == "BLOCKED":
            print(f"- {row['model_name']} blocked: {row['blocked_reason']}")
    for row in result["reference_rows"]:
        print(f"- Separate reference row (different sample, not part of the comparison): {row['model_name']} run `{row['run_id']}`, "
              f"{row['sample_pixel_count']} pixels: accuracy {cell(row['metrics']['overall_accuracy'])}")


if __name__ == "__main__":
    main()
