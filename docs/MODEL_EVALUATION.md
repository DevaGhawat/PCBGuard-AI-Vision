# YOLO11n evaluation protocol

## Final official test

The completed run `reports/evaluation/test-20261122T192716843168Z` scored 500 images containing 3,140 defects. Ultralytics mAP@50 was **0.973245** and mAP@50:95 was **0.763741**. At the frozen confidence of **0.55**, same-class matching at IoU ≥ 0.50 yielded 2,979 TP, 202 FP and 161 FN. Operating precision was **0.936498**, recall **0.948726** and micro-F1 **0.942572**. Across 2,500 CPU application requests the median was **98.60 ms** and p95 was **133.06 ms**. The editor and annotation-effort pilot use the previously deployed **0.25** threshold.

## Validation evidence

Run `val-20261122T135021828717Z` evaluated 150 validation images containing 1,028 labeled defects. Ultralytics reported mAP@50 **0.98502** and mAP@50:95 **0.80128**. The library's mean precision was 0.96548 and mean recall was 0.96515. The table below reports pooled counts at each explicit application confidence cutoff.

| Confidence | TP | FP | FN | Precision | Recall | Micro-F1 |
|---:|---:|---:|---:|---:|---:|---:|
| 0.15 | 1007 | 126 | 21 | 0.88879 | 0.97957 | 0.93198 |
| 0.25 | 1005 | 86 | 23 | 0.92117 | 0.97763 | 0.94856 |
| 0.40 | 998 | 48 | 30 | 0.95411 | 0.97082 | 0.96239 |
| 0.55 | 987 | 30 | 41 | 0.97050 | 0.96012 | **0.96528** |

The predefined rule selected 0.55. Compared with that point, the editor's 0.25 recovered 18 additional labeled defects and presented 56 additional false suggestions on validation. The application factory accepts an optional detector so the benchmark can send real endpoint requests at 0.55 in a temporary database. An ordinary application instance constructs its detector with the default 0.25. Both use the same checkpoint loader, class and geometry checks, NMS settings and response format.

Five warm-up requests preceded 750 measured calls on the AMD Ryzen 7 7435HS with Python 3.11.9, PyTorch 2.12.1+cpu and Ultralytics 8.3.230. Model-forward latency was **83.83 ms median / 101.01 ms p95**. In-process application-endpoint latency was **102.11 ms median / 127.62 ms p95**. A read-only audit matched all 150 IDs to the seed-42 validation manifest, found exactly one finite positive timing for each ID and repeat 1–5, and reproduced both percentiles from the CSV. Per-image counts sum to 987 TP, 30 FP and 41 FN. The original JSON, CSVs and five failure images remain in the private run directory.

The [review configuration](../config/yolo11n-evaluation-freeze.json) preserves the original freeze. Its checkpoint SHA-256 is `40c370c9958d83e5a3e0d3573bb8541b7dced8eb088ff7b23029e8141b06da35`. The split-manifest SHA-256 is `3ec871a6ae833f38bede32719901ec986077797092ef0ac30857e0f0e155885e`.

| Validation class | Ultralytics AP@50 | Ultralytics AP@50:95 | Precision at 0.55 | Recall at 0.55 |
|---|---:|---:|---:|---:|
| Open | 0.9841 | 0.7383 | 0.9886 | 0.9454 |
| Short | 0.9889 | 0.7359 | 0.9321 | 0.9742 |
| Mousebite | 0.9848 | 0.7854 | 0.9730 | 0.9626 |
| Spur | 0.9904 | 0.7775 | 0.9944 | 0.9727 |
| Copper | 0.9922 | 0.9056 | 0.9693 | 0.9753 |
| Pin-hole | 0.9698 | 0.8650 | 0.9608 | 0.9304 |

## Reproduce from the repository root

Use Python 3.11, the CPU training environment, and the original and converted DeepPCB directories documented in [Stage 0](STAGE_0_VALIDATION.md). Install `requirements-dev.txt` and `requirements-training.txt` in that environment. The evaluator needs FastAPI's TestClient for its temporary benchmark app.

```powershell
.venv/training/Scripts/python.exe -m pytest -q tests/test_evaluation.py
.venv/training/Scripts/python.exe scripts/evaluate_yolo11n.py validation
```

Both modes reconstruct seed-42 membership from the official trainval and test file lists using the original converter's board-group-stratified split. They compare every ID and split, verify all 850/150/500 image and label filenames, and accept only canonical prepared paths. Reading split membership needs filenames only. Metric computation, ground-truth loading, example rendering and timing use only the requested split. Board groups occur on both sides of the 850/150 split.

## Metrics and threshold selection

- **Standard detection metrics.** Ultralytics 8.3.230 evaluates the verified image list at 640 px on CPU, batch 4, workers 0, FP32, confidence floor 0.001, class-aware NMS IoU 0.70 and at most 300 detections per image. AP@50 integrates the confidence-ranked precision–recall curve at IoU 0.50. AP@50:95 averages AP over ten IoU thresholds from 0.50 to 0.95. mAP averages over classes. The library's per-class P/R use its smoothed mean-F1 curve's peak. [Pinned metric implementation](https://github.com/ultralytics/ultralytics/blob/v8.3.230/ultralytics/utils/metrics.py)
- **Application operating point.** Use the live CPU detector on one tested image at a time. Evaluate confidence strictly above each cutoff in the predefined validation grid of 0.15, 0.25, 0.40 and 0.55. Score descending-confidence predictions against unused same-class labels in that image. Match the highest IoU at or above 0.50. Tied scores keep detector order and tied IoUs keep label-file order. Extra predictions count as FP, remaining labels as FN. A wrong class can yield both. Pool TP/FP/FN across images and classes for micro precision, recall and F1. A zero denominator yields JSON null.
- **Selection.** Maximize validation micro-F1 to give false suggestions and missed labels equal weight. Break ties by higher recall, then the lower cutoff. Validation filters the outputs of one post-NMS pass at the lowest grid cutoff. Final-test inference uses only the frozen cutoff.
- **Failure examples.** Retain up to five images ranked by FP plus FN, breaking ties by image ID. Each overlay marks unmatched predictions in red with class and score, and missed labels in cyan. These examples illustrate observed errors and do not estimate their prevalence.
- **Latency.** An isolated in-process FastAPI TestClient uploads tested pixels to temporary SQLite storage. The endpoint gets no ground truth. Exclude uploads, loading the checkpoint and five warm-up requests. Make five shuffled, sequential passes over every image at batch size one and the selected cutoff. Each request yields the Ultralytics forward-pass time and client wall time through the real endpoint, including storage lookup, decoding, preprocessing, postprocessing and response serialization. Report the median and linear-interpolated p95 over all recorded calls. These are local application measurements without socket, Nginx or browser transit.

## Outputs and final command

Each run creates a fresh, Git-ignored directory under `reports/evaluation/`. `results.json` records the command, environment, checkpoint and manifest hashes, protocol, standard and operating-point metrics, and latency. `per-image.csv` contains TP/FP/FN. `latency.csv` contains paired forward and endpoint times for each image and repeat. The directory also holds the evaluated image list, dataset YAML, failure PNGs and, for validation, the proposed `freeze.json`.

The completed official run used this command (recorded for provenance).

```powershell
.venv/training/Scripts/python.exe scripts/evaluate_yolo11n.py final-test --freeze config/yolo11n-evaluation-freeze.json
```
