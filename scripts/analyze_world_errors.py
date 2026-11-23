"""Post-hoc read-only audit of YOLO-World pilot run 01. No detector is loaded."""
import argparse
from collections import Counter
import csv
from io import BytesIO
from itertools import combinations
import json
import math
from pathlib import Path
from zipfile import ZipFile

from PIL import Image, ImageDraw, ImageFont

import evaluate_world_pilot as pilot


RESULTS_SHA = "b68d75e155e1933449b5ac5b784c9fa76c1e3958fe98d2632413d761b0b81398"
CONFLICT_IOU = .85
LOCALIZATION_IOU = .25
RAW_FIELDS = ("model_index", "category_id", "confidence", "bbox")

# Visual review of the frozen pixels, keyed by domain, image and one-based proposal
# rank (P) or archive annotation ID (G). These observations never enter either policy.
NOTES = {
    ("animals", 2, "P3"): "Dog outline coincides with the matched black cat. The labeled dog is elsewhere.",
    ("animals", 3, "P2"): "A brown dog is visible beside the curb, away from the sole labeled foreground dog.",
    ("animals", 3, "P3"): "Box surrounds a seated person's legs and shoes. No distinct dog identifiable there.",
    ("animals", 3, "P4"): "Box spans two curbside dogs, including the brown dog in P2. Missing instances and grouping are plausible.",
    ("indoor", 5, "P1"): "Same handled vessel as the Bottle proposal. Cup is plausible in ordinary language; saved label is Bottle.",
    ("street", 2, "P3"): "Partial overlap with the claimed foreground car box. A light vehicle behind the blue pickup makes the intended instance ambiguous.",
    ("street", 3, "P2"): "A separate light-colored vehicle is visible behind the labeled car. Tiny overlap with the foreground GT.",
    ("street", 3, "P3"): "A vehicle is visible behind foliage and a tree, left of the labeled foreground car.",
    ("street", 4, "P2"): "Second Person box on the cyclist. Higher-confidence P1 already claimed G7.",
    ("street", 4, "P7"): "A distant vehicle-like front is visible away from the car labels. Too blurry for confident adjudication.",
    ("street", 4, "P8"): "Right-shifted relative to claimed G13. An adjacent figure makes a separate unlabeled person plausible.",
    ("street", 4, "G9"): "Small dark/red car in the background queue, adjacent to the matched car. No qualifying proposal.",
    ("street", 4, "G10"): "Light vehicle partly occluded in the same queue. Low resolution and neighboring vehicles are plausible factors.",
    ("street", 4, "G11"): "Farthest/leftmost of the three missed boxes in the queue, near a yellow obstruction. Smallest of the three.",
}
POSSIBLE_OMISSIONS = {("animals", 3, "P2"), ("animals", 3, "P4"), ("street", 3, "P2"),
                      ("street", 3, "P3"), ("street", 4, "P7")}


def raw(p):
    return {key: p[key] for key in RAW_FIELDS}


def replay(path, exports):
    pilot.checked(path, RESULTS_SHA)
    frozen = json.loads(path.read_bytes())
    datasets = pilot.read_pilot(exports)
    expected = {(domain, im["id"]) for domain, (_, doc, _) in datasets.items() for im in doc["images"]}
    rows = frozen["instances"]
    if len(rows) != len(expected) or {(r["domain"], r["image_id"]) for r in rows} != expected:
        raise ValueError("Frozen image membership differs from the archives")
    for row in rows:
        _, doc, info = datasets[row["domain"]]
        image_id = row["image_id"]
        im = next(i for i in doc["images"] if i["id"] == image_id)
        truth = [g for g in doc["annotations"] if g["image_id"] == image_id]
        if truth != row["truth"] or any(im[k] != row[k] for k in ("width", "height", "file_name")):
            raise ValueError("Frozen geometry differs from the archive")
        props = [raw(p) for p in row["predictions"]]
        if any(info["categories"][p["model_index"]]["id"] != p["category_id"] for p in props):
            raise ValueError("Prediction vocabulary differs from the archive")
        decisions, missed = pilot.match_image(truth, props)
        if decisions != row["predictions"] or missed != row["missed_ids"]:
            raise ValueError("Could not reproduce per-image matches")
    if pilot.summary(rows) != frozen["overall"] or frozen["overall"] != pilot.scores(22, 11, 3):
        raise ValueError("Could not reproduce the primary pilot")
    return rows, datasets


def overlap(a, b):
    return pilot.iou(pilot.corners(a), pilot.corners(b))


