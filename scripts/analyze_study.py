"""Analyze completed pilot sessions against private validation labels, offline."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import sqlite3
from statistics import median

from evaluate_yolo11n import Box, labels, match, scores
from select_study import DATA, PLAN, digest, label_digest


def analyze(db, plan, data):
    if plan["split"] != "val" or digest(data / "split_manifest.csv") != plan["manifest_sha256"]:
        raise ValueError("Unexpected split or manifest checksum")
    with (data / "split_manifest.csv").open(newline="") as file:
        rows = {r["id"]: r for r in csv.DictReader(file) if r["split"] == "val" and r["source_split"] == "trainval"}
    assignments = plan["assignments"]
    ids = [r["original_id"] for r in assignments]
    if len(ids) != len(set(ids)) or any(key not in rows for key in ids):
        raise ValueError("Assignments must be unique validation IDs")
    if label_digest(data, assignments) != plan["labels_sha256"]:
        raise ValueError("Study scoring labels differ from the frozen plan")
    images = []
    for assignment in plan["assignments"]:
        key, condition = assignment["original_id"], assignment["condition"]
        row = rows[key]
        if row["yolo_label"] != f"labels/val/{key}.txt":
            raise ValueError("Unexpected ground-truth path")
        trial = db.execute("SELECT * FROM study_sessions WHERE original_id=?", (key,)).fetchone()
        result = dict(original_id=key, condition=condition, status=trial["status"] if trial else "unopened")
        images.append(result)
        if trial is None:
            continue
        if trial["condition"] != condition:
            raise ValueError("Recorded condition differs from plan")
        result.update(session_id=trial["id"], image_id=trial["image_id"], started_at=trial["started_at"],
                      completed_at=trial["completed_at"], uncertain=bool(trial["uncertain"]))
        if trial["status"] != "complete":
            continue
        events = db.execute("SELECT * FROM study_events WHERE session_id=? ORDER BY seq", (trial["id"],)).fetchall()
        annotations = db.execute("SELECT * FROM annotations WHERE image_id=? ORDER BY position", (trial["image_id"],)).fetchall()
        if ([e["seq"] for e in events] != list(range(1,trial["seq"]+1)) or events[-1]["kind"] != "complete"
                or sum(e["credited_ms"] for e in events) != trial["active_ms"] or len(annotations) != trial["final_count"]):
            raise ValueError(f"Inconsistent session records for {key}")
        final = [Box(b["class_id"], (b["x"],b["y"],b["x"]+b["width"],b["y"]+b["height"])) for b in annotations]
        truth = labels(data,row)
        tp, fp, fn = match(truth, final, 0)
        actions = Counter(e["kind"] for e in events)
        edited_ai_ids = {json.loads(e["payload"])["target"] for e in events if e["ai_edit"]}
        result.update(scores(len(tp),len(fp),len(fn)), active_ms=trial["active_ms"], final_boxes=len(final),
                      truth_boxes=len(truth), manual_draws=actions["draw"], accepted=actions["accept"],
                      rejected=actions["reject"], ai_edits=sum(e["ai_edit"] for e in events),
                      ai_boxes_edited=len(edited_ai_ids), deletions=actions["delete"], class_corrections=sum(e["class_change"] for e in events),
                      undo=actions["undo"], redo=actions["redo"], suggestions=actions["suggest"])
    arms = {}
    for arm in ("A","B"):
        assigned = [r for r in images if r["condition"] == arm]
        done = [r for r in assigned if r["status"] == "complete"]
        times = [r["active_ms"] for r in done if not r["uncertain"]]
        counts = {k:sum(r[k] for r in done) for k in ("tp","fp","fn","final_boxes","truth_boxes","manual_draws",
                  "accepted","rejected","ai_edits","ai_boxes_edited","deletions","class_corrections","undo","redo","suggestions")}
        arms[arm] = dict(assigned=len(assigned), completed=len(done), timing_eligible=len(times),
                         total_active_ms=sum(times) if times else None, median_image_ms=median(times) if times else None,
                         **counts, **{k:v for k,v in scores(counts["tp"],counts["fp"],counts["fn"]).items()
                                      if k not in counts})
    a,b = arms.values()
    savings = None
    if a["assigned"] == b["assigned"] and all(r["assigned"] == r["timing_eligible"] for r in arms.values()) and a["total_active_ms"]:
        savings = 100*(1-b["total_active_ms"]/a["total_active_ms"])
    return dict(conditions=arms, relative_time_savings_percent=savings, images=images)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--plan", type=Path, default=PLAN)
    args = parser.parse_args()
    with sqlite3.connect(args.database.resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        report = analyze(db, json.loads(args.plan.read_text()), args.data)
    args.output.mkdir(parents=True, exist_ok=False)
    report["plan_sha256"] = digest(args.plan)
    (args.output/"summary.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    with (args.output/"per-image.csv").open("w",newline="",encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(dict.fromkeys(k for row in report["images"] for k in row)))
        writer.writeheader()
        writer.writerows(report["images"])


if __name__ == "__main__":
    main()
