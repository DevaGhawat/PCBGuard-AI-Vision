# Engineering reference

Technical details retained from the pre-release README. The root README is the canonical startup and release guide. The PCB preset is optional; custom projects use their own ordered categories.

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