def best(box, candidates):
    """Highest positive IoU and ID. On ties keep the earliest item; zero has no ID."""
    value, key = max(((overlap(box, other), ident) for ident, other in candidates),
                     key=lambda v: v[0], default=(0., None))
    return value, key if value > 0 else None


def policies(proposals):
    """Only boxes, predicted labels and confidence are available to the policies."""
    pairs = []
    conflicts = {i: [] for i in proposals}
    for (i, p), (j, q) in combinations(proposals.items(), 2):
        value = overlap(p, q)
        warning = p["category_id"] != q["category_id"] and value >= CONFLICT_IOU
        pairs.append((i, j, value, warning))
        if warning:
            conflicts[i].append(j)
            conflicts[j].append(i)
    kept, removed = [], {}
    for i in sorted(proposals, key=lambda k: (-proposals[k]["confidence"], k)):
        keeper = next((j for j in kept if j in conflicts[i]), None)
        if keeper is None:
            kept.append(i)
        else:
            removed[i] = keeper
    return pairs, conflicts, removed


def category(same_gt, conflict, possible_omission):
    if same_gt >= pilot.MATCH_IOU:
        return "same-class duplicate"
    if conflict:
        return "conflicting class"
    if same_gt >= LOCALIZATION_IOU:
        return "localization"
    if possible_omission:
        return "possible missing/ambiguous GT"
    return "unmatched background"


