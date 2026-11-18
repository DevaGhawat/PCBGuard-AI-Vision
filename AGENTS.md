# PCBGuard — instructions for Codex

## Mission and constraints
This is an **individual Master's AI Vision assessment**, targeted for submission by 29 November 2026 (confirm the actual Moodle timestamp; the supplied slide says Sunday 30 November 2026, but 30 November is Monday). Build a working, original **AI-assisted image annotation web app** for PCB defects, not a model-only notebook. Do not fork/wrap CVAT, Label Studio, or existing annotation platforms.

Before changing architecture, read `docs/PCBGuard_Complete_Implementation_Blueprint.md` and `docs/COURSE_REQUIREMENTS.md`. Follow `TASKS.md` in order. The blueprint is a **plan**, not existing implementation or measured performance. Existing code is currently **only dataset audit/preparation scripts + tests**. Never claim unverified training metrics or finished features.

## Locked MVP architecture
- Frontend: React + TypeScript + Konva canvas, editable defect boxes, side-by-side reference/test images.
- Backend: Python FastAPI + SQLAlchemy/SQLite. HTTP endpoints for uploads, predictions, differencing, QA flags, save/load, export, session events. Use simple code and small dependency surface.
- Detection: one **fine-tuned six-class YOLO11n** checkpoint for default CPU inference; optional YOLO11s comparison if time permits. Never serve untouched COCO weights as a PCB defect model. Training script separate from runtime; `/predict` must run a live model within the app.
- QA: OpenCV absdiff + validated thresholds / components and matching against **current boxes**, with `possible_missing_defect` and `possible_boundary_error` warnings. QA is classical CV, not a learned second model.
- Export: valid COCO bounding boxes `[x,y,width,height]`, category IDs 1..6, images included, and annotations **saved**, reloaded, edited.
- Deployment: `docker compose up --build` for a **CPU-only default** without institutional credentials; the absence of model weights must fail clearly, not silently. Document how a compliant fine-tuned checkpoint is obtained/distributed.

## Reproducibility and scientific integrity
- DeepPCB source: `https://github.com/tangsanli5201/DeepPCB`. Original 1,000 trainval / 500 official test; seed-42 850/150 split from trainval. Ensure *paired* reference/test filenames and original class IDs 1..6 are correctly converted to YOLO 0..5.
- Keep test ground truth out of the annotator and training/tuning. Do not use final test metrics to choose weights, confidence, QA thresholds, or prompts.
- Evaluate mAP@50 and mAP@50:95 (separately from original DeepPCB custom IoU=0.33 metric); compare manual vs YOLO vs YOLO+QA, including corrected label quality and actual human time. Evaluate real missed defects separately from synthetic dropped/shifted-box QA tests.
- Never fabricate measured results, model checkpoints, licenses, dataset access, or live deployment success. Report uncertainty and failure modes.
- Default dataset and model assets are NOT to be committed publicly without checking dataset research-use terms and Ultralytics licensing. Keep large/private raw datasets, `.env`, session logs and experiment artifacts ignored. Do not rely on private SRH DataLab GPU for default runtime.

## Working style
- Use `https://github.com/DevaGhawat/PCBGuard-AI-Vision.git` as the single project repository. After each completed, tested milestone, update TASKS.md and relevant README instructions, commit descriptively, and push to main. At the end of each development day, verify completed work is committed and pushed. Inspect ignore rules and staged files before committing. Never force-push or overwrite remote changes without explicit permission.
- First inspect existing files and run `python -m unittest discover -s tests -v`. Use short iterative tasks; make a complete, tested vertical slice before adding features.
- Each task: state files changed, commands run, actual results/errors, and the next single highest-priority action. Do not call a partial mock an implemented endpoint.
- Prefer type hints, Pydantic validation, deterministic splits, focused unit tests, and input validation. Fix bugs rather than suppress tests.
- Preserve prior dataset scripts and update their tests whenever behavior changes.
- Frontend annotation events should be persisted with timestamps and study condition so effort evaluation is possible.
- For any scope conflict, prioritize: upload → manual draw/edit → save/reload → COCO export → integrated inference → QA → experiments → polished visuals.
