# Manual versus AI-assisted annotation pilot

## Design for review

One annotator labels 24 distinct DeepPCB validation images in one fixed sequence. A is manual drawing. B requires one real YOLO11n suggestion request at the deployed confidence of 0.25. Both conditions have the same six classes, original-pixel coordinates, editing tools and defect-free reference view. Each image starts with zero confirmed boxes. The official detector evaluation at 0.55 is final and separate. Human effort and corrected-label quality are pending.

Seed 42 samples 24 of the 150 seed-42 validation IDs after excluding the routinely used editor smoke image. From this sample, 5,000 shuffled 12/12 partitions are considered. Minimize the absolute difference in total defects, then the sum of absolute per-class differences, retaining the first tie. Each four-image block follows A, B, B, A. The checked-in plan preserves the sequence, conditions, original IDs, split-manifest hash, scoring-label digest and both image hashes. [Frozen assignments](../config/effort-study.json)

| Ground-truth composition | Images | Open | Short | Mousebite | Spur | Copper | Pin-hole | Total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A manual | 12 | 15 | 12 | 15 | 13 | 14 | 14 | 83 |
| B assisted | 12 | 14 | 11 | 15 | 14 | 14 | 14 | 82 |

The following original filename stems give the review order. The plan includes their board-group prefixes. Read each row left to right, then proceed to the next row.

| Block | A | B | B | A |
|---|---|---|---|---|
| 1 | 50600009 | 92000060 | 00041045 | 20085081 |
| 2 | 00041187 | 20085016 | 00041194 | 13000187 |
| 3 | 44000110 | 92000098 | 00041047 | 13000180 |
| 4 | 77000083 | 00041162 | 20085002 | 44000088 |
| 5 | 20085069 | 00041044 | 00041167 | 44000103 |
| 6 | 50600034 | 13000043 | 13000135 | 13000185 |

## Run after protocol approval

Use one workstation, one browser tab, one viewport and the same input device throughout. Keep the private prepared data and verified checkpoint on the host. Use a fresh named Compose project for this pilot and retain its data volume across breaks. From the repository root in PowerShell:

```powershell
.venv/training/Scripts/python.exe scripts/select_study.py bundle
$env:PCBGUARD_PORT = "18082"
docker compose -p pcbguard-pilot up --build -d
```

The bundle command regenerates and checks the committed assignment, then copies only the 48 JPEGs and plan to the private app input directory. The app mounts that directory and the model read-only. Ground-truth files stay outside the application. To reproduce the selection independently, run `python scripts/select_study.py select --plan storage/reproduced-study.json` with a fresh output filename.

1. Open `http://127.0.0.1:18082/?study=1`. Read these instructions before beginning. Use the supplied reference to identify every visible defect and draw one tight box per defect, choosing Open, Short, Mousebite, Spur, Copper or Pin-hole. Use the same standard of completeness in both conditions. Avoid label files, overlays, prior predictions, other tabs and assistance.
2. Choose **Prepare image pair**. Both images load behind a hidden workspace. Choose **Start annotation** when ready. Preparation and between-image breaks occur outside the timer.
3. In A, draw and classify all boxes manually. In B, choose **Suggest defects**, explicitly reject unsuitable proposals, accept useful ones, correct their geometry or class, and add missed defects manually. Resolve all pending proposals before finishing. A successful zero-proposal inference permits manual completion. The first assisted trial includes the detector's cold-load cost if the model has not been used in this backend. Subsequent requests reuse it.
4. Choose **Pause** before a break, refresh or closing the tab. Wait for **Resume annotation**. On return, resume the existing draft. A network error calls for reloading and checking the last recorded edit. If **Recover interrupted session** appears, use it and continue. Record any exceptional circumstances privately for the report.
5. Review the entire image and choose **Confirm final annotations**, including when your final count is zero. Confirmation locks that image and writes its boxes to ordinary SQLite annotations. Choose **Next assignment** for the next pair. Stop when the queue is empty. Use the regular editor's **Download COCO ZIP** for the image-inclusive saved annotations. Session events remain in SQLite.

