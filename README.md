# PCBGuard

Project repository — [PCBGuard-AI-Vision](https://github.com/DevaGhawat/PCBGuard-AI-Vision).

**Status** · Stage 0 dataset preparation and Stage 1 Milestone 1 are complete. The FastAPI backend supports image upload, retrieval, and persistent metadata. The annotation UI, detector, QA, and Docker deployment are planned.

## Run the upload API

From the repository root:

```powershell
python -m pip install -r requirements.txt
python -m uvicorn backend.app.main:app
```

Open the interactive API docs at [localhost:8000/docs](http://127.0.0.1:8000/docs) or send a multipart upload with your own local images:

```powershell
curl.exe -F "image=@tested.jpg" -F "reference=@reference.png" http://127.0.0.1:8000/api/images
```

| Method | Endpoint | Result |
|---|---|---|
| GET | `/api/health` | Service status |
| POST | `/api/images` | `201` with ID, dimensions, creation timestamp, and image URLs |
| GET | `/api/images/{image_id}` | Stored metadata and image URLs |
| GET | `/api/images/{image_id}/tested` | Stored PCB image bytes |
| GET | `/api/images/{image_id}/reference` | Stored reference bytes, or `404` if absent |

The required `image` and optional `reference` fields accept single-frame JPEG and PNG based on decoded content. Paired images must have the same pixel dimensions. Missing fields and dimension mismatches return `422`, invalid or unsupported files return `415`, and oversized files return `413`. A well-formed unknown image ID returns `404`.

Set these environment variables before starting Uvicorn. The defaults keep all data under the Git-ignored `storage/` directory.

| Variable | Default |
|---|---|
| `DATABASE_URL` | `sqlite:///./storage/pcbguard.db` |
| `UPLOAD_DIR` | `storage/uploads` |
| `MAX_UPLOAD_MB` | `25` MiB per file |

SQLite stores one `images` row per upload with a UUID primary key, relative tested and optional reference paths, integer width and height, and an ISO 8601 UTC creation timestamp. Restart with the same database and upload directory to retrieve existing uploads. A separate 16-million-pixel cap limits image decoding. The per-file byte limit is checked after multipart parsing; this local API has no whole-request limit or authentication.

## Run tests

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

## Planned stack

React + TypeScript + Konva / FastAPI + SQLite / YOLO11n fine-tuned for six DeepPCB categories / OpenCV reference differencing / COCO ZIP export / reproducible evaluation / CPU-default Docker Compose.

## Codex CLI

From this folder after installing Codex CLI:

```bash
codex
```

Tell Codex to read `docs/FIRST_CODEX_PROMPT.md` and execute only Task 1. Codex can also use this folder through the desktop app or GitHub-connected Codex Cloud environment.
