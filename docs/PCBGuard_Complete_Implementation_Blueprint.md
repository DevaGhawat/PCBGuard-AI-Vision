# PCBGuard — Complete Implementation and Evaluation Blueprint
**Course:** SRH Hochschule Heidelberg — AI Vision  
**Project:** Individual, AI-assisted image annotation web application  
**Planning date:** 18 November 2026  
**Submission target:** 29 November 2026 (buffer before the stated 30 November deadline; confirm Moodle because 30 November 2026 is a Monday)  
**Title:** *PCBGuard: An AI-Assisted, Reference-Guided PCB Defect Annotation Platform with Human-in-the-Loop Quality Assurance*

> **Design status:** This is a technical plan, not evidence of an implemented, trained, or evaluated system. Performance targets are hypotheses. All reported results must be measured.

## 1. Problem, user, contribution

**User:** a PCB quality-control image annotator, inspection engineer, or computer-vision researcher. **Pain point:** small defects require repetitive box drawing; model suggestions can omit defects or misclassify confusing regions; repeated indiscriminate review is time-consuming.

**Research contribution:** fuse (i) six-class defect proposals from a fine-tuned YOLO detector with (ii) paired reference-image differencing. Show an interpretable discrepancy queue for missing/suspicious regions. Human users correct and export valid annotations. Compare manual annotation, YOLO-assisted correction, and YOLO plus discrepancy-guided QA. A reference image is useful but *optional*: single-image YOLO-only annotation must also work.

**Explicit research questions:**
- RQ1: What is the baseline detection quality of a fine-tuned YOLO detector on DeepPCB's original held-out test split?
- RQ2: How much active annotation time does YOLO pre-labeling save relative to manual boxing at comparable final label accuracy?
- RQ3: Does reference-guided discrepancy QA find more genuinely missed defects than a confidence-only review baseline? Does it reduce residual error at acceptable review overhead?

**Non-goals (for the deadline):** pixel-precise segmentation, live retraining, active learning, multi-user roles, video, production PCB diagnosis, highly calibrated 95% automated acceptance, OCR, manufacturing safety certifications, mobile deployment.

## 2. Verified dataset and citation

- Official data: https://github.com/tangsanli5201/DeepPCB (folder `PCBData/`)
- Original paper: https://arxiv.org/abs/1902.06197 (*On-line PCB Defect Detector On A New PCB Defect Dataset*)
- Dataset consists of **1,500 aligned template/test pairs** at **640 × 640**, with roughly **3–12 labeled defects per tested image**, for **six classes**.
- Official train/test split: **1,000/500 pairs**; retain official test as unseen test. Develop a fixed validation subset from the 1,000 training pairs.
- For each sample, names include `00041000_temp.jpg` (reference), `00041000_test.jpg` (tested PCB), and `00041000.txt` (labels).
- Original annotation text rows are `x1,y1,x2,y2,type`; class map: `1=open`, `2=short`, `3=mousebite`, `4=spur`, `5=copper` (spurious copper), `6=pin-hole`. Background 0 not used.
- **Mapping into YOLO classes:** original 1→0, 2→1, 3→2, 4→3, 5→4, 6→5. **Mapping into COCO export:** use category IDs 1..6 with explicit names.
- Original paper and repository evaluation use an IoU 0.33 matching criterion in a custom benchmark; **do not conflate their published mAP with standard COCO mAP@50 or mAP@50:95**.
- Author specifies **research use only** for dataset. Repository's MIT code license is not permission to freely redistribute image content. Include download instructions and restrict sharing image-containing exports to the authorized Moodle channel or obtain permission for public release.
- Some sampled defects were artificially introduced: external validity for genuine production faults is limited.

