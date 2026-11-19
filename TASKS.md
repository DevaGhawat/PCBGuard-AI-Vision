# PCBGuard â€” execution plan for Codex

**Status:** Stage 0 verified on official DeepPCB. Stage 1 is verified through Milestone 4. See [Stage 0 validation](docs/STAGE_0_VALIDATION.md) for dataset commands and results.

## Stage 0 â€” Git initialization, dataset acquisition, and validation

- [x] Read project instructions, blueprint, course requirements, and dataset scripts/tests.
- [x] Initialize local Git and verify data, reports, and weights are ignored or excluded from staging.
- [x] Clone official DeepPCB, inspect its manifests, and audit all 1,500 pairs.
- [x] Preserve official test membership and verify the seed-42 850/150/500 YOLO conversion.
- [x] Visually inspect 20 train/validation overlays and pass all three existing tests.

## Stage 1 â€” Working web annotator
- [x] FastAPI health, validated single/pair upload, SQLite image metadata, and stored image retrieval.
  Verification before GitHub publication passed all 16 pytest tests, including the three dataset tests. Starlette emitted one TestClient deprecation warning.
- [x] Milestone 2A â€” React/TypeScript/Konva upload, reference panel, draw/select/move/resize/delete, six classes, undo/redo, zoom/pan, and original-pixel coordinates. Five unit tests, one real-browser workflow, and 16 Python tests passed. Persistence added in Milestone 2B.
- [x] Milestone 2B — SQLite annotation table, atomic GET/PUT save/reload, uploaded-image reopening, and unsaved-change protection. Verified with 17 Python tests, five frontend unit tests, two browser tests and production build. Projects remain pending.
- [x] Milestone 3 — COCO ZIP export with saved boxes, tested-image bytes, and an unsaved-edit warning. Verified with 19 Python tests, five frontend unit tests, TypeScript, the production build, and three Chromium workflows. The pycocotools check reopened SQLite before export and verified three uploaded images, six categories and boxes, and one zero-annotation image.
- [x] Milestone 4 — One-command CPU Docker deployment verified from a clean Git checkout on Linux/amd64. Both services became healthy. Three Chromium workflows passed against the Nginx proxy, and pycocotools validated the exported ZIP before and after stopping and starting both containers. Saved boxes and the exact tested and reference image bytes survived restart. Container recreation also preserved the exported JSON and image files byte for byte.

**Stage 1 acceptance:** Upload a tested+reference pair, manually label it, save, reload, and export a valid COCO dataset from UI.

## Stage 2 â€” AI assist and QA
- [x] Prepare the YOLO11n train/validation pipeline and document CPU and CUDA commands, checkpoint provenance and DataLab transfer. See [Stage 2 training](docs/STAGE_2_TRAINING.md).
- [x] Verify CPU smoke training on official DeepPCB train/validation and check both checkpoints, metrics and prediction files.
- [ ] Run the YOLO11n training smoke test on SRH DataLab CUDA.
- [ ] Fine-tune YOLO11n using only train/val; document hyperparameters and validation. Optional YOLO11s comparison only after MVP.
- [ ] Live FastAPI `/predict` with correct six-class labels; UI accept/reject/correct buttons.
- [ ] OpenCV paired diff candidates and QA matching against current annotations with both `possible_missing_defect` and `possible_boundary_error`.
- [ ] Persist timing, edits, accept/reject and warning review actions.

**Stage 2 acceptance:** Actual live inference â†’ proposal correction â†’ discrepancy flags â†’ save/export works in the app, not a separate script.

## Stage 3 â€” Evidence and submission
- [ ] Model test metrics: mAP@50, mAP@50:95, per-class P/R, latency and visible failures.
- [ ] Human effort: condition A manual, B YOLO, C YOLO+QA, equal reference access, balanced images and event logs.
- [ ] QA: real missed-defect recovery + false-alert rate; synthetic missing/shifted box robustness as **separate** tests.
- [ ] Report limitations: artificial defects, near-duplicate/layout risk, single annotator if applicable, licensing.
- [ ] Reproducible evaluation scripts; model weights provenance; CPU Docker build.
- [ ] Prepare report, demo video, GitHub source, standard exported annotated dataset with images.

**Cut first if behind:** dashboard polish â†’ YOLO11s comparison â†’ augmentation ablation. Never cut upload/edit/save/export, live AI assistance, effort evaluation, or documented reproducibility.
