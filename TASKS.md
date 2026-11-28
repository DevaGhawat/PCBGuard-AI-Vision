# PCBGuard â€” execution plan for Codex

**Status:** Stage 1 is complete. Stage 2 is verified through live CPU inference and human correction. See [Stage 0 validation](docs/STAGE_0_VALIDATION.md) and [training evidence](docs/STAGE_2_TRAINING.md).

## Stage 0 â€” Git initialization, dataset acquisition, and validation

- [x] Read project instructions, blueprint, course requirements, and dataset scripts/tests.
- [x] Initialize local Git and verify data, reports, and weights are ignored or excluded from staging.
- [x] Clone official DeepPCB, inspect its manifests, and audit all 1,500 pairs.
- [x] Preserve official test membership and verify the seed-42 850/150/500 YOLO conversion.
- [x] Visually inspect 20 train/validation overlays and pass all three existing tests.

## Stage 1 â€” Working web annotator
- [x] Deliver the Annotra dashboard and themed annotation workspace with backend project statistics, image thumbnails, keyboard tools and live proposal review.
- [x] Support project-specific custom categories, manual editing and image-inclusive COCO export for arbitrary supported images. Retain the six-class PCB preset for AI assistance and the existing study. [Custom dataset workflow](README.md#annotate-a-custom-dataset)
- [x] Append and rename custom project categories with stable IDs and refresh YOLO-World suggestions when labels change.
- [x] Evaluate optional YOLO-World suggestions offline on the three private generic COCO exports. [Pilot measurements and integration decision](docs/OPEN_VOCABULARY_PILOT.md)
- [x] Replay the frozen pilot and review every FP and FN. Compare conflict warnings and suppression offline. [Post-hoc error analysis](docs/GENERIC_AI_ERROR_ANALYSIS.md)
- [x] Display advisory cross-class overlap warnings for pending generic AI suggestions. Preserve independent review actions and saved-only export. [Editor workflow](README.md#annotate-a-custom-dataset)
- [x] Integrate opt-in custom-category suggestions with serialized CPU inference, human review, manual fallback and project-scoped save/export. Verify the separate PCB preset and study workflows. [Generic AI setup](README.md#enable-generic-ai-suggestions)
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
- [x] Complete CUDA smoke training on SRH DataLab with zero DataLoader workers.
- [x] Fine-tune YOLO11n on the 850/150 train/validation split. Checkpoint hash, run ID and validation metrics are recorded in the training guide.
- [x] Verify examiner-side CPU readiness, manual fallback and real upload/prediction with an original synthetic fixture in Docker. External checkpoint handoff awaits permission. [Reproduction commands and licensing](docs/EXAMINER_INFERENCE.md)
- [x] Live CPU prediction and human review via `POST /api/images/{id}/predict`. A Chromium workflow uploaded a validation image, received seven suggestions, rejected one, corrected another, saved, reloaded and checked the exported COCO box. All five browser workflows passed locally and through Compose. The Python suite passed 23 tests and the frontend passed five unit tests, TypeScript and the production build.
- [ ] OpenCV paired diff candidates and QA matching against current annotations with both `possible_missing_defect` and `possible_boundary_error`.
- [x] Persist manual and AI-assisted study timing, edits and accept/reject actions.
- [x] Add ordinary-editor extent guidance, live pixel dimensions, selected-box inspection and exact-duplicate review following the completed study diagnostic.
- [x] Separate ordinary and completed-study COCO exports, show saved counts, and validate image-inclusive submission archives. [Submission procedure](README.md#generate-and-validate-a-submission-coco-zip)
- [ ] Record QA warning reviews when QA is implemented.

**Stage 2 acceptance:** Actual live inference â†’ proposal correction â†’ discrepancy flags â†’ save/export works in the app, not a separate script.

## Stage 3 â€” Evidence and submission
- [x] Verify the evaluation tooling on validation, audit all 750 timing observations, and freeze the evaluation cutoff at 0.55. The editor uses 0.25 for higher recall. [Evaluation evidence and run provenance](docs/MODEL_EVALUATION.md)
- [x] Complete the frozen official detector evaluation on 500 images and 3,140 defects. mAP@50 was 0.973245 and mAP@50:95 was 0.763741.
- [x] Implement the A/B single-annotator pilot, frozen 12/12 validation assignment, SQLite event logging, active timing, offline scoring and synthetic-session tests. [Study protocol](docs/EFFORT_STUDY.md)
- [x] Revise the frozen allocation before collection, matching all seven board groups across arms and excluding 33 previously visualized validation images. Verify untimed detector warm-up and timed AI waiting.
- [x] Prepare the final seed-42 allocation after practice, preserve all 35 exclusions and isolate the final image bundle and Compose project. [Final protocol](docs/EFFORT_STUDY.md)
- [x] Complete all 24 human sessions and reproduce the frozen quality and timing results from the completed backup. [Diagnostic results and limits](docs/STUDY_QUALITY_DIAGNOSTIC.md)
- [ ] Consider a separate YOLO+QA condition after QA validation.
- [ ] QA: real missed-defect recovery + false-alert rate; synthetic missing/shifted box robustness as **separate** tests.
- [ ] Report limitations: artificial defects, near-duplicate/layout risk, single annotator if applicable, licensing.
- [x] Reproducible detector evaluation script, verified checkpoint provenance and CPU Docker build.
- [ ] Prepare report, demo video, GitHub source, standard exported annotated dataset with images.

**Cut first if behind:** dashboard polish â†’ YOLO11s comparison â†’ augmentation ablation. Never cut upload/edit/save/export, live AI assistance, effort evaluation, or documented reproducibility.
