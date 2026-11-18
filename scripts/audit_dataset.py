#!/usr/bin/env python3
"""Audit the *original* DeepPCB repository before converting to YOLO.

Official manifest paths omit the on-disk '_test' / '_temp' image suffixes.
This script resolves both members of each image pair, validates labels,
measures label distributions, and screens cross-split duplicates.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError

CLASS_NAMES = ("open", "short", "mousebite", "spur", "copper", "pin-hole")
EXPECTED_COUNTS = {"trainval": 1000, "test": 500}


@dataclass(frozen=True)
class Record:
    key: str
    group: str
    original_split: str
    tested: Path
    reference: Path
    annotation: Path
    tested_rel: str
    reference_rel: str
    annotation_rel: str


def data_root(path: Path) -> Path:
    path = path.expanduser().resolve()
    root = path if (path / "trainval.txt").is_file() else path / "PCBData"
    if not (root / "trainval.txt").is_file() or not (root / "test.txt").is_file():
        raise FileNotFoundError(
            f"Cannot find PCBData/trainval.txt and PCBData/test.txt under {path}"
        )
    return root


def _safe_manifest_path(root: Path, value: str) -> Path:
    # Manifest is external input; refuse path traversal rather than reading arbitrary files.
    relative = Path(value.replace("\\", "/"))
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"Unsafe manifest path: {value}")
    return root / relative


def load_records(root: Path) -> list[Record]:
    root = data_root(root)
    records: list[Record] = []
    seen: set[tuple[str, str]] = set()
    for split in ("trainval", "test"):
        for line_no, line in enumerate((root / f"{split}.txt").read_text().splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) != 2:
                raise ValueError(f"{split}.txt:{line_no}: expected image and label paths")
            listed_img, listed_ann = parts
            listed = _safe_manifest_path(root, listed_img)
            annotation = _safe_manifest_path(root, listed_ann)
            base = listed.stem
            if base.endswith("_test") or base.endswith("_temp"):
                base = base.rsplit("_", 1)[0]
            tested = listed.with_name(f"{base}_test{listed.suffix}")
            reference = listed.with_name(f"{base}_temp{listed.suffix}")
            # Some repackaged variants refer directly to tested files.
            if not tested.is_file() and listed.is_file() and listed.name.endswith("_test" + listed.suffix):
                tested = listed
            key = f"{listed.parent.parent.name}__{base}"
            if (split, key) in seen:
                raise ValueError(f"Duplicate manifest entry in {split}: {key}")
            seen.add((split, key))
            records.append(
                Record(
                    key=key, group=listed.parent.parent.name,
                    original_split=split, tested=tested, reference=reference,
                    annotation=annotation,
                    tested_rel=tested.relative_to(root).as_posix(),
                    reference_rel=reference.relative_to(root).as_posix(),
                    annotation_rel=annotation.relative_to(root).as_posix(),
                )
            )
    return records


def load_boxes(path: Path, width: int, height: int) -> list[tuple[int, int, int, int, int]]:
    """Return (x1,y1,x2,y2,original_class), fail instead of clipping bad labels."""
    result: list[tuple[int, int, int, int, int]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        fields = [x for x in re.split(r"[\s,]+", line) if x]
        if len(fields) != 5:
            raise ValueError(f"{path}:{line_no}: expected 5 fields, got {len(fields)}")
        try:
            x1, y1, x2, y2, class_id = (int(float(x)) for x in fields)
            if any(float(x) != int(float(x)) for x in fields):
                raise ValueError("non-integer coordinate/class")
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"{path}:{line_no}: invalid integer values: {line}") from exc
        if class_id not in range(1, 7):
            raise ValueError(f"{path}:{line_no}: invalid class {class_id}, expected 1..6")
        if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
            raise ValueError(
                f"{path}:{line_no}: box {(x1,y1,x2,y2)} out of {width}x{height} bounds"
            )
        result.append((x1, y1, x2, y2, class_id))
    return result


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def dhash(path: Path) -> int:
    """64-bit difference hash; candidate detection, NOT evidence of data leakage."""
    with Image.open(path) as img:
        pixels = list(img.convert("L").resize((9, 8), Image.Resampling.LANCZOS).tobytes())
    result = 0
    for row in range(8):
        for col in range(8):
            result = (result << 1) | int(pixels[row * 9 + col] > pixels[row * 9 + col + 1])
    return result


def inspect(records: list[Record], near_threshold: int = 4,
            max_near_pairs: int = 200) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    issues: list[dict[str, Any]] = []
    details: list[dict[str, Any]] = []
    class_counts: dict[str, Counter[int]] = defaultdict(Counter)
    groups: dict[str, Counter[str]] = defaultdict(Counter)
    hash_data: list[tuple[Record, str, int]] = []

    ids_by_split = defaultdict(set)
    for record in records:
        ids_by_split[record.original_split].add(record.key)
        groups[record.original_split][record.group] += 1
        for role, path in (("tested", record.tested), ("reference", record.reference),
                           ("annotation", record.annotation)):
            if not path.is_file():
                issues.append({"severity": "error", "key": record.key,
                               "problem": f"missing_{role}", "details": str(path)})
        if not all(path.is_file() for path in (record.tested, record.reference, record.annotation)):
            continue
        try:
            with Image.open(record.tested) as im:
                im.load()
                width, height = im.size
            with Image.open(record.reference) as im:
                im.load()
                ref_size = im.size
            if ref_size != (width, height):
                raise ValueError(f"reference is {ref_size}, tested is {(width,height)}")
            if (width, height) != (640, 640):
                issues.append({"severity": "warning", "key": record.key,
                               "problem": "unexpected_dimensions", "details": f"{width}x{height}"})
            boxes = load_boxes(record.annotation, width, height)
            class_counts[record.original_split].update(box[4] for box in boxes)
            if not boxes:
                issues.append({"severity": "warning", "key": record.key,
                               "problem": "empty_annotations", "details": "no boxes"})
            details.append({"key": record.key, "split": record.original_split,
                            "group": record.group, "width": width, "height": height,
                            "boxes": len(boxes), "tested": record.tested_rel,
                            "reference": record.reference_rel,
                            "annotation": record.annotation_rel})
            hash_data.append((record, sha256_file(record.tested), dhash(record.tested)))
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            issues.append({"severity": "error", "key": record.key,
                           "problem": "invalid_image_or_label", "details": str(exc)})

    exact: list[dict[str, Any]] = []
    near: list[dict[str, Any]] = []
    train_hashes = [item for item in hash_data if item[0].original_split == "trainval"]
    test_hashes = [item for item in hash_data if item[0].original_split == "test"]
    train_by_sha = defaultdict(list)
    for record, digest, fingerprint in train_hashes:
        train_by_sha[digest].append(record)
    for record, digest, fingerprint in test_hashes:
        for train_record in train_by_sha.get(digest, ()):
            exact.append({"train_key": train_record.key, "test_key": record.key})

    near_count = 0
    # 1,000 x 500 comparisons are modest; show only nearest candidate pairs.
    for test_record, digest, fingerprint in test_hashes:
        for train_record, train_digest, train_fingerprint in train_hashes:
            if digest == train_digest:
                continue
            distance = (fingerprint ^ train_fingerprint).bit_count()
            if distance <= near_threshold:
                near_count += 1
                if len(near) < max_near_pairs:
                    near.append({"train_key": train_record.key, "test_key": test_record.key,
                                 "hamming_distance": distance})

    overlaps = sorted(ids_by_split["trainval"] & ids_by_split["test"])
    if overlaps:
        issues.append({"severity": "error", "key": "", "problem": "split_identifier_overlap",
                       "details": f"{len(overlaps)} overlapping keys"})
    if exact:
        issues.append({"severity": "warning", "key": "", "problem": "cross_split_exact_duplicates",
                       "details": f"{len(exact)} pairs (review and exclude before training)"})
    for split, expected in EXPECTED_COUNTS.items():
        observed = sum(r.original_split == split for r in records)
        if observed != expected:
            issues.append({"severity": "warning", "key": "", "problem": "nonstandard_split_size",
                           "details": f"{split}: observed {observed}, published {expected}"})

    summary = {
        "records_total": len(records),
        "record_counts": {split: sum(r.original_split == split for r in records)
                          for split in EXPECTED_COUNTS},
        "validated_records": len(details),
        "class_counts_original_1_to_6": {
            split: {CLASS_NAMES[i - 1]: count.get(i, 0) for i in range(1, 7)}
            for split, count in class_counts.items()
        },
        "group_counts": {split: dict(c) for split, c in groups.items()},
        "groups_shared_by_official_train_and_test": sorted(
            set(groups["trainval"]) & set(groups["test"])
        ),
        "exact_duplicate_cross_split_pairs": len(exact),
        "near_duplicate_cross_split_candidate_pairs": near_count,
        "near_duplicate_threshold_hamming": near_threshold,
        "near_duplicate_pairs_output_truncated": near_count > max_near_pairs,
        "error_count": sum(i["severity"] == "error" for i in issues),
        "warning_count": sum(i["severity"] == "warning" for i in issues),
        "interpretation": "dHash near-matches and shared groups are screening signals, not proof of leakage. Inspect flagged image pairs visually."
    }
    return summary, {"issues": issues, "records": details, "exact_duplicates": exact,
                     "near_duplicates": near}


def write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True,
                        help="DeepPCB repository root or its PCBData directory")
    parser.add_argument("--output", type=Path, default=Path("reports/data_audit"))
    parser.add_argument("--near-threshold", type=int, default=4,
                        help="dHash Hamming distance threshold for candidate pairs")
    parser.add_argument("--max-near-pairs", type=int, default=200)
    args = parser.parse_args()
    if not 0 <= args.near_threshold <= 64:
        parser.error("--near-threshold must be between 0 and 64")
    records = load_records(args.root)
    summary, data = inspect(records, args.near_threshold, args.max_near_pairs)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2))
    write_csv(args.output / "issues.csv", data["issues"],
              ["severity", "key", "problem", "details"])
    write_csv(args.output / "image_inventory.csv", data["records"],
              ["key", "split", "group", "width", "height", "boxes", "tested", "reference", "annotation"])
    write_csv(args.output / "exact_duplicates.csv", data["exact_duplicates"],
              ["train_key", "test_key"])
    write_csv(args.output / "near_duplicate_candidates.csv", data["near_duplicates"],
              ["train_key", "test_key", "hamming_distance"])
    print(json.dumps(summary, indent=2))
    print(f"Audit files saved to {args.output.resolve()}")
    return 2 if summary["error_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
