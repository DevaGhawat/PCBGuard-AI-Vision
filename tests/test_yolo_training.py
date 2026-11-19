import csv
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

if importlib.util.find_spec("yaml"):
    import train_yolo11n as training


@unittest.skipUnless(importlib.util.find_spec("yaml"), "Install requirements-training.txt")
class TrainingPreflightTests(unittest.TestCase):
    def test_portable_yaml_and_split_isolation(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            training, "COUNTS", {"train": 1, "val": 1}
        ):
            root = Path(directory)
            source = root / "deeppcb.yaml"
            config = {"path": ".", "train": "images/train", "val": "images/val",
                      "test": "images/test", "nc": 6, "names": training.NAMES}
            source.write_text(training.yaml.safe_dump(config), encoding="utf-8")
            rows = []
            for split in training.COUNTS:
                image_path = f"images/{split}/{split}.jpg"
                label_path = f"labels/{split}/{split}.txt"
                for item in (image_path, label_path):
                    (root / item).parent.mkdir(parents=True)
                (root / image_path).touch()
                (root / label_path).write_text("0 0.5 0.5 0.2 0.2\n", encoding="utf-8")
                rows.append(dict(id=split, split=split, source_split="trainval",
                                 tested_image=image_path, yolo_label=label_path, box_count=1))

            manifest = root / "split_manifest.csv"
            with manifest.open("w", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
            data, _ = training.preflight(source)
            self.assertEqual(data["path"], root.resolve().as_posix())
            self.assertNotIn("test", data)

            config["val"] = "images/test"
            source.write_text(training.yaml.safe_dump(config), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Expected val"):
                training.preflight(source)
            config["val"] = "images/val"
            source.write_text(training.yaml.safe_dump(config), encoding="utf-8")
            (root / rows[1]["yolo_label"]).unlink()
            with self.assertRaisesRegex(ValueError, "matching manifest rows, JPGs and labels"):
                training.preflight(source)
