"""Generate the frozen A/B pilot order or prepare a pixels-only app bundle."""
import argparse
import csv
import hashlib
import json
import random
import shutil
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed/deeppcb"
PLAN = ROOT / "config/effort-study.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def label_digest(data, assignments):
    """Fingerprint the scored labels in fixed assignment order."""
    result = hashlib.sha256()
    for row in assignments:
        key = row["original_id"]
        result.update(f"{key} {digest(data / 'labels/val' / (key + '.txt'))}\n".encode())
    return result.hexdigest()


def select(data=DATA):
    with (data / "split_manifest.csv").open(newline="") as file:
        ids = sorted(r["id"] for r in csv.DictReader(file)
                     if r["split"] == "val" and r["source_split"] == "trainval")
    if len(set(ids)) != 150 or len(ids) != 150:
        raise ValueError("Expected 150 unique validation IDs")
    # The editor smoke test uses this image repeatedly.
    ids.remove("group00041__00041002")
    rng = random.Random(42)
    sample = rng.sample(ids, 24)
    counts = {key: Counter(int(line.split()[0]) for line in
              (data / "labels/val" / f"{key}.txt").read_text().splitlines()) for key in sample}
    best_score = None
    for _ in range(5000):
        rng.shuffle(sample)
        a = sum((counts[k] for k in sample[:12]), Counter())
        b = sum((counts[k] for k in sample[12:]), Counter())
        score = (abs(a.total()-b.total()), sum(abs(a[i]-b[i]) for i in range(6)))
        if best_score is None or score < best_score:
            best_score, arms = score, {"A": sample[:12], "B": sample[12:]}
    assignments = []
    for condition in "ABBA" * 6:
        key = arms[condition].pop()
        assignments.append(dict(original_id=key, condition=condition,
                                tested_sha256=digest(data / "images/val" / f"{key}.jpg"),
                                reference_sha256=digest(data / "references/val" / f"{key}.jpg")))
    return dict(seed=42, split="val", manifest_sha256=digest(data / "split_manifest.csv"),
                labels_sha256=label_digest(data, assignments), assignments=assignments)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("select", "bundle"))
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--plan", type=Path, default=PLAN)
    parser.add_argument("--output", type=Path, default=ROOT / "storage/study-inputs")
    args = parser.parse_args()
    plan = select(args.data)
    if args.mode == "select":
        with args.plan.open("x", encoding="utf-8") as file:
            json.dump(plan, file, indent=2)
            file.write("\n")
        return
    if plan != json.loads(args.plan.read_text()):
        raise ValueError("Selection or image bytes differ from the frozen plan")
    args.output.mkdir(parents=True, exist_ok=True)
    for row in plan["assignments"]:
        for kind, directory in (("tested", "images"), ("reference", "references")):
            key = row["original_id"]
            dest = args.output / f"{key}-{kind}.jpg"
            if dest.exists() and digest(dest) != row[f"{kind}_sha256"]:
                raise ValueError(f"Different existing study input: {dest}")
            if not dest.exists():
                shutil.copyfile(args.data / directory / "val" / f"{key}.jpg", dest)
    dest = args.output / "plan.json"
    if dest.exists() and json.loads(dest.read_text()) != plan:
        raise ValueError("Existing bundle has a different plan")
    if not dest.exists():
        shutil.copyfile(args.plan, dest)


if __name__ == "__main__":
    main()
