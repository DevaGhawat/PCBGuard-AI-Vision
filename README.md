# Annotra

**Human-in-the-loop, open-vocabulary image annotation.**

Annotra is a local web application for creating object-detection datasets from JPEG and PNG images. Users define project-specific categories, draw or correct bounding boxes, save annotations, and export a standard COCO ZIP. A pretrained YOLO-World detector proposes objects using the project's text labels. An optional fine-tuned YOLO11n preset handles six PCB defect categories.

The repository retains its original `PCBGuard-AI-Vision` name and internal identifiers for compatibility. Annotra is the user-facing application name.

## Quick start

Prerequisites: Git, Docker with Linux containers, Docker Compose v2, and internet access for the first build and model download. A GPU is not required.

```sh
git clone https://github.com/DevaGhawat/PCBGuard-AI-Vision.git
cd PCBGuard-AI-Vision
docker compose up --build
```

Open [http://127.0.0.1:8080](http://127.0.0.1:8080). Check [API health](http://127.0.0.1:8080/api/health) if necessary. The first build installs dependencies and automatically provisions approximately 362 MiB of detector and text-encoder assets. The provisioning service verifies SHA-256 digests before the backend starts. Subsequent startups reuse verified cached assets. The model loads on demand; the first AI request may be slower.

No API key or separately supplied PCB checkpoint is needed for generic AI-assisted annotation. If port 8080 is occupied, set `PCBGUARD_PORT` to a free port before starting Compose. The application is localhost-only and has no authentication; it is not intended for direct internet exposure.

Use `docker compose stop` to pause and `docker compose start` to resume. `docker compose down` preserves named volumes. Do not use `docker compose down -v` if you want to retain uploads, annotations and cached models.

## Annotation workflow

1. Create a custom project with a name and one category per line (1–256 distinct labels).
2. Upload a JPEG or PNG and select a class for new bounding boxes.
3. Draw boxes manually, or choose **Load AI assistant** and then **Suggest objects**.
4. Review dashed AI proposals: **Accept & edit** or **Reject**. Correct class and geometry, and draw missed objects manually.
5. Choose **Save** to persist reviewed annotations. Reopen images from the project later if required.
6. Review saved counts and choose **Download COCO ZIP**.

**Manage categories** supports adding and renaming project-specific labels while keeping their IDs stable. Vocabulary edits invalidate pending suggestions and require reloading the AI assistant. A possible-label-conflict warning highlights overlapping pending suggestions of different classes at IoU >= 0.85; it is a review aid, not automatic error correction.

Other editing features include selection, resize, move, class correction, deletion, undo/redo, zoom/pan, fit-to-image, unsaved-change warnings, light/dark theme and keyboard shortcuts. The editor works without AI models.

## Architecture

```mermaid
flowchart LR
    U[Browser / annotator] --> F[React + TypeScript + Konva]
    F --> N[Nginx / API proxy]
    N --> B[FastAPI]
    B --> D[(SQLite + uploaded images)]
    B --> W[YOLO-World v2 + CLIP]
    B --> P[Optional YOLO11n PCB detector]
    M[SHA-256 verified model provisioning] --> W
    B --> E[COCO ZIP export]
    E --> F
```

| Layer | Implementation |
|---|---|
| Frontend | React, TypeScript, Konva, Vite |
| Backend | FastAPI, SQLAlchemy, Pillow |
| Persistence | SQLite and local image files, Docker named volume |
| Generic AI | Ultralytics YOLOv8s-World v2, CLIP ViT-B/32, CPU PyTorch |
| Specialist AI | Fine-tuned YOLO11n on DeepPCB |
| Deployment | Docker Compose, Nginx |
| Export | COCO detection JSON and images in ZIP |

Project-scoped APIs isolate image membership and category vocabularies. Coordinates use original-image pixels. A single generic model is reused per process; vocabulary changes and inference are serialized. Predictions do not save annotations automatically. Human-reviewed saved boxes are the export source of truth.

## Models and operating modes

The default generic model uses 640-pixel inference, confidence 0.25 and class-aware NMS IoU 0.70. Generic weights are not fine-tuned for this project. The pretrained assets and exact hashes are documented in [model provenance](docs/MODEL_PROVENANCE.md).

| `GENERIC_AI_MODE` | Behavior |
|---|---|
| `auto` (default) | Verify cache, download missing or corrupt default assets |
| `offline` | Require verified local assets; no model download |
| `manual` | Skip generic model provisioning and disable generic inference |

Set the mode in `.env` or your shell. For offline/manual startup with already built images, use `docker compose up --no-build --pull never`. For operator-supplied verified weights, place them in `model_weights/` and set `WORLD_MODEL_PATH=/models/yolov8s-worldv2.pt` and/or `WORLD_CLIP_PATH=/models/ViT-B-32.pt`. The cache is read-only to the backend. On provisioning failure inspect `docker compose logs model-provision`.

### Optional PCB specialist

The PCB preset is independent of generic AI. Place the verified `best.pt` in `model_weights/`, then open `http://127.0.0.1:8080/?project=pcb` and choose **Suggest defects**. The six categories are Open, Short, Mousebite, Spur, Copper and Pin-hole. The live confidence threshold is 0.25. Missing specialist weights do not prevent manual editing or generic AI use.

Checkpoint SHA-256: `40c370c9958d83e5a3e0d3573bb8541b7dced8eb088ff7b23029e8141b06da35`.

The evaluated specialist checkpoint is now available separately on [Hugging Face](https://huggingface.co/DevendraG1/Annotra-YOLO11n-DeepPCB) ([download best.pt](https://huggingface.co/DevendraG1/Annotra-YOLO11n-DeepPCB/resolve/main/best.pt)). The original v1.0.0 GitHub release is unchanged. For permitted research use, download the file into `model_weights/` and verify the SHA-256 above before loading. The course supervisor accepted publication of the student-fine-tuned checkpoint; independent upstream redistribution authorization remains unconfirmed. Generic AI does not require this checkpoint. See [training](docs/STAGE_2_TRAINING.md) and [model provenance](docs/MODEL_PROVENANCE.md). Do not substitute an unrelated checkpoint.

## Evaluation results

These are recorded experimental results, not a new inference run on the release build. Detection proposals and final human-reviewed annotations are different endpoints.

### Detector quality

| Evaluation | Images | Result |
|---|---:|---|
| YOLO11n, official DeepPCB test | 500 | mAP@50 0.9732; mAP@50:95 0.7637 |
| YOLO11n, confidence 0.55, IoU 0.50 | 500 | Precision 0.9365; recall 0.9487; micro-F1 0.9426 |
| YOLO-World exploratory pilot, IoU 0.50 | 15 | Precision 0.6667; recall 0.8800; micro-F1 0.7586 (22 TP, 11 FP, 3 FN) |

The PCB confidence 0.55 was selected on validation data, not the test set. The generic pilot used animal, indoor and street images and nine labels. Its 45 recorded CPU prediction calls had median 185.68 ms and p95 216.60 ms (predict-call timing, not end-to-end UI latency). These historical experiments used their documented environments.

### Manual versus AI-assisted annotation

| Study | Manual | AI-assisted | Observed time reduction |
|---|---:|---:|---:|
| PCB: 12 images per arm, active-session clock | 815.00 s | 471.79 s | 42.11% |
| Generic: 6 images per arm, HAR request-interval proxy | 280.63 s | 162.69 s | 42.03% |

| Final annotation quality, IoU 0.50 | Manual micro-F1 | AI-assisted micro-F1 |
|---|---:|---:|
| PCB | 0.3462 | 0.9560 |
| Generic | 0.7347 | 0.7789 |

The generic pilot used 12 distinct images in six approximately matched pairs. Manual/AI-assisted arms had 54/55 reference objects. The HAR interval is a wall-clock proxy from selected image/annotation GET start to final annotation PUT response completion; it is not independent stopwatch or active-session time. The generic median per-image proxy was 27.13 s manual and 27.24 s assisted; the pooled reduction was driven mainly by street scenes. The PCB quality comparison is strongly confounded by bounding-box extent conventions. Both studies involved one annotator and disjoint images; neither establishes a causal productivity effect.

See [generic effort study](docs/GENERIC_EFFORT_STUDY.md), [PCB detector evaluation](docs/MODEL_EVALUATION.md), [PCB effort study](docs/EFFORT_STUDY.md), [quality diagnostic](docs/STUDY_QUALITY_DIAGNOSTIC.md), [open-vocabulary pilot](docs/OPEN_VOCABULARY_PILOT.md) and [error analysis](docs/GENERIC_AI_ERROR_ANALYSIS.md). Older development documents describe historical states of the project, not the current feature set.

## Reproduce the evaluation

Use Python 3.11 for native evaluation environments. From the repository root, recompute the public generic study aggregates from de-identified per-trial metrics (standard library only):

```sh
python scripts/summarize_generic_effort.py
```

For the raw generic study analysis, install NumPy and SciPy and run `python scripts/reproduce_generic_effort.py --input-dir PATH_TO_AUTHORIZED_INPUTS --output-dir reports/generic-effort`. The original archives, images and HARs are private; this command requires authorized access to them. It is not a self-contained public raw-data reproduction. The public CSV and summary script reproduce aggregate arithmetic, not the original image matching or timing extraction.

For the PCB dataset, obtain DeepPCB from its upstream repository for permitted research use. Follow the [training guide](docs/STAGE_2_TRAINING.md) and [model evaluation guide](docs/MODEL_EVALUATION.md) for environments, dataset preparation, checkpoint verification, training and frozen test commands. The [PCB effort protocol](docs/EFFORT_STUDY.md) and [generic detector pilot](docs/OPEN_VOCABULARY_PILOT.md) give their respective evaluation instructions and input requirements. Historical research inputs are not bundled in the public source tree.

## Public example dataset

**Annotra Electronics Dataset v1.0**: 8 unique self-photographed images, 9 saved bounding boxes and 5 custom categories (USB flash drive, USB-A connector, RJ45 connector, Ethernet port, USB-A port). Five accidental unannotated uploads were excluded; screen content was redacted in two retained images. Licensed CC BY 4.0, attribution DevaGhawat. This is a small annotation demonstration, not an exhaustive detection benchmark. The dataset is scheduled for distribution as a [v1.0.0 release asset](https://github.com/DevaGhawat/PCBGuard-AI-Vision/releases/tag/v1.0.0). SHA-256: `326175d9a0adf212c986bd695a7b802792711e885adc611fa79ea0b46c249350`.

Application COCO exports contain `annotations.json` and `images/`. Editor class IDs are zero-based; COCO category IDs are one-based. Bounding boxes use `[x, y, width, height]` in original pixels. Zero-box uploads are included by the application, so review their intent before releasing a dataset.

## Development and verification

Use Python 3.11 for native backend tests and Node 24 (or a compatible release) for the frontend. Install development dependencies in a dedicated environment.

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
npm ci --prefix frontend
npm test --prefix frontend
npm run build --prefix frontend
npx --prefix frontend playwright install chromium
npm run test:e2e --prefix frontend
```

The default browser tests use a dedicated synthetic test setup. Real-model tests require appropriate model assets and authorized fixtures; see [engineering reference](docs/ENGINEERING_REFERENCE.md) and [examiner inference guide](docs/EXAMINER_INFERENCE.md). Do not point browser tests at a study or production-data volume. For model-specific tests, use the CPU dependency versions and pinned CLIP fork recorded in [model provenance](docs/MODEL_PROVENANCE.md). Historical checks and current test runs are distinct; optional tests may skip without their fixtures.

## Limitations

- Open-vocabulary models can miss objects, confuse semantically similar labels, produce duplicates or poorly localized boxes. Custom labels do not imply guaranteed recognition.
- Small, crowded and occluded objects are challenging. Human review remains essential.
- Single-annotator pilots, distinct images, reference annotation conventions, possible prior exposure, and timing deviations limit the scientific conclusions. No significance or causal claim is made.
- Local single-user design: no authentication, no autosave, no multi-user conflict resolution for annotation saves. Image listing is unpaginated.
- First build requires network access. The runtime is CPU-oriented; upstream model availability and dependency resolution remain external dependencies.

## License and attribution

Application source: [GNU AGPL-3.0-only](LICENSE). Third-party software and weights retain their upstream terms; see [third-party notices](THIRD_PARTY_NOTICES.md), [dependency inventory](docs/DEPENDENCY_LICENSES.txt) and [model provenance](docs/MODEL_PROVENANCE.md). Corresponding project source, configurations and evaluation/training scripts are maintained in this repository. Do not redistribute third-party images or private study logs without permission. The separate electronics dataset uses CC BY 4.0.

Research references: [YOLO-World](https://github.com/AILab-CVC/YOLO-World), [Ultralytics](https://github.com/ultralytics/ultralytics), [OpenAI CLIP](https://github.com/openai/CLIP), [DeepPCB](https://github.com/tangsanli5201/DeepPCB), [COCO](https://cocodataset.org/). DeepPCB image use is subject to its research-use notice; the upstream repository license is not treated as unrestricted permission to redistribute dataset images.
