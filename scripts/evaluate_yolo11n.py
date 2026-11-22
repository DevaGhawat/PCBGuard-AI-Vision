"""Select an operating point on validation, or evaluate a previously frozen point."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import random
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import NAMESPACE_URL, uuid5

import numpy as np
from PIL import Image, ImageDraw
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.app.inference import CLASSES, MODEL_SHA256, Detector, load_model
from backend.app.main import create_app
from audit_dataset import load_records, write_csv
from prepare_deeppcb import make_splits
from train_yolo11n import detection_metrics, sha256, write_json

COUNTS = {"train": 850, "val": 150, "test": 500}
GRID = (0.15, 0.25, 0.40, 0.55)
MATCH_IOU = 0.50
SEED = 42
REPETITIONS = 5
WARMUP = 5
PROTOCOL = {"matching": "confidence-descending, same class, highest unmatched IoU",
            "match_iou": MATCH_IOU, "nms_iou": 0.7, "max_det": 300, "imgsz": 640,
            "ap_conf_floor": 0.001, "ap_batch": 4, "device": "cpu", "seed": SEED,
            "confidence_grid": list(GRID), "selection": "max micro-F1, then recall, then lower cutoff"}


def verified_rows(root: Path, raw: Path, split: str) -> list[dict]:
    records = load_records(raw)  # Only the original split lists and path metadata.
    expected = make_splits(records, seed=SEED, validation=COUNTS["val"])
    with (root / "split_manifest.csv").open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    membership = {r["id"]: r["split"] for r in rows}
    if (len(membership) != len(rows) or membership != expected
            or Counter(membership.values()) != COUNTS):
        raise ValueError("Manifest differs from the official seed-42 split or expected counts")
    for row in rows:
        key, part = row["id"], row["split"]
        if (row["group"] != key.split("__")[0]
                or row["source_split"] != ("test" if part == "test" else "trainval")
                or row["tested_image"] != f"images/{part}/{key}.jpg"
                or row["yolo_label"] != f"labels/{part}/{key}.txt"):
            raise ValueError(f"Unexpected manifest path or provenance for {key}")
    for part in COUNTS:
        ids = {key for key in membership if membership[key] == part}
        for directory, suffix in (("images", ".jpg"), ("labels", ".txt")):
            folder = root / directory / part
            files = list(folder.glob(f"*{suffix}"))
            if ({p.stem for p in files} != ids or folder.resolve() != folder
                    or any(p.is_symlink() or not p.is_file() for p in files)):
                raise ValueError(f"Unexpected files under {folder}")
    return sorted((r for r in rows if r["split"] == split), key=lambda r: r["id"])


@dataclass(frozen=True)
class Box:
    cls: int
    xyxy: tuple[float, float, float, float]
    score: float = 1.0


def labels(root: Path, row: dict) -> list[Box]:
    boxes = []
    w, h = int(row["width"]), int(row["height"])
    for line in (root / row["yolo_label"]).read_text().splitlines():
        cls, x, y, bw, bh = map(float, line.split())
        xyxy = ((x-bw/2)*w, (y-bh/2)*h, (x+bw/2)*w, (y+bh/2)*h)
        if (cls not in range(len(CLASSES)) or not all(map(math.isfinite, xyxy))
                or not -1e-5 <= xyxy[0] < xyxy[2] <= w+1e-5
                or not -1e-5 <= xyxy[1] < xyxy[3] <= h+1e-5):
            raise ValueError(f"Invalid label for {row['id']}")
        boxes.append(Box(int(cls), xyxy))
    if len(boxes) != int(row["box_count"]):
        raise ValueError(f"Label count mismatch for {row['id']}")
    return boxes


def iou(a, b) -> float:
    intersection = max(0, min(a[2], b[2])-max(a[0], b[0])) * max(0, min(a[3], b[3])-max(a[1], b[1]))
    union = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - intersection
    return intersection / union


def match(truth: list[Box], predictions: list[Box], cutoff: float):
    remaining = dict(enumerate(truth))
    tp, fp = [], []
    for p in sorted(predictions, key=lambda b: -b.score):
        if p.score <= cutoff:  # Ultralytics NMS uses strict confidence > threshold.
            continue
        candidates = [(iou(p.xyxy, g.xyxy), idx) for idx, g in remaining.items() if g.cls == p.cls]
        overlap, idx = max(candidates, key=lambda item: item[0], default=(0, -1))
        if overlap >= MATCH_IOU:
            tp.append(p)
            del remaining[idx]
        else:
            fp.append(p)
    return tp, fp, list(remaining.values())


def scores(tp: int, fp: int, fn: int) -> dict:
    return dict(tp=tp, fp=fp, fn=fn, precision=tp/(tp+fp) if tp+fp else None,
                recall=tp/(tp+fn) if tp+fn else None, f1=2*tp/(2*tp+fp+fn) if tp+fp+fn else None)


def operating_point(samples: dict, cutoff: float):
    totals = np.zeros((len(CLASSES), 3), dtype=int)
    errors = {}
    for key, (truth, predictions) in samples.items():
        tp, fp, fn = match(truth, predictions, cutoff)
        for column, boxes in enumerate((tp, fp, fn)):
            for box in boxes:
                totals[box.cls, column] += 1
        errors[key] = (fp, fn)
    return {"confidence": cutoff, **scores(*totals.sum(axis=0).tolist()),
            "per_class": {name: scores(*row) for name, row in zip(CLASSES, totals.tolist())}}, errors


def select_cutoff(points: list[dict]) -> float:
    return max(points, key=lambda p: (p["f1"] or 0, p["recall"] or 0, -p["confidence"]))["confidence"]


def freeze_record(manifest_hash: str, confidence: float) -> dict:
    return {"selected_on": "val", "checkpoint_sha256": MODEL_SHA256,
            "manifest_sha256": manifest_hash, "confidence": confidence, "protocol": PROTOCOL}


def read_freeze(path: Path, manifest_hash: str) -> dict:
    frozen = json.loads(path.read_text(encoding="utf-8"))
    cutoff = frozen.get("confidence")
    if cutoff not in GRID or frozen != freeze_record(manifest_hash, cutoff):
        raise ValueError("Freeze does not match the verified checkpoint, manifest and evaluation protocol")
    return frozen


def save_failures(root: Path, split: str, errors: dict, output: Path) -> None:
    ranked = sorted(errors, key=lambda k: (-sum(map(len, errors[k])), k))
    for key in ranked[:5]:
        fp, fn = errors[key]
        if not fp and not fn:
            break
        with Image.open(root / "images" / split / f"{key}.jpg") as source:
            image = source.convert("RGB")
        width, height = image.size
        sheet = Image.new("RGB", (2*width, height + 40 + 18*max(len(fn), len(fp))), "#1b2329")
        draw = ImageDraw.Draw(sheet)
        for offset, title, boxes, color in ((0, "Missed labels", fn, "cyan"),
                                             (width, "Unmatched predictions", fp, "red")):
            sheet.paste(image, (offset, 26))
            draw.text((offset+8, 6), f"{title} ({len(boxes)})", fill="white")
            for n, box in enumerate(boxes, 1):
                x1, y1, x2, y2 = box.xyxy
                draw.rectangle((offset+x1, 26+y1, offset+x2, 26+y2), outline=color, width=2)
                draw.text((offset+x1, 26+y1), str(n), fill="white", stroke_width=1, stroke_fill="black")
                score = f"  confidence {box.score:.3f}" if offset else ""
                draw.text((offset+8, height+30+18*(n-1)), f"{n}. {CLASSES[box.cls]}{score}", fill="white")
        sheet.save(output / f"failure-{key}.png")


def latency(detector: Detector, root: Path, rows: list[dict], samples: dict, out: Path) -> dict:
    from fastapi.testclient import TestClient

    timings = []
    with TemporaryDirectory() as tmp:
        db = Path(tmp, "bench.db").as_posix()
        app = create_app(database_url=f"sqlite:///{db}", upload_dir=Path(tmp, "uploads"), detector=detector)
        with TestClient(app) as client:
            urls = {}
            for r in rows:
                with (root / r["tested_image"]).open("rb") as image:
                    response = client.post("/api/images", files={"image": ("pcb.jpg", image, "image/jpeg")})
                response.raise_for_status()
                urls[r["id"]] = "/api/images/" + response.json()["id"] + "/predict"
            for key in list(urls)[:WARMUP]:
                client.post(urls[key]).raise_for_status()
            for repeat in range(REPETITIONS):
                order = list(urls)
                random.Random(SEED + repeat).shuffle(order)
                for key in order:
                    start = perf_counter()
                    response = client.post(urls[key])
                    endpoint_ms = (perf_counter()-start)*1000
                    response.raise_for_status()
                    if repeat == 0:
                        expected = sorted((p.cls, p.xyxy, p.score) for p in samples[key][1]
                                          if p.score > detector.confidence)
                        actual = sorted((p["class_id"], (p["x"], p["y"], p["x"]+p["width"], p["y"]+p["height"]),
                                         p["confidence"]) for p in response.json()["predictions"])
                        if actual != expected:
                            raise ValueError(f"Endpoint and operating-point detections differ for {key}")
                    forward_ms = detector.model.predictor.results[0].speed["inference"]
                    timings.append(dict(id=key, repeat=repeat+1, forward_ms=forward_ms, endpoint_ms=endpoint_ms))
    write_csv(out / "latency.csv", timings, list(timings[0]))
    summary = {"warmup_calls": min(WARMUP, len(rows)), "repetitions": REPETITIONS, "samples": len(timings)}
    for field in ("forward_ms", "endpoint_ms"):
        median, p95 = np.percentile([r[field] for r in timings], [50, 95])
        summary[field] = {"median": float(median), "p95": float(p95)}
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("validation", "final-test"))
    parser.add_argument("--data", type=Path, default=ROOT / "data/processed/deeppcb")
    parser.add_argument("--raw", type=Path, default=ROOT / "data/raw/DeepPCB")
    parser.add_argument("--weights", type=Path, default=ROOT / "model_weights/best.pt")
    parser.add_argument("--freeze", type=Path, help="Reviewed validation freeze, required for final-test")
    args = parser.parse_args()
    final = args.mode == "final-test"
    if final != bool(args.freeze):
        parser.error("Only final-test takes and requires --freeze")
    root = args.data.resolve()
    split = "test" if final else "val"
    manifest_hash = sha256(root / "split_manifest.csv")
    frozen = read_freeze(args.freeze, manifest_hash) if final else None
    rows = verified_rows(root, args.raw, split)
    out = ROOT / "reports/evaluation" / (split + "-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    out.mkdir(parents=True)
    os.environ.setdefault("YOLO_CONFIG_DIR", str(out.parent))
    os.environ["YOLO_AUTOINSTALL"] = "false"
    import torch
    import ultralytics

    if ultralytics.__version__ != "8.3.230":
        raise ValueError("Install the pinned Ultralytics version from requirements-training.txt")
    grid = [frozen["confidence"]] if final else GRID
    detector = Detector(args.weights, confidence=min(grid))
    detector.model = load_model(args.weights)
    print(f"{split}: {len(rows)} verified images. Output: {out}", flush=True)
    paths = out / "evaluated-images.txt"
    paths.write_text("".join((root / r["tested_image"]).as_posix() + "\n" for r in rows), encoding="utf-8")
    dataset = {"path": root.as_posix(), "train": "images/train", "val": "images/val",
               "names": dict(enumerate(CLASSES)), split: paths.as_posix()}
    cfg = out / "dataset.yaml"
    cfg.write_text(yaml.safe_dump(dataset), encoding="utf-8")
    metrics = detector.model.val(data=str(cfg), split=split, imgsz=PROTOCOL["imgsz"], device=PROTOCOL["device"],
                                conf=PROTOCOL["ap_conf_floor"], iou=PROTOCOL["nms_iou"], max_det=PROTOCOL["max_det"],
                                batch=PROTOCOL["ap_batch"], workers=0, seed=SEED, half=False,
                                plots=False, project=str(out), name="ultralytics", verbose=False)
    samples = {}
    for row in rows:
        key = row["id"]
        result = detector.predict(uuid5(NAMESPACE_URL, key), root / row["tested_image"],
                                  int(row["width"]), int(row["height"]))
        samples[key] = (labels(root, row),
                        [Box(p.class_id, (p.x, p.y, p.x+p.width, p.y+p.height), p.confidence)
                         for p in result.predictions])
    class_counts = Counter(b.cls for truth, _ in samples.values() for b in truth)
    if metrics.nt_per_class.tolist() != [class_counts[i] for i in range(len(CLASSES))]:
        raise ValueError("Ultralytics and manifest label counts differ")
    points = []
    if not final:
        points = [operating_point(samples, cutoff)[0] for cutoff in grid]
        frozen = freeze_record(manifest_hash, select_cutoff(points))
    detector.confidence = frozen["confidence"]
    selected, errors = operating_point(samples, detector.confidence)
    save_failures(root, split, errors, out)
    counts = [dict(id=k, fp=len(fp), fn=len(fn), tp=len(samples[k][0])-len(fn)) for k, (fp, fn) in errors.items()]
    write_csv(out / "per-image.csv", counts, list(counts[0]))
    print(f"Operating point {detector.confidence}; benchmarking warmed endpoint", flush=True)
    timings = latency(detector, root, rows, samples, out)
    write_json(out / "results.json", {
        "split": split, "images": len(rows), "verified_counts": COUNTS, "freeze": frozen,
        "standard_ultralytics": detection_metrics(metrics), "operating_point": selected,
        "validation_grid": points, "latency": timings, "command": [sys.executable, *sys.argv],
        "python": sys.version, "torch": torch.__version__, "ultralytics": ultralytics.__version__,
        "platform": platform.platform(), "processor": platform.processor(), "torch_threads": torch.get_num_threads(),
    })
    if not final:
        write_json(out / "freeze.json", frozen)
    print(f"Completed {split}: {out / 'results.json'}")


if __name__ == "__main__":
    main()
