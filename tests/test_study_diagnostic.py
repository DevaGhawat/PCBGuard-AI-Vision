import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from diagnose_study import Box, aggregate, inspect_image, pair_boxes


@pytest.mark.parametrize("threshold,width", [(.25, 1), (.50, 2), (.75, 3)])
def test_iou_boundary_class_and_order(threshold, width):
    g = [Box(1, (0,0,4,2))]
    h = [Box(0, (0,0,width,2))]
    assert pair_boxes(g,h,threshold,False,"greedy") == [(0,0)]
    assert pair_boxes(g,h,threshold,True,"maximum") == []
    assert pair_boxes(g,h,threshold+1e-8,False,"maximum") == []


def test_augmenting_path_and_saved_order():
    g = [Box(0,(0,0,4,4)), Box(0,(2,0,6,4))]
    h = [Box(0,(1,0,5,4)), g[0]]
    assert pair_boxes(g,h,.50,True,"greedy") == [(0,0)]
    for method in ("reverse","maximum"):
        assert pair_boxes(g,h,.50,True,method) == [(0,1),(1,0)]


def test_spatial_confusion_unmatched_overlap_and_area_ratio():
    g = [Box(0,(0,0,4,4)), Box(1,(8,0,12,4)), Box(2,(20,0,24,4))]
    h = [Box(3,g[0].xyxy),g[0],Box(1,(8,0,10,2))]
    record = inspect_image(g,h)
    assert record["spatial_pairs"] == [(0,0)]
    assert record["primary_pairs"] == [(1,0)]
    assert record["truth"][2]["nearest"] is None
    summary = aggregate([record])
    assert summary["confusion_truth_by_human"][0][3] == 1
    assert summary["unmatched_spatial_best_iou"] == dict(human=[0,0,1,0,1], truth=[1,0,1,0,0])
    assert summary["overlapping_unmatched_human"] == dict(count=2, smaller=1, below_half_area=1,
                                                          contained=2, median_area_ratio=.625)


def test_empty_images_cannot_match_across_image_boundaries():
    box = Box(0,(0,0,2,2))
    summary = aggregate([inspect_image([box],[]), inspect_image([],[box])])
    assert all((m["tp"],m["fp"],m["fn"],m["f1"]) == (0,1,1,0) for m in summary["metrics"])
    assert summary["unmatched_spatial_best_iou"] == dict(human=[1,0,0,0,0],truth=[1,0,0,0,0])