### 2.1 Data preparation policy
1. Clone **original dataset**, do not use preconverted third-party variants unless validated against source.
2. Check per-sample completeness: reference, tested image, annotation file; check image dimensions.
3. Parse each annotation line using commas and `int` conversion; validate `0 <= x1 < x2 <= width` and `0 <= y1 < y2 <= height`, `1 <= class <= 6`.
4. Convert boxes to YOLO `class cx cy w h`, all coordinates normalized 0–1; preserve a clean original copy.
5. Set `random_seed=42` and split the original 1,000 train pairs into 850 train and 150 validation pairs. Keep every test/template/label *pair* in the same subset; audit potential near-duplicate and board-pattern leakage (possible group-aware validation if meaningful board groups can be identified). Retain 500 original test pairs untouched for final model evaluation.
6. Compute class frequencies, per-image object counts, box widths/heights, duplicate file hashes; inspect 20–30 converted samples with boxes rendered over tested images before training.
7. Record source commit/checksum, manifest of split image IDs and preprocessing version for reproduction.
8. Keep *all ground truth inaccessible in the annotation UI and inference endpoints*. Evaluation scripts read a separate restricted ground-truth directory.

### 2.2 Dataset YAML

```yaml
# configs/deeppcb.yaml — adjust `path` for local or container execution
path: /workspace/data/processed/deeppcb_yolo
train: images/train
val: images/val
test: images/test
names:
  0: open
  1: short
  2: mousebite
  3: spur
  4: copper
  5: pin-hole
```

YOLO label row: `class_index x_center_norm y_center_norm box_width_norm box_height_norm`. Conversion:

```python
xc = ((x1 + x2) / 2) / image_width
yc = ((y1 + y2) / 2) / image_height
w  = (x2 - x1) / image_width
h  = (y2 - y1) / image_height
class_index = original_class_id - 1
```

### 2.3 Prepared dataset tree

```text
data/
  raw/DeepPCB/PCBData/       # original dataset; gitignored
  processed/deeppcb_yolo/
    images/train/             # 850 tested images
    images/val/               # 150 tested images
    images/test/              # 500 tested images
    labels/train/             # YOLO .txt
    labels/val/
    labels/test/
    references/train/         # matching _temp.jpg
    references/val/
    references/test/
  splits/{train,val,test}.csv # image_id, original_path, reference_path, defect_count, group
  gt_original/                # NEVER served to annotation users
```

## 3. Selected machine learning and algorithmic approach

### 3.1 Primary model: YOLO11s fine-tuned from pretrained detection weights
- **Why YOLO11s?** Supports six-class box detection, direct bounding-box editing, well-supported Python inference, high-performance GPU training and useful CPU performance on modest 640² images.
- **Main checkpoint:** `yolo11s.pt` fine-tuned on DeepPCB tested images.
- **CPU fallback checkpoint:** separately fine-tune `yolo11n.pt` (do not merely serve the untrained COCO weights; their classes do not represent DeepPCB defects).
- **Input:** tested PCB image; expand monochrome images to three RGB channels consistently. Preserve geometry.
- **Output:** for each prediction `[x1,y1,x2,y2]` in original-image pixels, class 0..5, confidence 0..1, model version and inference time. Apply standard nonmaximum suppression.
- **Model boundaries:** trained model proposes defect *classes*. OpenCV differencing produces unlabeled suspicious *regions*, not trustworthy defect classes.
- **License:** Ultralytics YOLO11 AGPL-3.0 / commercial license. Review implications for publication/redistribution; cite the software, package version and model family.

**First training experiment** (document versions and CLI flags):

```bash
yolo detect train \
  model=yolo11s.pt \
  data=configs/deeppcb.yaml \
  epochs=100 imgsz=640 batch=16 patience=20 \
  optimizer=AdamW lr0=0.001 \
  device=0 seed=42 deterministic=True \
  project=runs/detect name=yolo11s_deeppcb
```

Run the **nano fallback** separately (same splits, comparable budget):

```bash
yolo detect train \
  model=yolo11n.pt data=configs/deeppcb.yaml \
  epochs=100 imgsz=640 batch=16 patience=20 \
  optimizer=AdamW lr0=0.001 \
  device=0 seed=42 deterministic=True \
  project=runs/detect name=yolo11n_deeppcb
```

These are **starting hyperparameters**. Verify compatibility against your pinned Ultralytics version. Inspect mAP curves and validation losses. Early stop or adjust only on validation. Start with a 1-epoch smoke test before any expensive training.

