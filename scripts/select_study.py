"""Generate the frozen A/B pilot order or prepare a pixels-only app bundle."""
import argparse
import csv
import hashlib
import json
import random
import shutil
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed/deeppcb"
PLAN = ROOT / "config/effort-study.json"

WARMUP_ID = "group00041__00041002"
# Frozen from development visualizations and the two images viewed during human practice.
EXCLUDED = (
    "group00041__00041002",
    "group00041__00041003",
    "group00041__00041005",
    "group00041__00041013",
    "group00041__00041015",
    "group00041__00041030",
    "group00041__00041042",
    "group00041__00041044",
    "group00041__00041045",
    "group00041__00041047",
    "group00041__00041064",
    "group00041__00041066",
    "group00041__00041076",
    "group00041__00041101",
    "group00041__00041110",
    "group00041__00041111",
    "group00041__00041121",
    "group00041__00041126",
    "group00041__00041128",
    "group00041__00041130",
    "group00041__00041136",
    "group00041__00041158",
    "group00041__00041159",
    "group00041__00041162",
    "group13000__13000022",
    "group13000__13000028",
    "group13000__13000135",
    "group13000__13000169",
    "group13000__13000180",
    "group13000__13000194",
    "group20085__20085161",
    "group44000__44000096",
    "group44000__44000103",
    "group77000__77000081",
    "group92000__92000055",
)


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
        rows = sorted((r for r in csv.DictReader(file)
                       if r["split"] == "val" and r["source_split"] == "trainval"), key=lambda r: r["id"])
    ids = {r["id"] for r in rows}
    if len(ids) != 150 or len(rows) != 150 or not set(EXCLUDED) <= ids:
        raise ValueError("Expected 150 unique validation IDs including all frozen exclusions")
    groups = defaultdict(list)
    counts = {}
    for row in rows:
        key = row["id"]
        if key in EXCLUDED:
            continue
        groups[row["group"]].append(key)
        counts[key] = Counter(int(line.split()[0]) for line in
                              (data / "labels/val" / f"{key}.txt").read_text().splitlines())

    # One pair per board, then fill the largest deficit from its eligible-pool share.
    quotas = {g: 1 for g in sorted(groups)}
    if len(quotas) > 12 or any(len(groups[g]) < 2 for g in quotas):
        raise ValueError("Cannot represent every board in both arms")
    while sum(quotas.values()) < 12:
        available = [g for g in quotas if 2 * (quotas[g] + 1) <= len(groups[g])]
        if not available:
            raise ValueError("Insufficient disjoint board-matched pairs")
        group = max(available, key=lambda g: 12 * len(groups[g]) - quotas[g] * len(counts))
        quotas[group] += 1

    rng = random.Random(42)
    best_score = None
    for _ in range(25000):
        arms = {"A": [], "B": []}
        for group, quota in quotas.items():
            draw = rng.sample(groups[group], 2 * quota)
            arms["A"].extend(draw[:quota])
            arms["B"].extend(draw[quota:])
        a, b = (sum((counts[key] for key in arm), Counter()) for arm in arms.values())
        differences = [abs(a[i] - b[i]) for i in range(6)]
        score = (abs(a.total() - b.total()), sum(differences), max(differences))
        if best_score is None or score < best_score:
            best_score, best_arms = score, arms
    for arm in best_arms.values():
        rng.shuffle(arm)
    assignments = []
    for condition in "ABBA" * 6:
        key = best_arms[condition].pop()
        assignments.append(dict(original_id=key, condition=condition,
                                tested_sha256=digest(data / "images/val" / f"{key}.jpg"),
                                reference_sha256=digest(data / "references/val" / f"{key}.jpg")))
    return dict(seed=42, split="val", manifest_sha256=digest(data / "split_manifest.csv"),
                excluded_ids=list(EXCLUDED), warmup=dict(original_id=WARMUP_ID,
                tested_sha256=digest(data / "images/val" / f"{WARMUP_ID}.jpg")),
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
    dest = args.output / "plan.json"
    if dest.exists() and json.loads(dest.read_text()) != plan:
        raise ValueError("Existing bundle has a different plan; preserve it and use a fresh directory")
    for row in [*plan["assignments"], plan["warmup"]]:
        for kind, directory in (("tested", "images"), ("reference", "references")):
            if f"{kind}_sha256" not in row:
                continue
            key = row["original_id"]
            dest = args.output / f"{key}-{kind}.jpg"
            if dest.exists() and digest(dest) != row[f"{kind}_sha256"]:
                raise ValueError(f"Different existing study input: {dest}")
            if not dest.exists():
                shutil.copyfile(args.data / directory / "val" / f"{key}.jpg", dest)
    dest = args.output / "plan.json"
    if not dest.exists():
        shutil.copyfile(args.plan, dest)


if __name__ == "__main__":
    main()
