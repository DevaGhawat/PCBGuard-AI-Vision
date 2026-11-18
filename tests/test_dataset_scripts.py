import csv
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from audit_dataset import inspect, load_records, load_boxes
from prepare_deeppcb import convert, make_splits


class DatasetScriptsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / "DeepPCB"
        self.root = self.repo / "PCBData"
        self.root.mkdir(parents=True)
        train_lines, test_lines = [], []
        for idx in range(14):
            group = "group10000" if idx % 2 == 0 else "group20000"
            group_no = "10000" if idx % 2 == 0 else "20000"
            stem = f"{group_no}{idx:03d}"
            relative = Path(group) / group_no / f"{stem}.jpg"
            annotation = Path(group) / f"{group_no}_not" / f"{stem}.txt"
            tested = self.root / relative.with_name(f"{stem}_test.jpg")
            ref = self.root / relative.with_name(f"{stem}_temp.jpg")
            tested.parent.mkdir(parents=True, exist_ok=True)
            annotation_file = self.root / annotation
            annotation_file.parent.mkdir(parents=True, exist_ok=True)
            # Distinct images in each set; all valid 640x640.
            im = Image.new("RGB", (640, 640), (idx * 12, idx * 8, idx * 5))
            im.save(tested)
            Image.new("RGB", (640, 640), (0, 0, 0)).save(ref)
            annotation_file.write_text(
                f"10,20,40,60,{idx % 6 + 1}\n100 150 200 250 6\n"
            )
            (train_lines if idx < 10 else test_lines).append(
                f"{relative.as_posix()} {annotation.as_posix()}"
            )
        (self.root / "trainval.txt").write_text("\n".join(train_lines) + "\n")
        (self.root / "test.txt").write_text("\n".join(test_lines) + "\n")

    def test_manifest_resolves_real_names(self):
        records = load_records(self.repo)
        self.assertEqual(len(records), 14)
        self.assertTrue(all(r.tested.name.endswith("_test.jpg") for r in records))
        self.assertTrue(all(r.reference.name.endswith("_temp.jpg") for r in records))
        summary, results = inspect(records)
        self.assertEqual(summary["error_count"], 0)
        self.assertEqual(summary["record_counts"], {"trainval": 10, "test": 4})
        self.assertEqual(summary["validated_records"], 14)

    def test_conversion_and_id_mapping(self):
        out = Path(self.tmp.name) / "processed"
        result = convert(self.root, out, seed=42, validation=2)
        self.assertEqual(result["split_counts"], {"test": 4, "train": 8, "val": 2})
        self.assertTrue((out / "deeppcb.yaml").is_file())
        with (out / "split_manifest.csv").open() as f:
            rows = list(csv.DictReader(f))
        for item in rows:
            self.assertTrue((out / item["tested_image"]).is_file())
            self.assertTrue((out / item["reference_image"]).is_file())
            self.assertTrue((out / item["yolo_label"]).is_file())
            if item["split"] == "test":
                self.assertEqual(item["source_split"], "test")
            if item["split"] in ("train", "val"):
                self.assertEqual(item["source_split"], "trainval")
        sample = out / rows[0]["yolo_label"]
        labels = sample.read_text().splitlines()
        self.assertEqual(len(labels), 2)
        self.assertEqual(labels[1].split()[0], "5")  # Original 6 pin-hole -> YOLO 5
        self.assertEqual(len(labels[0].split()), 5)
        self.assertEqual(make_splits(load_records(self.root), 42, 2),
                         make_splits(load_records(self.root), 42, 2))

    def test_invalid_bbox_is_caught(self):
        record = load_records(self.root)[0]
        record.annotation.write_text("10,20,900,40,1\n")
        with self.assertRaises(ValueError):
            load_boxes(record.annotation, 640, 640)
        summary, _ = inspect(load_records(self.root))
        self.assertGreater(summary["error_count"], 0)


if __name__ == "__main__":
    unittest.main()