**Augmentation:** begin with conservative spatial transformations (horizontal/vertical flip and limited rotation if class semantics are orientation-invariant). Keep `hsv_*` changes minimal for binary/grayscale images; monitor mosaic/copy-paste because these can create unnatural copper topology and misleading labels. Do not augment the official test set. If paired images are ever augmented together, apply *identical geometry* to both tested/reference images.

**Recommended ablation:** compare `yolo11n` vs `yolo11s` on *exactly the same test split*, reporting accuracy and CPU/GPU latency. Add one augmentation ablation only if time permits.

### 3.2 Reference-image difference algorithm (classical CV)

Input: already aligned tested image `T` and defect-free reference `R`.
1. Validate same size and approximate alignment. DeepPCB pairs are preregistered; do not blindly realign unless visual inspection reveals offsets.
2. Convert to grayscale, optionally smooth with a small Gaussian kernel.
3. Compute `D = absdiff(T_gray, R_gray)`; optionally use binarized forms when lighting differences dominate.
4. Determine threshold from validation images only (fixed threshold or Otsu baseline); create `B = D > threshold`.
5. Use conservative 3×3 morphology/opening or closing, plus area filtering; examine if this erases tiny real defects.
6. Extract connected components/contours, turn into candidate boxes and attach a difference magnitude/area score.
7. Remove obvious image-edge and registration artifacts; cap excess flags to avoid alert floods.
8. Persist difference map/QA candidate boxes as separate artifacts (never as confirmed labels).

**Pseudocode:**

```python
reference = cv2.imread(reference_path, cv2.IMREAD_GRAYSCALE)
tested = cv2.imread(tested_path, cv2.IMREAD_GRAYSCALE)
assert reference is not None and tested is not None
assert reference.shape == tested.shape
diff = cv2.absdiff(tested, reference)
blurred = cv2.GaussianBlur(diff, (3, 3), 0)
_, binary = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
num, components, stats, centroids = cv2.connectedComponentsWithStats(binary, connectivity=8)
# Convert qualifying components into unlabeled region proposals.
# Tune the area/threshold policy using validation data only.
```

**Failure modes:** subpixel misregistration, illumination change, noise/binarization artifacts, closely spaced defects merging into one blob, very thin cracks being removed by filtering, and reference images that are not truly defect-free.

### 3.3 QA fusion and prioritization — the actual novel intervention

For each model box `b` and difference candidate `c`, compute overlap and/or center proximity using the original 640×640 pixel coordinates. Categories are *not* inferred from `c`.

**Flag types:**
- `possible_missed_defect`: difference candidate does not spatially match an existing AI or accepted human box.
- `unsupported_prediction`: AI box has low difference evidence and/or low detector confidence. This is a suggestion for review, **not a proof of false positive**.
- `possible_boundary_error`: detected box and difference region overlap but have markedly different extents.
- `reviewed`: annotator accepted/rejected/corrected the flag.

**Initial decision logic** (tune all thresholds with validation):

```text
candidate_difference_box overlaps any existing box sufficiently?
    YES: mark matching candidate reviewed/covered
    NO : queue "possible missed defect" and display candidate crop

yolo prediction confidence below review_threshold?
    YES: queue uncertain prediction for review

model detection and diff region are very inconsistent?
    YES: queue "inspect boundary / possible false positive"
```

Use a configurable overlap threshold (starting experiment 0.1–0.3 for diff-to-box matching, because pixel blobs and tight boxes differ), optional center containment, and `MAX_FLAGS_PER_IMAGE=15`. **Do not interpret low confidence as calibrated probability of error.** Compare QA against a fair confidence-only warning baseline with similar review budgets (e.g., top 5 flags per image).

### 3.4 Human correction and provenance

UI interactions on tested image: draw, move, resize, class change, accept, reject, delete, undo; zoom/pan; flip reference/difference overlay. Mark each annotation `source = manual | ai_proposal | ai_edited | qa_added`, `review_status = proposed | accepted | corrected | rejected`. Store every edit and timestamps with `model_version` and `session_id`.

