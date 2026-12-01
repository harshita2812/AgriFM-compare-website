"""Plan or import the openly licensed AgriFieldNet India benchmark.

The default mode is metadata-only. A download requires the exact CC BY 4.0
license acknowledgment, stays under AGRIFM_ASSET_ROOT, has a byte ceiling,
and records a SHA-256 for every fetched object so interrupted imports can be
resumed from completed atomic writes without trusting partial files.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable
from urllib.parse import quote
import xml.etree.ElementTree as ET

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


ACCOUNT = "radiantearth"
PRODUCT = "agrifieldnet-competition"
PREFIX = f"{PRODUCT}/"
DATA_PROXY = "https://data.source.coop"
PRODUCT_PAGE = f"https://source.coop/{ACCOUNT}/{PRODUCT}"
README_URL = f"{DATA_PROXY}/{ACCOUNT}/{PRODUCT}/README.md"
DOI = "https://doi.org/10.34911/rdnt.wu92p1"
LICENSE = "CC-BY-4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
EXPECTED_CLASSES = {
    0: "unlabelled / no-data",
    1: "Wheat",
    2: "Mustard",
    3: "Lentil",
    4: "No crop / fallow",
    5: "Green pea",
    6: "Sugarcane",
    8: "Garlic",
    9: "Maize",
    13: "Gram",
    14: "Coriander",
    15: "Potato",
    16: "Berseem",
    36: "Rice",
}
DEFAULT_MAX_BYTES = 1024**3
S3_NS = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
ROOT = Path(__file__).resolve().parents[2]
_ledger_lock = threading.Lock()
_session_local = threading.local()


class AcquisitionError(RuntimeError):
    """A source, license, inventory, or integrity check failed."""


def verify_source_readme(readme: str) -> None:
    if "CC-BY-4.0" not in readme or DOI not in readme:
        raise AcquisitionError(
            "The upstream README no longer confirms CC-BY-4.0 and the expected DOI; "
            "recheck licensing before importing."
        )


def safe_object_path(key: str, prefix: str = PREFIX) -> PurePosixPath:
    if not key.startswith(prefix):
        raise AcquisitionError(f"Object key escaped the expected dataset prefix: {key!r}")
    relative = PurePosixPath(key[len(prefix):])
    if relative.is_absolute() or not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
        raise AcquisitionError(f"Unsafe object key in public inventory: {key!r}")
    return relative


def parse_listing_page(payload: bytes, prefix: str = PREFIX) -> tuple[list[dict[str, Any]], str | None]:
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as error:
        raise AcquisitionError(f"Source Cooperative returned an invalid object listing: {error}") from error
    objects = []
    for node in root.findall("s:Contents", S3_NS):
        key = node.findtext("s:Key", namespaces=S3_NS) or ""
        size_text = node.findtext("s:Size", namespaces=S3_NS)
        if not size_text or not size_text.isdigit():
            raise AcquisitionError(f"Object listing omitted a valid size for {key!r}.")
        relative = safe_object_path(key, prefix)
        objects.append({"key": key, "relative_path": relative.as_posix(), "size_bytes": int(size_text)})
    if not objects and root.findtext("s:IsTruncated", default="false", namespaces=S3_NS) == "false":
        raise AcquisitionError("The public dataset inventory is empty.")
    token = root.findtext("s:NextContinuationToken", default="", namespaces=S3_NS) or None
    return objects, token


def list_public_objects(timeout: int = 60) -> list[dict[str, Any]]:
    objects: list[dict[str, Any]] = []
    token: str | None = None
    while True:
        params: dict[str, str] = {"list-type": "2", "prefix": PREFIX, "max-keys": "1000"}
        if token:
            params["continuation-token"] = token
        try:
            response = requests.get(f"{DATA_PROXY}/{ACCOUNT}", params=params, timeout=timeout)
            response.raise_for_status()
        except requests.RequestException as error:
            raise AcquisitionError(f"Could not read the public Source Cooperative inventory: {error}") from error
        page, token = parse_listing_page(response.content)
        objects.extend(page)
        if not token:
            break
    keys = [item["key"] for item in objects]
    if len(keys) != len(set(keys)):
        raise AcquisitionError("Source inventory contained duplicate object keys.")
    return objects


def source_metadata(timeout: int = 30) -> dict[str, Any]:
    try:
        response = requests.get(README_URL, timeout=timeout)
        response.raise_for_status()
    except requests.RequestException as error:
        raise AcquisitionError(f"Could not verify upstream license and citation: {error}") from error
    readme = response.text
    verify_source_readme(readme)
    return {
        "publisher": "Radiant Earth Foundation and IDinsight",
        "title": "AgriFieldNet Competition Dataset, Version 1.0",
        "doi": DOI,
        "source_url": PRODUCT_PAGE,
        "license": LICENSE,
        "license_url": LICENSE_URL,
        "license_verified_at": datetime.now(timezone.utc).isoformat(),
        "geographic_coverage": ["Uttar Pradesh", "Rajasthan", "Odisha", "Bihar"],
        "classes": EXPECTED_CLASSES,
        "sensor": "Sentinel-2, 12 bands reprojected to a 10 m grid; source stores uint8 values and does not document reflectance calibration",
        "ground_truth": "IDinsight Data on Demand field survey, curated by Radiant Earth Foundation",
        "limitations": [
            "The published train/test assignment is field-level and is not assumed to be spatially independent.",
            "Train/test field distributions differ; this import preserves source masks and does not remap labels.",
            "This dataset does not contain Cotton and does not represent the project's five-crop task.",
            "The source provides single-snapshot Sentinel-2 chips, not a multi-season Sentinel-1/2 time series.",
            "The source documentation notes that fields may span tiles; field IDs must be grouped globally before splitting.",
        ],
        "upstream_readme_sha256": hashlib.sha256(response.content).hexdigest(),
    }


def inventory_summary(objects: Iterable[dict[str, Any]]) -> dict[str, Any]:
    entries = list(objects)
    total_bytes = sum(int(item["size_bytes"]) for item in entries)
    by_prefix = {name: 0 for name in ("source/", "train_labels/", "test_labels/", ".source/")}
    for item in entries:
        relative = item["relative_path"]
        for directory in by_prefix:
            if relative.startswith(directory):
                by_prefix[directory] += 1
                break
    return {"object_count": len(entries), "total_bytes": total_bytes, "total_gib": round(total_bytes / 1024**3, 3),
        "objects_by_directory": by_prefix}


def load_download_ledger(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    result: dict[str, dict[str, Any]] = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                entry = json.loads(line)
                result[entry["key"]] = entry
    except (OSError, json.JSONDecodeError, KeyError) as error:
        raise AcquisitionError(f"Could not resume the dataset import ledger: {error}") from error
    return result


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _worker_session() -> requests.Session:
    session = getattr(_session_local, "session", None)
    if session is None:
        retry = Retry(total=4, connect=4, read=2, status=4, backoff_factor=0.35,
            status_forcelist=(429, 500, 502, 503, 504), allowed_methods=frozenset({"GET"}))
        adapter = HTTPAdapter(max_retries=retry, pool_connections=1, pool_maxsize=1)
        session = requests.Session()
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        _session_local.session = session
    return session


def _target_path(destination: Path, item: dict[str, Any]) -> Path:
    # safe_object_path rejects absolute paths, dot segments and keys outside the
    # fixed source prefix before this join. Keep the check lexical: resolving a
    # not-yet-created leaf during concurrent imports can be inconsistent on
    # Windows when sibling directories are created at the same time.
    relative = safe_object_path(item["key"])
    target = destination.joinpath(*relative.parts)
    if relative.is_absolute() or any(part in {"", ".", ".."} for part in relative.parts):
        raise AcquisitionError(f"Dataset object resolves outside import directory: {item['key']!r}")
    return target


def _download_one(item: dict[str, Any], destination: Path, ledger_path: Path, previous: dict[str, dict[str, Any]]) -> dict[str, Any]:
    target = _target_path(destination, item)
    recorded = previous.get(item["key"])
    if target.exists():
        if recorded and target.is_file() and target.stat().st_size == item["size_bytes"] == recorded["size_bytes"]:
            if re.fullmatch(r"[0-9a-f]{64}", str(recorded.get("sha256", ""))):
                return recorded | {"status": "verified_existing"}
        raise AcquisitionError(f"Refusing to overwrite unverified existing data: {target}")

    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + f".{os.getpid()}.partial")
    url = f"{DATA_PROXY}/{ACCOUNT}/{quote(item['key'], safe='/')}"
    digest = hashlib.sha256()
    bytes_written = 0
    try:
        with _worker_session().get(url, stream=True, timeout=(20, 120)) as response:
            response.raise_for_status()
            expected_header = response.headers.get("Content-Length")
            if expected_header and int(expected_header) != item["size_bytes"]:
                raise AcquisitionError(f"Remote size changed for {item['key']} (inventory {item['size_bytes']}, response {expected_header}).")
            with partial.open("xb") as output:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        output.write(chunk)
                        digest.update(chunk)
                        bytes_written += len(chunk)
                output.flush()
                os.fsync(output.fileno())
        if bytes_written != item["size_bytes"]:
            raise AcquisitionError(f"Incomplete download for {item['key']}: expected {item['size_bytes']} bytes, got {bytes_written}.")
        os.replace(partial, target)
    except Exception:
        partial.unlink(missing_ok=True)
        raise

    record = {"key": item["key"], "relative_path": item["relative_path"], "size_bytes": bytes_written,
        "sha256": digest.hexdigest(), "verified_at": datetime.now(timezone.utc).isoformat()}
    with _ledger_lock:
        with ledger_path.open("a", encoding="utf-8") as ledger:
            ledger.write(json.dumps(record, ensure_ascii=False) + "\n")
            ledger.flush()
            os.fsync(ledger.fileno())
    return record


def acquire_dataset(
    asset_root: Path,
    max_bytes: int = DEFAULT_MAX_BYTES,
    workers: int = 8,
    progress: bool = True,
    verified_source: dict[str, Any] | None = None,
    listed_objects: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive.")
    if not 1 <= workers <= 64:
        raise ValueError("workers must be between 1 and 64.")
    metadata = verified_source or source_metadata()
    objects = listed_objects if listed_objects is not None else list_public_objects()
    summary = inventory_summary(objects)
    if summary["total_bytes"] > max_bytes:
        raise AcquisitionError(
            f"Inventory is {summary['total_bytes']} bytes, above the configured cap of {max_bytes}; "
            "nothing was downloaded."
        )

    root = asset_root.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root).free < summary["total_bytes"] + 64 * 1024**2:
        raise AcquisitionError("Insufficient free space for the verified dataset plus a 64 MiB safety margin.")
    destination = root / "data" / "raw" / "agrifieldnet-competition" / "v1.0"
    destination.mkdir(parents=True, exist_ok=True)
    ledger_path = destination / ".import-ledger.jsonl"
    previous = load_download_ledger(ledger_path)
    completed_manifest_path = destination / "import-manifest.json"
    if completed_manifest_path.is_file():
        try:
            completed_manifest = json.loads(completed_manifest_path.read_text(encoding="utf-8"))
            completed_objects = completed_manifest.get("objects")
            if (completed_manifest.get("dataset_id") != "agrifieldnet-competition-v1.0"
                    or len(completed_objects) != summary["object_count"]
                    or completed_manifest.get("inventory", {}).get("total_bytes") != summary["total_bytes"]):
                raise AcquisitionError("Existing AgriFieldNet manifest does not match the current public inventory.")
            previous.update({item["key"]: item for item in completed_objects})
        except (OSError, json.JSONDecodeError, TypeError, KeyError) as error:
            raise AcquisitionError(f"Existing AgriFieldNet import manifest is invalid: {error}") from error
    verified: list[dict[str, Any]] = []
    errors: list[str] = []
    completed = 0
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="agrifieldnet-download") as pool:
        futures = {pool.submit(_download_one, item, destination, ledger_path, previous): item for item in objects}
        for future in as_completed(futures):
            item = futures[future]
            try:
                verified.append(future.result())
            except Exception as error:
                errors.append(f"{item['key']}: {error}")
            completed += 1
            if progress and (completed % 250 == 0 or completed == len(objects)):
                print(f"verified {completed}/{len(objects)} objects", file=sys.stderr, flush=True)
    if errors:
        raise AcquisitionError(
            f"{len(errors)} object(s) failed. Verified files remain resumable at {destination}. "
            + " | ".join(errors[:5])
        )

    verified.sort(key=lambda item: item["key"])
    if sum(item["size_bytes"] for item in verified) != summary["total_bytes"]:
        raise AcquisitionError("Downloaded size total does not match the source inventory.")
    manifest = {
        "schema_version": 1,
        "dataset_id": "agrifieldnet-competition-v1.0",
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "inventory": summary,
        "source": metadata,
        "class_mapping": EXPECTED_CLASSES,
        "objects": verified,
        "import_integrity": "downloaded bytes checked against source lengths and SHA-256 recorded; resumed objects require matching ledger SHA record and source byte length",
    }
    manifest_path = destination / "import-manifest.json"
    temporary = manifest_path.with_suffix(".json.partial")
    temporary.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, manifest_path)
    ledger_path.unlink(missing_ok=True)
    return {"destination": str(destination), "manifest_path": str(manifest_path), **summary,
        "license": LICENSE, "citation": DOI, "status": "downloaded_and_integrity_checked"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset-root", type=Path, default=Path(os.environ.get("AGRIFM_ASSET_ROOT", ROOT)))
    parser.add_argument("--max-gib", type=float, default=1.0,
        help="Refuse inventories larger than this size before any file is downloaded (default: 1 GiB).")
    parser.add_argument("--workers", type=int, default=32)
    parser.add_argument("--download", action="store_true", help="Download after source/license/size preflight; default only reports the plan.")
    parser.add_argument("--accept-license", choices=[LICENSE], help=f"Required with --download to acknowledge {LICENSE} attribution terms.")
    args = parser.parse_args()
    if args.max_gib <= 0:
        parser.error("--max-gib must be positive")
    if args.download and args.accept_license != LICENSE:
        parser.error(f"--download requires --accept-license {LICENSE}")
    if args.accept_license and not args.download:
        parser.error("--accept-license is only meaningful with --download")

    metadata = source_metadata()
    objects = list_public_objects()
    summary = inventory_summary(objects)
    max_bytes = int(args.max_gib * 1024**3)
    plan = {"status": "download_requires_explicit_flags" if not args.download else "preflight_passed",
        "source": metadata, "inventory": summary, "asset_root": str(args.asset_root.resolve()),
        "max_bytes": max_bytes, "free_bytes": shutil.disk_usage(args.asset_root.resolve()).free if args.asset_root.exists() else None}
    if summary["total_bytes"] > max_bytes:
        plan["status"] = "blocked_by_size_cap"
        plan["detail"] = "No files were downloaded because the inventory is above --max-gib."
    print(json.dumps(plan, indent=2, ensure_ascii=False))
    if not args.download:
        return
    if summary["total_bytes"] > max_bytes:
        raise AcquisitionError(f"Inventory is {summary['total_bytes']} bytes, above --max-gib; nothing was downloaded.")
    print(json.dumps(acquire_dataset(args.asset_root, max_bytes=max_bytes, workers=args.workers,
        verified_source=metadata, listed_objects=objects), indent=2), flush=True)


if __name__ == "__main__":
    main()
