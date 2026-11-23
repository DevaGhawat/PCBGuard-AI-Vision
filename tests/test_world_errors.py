from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import analyze_world_errors as audit


def proposal(cls, confidence, x=0, width=100):
    return dict(category_id=cls, confidence=confidence, bbox=[x, 0, width, 10])


def test_boundary_and_same_class_exemption():
    props = {1: proposal(1, .9), 2: proposal(2, .8, width=85), 3: proposal(1, .7)}
    pairs, conflicts, removed = audit.policies(props)
    assert pairs == [(1, 2, .85, True), (1, 3, 1., False), (2, 3, .85, True)]
    assert conflicts == {1: [2], 2: [1, 3], 3: [2]}
    assert removed == {2: 1}
    props[2]["bbox"][2] = 84.99
    assert audit.policies(props)[2] == {}


def test_only_kept_proposals_can_suppress_and_ties_use_rank():
    props = {3: proposal(3, .5, x=16), 1: proposal(1, .5), 2: proposal(2, .5, x=8)}
    _, conflicts, removed = audit.policies(props)
    assert set(conflicts[2]) == {1, 3}
    assert removed == {2: 1}
    assert audit.policies({}) == ([], {}, {})


def test_filtered_predictions_must_be_rematched():
    # A high-confidence wrong label removes the original TP. An unsuppressed
    # partial duplicate now matches the GT, so subtracting frozen TP counts fails.
    props = {1: proposal(2, .8), 2: proposal(1, .7), 3: proposal(1, .6, width=60)}
    gt = [dict(id=5, category_id=1, bbox=[0, 0, 100, 10])]
    before, _ = audit.pilot.match_image(gt, list(props.values()))
    assert [p["outcome"] for p in before] == ["FP", "TP", "FP"]
    _, _, removed = audit.policies(props)
    after, missed = audit.pilot.match_image(gt, [p for i,p in props.items() if i not in removed])
    assert [(p["confidence"],p["outcome"]) for p in after] == [(.8,"FP"), (.6,"TP")]
    assert not missed


def test_zero_overlap_has_no_nearest_id_and_review_does_not_relabel():
    box = proposal(1, .7)
    assert audit.best(box, []) == (0., None)
    assert audit.best(box, [(10, proposal(2, .7, x=100))]) == (0., None)
    assert audit.best(box, [(8, box), (9, box)]) == (1., 8)
    assert audit.category(.5, True, True) == "same-class duplicate"
    assert audit.category(.26, True, True) == "conflicting class"
    assert audit.category(.25, False, True) == "localization"
    assert audit.category(.01, False, True) == "possible missing/ambiguous GT"
    assert audit.category(0., False, False) == "unmatched background"


def test_replay_refuses_changed_evidence(tmp_path):
    wrong = tmp_path / "results.json"
    wrong.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256"):
        audit.replay(wrong, tmp_path)