**Critical protection:** do not let a prediction become part of the final exported gold-like dataset until it is explicitly accepted or edited by the user. Avoid silent auto-accept for this coursework.

## 4. Architecture and services

```text
Browser React + TypeScript + react-konva
  |  upload pair, view overlays, draw/edit boxes, accept/reject
  v
FastAPI (single service, HTTP REST)
  |-- image handling / storage / validation
  |-- annotation CRUD / session + event recording
  |-- POST /predict -> loaded fine-tuned YOLO11s/n
  |-- POST /analyze-reference -> OpenCV diff candidates
  |-- POST /review-flags -> QA fusion rules
  |-- GET /export/coco -> validator + ZIP builder
  +-- SQLite DB (SQLAlchemy) + filesystem uploads
            |
            +--> audit and performance logs

Offline only: scripts/prepare_dataset.py -> train/train_yolo.py ->
    evaluation/detection.py, effort.py, qa.py -> report figures
```

One API service and one React frontend are enough; **do not introduce a background inference queue or microservice architecture unless genuinely needed**. Use one loaded model per backend process; for CPU mode prefer a single worker to avoid repeated weight loads. Handle long inference requests with loading indicators/timeouts.

### 4.1 Minimum frontend screens
1. **Project / dataset screen:** upload tested PCB; optionally upload reference; display image list + saved progress.
2. **Annotation editor:** central tested image canvas, left reference/diff toggle, right class/proposal panel; draw rectangles/drag handles; zoom/pan; accept/edit/reject; save status; active time display.
3. **QA review tab:** ranked difference candidates with crop preview, reason, acknowledge/accept/reject.
4. **Export/evaluation page:** export button, completed image count, average measured annotation time (from real sessions, not placeholder), validated COCO preview.

### 4.2 API contract

| Verb | Route | Input | Output |
|---|---|---|---|
| POST | `/api/projects` | name, classes | project ID |
| POST | `/api/projects/{id}/images` | multipart tested image, optional reference | image ID, URLs, dimensions |
| GET | `/api/projects/{id}/images` | pagination | image summaries |
| GET | `/api/images/{id}` | image ID | metadata and latest labels |
| POST | `/api/images/{id}/predict` | optional model variant, conf threshold | boxes, classes, confidence, latency, version |
| POST | `/api/images/{id}/difference` | diff parameters | candidate boxes + overlay URL |
| POST | `/api/images/{id}/qa` | prediction version + current annotations | prioritized flags |
| PUT | `/api/images/{id}/annotations` | full revision with provenance | saved revision/version |
| POST | `/api/sessions` | condition `manual/ai/ai_qa`, image_id | session_id |
| POST | `/api/sessions/{id}/events` | action type, timestamp, details | event ID |
| POST | `/api/sessions/{id}/finish` | completion/quality review | elapsed_active_ms, actions |
| GET | `/api/projects/{id}/export/coco` | accepted annotations only | zip with `annotations.json`, `images/` |
| GET | `/api/health` | none | service ready, model configured |

Sample prediction:

```json
{
  "image_id": 23,
  "model_version": "yolo11s-deeppcb-v1",
  "latency_ms": 42.7,
  "detections": [
    {"bbox_xyxy": [102, 91, 143, 129], "class_id": 1,
     "class_name": "short", "confidence": 0.86, "proposal_id": "p-001"}
  ]
}
```

The `latency_ms` above is merely an API example, **not a measured performance claim**.

### 4.3 SQLite schema (minimal viable)

```text
projects(id PK, name, class_schema_json, created_at)
images(id PK, project_id FK, tested_path, reference_path NULL,
       width, height, split_tag NULL, checksum, created_at)
annotations(id PK, image_id FK, class_id, x1, y1, x2, y2,
            source, status, model_version NULL, revision, created_at, updated_at)
predictions(id PK, image_id FK, model_version, class_id, x1, y1,
            x2, y2, confidence, inference_ms, created_at)
review_flags(id PK, image_id FK, flag_type, x1, y1, x2, y2,
             score, reason, status, created_at)
sessions(id PK, image_id FK, annotator_code, study_condition,
         started_at, ended_at, active_ms, inference_ms, completed)
events(id PK, session_id FK, kind, annotation_id NULL,
       timestamp, metadata_json)
```

