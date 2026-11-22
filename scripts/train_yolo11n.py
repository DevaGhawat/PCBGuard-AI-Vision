#!/usr/bin/env python3
"""Preflight, fine-tune and validate YOLO11n on DeepPCB train/val."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

from audit_dataset import CLASS_NAMES

COUNTS = {"train": 850, "val": 150}
NAMES = dict(enumerate(CLASS_NAMES))
RUNS = Path("runs/pcbguard").resolve()
PRETRAINED_URL = "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt"


def preflight(source: Path) -> tuple[dict, Path]:
    source = source.resolve(strict=True)
    root = source.parent
    data = yaml.safe_load(source.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("nc") != 6 or data.get("names") != NAMES:
        raise ValueError("Expected the six DeepPCB classes in converter order")
    dataset_path = data.get("path", ".")
    if not isinstance(dataset_path, str) or (root / dataset_path).resolve() != root:
        raise ValueError(f"Dataset path must point to {root}; set YAML path to '.' after transfer")
    manifest = root / "split_manifest.csv"
    with manifest.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    seen = set()
    for split, count in COUNTS.items():
        images_dir = root / "images" / split
        labels_dir = root / "labels" / split
        if data.get(split) != f"images/{split}":
            raise ValueError(f"Expected {split}: images/{split} in {source}")
        for directory in (images_dir, labels_dir):
            if not directory.is_dir() or directory.resolve() != directory:
                raise ValueError(f"Expected a local directory at {directory}")
        images = {p.name for p in images_dir.iterdir() if p.is_file()}
        labels = {p.name for p in labels_dir.glob("*.txt") if p.is_file()}
        entries = [row for row in rows if row["split"] == split]
        ids = {row["id"] for row in entries}
        if (len(entries) != count or len(ids) != count or seen & ids
                or images != {f"{key}.jpg" for key in ids}
                or labels != {f"{key}.txt" for key in ids}):
            raise ValueError(f"{split}: expected {count} matching manifest rows, JPGs and labels; "
                             f"found {len(entries)}, {len(images)}, {len(labels)}")
        for row in entries:
            key = row["id"]
            image = images_dir / f"{key}.jpg"
            label = labels_dir / f"{key}.txt"
            if (row["source_split"] != "trainval" or image.is_symlink() or label.is_symlink()
                    or row["tested_image"] != f"images/{split}/{image.name}"
                    or row["yolo_label"] != f"labels/{split}/{label.name}"):
                raise ValueError(f"Unexpected source or path for {split}/{key}")
            lines = label.read_text(encoding="utf-8").splitlines()
            if len(lines) != int(row["box_count"]):
                raise ValueError(f"Label count differs from manifest: {label}")
            for line in lines:
                cls, x, y, width, height = map(float, line.split())
                if (cls not in NAMES or not 0 <= x <= 1 or not 0 <= y <= 1
                        or not 0 < width <= 1 or not 0 < height <= 1):
                    raise ValueError(f"Invalid YOLO label: {label}: {line}")
        seen.update(ids)
        print(f"{split}: {count} verified images and labels")
    return {"path": root.as_posix(), "train": data["train"], "val": data["val"],
            "nc": 6, "names": NAMES}, manifest


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def detection_metrics(metrics) -> dict:
    keys = ("precision", "recall", "ap50", "ap50_95")
    per_class = {name: None for name in NAMES.values()}
    for index, class_id in enumerate(metrics.box.ap_class_index):
        per_class[NAMES[int(class_id)]] = dict(zip(keys, map(float, metrics.box.class_result(index))))
    return {
        "overall": dict(zip(("precision", "recall", "map50", "map50_95"),
                            map(float, metrics.box.mean_results()))),
        "per_class": per_class,
    }


def validate(model, options: dict, output: Path) -> None:
    if model.task != "detect" or model.names != NAMES:
        raise ValueError("Validation requires a fine-tuned six-class DeepPCB detection checkpoint")
    metrics = model.val(**options, project=str(output.parent), name=output.name,
                        exist_ok=True, split="val")
    write_json(output / "metrics.json", {"split": "val", **detection_metrics(metrics)})
    # Save an overlay even when the smoke checkpoint produces no detections.
    data = yaml.safe_load(Path(options["data"]).read_text(encoding="utf-8"))
    images = sorted((Path(data["path"]) / data["val"]).glob("*.jpg"))
    model.predict([str(path) for path in images[:8]], imgsz=options["imgsz"],
                  device=options["device"], conf=0.25, save=True, project=str(output),
                  name="predictions", exist_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check", "smoke", "train", "validate"))
    parser.add_argument("--data", type=Path, default=Path("data/processed/deeppcb/deeppcb.yaml"))
    parser.add_argument("--device", choices=("0", "cpu"), default="0")
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--weights", type=Path)
    args = parser.parse_args()
    if args.batch < 1 or args.workers < 0:
        parser.error("batch must be positive and workers must be nonnegative")
    try:
        data, manifest = preflight(args.data)
        if args.mode == "check":
            return
        if args.weights is None:
            if args.mode == "validate":
                parser.error("validate requires --weights pointing to a fine-tuned checkpoint")
            args.weights = Path("model_weights/yolo11n.pt")
        weights = args.weights.resolve(strict=True)
        if args.mode != "validate" and weights.name != "yolo11n.pt":
            raise ValueError("Use the official pretrained yolo11n.pt for smoke and train")

        import torch

        if args.device == "0" and not torch.cuda.is_available():
            raise ValueError("CUDA device 0 is unavailable; use --device cpu for explicit fallback")
        RUNS.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("YOLO_CONFIG_DIR", str(RUNS))
        os.environ["YOLO_AUTOINSTALL"] = "false"
        from ultralytics import YOLO

        smoke = args.mode == "smoke"
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        run = RUNS / f"{args.mode}-{stamp}"
        run.mkdir(parents=True)
        dataset = run / "dataset.yaml"
        dataset.write_text(yaml.safe_dump(data), encoding="utf-8")
        options = dict(data=str(dataset), imgsz=320 if smoke else 640, batch=args.batch,
                       workers=args.workers, device=args.device, plots=True, half=False)
        validation = dict(options, conf=0.001, iou=0.7, max_det=300)
        training = dict(epochs=1 if smoke else 100, fraction=0.02 if smoke else 1.0,
                        seed=42, patience=20, deterministic=True, amp=False, save=True,
                        pretrained=True)
        provenance = {
            "mode": args.mode, "started_utc": stamp, "command": sys.argv,
            "python": sys.version, "platform": platform.platform(),
            "cpu": platform.processor() or platform.machine(), "logical_cpus": os.cpu_count(),
            "torch_cuda": torch.version.cuda,
            "gpu": torch.cuda.get_device_name(0) if args.device == "0" else None,
            "dataset_manifest_sha256": sha256(manifest),
            "source_yaml_sha256": sha256(args.data),
            "input_checkpoint": {"path": str(weights), "sha256": sha256(weights),
                                 "expected_source": None if args.mode == "validate" else PRETRAINED_URL},
            "validation_options": validation, "prediction_confidence": 0.25,
            "training_options": training if args.mode != "validate" else None,
        }
        with (run / "packages.txt").open("w", encoding="utf-8") as file:
            subprocess.run([sys.executable, "-m", "pip", "--disable-pip-version-check",
                            "list", "--format=freeze"], stdout=file, check=True)
        write_json(run / "provenance.json", provenance)
        print(f"Run directory: {run}", flush=True)
        model = YOLO(str(weights))
        if args.mode != "validate":
            if model.task != "detect" or len(model.names) != 80:
                raise ValueError("Expected pretrained YOLO11n detection weights with COCO classes")
            model.train(**options, **training, project=str(run), name="fit", exist_ok=True)
            checkpoints = [run / "fit" / "weights" / name for name in ("best.pt", "last.pt")]
            provenance["output_checkpoints"] = {
                path.name: {"path": str(path.relative_to(run)), "sha256": sha256(path)}
                for path in checkpoints
            }
            write_json(run / "provenance.json", provenance)
            model = YOLO(str(checkpoints[0]))
        validate(model, validation, run / "validation")
    except (OSError, ValueError, KeyError, ImportError, yaml.YAMLError) as exc:
        parser.exit(1, f"PCBGuard: {exc}\n")


if __name__ == "__main__":
    main()
