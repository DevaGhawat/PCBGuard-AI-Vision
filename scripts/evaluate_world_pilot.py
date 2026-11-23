"""Offline CPU evaluation of the three private PCBGuard COCO pilot exports."""
import argparse
from collections import Counter
from io import BytesIO
import hashlib
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import platform
from time import perf_counter
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from evaluate_yolo11n import iou, scores
from train_yolo11n import sha256, write_json
from backend.app.validate_coco import validate_archive


ARCHIVES = {
    "animals": "54d08ac0e5ddde84f3aad4e3ecf0f961f53c8e18fe23050a421b80df2d1cc5b7",
    "indoor": "53a12ecb7c581de95df70c22da1ab1c67be1c0e712caa921573abfc7c12c7aa8",
    "street": "b87fe4ed11eed1ac166839907207c85c7b857633db8918233c41964c0acc28c7",
}
WEIGHTS = {"yolov8s-worldv2.pt": "9b2c17ab6124a913e9b3a5c170617920d91b0f01111a8479da69f00e2cf27792",
           "ViT-B-32.pt": "40d365715913c9da98579312b702a82c18be219cc2a73407c4526f58eba950af"}
PREDICT = dict(device="cpu", imgsz=640, conf=0.25, iou=0.70, max_det=300,
               augment=False, half=False, verbose=False, save=False)
MATCH_IOU = 0.50
REPEATS = 3


def checked(path, expected):
    digest = sha256(path)
    if digest != expected:
        raise ValueError(f"Unexpected SHA-256 for {path.name}: {digest}")
    return dict(file=path.name, sha256=digest, bytes=path.stat().st_size)


def read_pilot(exports):
    datasets = {}
    for domain, expected in ARCHIVES.items():
        path = exports / f"{domain}-pilot-gt.zip"
        info = checked(path, expected)
        with ZipFile(path) as archive:
            doc = json.loads(archive.read("annotations.json"))
        categories = doc["categories"]
        names = [c["name"] for c in sorted(categories, key=lambda c: c["id"])]
        if not names or any(not isinstance(n, str) or not n.strip() for n in names) or len(set(names)) != len(names):
            raise ValueError("Missing or ambiguous category names")
        # The export validator expects the project's one-based COCO IDs in ID order.
        images, boxes = validate_archive(path, names)
        datasets[domain] = (path, doc, dict(**info, images=images, gt_boxes=boxes, categories=categories))
    if tuple(sum(data[2][k] for data in datasets.values()) for k in ("images", "gt_boxes")) != (15, 25):
        raise ValueError("Pilot membership changed")
    return datasets


def predictions(result, categories, size):
    names = [c["name"] for c in categories]
    reported = result.names
    if isinstance(reported, dict):
        reported = [reported[i] for i in range(len(reported))]
    if reported != names or result.orig_shape != size[::-1] or result.boxes is None:
        raise ValueError("Wrong active vocabulary, image dimensions or detection output")
    boxes = []
    for row in result.boxes.data.tolist():
        if len(row) != 6 or not all(map(math.isfinite, row)):
            raise ValueError("Invalid detection")
        x, y, right, bottom, confidence, slot = row
        if not (slot in range(len(names)) and PREDICT["conf"] < confidence <= 1 and
                0 <= x < right <= size[0] and 0 <= y < bottom <= size[1]):
            raise ValueError("Invalid category, confidence or original-image box")
        boxes.append(dict(model_index=int(slot), category_id=categories[int(slot)]["id"],
                          confidence=confidence, bbox=[x, y, right-x, bottom-y]))
    return boxes


def corners(box):
    x, y, w, h = box["bbox"]
    return x, y, x+w, y+h