Maintain consistent coordinates in original-image pixels; canvas screen coordinates are only a frontend display transform. Use validated Pydantic models and constrain legal class IDs and box extent.

## 5. Exact repository structure

```text
pcbguard/
├── README.md
├── LICENSE                           # select with dependency licensing in mind
├── .env.example
├── .gitignore
├── compose.yaml                      # default CPU one-command startup
├── compose.gpu.yaml                  # optional advanced deployment
├── Dockerfile.api
├── Dockerfile.web
├── requirements.lock.txt             # pinned Python dependencies
├── frontend/
│   ├── package.json
│   ├── package-lock.json
│   ├── src/
│   │   ├── App.tsx
│   │   ├── api/client.ts
│   │   ├── types/annotation.ts
│   │   ├── components/UploadPair.tsx
│   │   ├── components/AnnotationCanvas.tsx
│   │   ├── components/ReferenceViewer.tsx
│   │   ├── components/ProposalList.tsx
│   │   ├── components/QAFlagPanel.tsx
│   │   ├── components/SessionTimer.tsx
│   │   └── components/ExportPanel.tsx
│   └── index.html
├── backend/
│   ├── app/main.py
│   ├── app/config.py
│   ├── app/database.py
│   ├── app/models.py                  # SQLAlchemy entities
│   ├── app/schemas.py                 # Pydantic payloads
│   ├── app/routers/{projects,images,predictions,annotations,export,sessions}.py
│   ├── app/services/yolo_service.py
│   ├── app/services/reference_diff.py
│   ├── app/services/qa_engine.py
│   ├── app/services/coco_exporter.py
│   └── app/services/event_logger.py
├── configs/
│   ├── deeppcb.yaml
│   ├── train_nano.yaml
│   └── train_small.yaml
├── scripts/
│   ├── download_instructions.md
│   ├── audit_dataset.py
│   ├── prepare_deeppcb.py
│   ├── inspect_samples.py
│   ├── validate_coco.py
│   └── smoke_test.py
├── training/
│   ├── train_yolo.py
│   ├── select_checkpoint.py
│   └── model_manifest.json
├── evaluation/
│   ├── detection.py                  # official test: mAP/F1/latency
│   ├── qa_ablation.py                # confidence-only vs disagreement QA
│   ├── effort.py                     # active times, clicks, intervals
│   ├── exported_quality.py           # corrected labels vs withheld GT
│   ├── plots.py
│   ├── results/                      # CSV/JSON/PNG generated outputs
│   └── README.md                     # exact reproduction commands
├── tests/
│   ├── test_conversion.py
│   ├── test_box_geometry.py
│   ├── test_qa_matching.py
│   ├── test_api.py
│   └── test_export.py
├── model_weights/
│   ├── README.md                      # how exact weights are obtained
│   └── .gitkeep
├── data/{raw,processed,splits,gt_original}/  # gitignored
├── storage/{uploads,exports}/         # persistent mounts, gitignored
├── deliverables/
│   ├── final_report.pdf
│   ├── demo_video.mp4
│   └── export_manifest.txt
└── docs/
    ├── architecture.md
    ├── methods.md
    └── references.bib
```

## 6. Deployment and reproducibility

`docker compose up` must start an app on a grader's **CPU-only** machine without requiring university GPU credentials. Build the web frontend into a served static bundle and run FastAPI separately, or proxy UI `/api` to backend. Persist SQLite, uploads, and exports in Docker volumes. Pin Python and Node versions; check CORS and reverse-proxy configuration. `MODEL_PATH` must resolve to a **fine-tuned PCB checkpoint**, not a generic COCO model; provide a self-contained prepackaged lightweight checkpoint or a stable public release asset plus offline installation instructions (license permitting). Never require a Hugging Face secret or student DataLab login for the default demo.

**Environment:**