def write_table(path, rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def detail_overlay(path, image, target, ident, row, names):
    """Same contextual crop in each panel so coincident outlines remain separable."""
    x, y, right, bottom = pilot.corners(target)
    margin = max(20., .65 * max(right-x, bottom-y))
    crop = (max(0, math.floor(x-margin)), max(0, math.floor(y-margin)),
            min(image.width, math.ceil(right+margin)), min(image.height, math.ceil(bottom+margin)))
    pixels = image.crop(crop)
    scale = min(400/pixels.width, 390/pixels.height)
    pixels = pixels.resize((round(pixels.width*scale), round(pixels.height*scale)), Image.Resampling.LANCZOS)
    truth = [(f"G{g['id']}", g) for g in row["truth"]]
    preds = [(f"P{i}", p) for i, p in enumerate(row["predictions"], 1)]
    panels = [("Saved ground truth", truth),
              ("Reviewed proposal" if ident.startswith("P") else "Original pixels",
               [(ident, target)] if ident.startswith("P") else []),
              ("Other proposals" if ident.startswith("P") else "All proposals",
               [(key, p) for key, p in preds if key != ident])]
    font = ImageFont.load_default(size=16)
    result = Image.new("RGB", (3*420, pixels.height+110+23*max(len(truth), len(preds))), "#182430")
    draw = ImageDraw.Draw(result)
    draw.text((10, 5), f"{row['domain']} / image {row['image_id']} / {ident}   |   original-pixel crop {crop}", font=font)
    for column, (title, boxes) in enumerate(panels):
        left = 10 + column*420
        draw.text((left, 34), title, font=font)
        panel = pixels.copy()
        pen = ImageDraw.Draw(panel)
        line = 0
        for key, box in boxes:
            a, b, c, d = pilot.corners(box)
            if a >= crop[2] or b >= crop[3] or c <= crop[0] or d <= crop[1]:
                continue
            color = "#ffd15a" if key == ident else "#5ad7ff" if key.startswith("G") else "#ff99ac"
            a, b, c, d = (max(0,(a-crop[0])*scale), max(0,(b-crop[1])*scale),
                           min(panel.width-1,(c-crop[0])*scale), min(panel.height-1,(d-crop[1])*scale))
            pen.rectangle((min(a,c), min(b,d), c,d), outline=color, width=2)
            pen.text((min(a,panel.width-25), min(b,panel.height-17)), key, fill=color,
                     stroke_width=1, stroke_fill="black", font=font)
            tag = (f"{box['confidence']:.3f} {box['outcome']}" if key.startswith("P")
                   else "missed" if box["id"] in row["missed_ids"] else "matched")
            draw.text((left, 66+pixels.height+23*line), f"{key}  {names[box['category_id']]}  {tag}", fill=color, font=font)
            line += 1
        result.paste(panel, (left, 60))
    result.save(path, quality=94)


def analyze(results, exports, out):
    rows, datasets = replay(results, exports)
    out.mkdir(parents=True, exist_ok=False)
    box_rows, pair_rows, filtered_rows = [], [], []
    reasons, flagged, removed_counts = Counter(), Counter(), Counter()
    for r in rows:
        domain, image_id = r["domain"], r["image_id"]
        prefix = dict(domain=domain, image_id=image_id)
        archive, doc, _ = datasets[domain]
        names = {c["id"]: c["name"] for c in doc["categories"]}
        props = dict(enumerate(r["predictions"], 1))
        pairs, conflicts, removed = policies({i: raw(p) for i, p in props.items()})
        rescored, missed = pilot.match_image(r["truth"], [raw(p) for i,p in props.items() if i not in removed])
        filtered_rows.append(dict(predictions=rescored, missed_ids=missed))
        for i,j,value,warning in pairs:
            pair_rows.append(dict(**prefix, p=i, class_p=names[props[i]["category_id"]], outcome_p=props[i]["outcome"],
                                  q=j, class_q=names[props[j]["category_id"]], outcome_q=props[j]["outcome"],
                                  proposal_iou=value, warn=warning))
        targets = [(f"P{i}", p, p["outcome"]) for i,p in props.items()]
        targets.extend((f"G{g['id']}", g, "FN") for g in r["truth"] if g["id"] in r["missed_ids"])
        if any(status != "TP" for _,_,status in targets):
            with ZipFile(archive) as z, Image.open(BytesIO(z.read(r["file_name"]))) as src:
                image = src.convert("RGB")
        for ident, box, status in targets:
            cls = box["category_id"]
            key = (domain, image_id, ident)
            x,y,w,h = box["bbox"]
            entry = dict(**prefix, id=ident, predicted_class=names[cls] if status != "FN" else None,
                         gt_class=names[cls] if status != "FP" else None, confidence=box.get("confidence"),
                         x=x, y=y, width=w, height=h, status=status, matched_gt_id=box.get("gt_id"),
                         match_iou=box.get("match_iou"))
            peers = [(f"P{i}",p) for i,p in props.items() if f"P{i}" != ident]
            for relation, same in (("same", True), ("different", False)):
                entry[f"max_{relation}_proposal_iou"], entry[f"nearest_{relation}_proposal"] = best(
                    box, [(k,p) for k,p in peers if (p["category_id"] == cls) == same])
            if status == "FN":
                entry["error_category"] = "missed object"
                entry["area_px2"] = w*h
                entry["image_area_pct"] = 100*w*h/(r["width"]*r["height"])
                entry["scaled_width_at_640"] = w*640/max(r["width"],r["height"])
                entry["scaled_height_at_640"] = h*640/max(r["width"],r["height"])
            else:
                i = int(ident[1:])
                for relation, same in (("same", True), ("different", False)):
                    entry[f"max_{relation}_gt_iou"], entry[f"nearest_{relation}_gt"] = best(
                        box, [(g["id"],g) for g in r["truth"] if (g["category_id"] == cls) == same])
                entry["max_gt_iou"] = max(entry["max_same_gt_iou"], entry["max_different_gt_iou"])
                entry["warning_peers"] = " ".join(f"P{j}" for j in conflicts[i])
                entry["suppressed_by"] = f"P{removed[i]}" if i in removed else None
                if conflicts[i]:
                    flagged[status] += 1
                if i in removed:
                    removed_counts[status] += 1
                entry["error_category"] = "matched" if status == "TP" else category(
                    entry["max_same_gt_iou"], bool(conflicts[i]), key in POSSIBLE_OMISSIONS)
                if status == "FP":
                    reasons[entry["error_category"]] += 1
            entry["review_notes"] = "" if status == "TP" else NOTES[key]
            if status != "TP":
                entry["overlay"] = f"{domain}-{image_id}-{ident}.jpg"
                detail_overlay(out / entry["overlay"], image, box, ident, r, names)
            box_rows.append(entry)
    write_table(out / "boxes.csv", box_rows)
    write_table(out / "errors.csv", [entry for entry in box_rows if entry["status"] != "TP"])
    write_table(out / "proposal-pairs.csv", pair_rows)
    baseline = pilot.summary(rows)
    filtered = pilot.summary(filtered_rows)
    report = dict(results_sha256=RESULTS_SHA, archive_sha256=pilot.ARCHIVES, conflict_iou=CONFLICT_IOU,
                  baseline=dict(proposals=baseline["tp"]+baseline["fp"], **baseline),
                  warning=dict(proposals=baseline["tp"]+baseline["fp"], **baseline, flagged=dict(flagged),
                               pairs=sum(p["warn"] for p in pair_rows)),
                  suppression=dict(proposals=filtered["tp"]+filtered["fp"], **filtered, removed=dict(removed_counts)),
                  fp_categories=dict(reasons))
    pilot.write_json(out / "summary.json", report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("reports/world-pilot/run-01/results.json"))
    parser.add_argument("--exports", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="New private directory under reports/")
    args = parser.parse_args()
    analyze(args.results, args.exports, args.out)