def match_image(truth, proposals):
    remaining = {g["id"]: g for g in truth}
    decisions = []
    for p in sorted(proposals, key=lambda row: -row["confidence"]):
        overlaps = [(iou(corners(p), corners(g)), g["id"]) for g in truth if g["category_id"] == p["category_id"]]
        overlap, ident = max((v for v in overlaps if v[1] in remaining), default=(0., None),
                             key=lambda v: (v[0], -v[1]))
        best = max((v[0] for v in overlaps), default=0.)
        matched = overlap >= MATCH_IOU
        reason = "matched" if matched else ("duplicate" if best >= MATCH_IOU else
                                            "low IoU" if best > 0 else "no same-class overlap")
        decisions.append(dict(**p, outcome="TP" if matched else "FP", reason=reason,
                              gt_id=ident if matched else None, match_iou=overlap if matched else None,
                              best_same_class_iou=best))
        if matched:
            del remaining[ident]
    return decisions, list(remaining)


def summary(rows):
    tp = sum(p["outcome"] == "TP" for row in rows for p in row["predictions"])
    return scores(tp, sum(len(r["predictions"]) for r in rows)-tp, sum(len(r["missed_ids"]) for r in rows))


def category_scores(rows, categories):
    result = {}
    for c in categories:
        ident = c["id"]
        counts = Counter(p["outcome"] for r in rows for p in r["predictions"] if p["category_id"] == ident)
        missed = sum(g["category_id"] == ident and g["id"] in r["missed_ids"] for r in rows for g in r["truth"])
        result[c["name"]] = scores(counts["TP"], counts["FP"], missed)
    return result


def latency(rows):
    samples = [ms for r in rows for ms in r["warm_ms"]]
    return dict(calls=len(samples), images=len(rows), median_ms=float(np.median(samples)),
                p95_ms=float(np.percentile(samples, 95)))


def overlay(image, row, categories, path):
    names = {c["id"]: c["name"] for c in categories}
    photo = image.copy()
    photo.thumbnail((800, 600))
    scale_x, scale_y = photo.width/image.width, photo.height/image.height
    panels = []
    for title, boxes in [("Human ground truth", row["truth"]), ("YOLO-World suggestions", row["predictions"])]:
        panel = Image.new("RGB", (max(440, photo.width), photo.height+58+22*len(boxes)), "#17212c")
        panel.paste(photo, (0, 40))
        draw = ImageDraw.Draw(panel)
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 15)
        except OSError:
            font = ImageFont.load_default(size=15)
        draw.text((8, 8), f"{row['domain']} #{row['image_id']}  |  {title}", font=font)
        for index, box in enumerate(boxes, 1):
            if "confidence" in box:
                label = f"{box['outcome']} {box['confidence']:.2f}  {box['reason']} (IoU {box['best_same_class_iou']:.2f})"
                color = "#62ed91" if box["outcome"] == "TP" else "#ffaf50"
            else:
                label = "missed (FN)" if box["id"] in row["missed_ids"] else "matched"
                color = "#ff7790" if box["id"] in row["missed_ids"] else "#62cafa"
            x, y, right, bottom = corners(box)
            x, y = x*scale_x, 40+y*scale_y
            draw.rectangle((x, y, right*scale_x, 40+bottom*scale_y), outline=color, width=3)
            draw.text((x, max(40, y-16)), str(index), font=font, fill=color, stroke_width=2, stroke_fill="black")
            draw.text((8, photo.height+46+22*(index-1)), f"{index}. {names[box['category_id']]}  {label}",
                      font=font, fill=color)
        panels.append(panel)
    out = Image.new("RGB", (panels[0].width*2+8, max(p.height for p in panels)), "#17212c")
    out.paste(panels[0], (0, 0))
    out.paste(panels[1], (panels[0].width+8, 0))
    out.save(path, quality=92)


