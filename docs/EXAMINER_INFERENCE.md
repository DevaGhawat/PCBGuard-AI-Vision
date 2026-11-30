# Verify CPU inference on an examiner machine

Use Docker Desktop in Linux container mode, Git, Windows PowerShell 5.1 or newer and `curl.exe`. The first Compose build needs internet access for the base images and pinned application dependencies. Inference uses a local, read-only mount. The examiner smoke image is an original 640 × 640 drawing of PCB traces, pads and discontinuities. It can be used without access to DeepPCB or the study database.

## Clean setup with an authorized local checkpoint

The evaluated checkpoint is available on [Hugging Face](https://huggingface.co/DevendraG1/Annotra-YOLO11n-DeepPCB) ([download best.pt](https://huggingface.co/DevendraG1/Annotra-YOLO11n-DeepPCB/resolve/main/best.pt)). Download it for permitted research use and supply its local path when prompted. Start in an empty parent directory. Use a separate Compose project so demonstration uploads have their own SQLite database and volume.

```powershell
git clone https://github.com/DevaGhawat/PCBGuard-AI-Vision.git
Set-Location .\PCBGuard-AI-Vision
$weights = Read-Host 'Absolute path to the authorized best.pt'
$expected = (Get-Content .\config\yolo11n-evaluation-freeze.json -Raw | ConvertFrom-Json).checkpoint_sha256
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $weights -ErrorAction Stop).Hash -ne $expected) { throw 'Checkpoint SHA-256 mismatch' }
Copy-Item -LiteralPath $weights -Destination .\model_weights\best.pt -ErrorAction Stop

$env:COMPOSE_PROJECT_NAME = 'pcbguard-examiner'
$env:PCBGUARD_PORT = '18115'
$env:MODEL_PATH = '/models/best.pt'
docker compose up --build -d --wait
if ($LASTEXITCODE -ne 0) { throw 'Compose startup failed' }
docker compose exec -T backend python -m backend.app.verify_checkpoint
if ($LASTEXITCODE -ne 0) { throw 'Checkpoint verification failed' }
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\smoke_inference.ps1 -BaseUrl http://127.0.0.1:18115
if ($LASTEXITCODE -ne 0) { throw 'Upload and prediction smoke test failed' }
```

Open the [local PCB preset](http://127.0.0.1:18115/?project=pcb), select the uploaded `examiner-board.png`, and choose **Suggest defects**. Accept or correct a suggestion and choose **Save** to keep it in the demo volume. Use `docker compose stop` in the same shell to pause the demo.

## What the checks establish

- The verifier uses the same loader, CPU prediction settings and output validation as the API. It checks for the file, compares SHA-256 **before loading**, verifies the detection task and six class names in order, and runs a forward pass on an in-memory image. Exit code 0 and JSON with `status=ready`, `device=cpu` and the digest indicate success. Errors go to stderr with a nonzero exit code. Library settings are temporary. The command requires no application database or uploaded image.
- The expected digest is `40c370c9958d83e5a3e0d3573bb8541b7dced8eb088ff7b23029e8141b06da35`. Compose mounts `./model_weights` read-only at `/models`. The offline inference configuration disables Ultralytics online checks and automatic dependency installation.
- The HTTP smoke test checks readiness, uploads the synthetic PNG through the frontend proxy, then calls `POST /api/images/{id}/predict`. It requires the frozen digest, positive timing, and at least one detection with a valid ID, class, confidence and box inside the original image. A different image can legitimately produce zero detections. The script leaves one ordinary upload in the demo volume per run and saves no annotations. This checks the deployment path. Model accuracy is recorded in the [frozen evaluation](MODEL_EVALUATION.md).
- `GET /api/health` checks the application. `GET /api/model/readiness` separately checks AI capability. A missing file, digest mismatch or incompatible CPU runtime returns HTTP 503 with the reason. The editor displays the failure beside **Suggest defects** and manual drawing, saving and COCO export remain available. Install the authorized file and reload the page to retry. Restart the backend if replacing an already-loaded model. A successful readiness probe is cached per backend process. The application confidence is 0.25 and the frozen evaluation operating point is 0.55.

## Permission for an examiner handoff

The course supervisor accepted publication of the student-fine-tuned checkpoint. It is now available separately on Hugging Face; the downloaded file matches the recorded SHA-256. A successful hash comparison establishes file identity only, not licensing authorization. Independent upstream redistribution authorization remains unconfirmed. Use is subject to applicable upstream terms. The repository supplies code and the original smoke fixture.

DeepPCB's maintainers limit the dataset to research use. The repository also contains MIT terms for software and associated documentation. Research use alone does not establish permission to redistribute the images or this trained artifact to examiners or the public. [Dataset notice](https://github.com/tangsanli5201/DeepPCB#notification) · [Software license](https://github.com/tangsanli5201/DeepPCB/blob/master/LICENSE)

Ultralytics publishes the pinned runtime under AGPL-3.0 and states that its default licensing applies to trained models. Before publishing the combined application, container or weights, resolve corresponding-source and notice obligations for the intended distribution or network deployment, or establish coverage under a suitable alternative license. This project has no confirmed Enterprise grant. The Annotra application source is licensed under AGPL-3.0-only. This does not independently grant redistribution rights for third-party datasets or the specialist checkpoint. [Pinned runtime license](https://github.com/ultralytics/ultralytics/blob/v8.3.230/LICENSE) · [Ultralytics licensing guidance](https://www.ultralytics.com/license)
