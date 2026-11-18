#!/usr/bin/env python3
"""Convert DeepPCB's official split to YOLO format without test leakage.

- Original trainval.txt (1,000 pairs) -> seeded, group-stratified 850/150.
- Original test.txt (500 pairs) -> held-out test, never used for tuning.
- Original labels 1..6 -> YOLO labels 0..5.
- Preserve test/reference pairs for the PCBGuard QA interface.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image

from audit_dataset import CLASS_NAMES, data_root, inspect, load_boxes, load_records


def make_splits(records, seed: int = 42, validation: int = 150):
    trainval = [r for r in records if r.original_split == "trainval"]
    test = [r for r in records if r.original_split == "test"]
    if not (0 < validation < len(trainval)):
        raise ValueError(f"Validation count must be in (0, {len(trainval)})")
    # Group-stratified allocation: keep board-group proportions reasonably similar.
    # Important: this is NOT a board-disjoint generalization test.
    grouped = defaultdict(list)
    for record in trainval:
        grouped[record.group].append(record)
    rng = random.Random(seed)
    quotas = {}
    remainders = []
    for group in sorted(grouped):
        rng.shuffle(grouped[group])
        raw_quota = validation * len(grouped[group]) / len(trainval)
        quotas[group] = int(raw_quota)
        remainders.append((raw_quota - quotas[group], group))
    remainder_count = validation - sum(quotas.values())
    # Tie-breaking is stable and seeded; initial group shuffle also uses seed.
    for _, group in sorted(remainders, key=lambda entry: (-entry[0], entry[1]))[:remainder_count]:
        quotas[group] += 1
    val_keys = {record.key for group in grouped for record in grouped[group][:quotas[group]]}
    split_by_key = {r.key: ("val" if r.key in val_keys else "train") for r in trainval}
    for r in test:
        if r.key in split_by_key:
            raise ValueError(f"Train/test manifest key overlap: {r.key}")
        split_by_key[r.key] = "test"
    if Counter(split_by_key.values()) != Counter({"train": len(trainval) - validation,
                                                   "val": validation, "test": len(test)}):
        raise AssertionError("Incorrect split sizes")
    return split_by_key


def convert_boxes(boxes, width: int, height: int) -> str:
    lines = []
    for x1, y1, x2, y2, original_class in boxes:
        # YOLO coordinates are normalized xywh, class indexes start at zero.
        xc = (x1 + x2) / (2 * width)
        yc = (y1 + y2) / (2 * height)
        w = (x2 - x1) / width
        h = (y2 - y1) / height
        lines.append(f"{original_class - 1} {xc:.8f} {yc:.8f} {w:.8f} {h:.8f}")
    return "\n".join(lines) + ("\n" if lines else "")


def convert(root: Path, output: Path, seed: int = 42,
            validation: int = 150, overwrite: bool = False) -> dict:
    root = data_root(root)
    output = output.expanduser().resolve()
    if output == root or output in root.parents or root in output.parents:
        raise ValueError("Output must be separate from the source dataset and its parent directories")
    if output.exists() and any(output.iterdir()):
        if not overwrite:
            raise FileExistsError(f"Output is not empty: {output}. Use --overwrite to replace it")
        shutil.rmtree(output)

    records = load_records(root)
    # Prevent silently training with incorrect annotations or missing image pairs.
    summary, _ = inspect(records, near_threshold=0, max_near_pairs=0)
    if summary["error_count"]:
        raise ValueError(f"Audit found {summary['error_count']} errors. Run audit_dataset.py first")
    if summary["exact_duplicate_cross_split_pairs"]:
        raise ValueError("Exact image duplicates across official train/test; investigate before preparation")

    split_by_key = make_splits(records, seed=seed, validation=validation)
    rows: list[dict[str, str | int]] = []
    for record in sorted(records, key=lambda r: (split_by_key[r.key], r.key)):
        split = split_by_key[record.key]
        tested_out = Path("images") / split / f"{record.key}.jpg"
        reference_out = Path("references") / split / f"{record.key}.jpg"
        label_out = Path("labels") / split / f"{record.key}.txt"
        for p in (tested_out, reference_out, label_out):
            (output / p).parent.mkdir(parents=True, exist_ok=True)
        with Image.open(record.tested) as image:
            width, height = image.size
        boxes = load_boxes(record.annotation, width, height)
        shutil.copy2(record.tested, output / tested_out)
        shutil.copy2(record.reference, output / reference_out)
        (output / label_out).write_text(convert_boxes(boxes, width, height), encoding="utf-8")
        rows.append({
            "id": record.key, "group": record.group, "source_split": record.original_split,
            "split": split, "tested_image": tested_out.as_posix(),
            "reference_image": reference_out.as_posix(),
            "yolo_label": label_out.as_posix(), "source_tested": record.tested_rel,
            "source_reference": record.reference_rel,
            "source_annotation": record.annotation_rel, "width": width,
            "height": height, "box_count": len(boxes),
        })

    names = "\n".join(f"  {idx}: {name}" for idx, name in enumerate(CLASS_NAMES))
    yaml = (f'path: "{output.as_posix()}"\ntrain: images/train\nval: images/val\n'
            f'test: images/test\nnc: 6\nnames:\n{names}\n')
    (output / "deeppcb.yaml").write_text(yaml, encoding="utf-8")
    columns = ["id", "group", "source_split", "split", "tested_image", "reference_image",
               "yolo_label", "source_tested", "source_reference", "source_annotation",
               "width", "height", "box_count"]
    with (output / "split_manifest.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    counts = Counter(row["split"] for row in rows)
    manifest = {
        "dataset_source": "https://github.com/tangsanli5201/DeepPCB",
        "source_split_policy": "Official trainval.txt/test.txt, no migration from official test",
        "validation_strategy": "Seeded board-group-stratified within official training data (NOT group-disjoint)",
        "seed": seed, "validation_count": validation,
        "split_counts": dict(sorted(counts.items())),
        "original_to_yolo_class_mapping": {
            str(i): {"yolo_id": i - 1, "name": CLASS_NAMES[i - 1]} for i in range(1, 7)
        },
        "records": rows,
    }
    (output / "split_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (output / "SOURCE_AND_LICENSE.txt").write_text(
        "Source: https://github.com/tangsanli5201/DeepPCB\n"
        "DeepPCB's README states that the dataset may only be used for research.\n"
        "Check permission before distributing these images publicly.\n",
        encoding="utf-8",
    )
    print("Prepared YOLO dataset:", dict(sorted(counts.items())))
    print("Configuration:", output / "deeppcb.yaml")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True,
                        help="DeepPCB repository root or PCBData directory")
    parser.add_argument("--output", type=Path, default=Path("data/processed/deeppcb"))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--validation", type=int, default=150)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    convert(args.root, args.output, seed=args.seed,
            validation=args.validation, overwrite=args.overwrite)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