def run(exports, weights, out):
    datasets = read_pilot(exports)
    assets = [checked(weights / name, digest) for name, digest in WEIGHTS.items()]
    out.mkdir(parents=True, exist_ok=False)
    os.environ.update(YOLO_AUTOINSTALL="false", YOLO_OFFLINE="true")
    started = perf_counter()
    import torch
    from ultralytics import YOLOWorld
    from ultralytics.nn.text_model import CLIP

    torch.manual_seed(42)
    torch.set_num_threads(4)
    detector = YOLOWorld(str(weights / "yolov8s-worldv2.pt"))
    detector.model.clip_model = CLIP(str(weights / "ViT-B-32.pt"), device=torch.device("cpu"))
    load_ms = (perf_counter()-started)*1000
    data = dict(weights=assets, settings=PREDICT, match_iou=MATCH_IOU, repeats=REPEATS, seed=42,
                versions={p: version(p) for p in ("ultralytics","clip","torch","torchvision","numpy","Pillow","ftfy")},
                platform=platform.platform(), cpu=platform.processor(), load_threads=torch.get_num_threads(),
                python=platform.python_version(), model_import_load_ms=load_ms, datasets={}, instances=[])
    first = None
    fingerprints = set()
    for domain, (path, doc, info) in datasets.items():
        categories = doc["categories"]
        t = perf_counter()
        detector.set_classes([c["name"] for c in categories])
        prompt_ms = (perf_counter()-t)*1000
        fingerprint = hashlib.sha256(detector.model.txt_feats.detach().cpu().numpy().tobytes()).hexdigest()
        if fingerprint in fingerprints:
            raise RuntimeError("Distinct pilot vocabularies produced identical text features")
        fingerprints.add(fingerprint)
        probe = Image.new("RGB", (640, 640))
        t = perf_counter()
        detector.predict(probe, **PREDICT)
        first_call = (perf_counter()-t)*1000
        if first is None:
            data["cold_to_first_result_ms"] = (perf_counter()-started)*1000
        rows = []
        with ZipFile(path) as archive:
            for item in sorted(doc["images"], key=lambda im: im["id"]):
                with Image.open(BytesIO(archive.read(item["file_name"]))) as original:
                    image = original.convert("RGB")
                warm = []
                for rep in range(REPEATS):
                    t = perf_counter()
                    result, = detector.predict(image, **PREDICT)
                    warm.append((perf_counter()-t)*1000)
                    if rep == 0:
                        boxes = predictions(result, categories, image.size)
                if first is None:
                    first = (image.copy(), categories, boxes, fingerprint)
                truth = [g for g in doc["annotations"] if g["image_id"] == item["id"]]
                decisions, missed = match_image(truth, boxes)
                row = dict(domain=domain, image_id=item["id"], file_name=item["file_name"], width=image.width,
                           height=image.height, truth=truth, predictions=decisions, missed_ids=missed, warm_ms=warm)
                rows.append(row)
                overlay(image, row, categories, out / f"{domain}-{item['id']:02}.jpg")
        data["datasets"][domain] = dict(**info, scores=summary(rows), per_category=category_scores(rows, categories),
                                        warm=latency(rows), predict_threads=torch.get_num_threads(),
                                        prompt_ms=prompt_ms, first_probe_ms=first_call,
                                        text_features_sha256=fingerprint)
        data["instances"].extend(rows)
        checked(path, ARCHIVES[domain])

    image, categories, original_boxes, original_features = first
    detector.set_classes([c["name"] for c in categories])
    result, = detector.predict(image, **PREDICT)
    replay = predictions(result, categories, image.size)
    if replay != original_boxes or hashlib.sha256(detector.model.txt_feats.detach().cpu().numpy().tobytes()).hexdigest() != original_features:
        raise RuntimeError("Animal vocabulary replay changed predictions or embeddings")
    data.update(vocabulary_replay="exact", overall=summary(data["instances"]), warm=latency(data["instances"]))
    write_json(out / "results.json", data)
    print(json.dumps({key: data[key] for key in ("overall", "warm", "cold_to_first_result_ms")}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exports", type=Path, required=True)
    parser.add_argument("--weights", type=Path, default=Path("model_weights"))
    parser.add_argument("--out", type=Path, required=True, help="New private report directory")
    args = parser.parse_args()
    run(args.exports, args.weights, args.out)