```dotenv
APP_MODE=cpu
MODEL_PATH=/app/model_weights/yolo11n_deeppcb_best.pt
CONF_THRESHOLD=0.25
IOU_THRESHOLD=0.50
DATABASE_URL=sqlite:////app/storage/pcbguard.sqlite
MAX_UPLOAD_MB=25
```

**Install and run:**

```bash
git clone <YOUR-OWN-REPO-URL> pcbguard
cd pcbguard
docker compose up --build
# Open http://localhost:8080
```

Test the default **without NVIDIA GPU** and with a fresh Docker cache. Separate training dependencies from runtime where possible. Include a small legally shareable demo pair if distribution permissions permit; otherwise document a 1-command sample-data preparation process that downloads from the official source with proper permission.

## 7. Model quality and scientific evaluation

### 7.1 Independent evaluation sets
- **Train 850 pairs:** fine-tune YOLOs.
- **Validation 150 pairs:** select checkpoint, tune confidence/NMS and QA thresholds, inspect error modes; never train on these.
- **Official test 500 pairs:** final mAP/F1 and QA ablation. Do not tune hyperparameters on the test set.
- **Human timing experiment 60 images:** select a comparable subset of held-out test images, reserve their ground truth for offline quality evaluation only. Stratify by defect count/type and exclude duplicate appearance where possible. Aim for 20 assigned per condition per annotator, rather than expecting 60 manual labels *plus* 60 AI labels from one person in a short schedule.

### 7.2 Model metrics

```text
mAP@50            # standard IoU 0.50 detection benchmark
mAP@50:95         # COCO-style mean over IoUs 0.50..0.95
per-class AP, precision, recall, F1 at specified confidence
false positives/image, false negatives/image
inference p50 and p95 latency, hardware (A6000 GPU, local CPU)
optional performance by small/medium defect size, if supported by samples
```

**Do not report mask IoU/Dice** as a segmentation result: DeepPCB ground truth is boxes, not masks. Box IoU can be used to compare corrected human annotations against original bounding boxes. Describe the different match thresholds explicitly.

**Official test command:**

```bash
yolo detect val \
  model=runs/detect/yolo11s_deeppcb/weights/best.pt \
  data=configs/deeppcb.yaml split=test imgsz=640 \
  device=0 project=runs/eval name=final_test
```

### 7.3 Human effort experiment: three conditions

| Condition | AI proposals | Reference QA | User task |
|---|---|---|---|
| A. Manual | None | None | Draw + class all boxes |
| B. YOLO only | Yes | None | Accept/edit/delete/missing boxes |
| C. YOLO + QA | Yes | Yes | Review proposals plus prioritized discrepancies |

**Controls:** same interface, same images' general difficulty distribution, the same time-start/time-stop logic, fixed detector checkpoint, fixed thresholds, no GT shown. If recruiting 2–3 annotators, rotate the same image assignments across different conditions without showing an annotator the same image twice. Randomize/counterbalance condition order. If only one annotator, use disjoint stratified image subsets; state n=1 limitation.

**Metrics and formulae:**

```text
active_seconds_per_image
seconds_per_final_annotation
manual_draws, accepts, resizes, class_changes, deletes, qa_flag_reviews
annotation_quality: corrected human box precision/recall/IoU vs withheld GT
manual-to-assisted saving (%) = 100 * (mean(T_manual) - mean(T_assisted)) / mean(T_manual)
AI proposal acceptance (%) = unchanged accepted proposals / all proposals reviewed * 100
```

Track both **wall time** and **active interaction time**; record model latency separately, and report user-perceived end-to-end elapsed time as well. Exclude initial model load/warmup consistently, or show it as a separate startup cost. Report mean, median, SD/IQR, and bootstrapped 95% confidence interval where defensible. Do not call a small single-annotator study a statistically representative user trial.

### 7.4 QA evaluation and ablation

Use held-out test images without training leakage:

