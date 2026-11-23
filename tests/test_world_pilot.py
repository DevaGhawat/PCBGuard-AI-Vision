from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import evaluate_world_pilot as pilot


def test_project_mapping_after_vocabulary_switch():
    first = [{"id": 3, "name": "Bird"}, {"id": 1, "name": "Dog"}]
    second = [{"id": 9, "name": "Car"}, {"id": 2, "name": "Bicycle"}]
    result = SimpleNamespace(names={0: "Bird", 1: "Dog"}, orig_shape=(40, 80),
                             boxes=SimpleNamespace(data=np.array([[1.5, 2, 8, 9, .8, 0]])))
    def mapped(categories):
        return pilot.predictions(result, categories, (80, 40))
    assert mapped(first)[0] == dict(model_index=0, category_id=3, confidence=.8, bbox=[1.5, 2, 6.5, 7])
    with pytest.raises(ValueError, match="vocabulary"):
        mapped(second)
    result.names = ["Car", "Bicycle"]
    assert mapped(second)[0]["category_id"] == 9
    result.boxes.data[0, 0] = -1
    with pytest.raises(ValueError, match="box"):
        mapped(second)


def test_matching_duplicates_boundary_wrong_class_and_empty():
    truth = [dict(id=4, category_id=2, bbox=[0, 0, 10, 10]), dict(id=5, category_id=1, bbox=[30, 0, 10, 10])]
    proposals = [dict(category_id=c, bbox=b, confidence=s) for c, b, s in [
        (2,[0,0,10,10],.7), (2,[0,0,5,10],.9), (2,[30,0,10,10],.8), (1,[30,0,4,10],.6)]]
    pred, missed = pilot.match_image(truth, proposals)
    assert [(p["reason"], p["gt_id"]) for p in pred] == [
        ("matched",4), ("no same-class overlap",None), ("duplicate",None), ("low IoU",None)]
    assert missed == [5]
    rows = [dict(predictions=pred, missed_ids=missed, truth=truth)]
    assert pilot.summary(rows) == pilot.scores(1, 3, 1)
    assert pilot.category_scores(rows, [{"id": 1, "name": "A"}])["A"] == pilot.scores(0, 1, 1)
    assert pilot.match_image([], []) == ([], [])
    assert pilot.latency([dict(warm_ms=[1,2,3])]) == dict(images=1, calls=3, median_ms=2, p95_ms=2.9)