## Measurement and audit

Each image gets an anonymous session UUID linked to the app image UUID, original dataset ID and assigned condition. Start and confirmation store UTC timestamps. Active time uses the browser's monotonic clock from the Start or Resume click through Pause or Confirm. This includes thinking time while active and time waiting for suggestions. Blur, hidden tabs and page exit request a pause. After 60 seconds without pointer, wheel or keyboard activity, credit ends at the 60-second boundary and the workspace hides. Explicit resume is required. Sustained motionless inspection can reach this timeout.

Every edit and a four-second heartbeat persist elapsed milliseconds. SQLite records an ordered event, clock update and draft in one transaction. Duplicate delivery of the same sequence and payload is idempotent. A conflicting sequence is rejected. Acknowledged edits, proposal decisions and undo/redo history survive refresh. A crash may lose an unacknowledged edit or the heartbeat tail. Recovery of a running session flags timing uncertainty and excludes the offline interval. An interval over 15 seconds or cumulative segment time more than 2 seconds ahead of or 15 seconds behind server wall time also flags the image and receives zero credit.

Counts describe performed operations even if subsequently undone. The report separates manual draws, accepts, rejects, edit operations on accepted AI boxes, distinct AI boxes edited, deletions, class changes, undo, redo and suggestion requests. A class edit on an AI box counts in both relevant columns. Final box count measures the confirmed snapshot.

## Offline analysis

After the final confirmation and COCO download, stop the study app to obtain a consistent SQLite copy. Use a fresh report directory. The existing evaluation environment can run the analysis. A separate Python 3.11 environment can install the offline analysis and test dependencies with `python -m pip install -r requirements-dev.txt`.

```powershell
docker compose -p pcbguard-pilot stop
docker compose -p pcbguard-pilot cp backend:/data/pcbguard.db storage/pilot-final.db
.venv/training/Scripts/python.exe scripts/analyze_study.py --database storage/pilot-final.db --output reports/effort-pilot
```

The script opens SQLite read-only, verifies the manifest and scoring-label fingerprints, and scores only completed images. Within each image, process final boxes in saved order, each with equal weight. Match the unused same-class ground truth with the highest IoU at or above 0.50, breaking ties by label-file order. Each label can match once. Extra boxes are FP and unmatched labels are FN. Pool TP/FP/FN for condition-level micro precision, recall and F1. Undefined ratios are JSON null.

`per-image.csv` contains status, IDs, timestamps, credited time, count and quality fields as applicable. `summary.json` includes these rows and arm totals. Time totals and medians use completed images with reliable timing. Quality includes all confirmed images, including timing-flagged ones. Report the denominators alongside all results. Relative time savings are 100 × (A total − B total) / A total, reported only when both complete, equal-size arms have usable timing and positive A time. A negative result means assistance took longer.

This is a descriptive, single-annotator pilot. Image difficulty and board layouts can differ between arms despite count and class balancing. Validation images can be familiar from development, and timeouts can affect sustained inspection. The fixed order distributes early and late trials across conditions but cannot eliminate fatigue or learning. Report these limitations alongside the observed effort and quality. Keep SQLite, images, raw events, exports and reports private.


## Tooling verification

The milestone regression run passed 29 Python tests, seven frontend unit tests, all six Chromium workflows, TypeScript and the production build. The browser study test used disposable sessions and the existing validation smoke image outside the 24 pilot assignments. It verified blur/pause, refresh, undo/redo, manual-mode AI restrictions and real assisted proposal acceptance, correction and rejection. A temporary bundle reproduced all 48 assigned JPEGs. Compose configuration validation passed.

```powershell
.venv/training/Scripts/python.exe -m pytest -q
npm test --prefix frontend
npm run build --prefix frontend
$env:PATH = (Resolve-Path .venv/training/Scripts).Path + ';' + $env:PATH
$env:PCBGUARD_REAL_AI = "1"
npm run test:e2e --prefix frontend -- --workers=1
docker compose -p pcbguard-pilot config --quiet
```