1. Generate frozen YOLO predictions for each image.
2. Compute reference difference boxes with thresholds tuned on validation only.
3. Generate QA flags using discrepancy rules.
4. Determine whether flagged regions correspond to ground-truth *missed* defects using IoU/proximity matching, and count spurious flags.
5. Compare **YOLO alone**, **confidence-only review queue**, **YOLO + reference QA** at matched review budgets (`top 3` or `top 5` flags per image).
6. Report: missed-defect recall, flag precision, false alerts/image, and how many human reviews required per true recovered defect.
7. Optional robustness test: deliberately remove/shift a known percentage of labels in copies of an otherwise verified annotation set. Distinguish synthetic error detection from native missed-defect detection.
8. Supplement with genuine timed interaction data, not only scripted simulations.

A QA alert is **not** automatically a corrected label: actual correction requires human confirmation.

### 7.5 Failure cases table to create from experiments

| Failure category | Why it matters | UI mitigation | Measurement |
|---|---|---|---|
| Missing tiny defect | Detector lacks small-object recall | Difference QA candidate | recovered misses |
| Wrong class (spur vs copper) | Ambiguous patterns | class selector and reference zoom | per-class confusion |
| Merged nearby defects | NMS / reference component merging | draw and split boxes | two-instance recall |
| Misalignment artifact | Difference map false positives | toggle reference overlay, reject | QA false-alert rate |
| AI false positive | Unnecessary correction | reject proposal | rejection rate |
| Over-alerting | QA wastes time | top-k review queue | total review time |

Create an annotated visual figure for at least **five** actual cases, with source IDs and model/QA outcomes.

## 8. COCO export and dataset deliverable

Produce `pcbguard_annotations.zip` containing:

```text
pcbguard_export/
  images/
    00041000_test.jpg
    ...
  annotations.json
  README.txt
  manifest.csv
```

COCO `annotations.json` must contain `images`, `annotations`, `categories`. For each box, write `[x_min, y_min, width, height]` in pixels, positive width/height, plus `area = width*height`, `iscrowd = 0`, unique IDs. Use `category_id` 1..6. The exported boxes must be **the reviewed app annotations**, not a copy of the source labels masquerading as user-produced annotations. Reference image filename and derivation metadata can go into `manifest.csv` or optional extension fields; avoid confusing standard COCO loaders.

```json
{
  "images": [{"id": 1, "file_name": "images/00041000_test.jpg", "width": 640, "height": 640}],
  "categories": [{"id": 1, "name": "open"}, {"id": 2, "name": "short"}, {"id": 3, "name": "mousebite"}, {"id": 4, "name": "spur"}, {"id": 5, "name": "copper"}, {"id": 6, "name": "pin-hole"}],
  "annotations": [{"id": 1, "image_id": 1, "category_id": 2, "bbox": [100, 90, 43, 39], "area": 1677, "iscrowd": 0}]
}
```

Example values are illustrative. Validate that every image exists, every referenced category exists, all coordinates are inside bounds, every image ID is unique, and `pycocotools.COCO(...)` can load the export. Be mindful of dataset author's research-only restriction: one project-specific exported dataset should be delivered as authorized via Moodle/private link unless redistribution is explicitly permitted.

## 9. Day-by-day schedule with non-negotiable acceptance criteria

| Date | Work | Definition of done |
|---|---|---|
| **18 Nov** | Clone data; inspect original format; choose title and scope; create repo and modules | Data accessible; 10 samples inspected; no licensing surprise |
| **19 Nov** | Audit samples, convert original labels, split 850/150/500, visualization and unit tests | Coordinate/class mapping tests pass, no pair leakage |
| **20 Nov** | React editor: upload, image rendering, manual boxes, class list, zoom/resize | Can manually annotate a new image in browser |
| **21 Nov** | FastAPI persistence, event logger, COCO export, Docker initial run | Manual full loop works; exported JSON passes validator |
| **22 Nov** | GPU smoke test; fine-tune YOLO11n then YOLO11s; record artifacts | Valid PCB checkpoint, validation results saved |
| **23 Nov** | Live `/predict`, editable suggestions, model latency logs | Upload→predict→correct→save works live |
| **24 Nov** | Paired-reference image viewer, difference map, components, tunable QA | OpenCV candidates visible, thresholds documented |
| **25 Nov** | Discrepancy QA queue, user review state, unit tests | Flags can be triaged and corrections persisted |
| **26 Nov** | Frozen model test, QA ablation, failure visualization | Real test metrics and at least 5 failure figures |
| **27 Nov** | Manual/YOLO/QA timing experiment; quality checks | Recorded events + study CSV and plots, no fake results |
| **28 Nov** | Draft final report; capture demonstration video; build exported annotated dataset | Report complete, demo covers full workflow |
| **29 Nov** | Clean-machine Docker trial, reproduce evaluation, verify Moodle files and private/public links | Submit all deliverables early |
| **30 Nov** | Contingency buffer, if this is actually Moodle's date | No major new features |

