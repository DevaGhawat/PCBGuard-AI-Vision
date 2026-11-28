# Annotra

Project repository · [PCBGuard-AI-Vision](https://github.com/DevaGhawat/PCBGuard-AI-Vision).

Annotra is a local AI-assisted image annotation platform. Create a project with your own categories, draw bounding boxes on JPEG or PNG images, and export the saved dataset as a standard COCO ZIP. Custom projects offer optional YOLO-World suggestions. The PCB preset uses the six-class YOLO11n detector. The official detector evaluation and human-effort study apply to that preset.

## Annotate a custom dataset

1. Start the application with `docker compose up --build` and open [Projects](http://127.0.0.1:8080).
2. Enter a project name and one category per line, in the order you want the IDs assigned. Select **Create project**. Names are trimmed, then spelling and capitalization are preserved. A project accepts 1–256 distinct categories.
3. Upload a JPEG or PNG. Select **Class for new boxes** and draw. Select a box to move, resize, change its class or delete it. **Save** writes the current image's boxes to SQLite. To resume later, open the project and select the image under **Previously uploaded images**.
4. Review the saved image and annotation counts, then select **Download COCO ZIP**. The archive contains this project's uploaded images and saved annotations. Editor class 0 maps to COCO category 1, continuing in the project's original category order. A zero-box image is included. For example, validate a two-category export with `python -m backend.app.validate_coco garden.zip --categories Leaf "Flower head"`.

The dashboard searches custom projects by name and summarizes their saved records. Open an image from its thumbnail or the image selector. The theme switch persists on this browser. In the ordinary workspace, **?** opens shortcut help. Use **B**, **V** and **H** to draw, select and pan, **F** to fit the image, and **Ctrl/⌘ S** to save. Shortcuts pause during text entry and modal dialogs.

For optional assistance, choose **Load AI assistant** in the project, then **Suggest objects** for the open image. Dashed boxes are proposals. Use **Accept & edit** to keep a proposal, resize it or correct its class. Use **Reject** to dismiss it. Draw anything the detector missed. **Save** persists reviewed and manually drawn boxes together. Editing and export also work without model weights.

In an existing custom project, open **Manage categories**. **Add category** appends a label. To rename one, choose it under **Category to edit**, enter the new name and select **Rename category**. Every box with that ID immediately displays the new name, including in future COCO exports. Pending suggestions clear and the assistant requires **Load AI assistant** again. Saved boxes, unsaved reviewed boxes and undo history keep their IDs.

**Possible label conflict** lists two pending suggestions when their project labels differ and their bounding-box intersection over union (IoU) is at least 0.85. The AI numbers, labels and confidence scores identify the boxes to compare. Either can be accepted, edited or rejected independently. Resolving one removes the pair from the warning. Distinct objects can overlap, and missed objects produce no warning.

This adds human review support only. The frozen pilot retains its original precision (0.6667), recall (0.8800) and micro-F1 (0.7586). The effect on annotation speed and final annotation quality requires prospective evaluation. [Pilot conflict analysis](docs/GENERIC_AI_ERROR_ANALYSIS.md)

## Enable generic AI suggestions

From a fresh clone run `docker compose up --build`. The one-shot `model-provision` service downloads the public detector and encoder (about 362 MiB combined) from their upstream URLs into the project's `generic-models` named volume. It checks SHA-256 before publishing each file and exits successfully before the backend starts. The backend mounts the cache read-only. In a custom project, choose **Load AI assistant**, then **Suggest objects**. [Upstream assets and manual download commands](docs/OPEN_VOCABULARY_PILOT.md#reproduce-privately)

| File | Purpose | Required SHA-256 |
|---|---|---|
| `yolov8s-worldv2.pt` | Ultralytics v8.3.0 pretrained YOLO-World v2 small detector | `9b2c17ab6124a913e9b3a5c170617920d91b0f01111a8479da69f00e2cf27792` |
| `ViT-B-32.pt` | OpenAI CLIP ViT-B/32 text encoder | `40d365715913c9da98579312b702a82c18be219cc2a73407c4526f58eba950af` |

Start with `docker compose up --build`. The CPU image includes PyTorch 2.9.1, torchvision 0.24.1, Ultralytics 8.3.230, ftfy 6.3.1 and the Ultralytics CLIP fork pinned to commit `7ffa84b3bfa40c42ecc1c77147a855e69cb2dd40`. Build-time package installation needs network access. Inference uses local assets and runs on demand. For native Python, install the CPU runtime below and run:

```powershell
python -m pip install ftfy==6.3.1 "clip @ https://codeload.github.com/ultralytics/CLIP/zip/7ffa84b3bfa40c42ecc1c77147a855e69cb2dd40"
$env:YOLO_OFFLINE = 'true'
$env:YOLO_AUTOINSTALL = 'false'
```

By default, each startup through Compose checks the cached bytes. A valid cache needs no model download. A missing or corrupt default file triggers up to three streamed download attempts with a 60-second socket timeout and backoff. The service writes a temporary file on the cache volume and atomically replaces the destination after the hash matches. On failure, inspect `docker compose logs model-provision`, correct the cause, and rerun `docker compose up --build`. At first inference load the backend independently verifies the files, encodes the ordered category names and runs a blank probe. Each process keeps one generic model and serializes vocabulary changes and predictions.

### Offline, explicit files and manual annotation

Set one of these modes in the checkout's `.env` or in the shell before starting Compose. An offline machine needs the application images built or imported in advance.

- **Verified assets already cached:** set `GENERIC_AI_MODE=offline` and run `docker compose up --no-build --pull never`. Missing or corrupt assets stop startup with the failing path and reason.
- **Bring your own verified files:** place the two files in `model_weights/`. Set `WORLD_MODEL_PATH=/models/yolov8s-worldv2.pt` and `WORLD_CLIP_PATH=/models/ViT-B-32.pt`. Either override works independently. Paths are inside the containers. Mount any additional external directory read-only at the same path in both services. External override files are verified in place; the operator supplies or repairs them.
- **Start the editor without generic models:** set `GENERIC_AI_MODE=manual` and run the same offline command. Provisioning skips both files. Generic AI requests return HTTP 503 with the mode in the message; uploads, editing, saving and COCO export remain available. Optional PCB inference still uses its separately supplied `MODEL_PATH`.

The default mode is `auto`. Restoring it and running `docker compose up --build` enables automatic provisioning again. Keep the named volume across restarts. For native Python, the loader continues to use local files in `model_weights/` or the explicit model paths.

Inference uses 640 pixels, confidence 0.25 and class-aware NMS IoU 0.70. The exploratory 15-image pilot found 22 TP, 11 FP and 3 FN (micro-F1 0.7586) on its nine labels. A post-hoc review examined competing labels, possible annotation omissions and missed small cars. Human effort on generic projects has yet to be measured. [Pilot results](docs/OPEN_VOCABULARY_PILOT.md) · [Error analysis](docs/GENERIC_AI_ERROR_ANALYSIS.md)

Obtain the assets through their upstream channels. Ultralytics lists AGPL-3.0 terms for its code and trained models and offers Enterprise terms. The pinned CLIP fork also ships an AGPL-3.0 license. Review the intended distribution and corresponding-source obligations before supplying a bundled application or weights. The PCB checkpoint has its own pending handoff approval. [Ultralytics licensing](https://www.ultralytics.com/license) · [CLIP fork license](https://github.com/ultralytics/CLIP/blob/7ffa84b3bfa40c42ecc1c77147a855e69cb2dd40/LICENSE)

## Run with Docker Compose

For examiner setup, use the PowerShell instructions to verify an authorized local checkpoint and run a real upload and prediction in an isolated Compose project. External checkpoint handoff is pending approval. [Examiner inference guide](docs/EXAMINER_INFERENCE.md)

From a clean checkout with Docker running in Linux container mode:

```sh
docker compose up --build
```

Open the editor at [127.0.0.1:8080](http://127.0.0.1:8080) and check [API health](http://127.0.0.1:8080/api/health). Set `PCBGUARD_PORT` if port 8080 is taken. Nginx serves the production React build and proxies `/api/…` to FastAPI over the Compose network. The only published port binds to localhost because the app has no authentication.

The Compose project’s `pcbguard-data` named volume stores SQLite and both uploaded images under `/data`. Use `docker compose stop` and `docker compose start` to pause and resume. `docker compose down` also preserves data. Avoid `docker compose down -v` for any project whose data you want to keep. The existing development database and uploads in `storage/` are separate. Each upload accepts up to two 25 MiB files, with a 51 MiB total request limit at Nginx.

Place the verified six-class DataLab `best.pt` in the local `model_weights/` directory before using Suggest defects. Compose mounts that directory read-only at `/models` and configures the backend with `MODEL_PATH=/models/best.pt`. With an empty directory, manual editing remains available and prediction returns HTTP 503 with a setup message. The backend installs CPU PyTorch and torchvision. The first build needs access to Docker's registry, the PyTorch CPU wheel index, PyPI, Debian mirrors and npm. The [training guide](docs/STAGE_2_TRAINING.md) gives the private checkpoint retrieval command, verified SHA-256, and validation metrics.

To run the Chromium workflows against Compose, point Playwright at an isolated test deployment. These tests write synthetic uploads and annotations to the target application.

```powershell
$env:PLAYWRIGHT_BASE_URL = 'http://127.0.0.1:8080'
npm run test:e2e --prefix frontend
Remove-Item Env:PLAYWRIGHT_BASE_URL
```

## Run the annotation editor locally

Start the API as described below. In a second terminal from the project root, run:

```powershell
npm ci --prefix frontend
npm run dev --prefix frontend
```

Open http://127.0.0.1:5173. Vite proxies `/api` requests to port 8000. Use Node 24 or a compatible current Node release.

Open a project, then upload a JPEG/PNG and optional reference. Choose a class and drag in Draw mode. Select mode supports moving boxes and resizing with corner handles. The annotation list selects boxes for class changes or deletion. Undo/Redo cover annotation edits. Pan mode moves the view, and zoom and Fit affect only display transforms. Coordinates remain original-image pixels. Resizes outside the image are rejected and moves are bounded.

In the ordinary editor, enclose the entire visible object and check its outer edges against the reference when available. The canvas shows the width and height in original pixels while you draw or resize. **Inspect selected box** centers the box with its surroundings and activates the resize handles. **Fit** restores the full image. With focus on an annotation-list button, use ↑ or ↓ to review adjacent boxes.

Boxes with exactly the same class and bounds get a dismissible duplicate warning. Both records remain available to save and export. Small boxes and partial overlaps alone do not trigger it. These aids address the extent mismatch seen in the completed study. Their effect on annotation quality requires a new prospective evaluation. [Study diagnostic](docs/STUDY_QUALITY_DIAGNOSTIC.md)

Use Save to persist all annotations for the current image. Reload restores the last saved version. The previously uploaded images selector reopens images after browser refresh or backend restart. Unsaved edits trigger discard confirmation on reload or image replacement and a browser warning on refresh/close.

In the PCB preset, choose **Suggest defects** for the current tested image. Numbered dashed boxes correspond to the AI suggestions list with class and confidence. **Accept & edit** selects a suggestion as a normal box. Drag or resize it, or change its class before saving. **Reject** dismisses it for this review. Repeated requests keep accepted IDs and current dismissals. Reloading or reopening starts a new review. Only saved boxes enter the COCO ZIP. AI-origin boxes keep their `source: "ai"` and original suggestion UUID through correction, save and reload.

```powershell
npm test --prefix frontend
npm run build --prefix frontend
npx --prefix frontend playwright install chromium
npm run test:e2e --prefix frontend
```

By default, Playwright starts both servers on ports 18000 and 15173 and uses synthetic images with a dedicated database and uploads under Git-ignored `storage/browser-test*` paths. Milestone 4 verification passed five frontend unit tests, the TypeScript check, the production build, three Chromium workflows in both local and Compose modes, and all 19 Python tests, including the three dataset tests.

Set `PCBGUARD_REAL_AI=1` and run `npm run test:e2e --prefix frontend -- predictions.spec.ts` against a dedicated Compose project to exercise the real model with the original synthetic board fixture. The test corrects a suggested class, saves and reloads the annotation, and checks the downloaded COCO JSON. It requires only the verified local weights.

On 22 November 2026, the 640 × 640 validation image produced seven suggestions. First and repeated prediction calls took 443 and 181 ms on the Windows laptop, and 330 and 129 ms in the CPU Docker backend, measured inside the prediction endpoint. These are two observations per environment on one image. Both deployments passed all five Chromium workflows.

Known tooling notices include a bundle above Vite's 500 kB warning threshold, the existing Starlette TestClient deprecation, and five npm high-severity development dependency advisories involving the glob-matching dependency chain. Public deployment remains pending.

## Run the upload API

From the repository root:

```powershell
python -m pip install -r requirements.txt
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.9.1 torchvision==0.24.1
python -m pip install ultralytics==8.3.230
python -m uvicorn backend.app.main:app
```

Open the interactive API docs at [localhost:8000/docs](http://127.0.0.1:8000/docs) or send a multipart upload with your own local images:

```powershell
curl.exe -F "image=@tested.jpg" -F "reference=@reference.png" http://127.0.0.1:8000/api/images
```

For a custom project, send `POST /api/projects` with `{"name":"Garden","categories":["Leaf","Flower head"]}`. Pass the returned UUID as `?project_id=<uuid>` on image, annotation, readiness, prediction, preview and export requests. Image URLs in responses already include the project. `GET /api/projects` lists custom projects and `GET /api/projects/{id}` returns the ordered labels. An image requested under another project returns 404. The prediction endpoint reads the labels from SQLite. A returned `class_id` is the zero-based index in this project's label list. COCO export uses that index plus one.

Both detectors return `predictions`, `inference_ms` and their own `model_sha256`. Generic timing covers the CPU predict call after model and vocabulary preparation. Proposals include an image-, model- and vocabulary-specific UUID, confidence and original-pixel bounds. The adapter validates the returned names, dimensions, class and geometry before responding. It omits subpixel extents that the save API cannot represent. Prediction and readiness write no annotations.

`PATCH /api/projects/{id}/categories` accepts `{"name":"Stem"}` to append or `{"category_id":1,"name":"Blossom"}` to rename a zero-based ID. It returns the updated project. The editor includes the optional `expected_categories` array, so a concurrent edit to a different vocabulary returns HTTP 409. Invalid IDs, duplicate names (case-insensitive), empty names and limit violations return 422. The PCB preset returns 403. Custom readiness and prediction responses include the ordered `categories` used by YOLO-World.

The unqualified endpoints still use the PCB preset. The project tables store custom project definitions and image membership. Existing image, annotation and study rows need no backfill. An older application does not understand custom project membership and should use its original volume or a pre-upgrade backup.

| Method | Endpoint | Result |
|---|---|---|
| GET | `/api/health` | Service status |
| GET | `/api/model/readiness` | Verified CPU model status and digest, or error details when suggestions are unavailable |
| POST | `/api/images` | `201` with ID, dimensions, creation timestamp, and image URLs |
| GET | `/api/images/{image_id}` | Stored metadata and image URLs |
| GET | `/api/images/{image_id}/tested` | Original uploaded image bytes |
| GET | `/api/images/{image_id}/reference` | Stored reference bytes, or `404` if absent |
| POST | `/api/images/{image_id}/predict` | No request body. Returns `predictions`, `inference_ms` and `model_sha256` |

In the PCB preset, each prediction has a stable `id`, a zero-based `class_id` (Open, Short, Mousebite, Spur, Copper, Pin-hole), `confidence` in [0, 1], and top-left `x, y, width, height` in original tested-image pixels. A successful request can return an empty list. CPU inference uses 640 px and confidence 0.25. The model loads once per API process on first use. Timing includes image conversion and the prediction call, including first-call warm-up, and excludes checkpoint loading and queueing. Prediction writes no annotations. Unknown images return 404, missing stored pixels 409, missing or incompatible weights/runtime 503, and invalid detection output 500.

The required `image` and optional `reference` fields accept single-frame JPEG and PNG based on decoded content. Paired images must have the same pixel dimensions. Missing fields and dimension mismatches return `422`, invalid or unsupported files return `415`, and oversized files return `413`. A well-formed unknown image ID returns `404`.

Set these environment variables before starting Uvicorn. The defaults keep all data under the Git-ignored `storage/` directory.

| Variable | Default |
|---|---|
| `DATABASE_URL` | `sqlite:///./storage/pcbguard.db` |
| `UPLOAD_DIR` | `storage/uploads` |
| `MAX_UPLOAD_MB` | `25` MiB per file |
| `MODEL_PATH` | `model_weights/best.pt` locally, `/models/best.pt` in Compose |

SQLite stores one `images` row per upload with a UUID primary key, relative tested and optional reference paths, integer width and height, and an ISO 8601 UTC creation timestamp. Restart with the same database and upload directory to retrieve existing uploads. A separate 16-million-pixel cap limits image decoding. The per-file byte limit is checked after multipart parsing; this local API has no whole-request limit or authentication.

## Run tests

The real YOLO-World API test consumes selected images read-only from the private pilot exports and uses a temporary SQLite database. Set `PCBGUARD_WORLD_PILOT_EXPORTS` to the directory containing the three ZIPs to include it in pytest. For the real browser review test, use a dedicated localhost Compose project and set `PLAYWRIGHT_BASE_URL` to its URL, `PCBGUARD_REAL_AI=1` and `PCBGUARD_WORLD_SMOKE_IMAGE` to the authorized private `Cat_and_dog_in_a_village_in_Georgia.jpg`. Run `npm run test:e2e --prefix frontend -- --workers=1 predictions.spec.ts world.spec.ts`. This uploads a copy into the test project's volume.

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m unittest discover -s tests -v
```

## Start here

1. Read `AGENTS.md` (agent rules), `TASKS.md` (implementation stages), and `docs/COURSE_REQUIREMENTS.md`.
2. Read `docs/PCBGuard_Complete_Implementation_Blueprint.md` (full design, **not** proof of implementation).
3. Paste `docs/FIRST_CODEX_PROMPT.md` into Codex.
4. Review actual changes, run tests, commit each verified milestone.

## Existing starter scripts

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v

# separately obtain source from https://github.com/tangsanli5201/DeepPCB
python scripts/audit_dataset.py --root data/raw/DeepPCB --output reports/data_audit
python scripts/prepare_deeppcb.py --root data/raw/DeepPCB --output data/processed/deeppcb --seed 42 --validation 150
```

The source license restricts DeepPCB images to research use. Keep images out of a public repository and verify what sharing is allowed for the required export. Never upload secrets or unrestricted real study logs.

## Train YOLO11n

Run `python -m pip install -r requirements-training.txt` and `python scripts/train_yolo11n.py check` from the repository root. The [Stage 2 training guide](docs/STAGE_2_TRAINING.md) covers pretrained weights, CPU and CUDA smoke commands, full training, validation artifacts, and SRH DataLab transfer.

## Evaluate YOLO11n

The final official test covered 500 images. YOLO11n achieved mAP@50 of 0.973245 and mAP@50:95 of 0.763741. At the validation-selected confidence of 0.55 its micro-F1 was 0.942572. The live editor uses 0.25 for human review. [Model evaluation](docs/MODEL_EVALUATION.md)

## Annotation effort pilot

The completed 24-image study observed a 42.11% reduction in active time. Frozen same-class F1 at IoU 0.50 was 0.34615 for manual annotation and 0.95597 for AI-assisted annotation. The read-only diagnostic examines box size, class confusion and matching order. [Annotation quality audit](docs/STUDY_QUALITY_DIAGNOSTIC.md)

The study workspace at `/?study=1` records timed manual and AI-assisted annotation in SQLite. Each condition has 12 distinct validation images with matching board-group counts. Warm the detector with the excluded smoke image before timing begins. The protocol includes setup, the complete order, interruption handling, COCO export and offline quality scoring. The final experiment uses the dedicated `pcbguard-final` project on port 18084 with `PCBGUARD_STUDY_INPUT_DIR=./storage/study-inputs-final`. The default mount still points to the practice bundle. [Study procedure and analysis](docs/EFFORT_STUDY.md)

## Planned stack

React + TypeScript + Konva / FastAPI + SQLite / YOLO11n fine-tuned for six DeepPCB categories / OpenCV reference differencing / COCO ZIP export / reproducible evaluation / CPU-default Docker Compose.

## Codex CLI

From this folder after installing Codex CLI:

```bash
codex
```

Tell Codex to read `docs/FIRST_CODEX_PROMPT.md` and execute only Task 1. Codex can also use this folder through the desktop app or GitHub-connected Codex Cloud environment.

## Annotation persistence (Milestone 2B)

`GET /api/images` lists uploaded images. `GET /api/images/{id}/annotations` returns an `annotations` array. `PUT` to the same URL atomically replaces the array, including an empty array to delete all boxes. Each box has a UUID `id`, integer `class_id` 0–5, and finite original-pixel `x`, `y`, `width`, `height`. Coordinates must stay inside the image, with width and height at least one pixel. Invalid requests return 422 without changing saved annotations.

The new SQLite `annotations` table uses `(image_id, id)` as its primary key, links `image_id` to `images.id`, and stores class, geometry and array order. Startup adds the table to existing databases. Existing uploads start with empty annotation sets. Save failures preserve local edits; successful saves preserve undo/redo. Reload resets editing history to the saved state.

On databases created before AI assistance, startup adds a nullable `source` column. Existing annotation IDs, geometry and order are preserved. The API omits `source` for legacy and manual boxes.

This single-user milestone uses last-successful-save semantics for concurrent clients. There is no conflict detection or autosave. Image listing is currently unpaginated. COCO export is available as described below.

## Generate and validate a submission COCO ZIP

Use a dedicated Compose project for submission and populate it only with images approved for delivery. From the repository root in PowerShell, choose a fresh project name and a free port:

```powershell
$env:COMPOSE_PROJECT_NAME = 'pcbguard-submission'
$env:PCBGUARD_PORT = '18117'
docker compose up --build -d --wait
```

1. For the six-class PCB export, open the [submission preset](http://127.0.0.1:18117/?project=pcb), upload each permitted image, annotate it, and choose **Save**. Check any zero-box images deliberately.
2. Choose **Ordinary uploads** under **Export scope**. Compare the displayed image and saved-annotation counts to the intended submission. **Download COCO ZIP** downloads the tested JPEG/PNG bytes and saved boxes. Unsaved edits prompt for confirmation and stay local. If another client changes the counts, the editor refreshes the preview and asks you to review it again. Use a quiet project for the final export because equal counts can describe different edits.
3. Save the ZIP privately. The following commands are an alternative to the browser download and validate the result with the same CPU backend image. Run them after saving, in the same PowerShell session. Each run uses a fresh local directory.

```powershell
$api = "http://127.0.0.1:$env:PCBGUARD_PORT/api/export/coco"
Invoke-RestMethod "${api}/preview?scope=uploads"
$out = New-Item -ItemType Directory -Path ("exports/submission-" + [guid]::NewGuid())
$zip = Join-Path $out.FullName 'pcbguard-coco.zip'
curl.exe --fail --show-error --silent --output $zip "${api}?scope=uploads"
if ($LASTEXITCODE -ne 0) { throw 'COCO download failed' }
docker compose run --rm --no-deps --volume "$($out.FullName):/export:ro" backend python -m backend.app.validate_coco /export/pcbguard-coco.zip
if ($LASTEXITCODE -ne 0) { throw 'COCO archive failed validation' }
Get-FileHash -Algorithm SHA256 -LiteralPath $zip
```

Compare the validator's image and annotation totals with the reviewed counts. Retain the digest with the submission record. With local backend dependencies installed, the equivalent read-only check is `python -m backend.app.validate_coco PATH_TO_ZIP`. The validator checks this project's detection format, required fields, unique IDs, references, finite in-bounds boxes, area, six categories, image format and dimensions, readable image pixels, and exact archive membership. The API validates each completed ZIP before sending it. A missing or inconsistent stored image fails the export with HTTP 409.

| Scope for `GET /api/export/coco` and `GET /api/export/coco/preview` | Included images |
|---|---|
| `uploads` (default) | Ordinary uploads with no linked study session, including uploads with zero saved boxes |
| `completed-study` | Tested images from completed sessions with their confirmed, saved boxes, including confirmed zero-box images |
| `all` (explicit API-only compatibility option) | Every PCB-preset image, including unfinished study sessions. Only persisted annotations are exported. An unfinished image can appear empty. |

Before this milestone the unqualified download included every stored image. Callers needing the former membership must request `?scope=all`. Ordinary uploads retain the filename `pcbguard-coco.zip`. Explicit study and legacy downloads use `pcbguard-completed-study-coco.zip` and `pcbguard-all-coco.zip`. All three use the same ZIP layout. Unknown scopes return HTTP 422. The preview returns `scope`, `images` and `annotations`; the download headers `X-Export-Images` and `X-Export-Annotations` describe its own SQLite snapshot.

For the PCB preset, COCO category IDs map from the editor IDs by adding one: 0 Open → 1 open, 1 Short → 2 short, 2 Mousebite → 3 mousebite, 3 Spur → 4 spur, 4 Copper → 5 copper, 5 Pin-hole → 6 pin-hole. Boxes use original-image `[x, y, width, height]`; area is width × height and iscrowd is 0. Image and annotation IDs are positive integers unique within each export. UUID filenames stay stable across exports. Images with no saved boxes are included with no annotations.

The ZIP contains only `annotations.json` and `images/<upload-uuid>.jpg` or `.png`. References, AI proposals, study events, ground truth and database files are excluded. ZIP generation spills to a temporary file above 8 MiB; the browser buffers the download.

**Delivery restriction.** Scope follows the database session link. A DeepPCB file uploaded manually is still an ordinary upload and retains its research-use restriction. Keep sensitive ZIPs private. Supply a DeepPCB-derived archive only after permission covers the recipients and delivery channel. For a deliverable without that permission, use images you own or have permission to share. [DeepPCB dataset notice](https://github.com/tangsanli5201/DeepPCB#notification)

Run `python -m pytest -q tests/test_image_api.py -k coco` after installing the development requirements to verify the export. The parser test uploads three same-name PNG and JPEG fixtures through the API, saves six boxes across two images, then reopens the database in a new application instance before exporting. It checks ZIP integrity, UUID filenames, exact tested-image bytes, dimensions, class mapping and box coordinates. The third image has zero annotations. A separate test covers an empty dataset.
