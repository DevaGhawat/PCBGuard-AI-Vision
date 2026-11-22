import csv
import json
from pathlib import Path
import sys

import pytest

pytest.importorskip("yaml")
pytest.importorskip("numpy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import evaluate_yolo11n as ev


def test_operating_point_duplicate_class_iou_and_confidence_boundaries():
    truth = [ev.Box(0, (0, 0, 2, 1)), ev.Box(1, (4, 4, 6, 6))]
    first = ev.Box(0, (0, 0, 1, 1), .9)  # IoU exactly .50
    duplicate = ev.Box(0, truth[0].xyxy, .8)
    wrong = ev.Box(2, truth[1].xyxy, .7)
    boundary = ev.Box(1, truth[1].xyxy, .25)
    predictions = [duplicate, wrong, boundary, first]
    assert ev.match(truth, predictions, .25) == ([first], [duplicate, wrong], [truth[1]])
    samples = {"one": (truth, predictions), "empty": ([], []), "miss": ([truth[1]], [])}
    point, _ = ev.operating_point(samples, .25)
    assert (point["tp"], point["fp"], point["fn"]) == (1, 2, 2)
    assert point["precision"] == point["recall"] == pytest.approx(1/3)
    assert point["per_class"]["pin-hole"]["recall"] is None


def test_selection_and_frozen_protocol(tmp_path):
    points = [dict(confidence=t, f1=f, recall=r) for t, f, r in
              [(.15, .8, 1), (.25, .9, .81), (.4, .9, .81), (.55, .9, .8)]]
    assert ev.select_cutoff(points) == .25
    path = tmp_path / "freeze.json"
    frozen = ev.freeze_record("manifest", .25)
    path.write_text(json.dumps(frozen))
    assert ev.read_freeze(path, "manifest") == frozen
    with pytest.raises(ValueError, match="Freeze"):
        ev.read_freeze(path, "different manifest")
    path.write_text(json.dumps({**frozen, "checkpoint_sha256": "different checkpoint"}))
    with pytest.raises(ValueError, match="Freeze"):
        ev.read_freeze(path, "manifest")


def test_membership_replays_official_lists_and_rejects_swapped_rows(tmp_path, monkeypatch):
    counts = {"train": 2, "val": 1, "test": 1}
    monkeypatch.setattr(ev, "COUNTS", counts)
    raw = tmp_path / "raw"
    raw.mkdir()
    lines = [f"group/board/{n}.jpg group/label/{n}.txt\n" for n in range(4)]
    (raw / "trainval.txt").write_text("".join(lines[:3]))
    (raw / "test.txt").write_text(lines[3])
    rows = []
    for key, split in ev.make_splits(ev.load_records(raw), 42, 1).items():
        image, label = f"images/{split}/{key}.jpg", f"labels/{split}/{key}.txt"
        for name in (image, label):
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).touch()  # Membership verification needs filenames only.
        rows.append(dict(id=key, split=split, group="group", source_split="test" if split=="test" else "trainval",
                         tested_image=image, yolo_label=label))
    def save():
        with (tmp_path / "split_manifest.csv").open("w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    save()
    for split, count in counts.items():
        assert len(ev.verified_rows(tmp_path.resolve(), raw, split)) == count
    train = next(row for row in rows if row["split"] == "train")
    val = next(row for row in rows if row["split"] == "val")
    train["split"], val["split"] = "val", "train"
    save()
    with pytest.raises(ValueError, match="seed-42"):
        ev.verified_rows(tmp_path.resolve(), raw, "val")
