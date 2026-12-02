from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from ml.pipeline.acquire_agrifieldnet import (
    AcquisitionError,
    DOI,
    LICENSE,
    PREFIX,
    inventory_summary,
    acquire_dataset,
    parse_listing_page,
    safe_object_path,
    verify_source_readme,
)


class AgriFieldNetAcquisitionTests(unittest.TestCase):
    def test_source_license_and_doi_must_be_present(self):
        verify_source_readme(f"License {LICENSE}; citation {DOI}")
        with self.assertRaises(AcquisitionError):
            verify_source_readme("License unknown; citation missing")

    def test_object_paths_are_limited_to_dataset_prefix(self):
        self.assertEqual(safe_object_path(PREFIX + "source/tile_B01.tif").as_posix(), "source/tile_B01.tif")
        for unsafe in ("other/file.tif", PREFIX + "../outside.tif", PREFIX + "/rooted.tif"):
            with self.subTest(key=unsafe), self.assertRaises(AcquisitionError):
                safe_object_path(unsafe)

    def test_listing_pages_parse_sizes_and_continuation_token(self):
        xml = f'''<?xml version="1.0"?>
        <ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">
          <Contents><Key>{PREFIX}train_labels/a.tif</Key><Size>17</Size></Contents>
          <IsTruncated>true</IsTruncated><NextContinuationToken>next-page</NextContinuationToken>
        </ListBucketResult>'''.encode()
        objects, token = parse_listing_page(xml)
        self.assertEqual(objects, [{"key": PREFIX + "train_labels/a.tif", "relative_path": "train_labels/a.tif", "size_bytes": 17}])
        self.assertEqual(token, "next-page")

    def test_inventory_summary_is_exact_and_keeps_split_files_distinct(self):
        objects = [
            {"relative_path": "source/scene/a_B01.tif", "size_bytes": 10},
            {"relative_path": "train_labels/scene.tif", "size_bytes": 3},
            {"relative_path": "test_labels/scene.tif", "size_bytes": 4},
            {"relative_path": ".source/metadata.json", "size_bytes": 2},
        ]
        summary = inventory_summary(objects)
        self.assertEqual(summary["object_count"], 4)
        self.assertEqual(summary["total_bytes"], 19)
        self.assertEqual(summary["objects_by_directory"], {
            "source/": 1, "train_labels/": 1, "test_labels/": 1, ".source/": 1,
        })

    def test_completed_import_resumes_from_its_manifest_without_replacing_files(self):
        content = b"already downloaded source bytes"
        item = {"key": PREFIX + "source/tile.bin", "relative_path": "source/tile.bin", "size_bytes": len(content)}
        with tempfile.TemporaryDirectory(prefix="agrifieldnet-resume-") as directory:
            root = Path(directory)
            destination = root / "data" / "raw" / "agrifieldnet-competition" / "v1.0"
            (destination / "source").mkdir(parents=True)
            (destination / "source" / "tile.bin").write_bytes(content)
            manifest = {
                "dataset_id": "agrifieldnet-competition-v1.0",
                "inventory": {"object_count": 1, "total_bytes": len(content)},
                "objects": [{**item, "sha256": hashlib.sha256(content).hexdigest()}],
            }
            (destination / "import-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            result = acquire_dataset(root, verified_source={"license": LICENSE}, listed_objects=[item], workers=1, progress=False)
            self.assertEqual(result["status"], "downloaded_and_integrity_checked")
            self.assertEqual((destination / "source" / "tile.bin").read_bytes(), content)
            self.assertFalse((destination / ".import-ledger.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