**Hard cut policy:** if behind, remove (1) fancy dashboard, (2) alternative models/augmentations, (3) optional QA alert types. Never cut upload/edit/save/export, live model assistance, model accuracy evaluation, effort experiment, or clean-run deployment. Prioritize plain React interface over elaborate styling.

## 10. Required deliverables and report outline

1. **Report (Moodle PDF):** abstract/summary; user problem and target user; related work and design rationale; feature justification; data and licensing; train/val/test protocol; YOLO and OpenCV details; frontend/backend and routes; experiment design; detector results; timing/effort results; QA ablation; failure cases; limitations, ethics/licensing; references.
2. **Source code (Git link):** original code, not a fork of CVAT/Label Studio. README with one-command CPU run, optional DataLab GPU guide, model weight acquisition/manifest and split reproduction, exact experiment commands, screenshots, known limitations.
3. **Demo video (Moodle):** show upload paired images → manual box drawing → AI proposal → correction → reference comparison/QA flag → save/reload → COCO export and open exported data; show terminal one-command setup at least briefly. Aim for clear workflow, no extended training footage.
4. **Exported annotations + images (link):** a genuinely reviewed dataset emitted by PCBGuard in COCO format; obey original dataset research-only use restrictions, supply authorized access route.

### Suggested result tables/figures
- Per-class detection AP and small/nano latency comparison.
- Manual vs AI vs AI+QA time per image with 95% CI and final-quality check.
- Confidence-only QA vs reference QA: flagged missed-defect recall at equal review budget.
- Five visual failure cases including misalignment false positives.
- Architecture figure and end-to-end workflow.

## 11. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Inference model missing from grader's CPU | Package or offer stable publicly accessible **fine-tuned** nano checkpoint; startup self-test |
| Original DeepPCB labels converted wrongly | Unit tests + rendered sample checks |
| Pair registration imperfect | Validate reference alignment; do not treat all differences as defects |
| QA introduces alert fatigue | Top-k alerts, validation tuning, evaluate net time benefit |
| Generic pretrained YOLO predicts unrelated classes | Must use DeepPCB-fine-tuned six-class weights |
| Inflated evaluation from leakage | Preserve original test, group/audit related train pairs |
| Model quality high but annotation slow | Measure inference+review time end-to-end, simplify UI |
| License conflict | Cite DeepPCB research-use condition and YOLO AGPL obligations; avoid public raw dataset export |
| Running out of time | Lock MVP on Nov 21 and preserve evaluation days |

## 12. References and official resources

- DeepPCB: https://github.com/tangsanli5201/DeepPCB
- DeepPCB paper: https://arxiv.org/abs/1902.06197
- YOLO11 documentation: https://docs.ultralytics.com/models/yolo11
- YOLO object detection dataset format: https://docs.ultralytics.com/datasets/detect
- YOLO training configuration: https://docs.ultralytics.com/usage/cfg
- Ultralytics licensing: https://www.ultralytics.com/license
- OpenCV documentation: https://docs.opencv.org/
- COCO API: https://github.com/cocodataset/cocoapi
- React Konva: https://konvajs.org/docs/react/
- FastAPI: https://fastapi.tiangolo.com/
- Docker Compose: https://docs.docker.com/compose/

**Final recommendation:** Prioritize one trained detector, one simple reference-difference method, one review queue, one export format, and a controlled 3-condition effort experiment. The scientific result is whether QA produces better annotation outcomes *without costing more time than it saves*.
