# Manual versus AI-assisted annotation pilot

## Design for review

One annotator labels 24 distinct DeepPCB validation images in one fixed sequence. A is manual drawing. B requires one real YOLO11n suggestion request at the deployed confidence of 0.25. Both conditions have the same six classes, original-pixel coordinates, editing tools and defect-free reference view. Each image starts with zero confirmed boxes. The official detector evaluation at 0.55 is final and separate. Human effort and corrected-label quality are pending.

The revised freeze supersedes the allocation at `add4e1b`, before human data collection. Of 150 validation IDs, 117 remain after 33 distinct exclusions. The exclusion list comes from identifiable local development artifacts. It is checked into source so the selection does not depend on access to private reports. [Frozen IDs and pixel checksums](../config/effort-study.json)

| Prior exposure | Excluded validation IDs (original filename stems) |
|---|---|
| Smoke fit mosaics (three batches of eight, including the editor smoke image and the eight standalone smoke overlays) | 00041002, 00041003, 00041005, 00041013, 00041015, 00041030, 00041042, 00041044, 00041045, 00041047, 00041064, 00041066, 00041076, 00041101, 00041110, 00041111, 00041121, 00041126, 00041128, 00041130, 00041136, 00041158, 00041159, 00041162 |
| Stage 0 labeled review sheets | 00041042, 00041044, 00041045, 00041159, 00041162, 13000169, 13000194, 44000103, 77000081, 92000055 |
| Five validation failure visualizations | 13000022, 13000028, 13000135, 13000180, 77000081 |

Some IDs occur in multiple artifacts. No model scores enter the allocation. Give each board one A/B pair, then allocate the remaining pairs to the board furthest below its share of the 117 eligible images, subject to enough unused images. Board ties use sorted group ID. With seed 42, draw 25,000 candidate allocations without replacement within each candidate, always using identical board quotas for A and B. Minimize the absolute difference in total defects, then the sum of six absolute class differences, then the largest class difference. Retain the first tie. Shuffle each selected arm with the same RNG and place images in six A-B-B-A blocks.

| Board group | Eligible | A | B |
|---|---:|---:|---:|
| group00041 | 6 | 1 | 1 |
| group13000 | 24 | 2 | 2 |
| group20085 | 44 | 4 | 4 |
| group44000 | 6 | 1 | 1 |
| group50600 | 7 | 1 | 1 |
| group77000 | 14 | 1 | 1 |
| group92000 | 16 | 2 | 2 |

| Ground-truth composition | Images | Open | Short | Mousebite | Spur | Copper | Pin-hole | Total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A manual | 12 | 14 | 10 | 12 | 14 | 13 | 12 | 75 |
| B assisted | 12 | 14 | 10 | 13 | 13 | 13 | 12 | 75 |

Each board has equal representation in A and B. The selected candidate differs by one Mousebite and one Spur between arms.

The following original filename stems give the review order. The plan includes their board-group prefixes. Read each row left to right, then proceed to the next row.

| Block | A | B | B | A |
|---|---|---|---|---|
| 1 | 44000096 | 20085161 | 20085016 | 20085019 |
| 2 | 00041194 | 44000110 | 20085081 | 92000101 |
| 3 | 20085090 | 13000125 | 00041187 | 20085095 |
| 4 | 50600034 | 92000089 | 92000060 | 77000096 |
| 5 | 13000129 | 77000077 | 20085055 | 92000096 |
| 6 | 20085144 | 50600031 | 13000085 | 13000072 |

## Run after protocol approval

Use one workstation, one browser tab, one viewport and the same input device throughout. Keep the private prepared data and verified checkpoint on the host. Use a fresh named Compose project for this pilot and retain its data volume across breaks. From the repository root in PowerShell:

```powershell
.venv/training/Scripts/python.exe scripts/select_study.py bundle
$env:PCBGUARD_PORT = "18082"
docker compose -p pcbguard-pilot up --build -d --wait
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:18082/api/study/warmup"
```

The bundle command regenerates and checks the committed assignment, then copies 48 assigned JPEGs, the excluded warm-up tested JPEG and the plan to the private app input directory. The app mounts that directory and the model read-only. Ground-truth files stay outside the application. To reproduce the selection independently, run `python scripts/select_study.py select --plan storage/reproduced-study.json` with a fresh output filename.

Before the first timed session, wait for the warm-up response `{"status":"ready"}`. The endpoint verifies the excluded editor smoke image `group00041__00041002` against the frozen checksum, runs the deployed detector once, and discards its predictions. It creates no upload, session or timer event. Use the same single-process backend throughout. Repeat the command after any backend restart, outside active annotation. A cold backend refuses to start or resume B or serve a timed suggestion. If an old bundle is present, preserve it separately and prepare this revision in a fresh input directory.

1. Open `http://127.0.0.1:18082/?study=1`. Read these instructions before beginning. Use the supplied reference to identify every visible defect and draw one tight box per defect, choosing Open, Short, Mousebite, Spur, Copper or Pin-hole. Use the same standard of completeness in both conditions. Avoid label files, overlays, prior predictions, other tabs and assistance.
2. Choose **Prepare image pair**. Both images load behind a hidden workspace. Choose **Start annotation** when ready. Preparation and between-image breaks occur outside the timer.
3. In A, draw and classify all boxes manually. In B, choose **Suggest defects**, explicitly reject unsuitable proposals, accept useful ones, correct their geometry or class, and add missed defects manually. Resolve all pending proposals before finishing. A successful zero-proposal inference permits manual completion. Timed suggestion requests reuse the warmed detector. The active clock continues while the annotator waits for suggestions.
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

This is a descriptive, single-annotator pilot. Image-level difficulty can differ within a board group. Unrecorded previous exposure cannot be ruled out, and timeouts can affect sustained inspection. The fixed order distributes early and late trials across conditions but cannot eliminate fatigue or learning. Report these limitations alongside the observed effort and quality. Keep SQLite, images, raw events, exports and reports private.


## Tooling verification

Regression checks passed 31 Python tests, seven frontend unit tests, six Chromium workflows, TypeScript and the production build. The Chromium study check uses disposable sessions with excluded smoke images. It verifies that an additional 350 ms response delay on a real suggestion is credited to active time. A separate API check warms the detector before opening any study session, receives only readiness and checks that the event table stays empty. These are software checks. Human timing starts after protocol approval.

```powershell
.venv/training/Scripts/python.exe -m pytest -q
npm test --prefix frontend
npm run build --prefix frontend
$env:PATH = (Resolve-Path .venv/training/Scripts).Path + ';' + $env:PATH
$env:PCBGUARD_REAL_AI = "1"
npm run test:e2e --prefix frontend -- --workers=1
docker compose -p pcbguard-pilot config --quiet
```
