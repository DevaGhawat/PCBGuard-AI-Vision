"""Verify the Stage 0 conversion and render 20 train/val overlays for review."""
import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image, ImageDraw

from audit_dataset import load_boxes, load_records, sha256_file
from prepare_deeppcb import make_splits


def main() -> None:
    source = load_records(Path("data/raw/DeepPCB"))
    output = Path("data/processed/deeppcb")
    report = Path("reports/data_audit")
    manifest = json.loads((output / "split_manifest.json").read_text())
    rows = {row["id"]: row for row in manifest["records"]}
    expected = make_splits(source, seed=42, validation=150)
    assert manifest["seed"] == 42
    assert len(rows) == len(manifest["records"]) == len(source) == 1500
    assert {key: row["split"] for key, row in rows.items()} == expected
    assert Counter(expected.values()) == {"train": 850, "val": 150, "test": 500}
    assert {key for key in rows if rows[key]["split"] == "test"} == {
        record.key for record in source if record.original_split == "test"
    }

    rng = random.Random(42)
    sample = sorted(
        rng.sample(sorted(key for key in rows if expected[key] == "train"), 10)
        + rng.sample(sorted(key for key in rows if expected[key] == "val"), 10)
    )
    sheets = [Image.new("RGB", (1200, 1280), "white") for _ in range(2)]
    hashes = defaultdict(list)
    counts = defaultdict(Counter)
    for record in source:
        row = rows[record.key]
        tested = output / row["tested_image"]
        for role, original, converted in (
            ("tested", record.tested, tested),
            ("reference", record.reference, output / row["reference_image"]),
        ):
            digest = sha256_file(original)
            assert digest == sha256_file(converted), (record.key, role)
            hashes[digest].append((record.key, role, row["split"]))
        width, height = row["width"], row["height"]
        original_boxes = load_boxes(record.annotation, width, height)
        converted_boxes = (output / row["yolo_label"]).read_text().splitlines()
        assert len(original_boxes) == len(converted_boxes) == row["box_count"]
        with Image.open(tested) as image:
            assert image.size == (width, height)
            overlay = image.convert("RGB") if record.key in sample else None
        for original, converted in zip(original_boxes, converted_boxes):
            class_id, xc, yc, w, h = converted.split()
            xc, yc, w, h = map(float, (xc, yc, w, h))
            assert all(0 <= value <= 1 for value in (xc, yc, w, h))
            assert w > 0 and h > 0
            assert int(class_id) == original[4] - 1
            corners = ((xc - w / 2) * width, (yc - h / 2) * height,
                       (xc + w / 2) * width, (yc + h / 2) * height)
            assert all(math.isclose(a, b, abs_tol=1e-5) for a, b in zip(corners, original[:4]))
            counts[row["split"]][class_id] += 1
            if overlay is not None:
                draw = ImageDraw.Draw(overlay)
                draw.rectangle(corners, outline="yellow", width=3)
                draw.text((corners[0], max(0, corners[1] - 12)), class_id, fill="cyan",
                          stroke_width=1, stroke_fill="black")
        if overlay is not None:
            page, cell = divmod(sample.index(record.key), 10)
            x, y = (cell % 4) * 300, (cell // 4) * 320
            sheets[page].paste(overlay.resize((300, 300)), (x, y + 20))
            ImageDraw.Draw(sheets[page]).text((x + 5, y + 4), f"{record.key} {row['split']}", fill="black")

    for index, sheet in enumerate(sheets, 1):
        sheet.crop((0, 0, 1200, 960)).save(report / f"yolo_samples_{index}.png")
    duplicates = {digest: entries for digest, entries in hashes.items() if len(entries) > 1}
    (report / "exact_image_groups.json").write_text(json.dumps(duplicates, indent=2))
    result = {"split_counts": dict(Counter(expected.values())), "yolo_class_counts": counts,
              "exact_image_groups_all_roles": len(duplicates), "visual_sample_ids": sample}
    (report / "conversion_verification.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
