# Supplementary retrospective YOLO-World pilot AP

This analysis uses the historical run-01 predictions already filtered at confidence > 0.25. It does not rerun inference or estimate standard COCO mAP. The included de-identified numeric records preserve category IDs, box coordinates, confidence scores and order; no images, source filenames, machine identifiers or private logs are included. Each instance represents one image. Category IDs are local to each domain. All reference boxes are non-crowd.

From the repository root, using Python 3.11 (standard library only):

```sh
python scripts/evaluate_world_pilot_ap.py evaluation/world_pilot_ap_inputs.json
```

Compare the output with `evaluation/world_pilot_ap_results.json`. The script greedily matches same-class boxes in descending confidence order, one-to-one at each IoU threshold, calculates 101-point interpolated AP, and macro-averages nine domain-specific classes. It reports AP50 and mean AP across IoU 0.50 to 0.95 in increments of 0.05. This is a small convenience pilot (15 images, 25 reference boxes, 33 retained predictions), not a standard unfiltered COCO benchmark. Unknown pretraining overlap and potentially incomplete labels limit interpretation. These numeric records reproduce retrospective scoring only, not the original inference.

Original private run-01 JSON SHA-256: `b68d75e155e1933449b5ac5b784c9fa76c1e3958fe98d2632413d761b0b81398`.

Expected filtered pilot mAP@50: 0.9353135313531352; mAP@50:95: 0.6984305097176384.
