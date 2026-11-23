"""Read-only post-study audit of the 24 frozen validation assignments."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
from statistics import median
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from PIL import Image, ImageDraw

from analyze_study import analyze
from audit_dataset import CLASS_NAMES, load_boxes
from evaluate_yolo11n import Box, iou, labels, scores
from select_study import DATA, PLAN, ROOT, digest

THRESHOLDS = (0.25, 0.50, 0.75)


def pair_boxes(truth, human, threshold, aware, method):
    """Return (human index, truth index) pairs. IoU ties keep label-file order."""
    if method not in ("greedy", "reverse", "maximum"):
        raise ValueError("Unknown matching method")
    neighbors = []
    for box in human:
        edges = [(i, iou(box.xyxy, g.xyxy)) for i, g in enumerate(truth)
                 if not aware or box.cls == g.cls]
        neighbors.append([i for i, overlap in sorted(edges, key=lambda e: -e[1])
                          if overlap >= threshold])
    owners = {}

    def assign(h, seen):
        for g in neighbors[h]:
            if g in seen:
                continue
            seen.add(g)
            if g not in owners or (method == "maximum" and assign(owners[g], seen)):
                owners[g] = h
                return True
        return False

    order = range(len(human))
    for h in reversed(order) if method == "reverse" else order:
        assign(h, set())
    return sorted((h, g) for g, h in owners.items())


def box_details(boxes, opposite, matches):
    details = []
    for i, box in enumerate(boxes):
        overlaps = [iou(box.xyxy, b.xyxy) for b in opposite]
        best = max(range(len(opposite)), key=overlaps.__getitem__, default=None)
        ratio = contained = None
        if best is not None and overlaps[best] > 0:
            x1,y1,x2,y2 = box.xyxy
            u1,v1,u2,v2 = opposite[best].xyxy
            ratio = (x2-x1)*(y2-y1) / ((u2-u1)*(v2-v1))
            contained = u1 <= x1 and v1 <= y1 and x2 <= u2 and y2 <= v2
        else:
            best = None
        partner = matches.get(i)
        details.append(dict(index=i, cls=box.cls, xyxy=box.xyxy, spatial_partner=partner,
                            matched_iou=overlaps[partner] if partner is not None else None,
                            nearest=best, area_ratio_to_nearest=ratio, inside_nearest=contained,
                            best_iou=max(overlaps, default=0),
                            best_same_class_iou=max((v for v,b in zip(overlaps, opposite)
                                                     if b.cls == box.cls), default=0)))
    return details


def inspect_image(truth, human):
    metrics = []
    for t in THRESHOLDS:
        for aware in (True, False):
            for method in ("greedy", "reverse", "maximum"):
                pairs = pair_boxes(truth, human, t, aware, method)
                tp = len(pairs)
                metrics.append(dict(iou=t, aware=aware, method=method,
                                    **scores(tp, len(human)-tp, len(truth)-tp)))
                if t == .50 and method == "greedy":
                    if aware:
                        primary = pairs
                    else:
                        spatial = pairs
    h2g = dict(spatial)
    g2h = {g:h for h,g in spatial}
    return dict(metrics=metrics, primary_pairs=primary, spatial_pairs=spatial,
                human=box_details(human, truth, h2g), truth=box_details(truth, human, g2h))


def aggregate(images):
    totals = defaultdict(Counter)
    matrix = [[0]*6 for _ in CLASS_NAMES]
    bins = {side:[0]*5 for side in ("human", "truth")}
    for image in images:
        for m in image["metrics"]:
            totals[m["iou"],m["aware"],m["method"]].update({k:m[k] for k in ("tp","fp","fn")})
        for h,g in image["spatial_pairs"]:
            matrix[image["truth"][g]["cls"]][image["human"][h]["cls"]] += 1
        for side in bins:
            for box in image[side]:
                if box["spatial_partner"] is None:
                    v = box["best_iou"]
                    band = 0 if v == 0 else 1 if v < .25 else 2 if v < .50 else 3 if v < .75 else 4
                    bins[side][band] += 1
    overlapping = [box for image in images for box in image["human"]
                   if box["spatial_partner"] is None and box["best_iou"] > 0]
    ratios = [box["area_ratio_to_nearest"] for box in overlapping]
    geometry = dict(count=len(ratios), smaller=sum(r < 1 for r in ratios),
                    below_half_area=sum(r < .5 for r in ratios),
                    contained=sum(b["inside_nearest"] for b in overlapping),
                    median_area_ratio=median(ratios) if ratios else None)
    return dict(overlapping_unmatched_human=geometry,
                metrics=[dict(iou=t, aware=a, method=m, **scores(**v))
                         for (t,a,m),v in totals.items()], confusion_truth_by_human=matrix,
                unmatched_spatial_best_iou=bins)


def overlay(folder, key, arm, tested, reference, record):
    width, height = tested.size
    canvas = Image.new("RGB", (width*3, height+58), "#16252d")
    draw = ImageDraw.Draw(canvas)
    draw.text((8,5), f"{arm}   {key}    |    Spatial IoU >= 0.50: green = same class, yellow = different class, pink = unmatched",
              fill="white")
    for panel, (name, image) in enumerate((("truth",tested),("human",tested),("reference",reference))):
        left = panel*width
        canvas.paste(image.convert("RGB"), (left,58))
        title = {"truth":"Ground truth on tested PCB", "human":"Confirmed annotations on tested PCB",
                 "reference":"Defect-free reference"}[name]
        draw.text((left+8,32), title, fill="white")
        if name == "reference":
            continue
        other = record["human" if name == "truth" else "truth"]
        for b in record[name]:
            partner = b["spatial_partner"]
            color = "#ff65b2" if partner is None else (
                "#6bed92" if other[partner]["cls"] == b["cls"] else "#ffd65b")
            x1,y1,x2,y2 = b["xyxy"]
            draw.rectangle((left+x1,58+y1,left+x2,58+y2), outline=color,width=2)
            label = f"{b['index']+1} {CLASS_NAMES[b['cls']]}"
            x = left+min(x1,width-draw.textlength(label)-3)
            y = 58+max(0,y1-15)
            draw.text((x,y), label, fill=color, stroke_width=2, stroke_fill="black")
    canvas.save(folder/f"{arm}-{key}.png")


def audit(db, data, raw, plan, previous, archive, out):
    reproduced = analyze(db, plan, data)
    if any(previous[k] != v for k,v in reproduced.items()):
        raise ValueError("Frozen study report differs from read-only reproduction")
    if any(s["completed"] != 12 or s["timing_eligible"] != 12 for s in reproduced["conditions"].values()):
        raise ValueError("Expected the final 24 completed timing-eligible trials")
    with (data/"split_manifest.csv").open(newline="") as file:
        manifest = {r["id"]:r for r in csv.DictReader(file) if r["split"] == "val"}
    coco = json.loads(archive.read("annotations.json"))
    if {c["id"]:c["name"] for c in coco["categories"]} != dict(enumerate(CLASS_NAMES,1)):
        raise ValueError("Unexpected COCO class mapping")
    exported = {Path(r["file_name"]).stem:r for r in coco["images"]}
    images = []
    for assignment, baseline in zip(plan["assignments"], reproduced["images"], strict=True):
        key, arm = assignment["original_id"], assignment["condition"]
        row = manifest[key]
        image_id = baseline["image_id"]
        meta = db.execute("SELECT width,height FROM images WHERE id=?", (image_id,)).fetchone()
        export = exported[image_id]
        tested, reference = (data/row[k+"_image"] for k in ("tested","reference"))
        if (digest(tested) != assignment["tested_sha256"] or digest(reference) != assignment["reference_sha256"]
                or hashlib.sha256(archive.read(export["file_name"])).hexdigest() != assignment["tested_sha256"]):
            raise ValueError(f"Image fingerprint differs for {key}")
        truth = labels(data, row)
        original = load_boxes(raw/row["source_annotation"], 640, 640)
        for (x1,y1,x2,y2,cls), g in zip(original, truth, strict=True):
            if cls != g.cls+1 or any(abs(a-b)>1e-5 for a,b in zip((x1,y1,x2,y2),g.xyxy)):
                raise ValueError(f"Raw DeepPCB class or coordinates differ for {key}")
        annotations = db.execute("SELECT * FROM annotations WHERE image_id=? ORDER BY position", (image_id,))
        human = []
        coco_boxes = [a for a in coco["annotations"] if a["image_id"] == export["id"]]
        for b, a in zip(annotations, coco_boxes, strict=True):
            x,y,w,h = (b[k] for k in ("x","y","width","height"))
            if (b["class_id"] not in range(6) or not (0 <= x < x+w <= 640 and 0 <= y < y+h <= 640)
                    or a["bbox"] != [x,y,w,h] or a["category_id"] != b["class_id"]+1):
                raise ValueError(f"Invalid or inconsistent saved annotation for {key}")
            human.append(Box(b["class_id"], (x,y,x+w,y+h)))
        record = inspect_image(truth,human)
        primary = next(m for m in record["metrics"] if m["iou"] == .5 and m["aware"] and m["method"] == "greedy")
        if any(primary[k] != baseline[k] for k in ("tp","fp","fn","precision","recall","f1")):
            raise ValueError(f"Diagnostic differs from frozen scoring for {key}")
        with Image.open(tested) as test, Image.open(reference) as ref:
            sizes = [tuple(meta),test.size,ref.size,(int(row["width"]),int(row["height"])),(export["width"],export["height"])]
            if any(size != (640,640) for size in sizes):
                raise ValueError(f"Image coordinate frame differs for {key}")
            overlay(out, key, arm, test, ref, record)
        images.append(dict(original_id=key, condition=arm, **record))
    return dict(class_order=CLASS_NAMES, iou_bins=["0","(0,.25)","[.25,.50)","[.50,.75)","[.75,1]"],
                conditions={a:aggregate([r for r in images if r["condition"]==a]) for a in "AB"}, images=images)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=ROOT/"storage/study-backups/pcbguard-final-completed.db")
    parser.add_argument("--coco", type=Path, default=ROOT/"storage/study-backups/pcbguard-final-coco.zip")
    parser.add_argument("--output", type=Path, default=ROOT/"reports/effort-diagnostic")
    args = parser.parse_args()
    prior = ROOT/"reports/effort-final"
    previous = json.loads((prior/"summary.json").read_text())
    if digest(PLAN) != previous["plan_sha256"]:
        raise ValueError("Frozen assignment checksum differs from published summary")
    with (prior/"per-image.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    expected = [{k:str(v) if v is not None else "" for k,v in r.items()} for r in previous["images"]]
    if rows != expected:
        raise ValueError("Published CSV and JSON differ")
    if args.output.exists():
        raise FileExistsError(f"Choose a fresh diagnostic output directory: {args.output}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as temp:
        staging = Path(temp)/"report"
        (staging/"overlays").mkdir(parents=True)
        uri = args.database.resolve().as_uri()+"?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db, ZipFile(args.coco) as archive:
            db.row_factory = sqlite3.Row
            report = audit(db, DATA, ROOT/"data/raw/DeepPCB/PCBData", json.loads(PLAN.read_text()),
                           previous, archive, staging/"overlays")
        inputs = (args.database, args.coco, PLAN, prior/"per-image.csv", prior/"summary.json")
        report["input_sha256"] = {p.name:digest(p) for p in inputs}
        (staging/"diagnostic.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
        with (staging/"metrics.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["condition","iou","aware","method","tp","fp","fn","precision","recall","f1"])
            writer.writeheader()
            for arm, results in report["conditions"].items():
                writer.writerows(dict(condition=arm, **m) for m in results["metrics"])
        staging.rename(args.output)


if __name__ == "__main__":
    main()
