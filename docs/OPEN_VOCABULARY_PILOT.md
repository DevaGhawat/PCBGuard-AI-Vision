# YOLO-World v2 as an optional annotation assistant

**Decision: GO for an opt-in, human-reviewed integration prototype.** On this exploratory pilot, a user would have received 33 proposals for 25 saved objects. Twenty-two proposals matched, eleven needed review as false positives, and three labeled cars still required manual drawing. This supports testing an assistant with accept, edit and reject controls. Human effort and performance on unseen projects require separate evaluation.

## Pilot results

One scored prediction set per image. Precision, recall and F1 are micro-averaged from counts. Latency covers the synchronous CPU predict call, including model preprocessing and NMS. Each row gives median / p95 in milliseconds across three consecutive calls per decoded image.

| Project | Images | GT | TP | FP | FN | Precision | Recall | F1 | Warm ms, median / p95 | Calls |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Animals | 6 | 7 | 7 | 4 | 0 | .6364 | 1.0000 | .7778 | 191.39 / 223.73 | 18 |
| Indoor | 5 | 5 | 5 | 1 | 0 | .8333 | 1.0000 | .9091 | 179.74 / 198.26 | 15 |
| Street | 4 | 13 | 10 | 6 | 3 | .6250 | .7692 | .6897 | 186.31 / 193.61 | 12 |
| **Overall** | **15** | **25** | **22** | **11** | **3** | **.6667** | **.8800** | **.7586** | **185.68 / 216.60** | **45** |

| Project | Category (COCO ID) | TP | FP | FN | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| Animals | Dog (1) | 3 | 4 | 0 | .4286 | 1 | .6000 |
| Animals | Cat (2) | 2 | 0 | 0 | 1 | 1 | 1 |
| Animals | Bird (3) | 2 | 0 | 0 | 1 | 1 | 1 |
| Indoor | Cup (1) | 2 | 1 | 0 | .6667 | 1 | .8000 |
| Indoor | Bottle (2) | 2 | 0 | 0 | 1 | 1 | 1 |
| Indoor | Chair (3) | 1 | 0 | 0 | 1 | 1 | 1 |
| Street | Person (1) | 4 | 2 | 0 | .6667 | 1 | .8000 |
| Street | Car (2) | 4 | 4 | 3 | .5000 | .5714 | .5333 |
| Street | Bicycle (3) | 2 | 0 | 0 | 1 | 1 | 1 |

## Inputs and scoring

All three ZIPs passed the PCBGuard COCO export validator, including unique IDs, category and image references, readable original pixels, dimensions, bounded geometry and archive membership. The SHA-256 digests matched the private pilot hash register and remained identical after inference.

| Read-only archive | SHA-256 |
|---|---|
| animals-pilot-gt.zip | `54d08ac0e5ddde84f3aad4e3ecf0f961f53c8e18fe23050a421b80df2d1cc5b7` |
| indoor-pilot-gt.zip | `53a12ecb7c581de95df70c22da1ab1c67be1c0e712caa921573abfc7c12c7aa8` |
| street-pilot-gt.zip | `b87fe4ed11eed1ac166839907207c85c7b857633db8918233c41964c0acc28c7` |

Fourteen archived images matched files in the supplied domain source folders byte-for-byte. The extra animal demonstration image is COCO image 4, with one labeled dog. It contributed one TP at IoU .95. Excluding it descriptively would give 21 TP, 11 FP, 3 FN and F1 .7500 across 14 images. The primary table includes it.

The initial settings were fixed before scoring. In archive order (animals, indoor, street), call `YOLOWorld.set_classes` with the exact category strings in the COCO category array. A returned model index selects that array entry's COCO ID. Validate the returned vocabulary, original shape, finite scores and in-bounds coordinates. Use FP32, CPU, `imgsz=640`, confidence strictly above .25, class-aware NMS IoU .70, `max_det=300`, no augmentation and seed 42. No fitting or prompt search was performed.

Score the first warm call per image. In descending confidence order, match to the best remaining same-class human box when IoU ≥ .50. Ties in confidence retain detector order and equal IoUs use the smaller annotation ID. A human box is matched once. Unmatched proposals count as FP and unmatched human boxes as FN. The other two calls supply timing only. Coordinates in the private JSON are original-image pixel `[x, y, width, height]`. IDs are local to each archive.

## Cold start and CPU feasibility

The Windows host used an AMD Ryzen 7 7435HS, Python 3.11.9, Ultralytics 8.3.230, PyTorch 2.12.1+cpu, torchvision 0.27.1+cpu, NumPy 2.4.6 and Pillow 12.2.0. PyTorch used four threads during initial loading. Ultralytics' CPU device selection sets the prediction thread count to eight on this 16-logical-processor host.

One fresh process took **17.45 s** from starting model-library imports to returning its first result on a blank 640 × 640 image. Imports and loading the two local weights accounted for 16.56 s. Initial animal prompt encoding took 261 ms and the first predictor call took 551 ms. Switching to indoor and street took 110 and 121 ms respectively to encode their prompts. Each vocabulary had one blank warm-up call before scoring. The three text-feature fingerprints differed, and switching back to animals reproduced both the original fingerprint and the first animal image's boxes, classes and scores exactly.

Warm timings exclude archive reads, JPEG decode, prompt setup, scoring, overlays and HTTP. The p95 uses linear percentile interpolation. There are 15 distinct images and 45 repeated timings on a single machine. First-call time is a single observation with local files and an uncontrolled OS file cache.

A second fresh process, using the same command with `--out reports/world-pilot/reproduction-01`, reproduced every scored box, class, confidence, match and text-feature fingerprint exactly. It confirmed eight prediction threads. Its 45 calls measured 181.81 ms median and 221.85 ms p95, with 13.90 s to the first blank-probe result. The tables use the first run throughout.

## What an annotator would see

The private run contains a side-by-side overlay for every image. The left panel numbers saved human boxes and flags misses in pink. The right panel numbers proposals, showing the class, confidence, outcome and best same-class IoU. A low overlap can also come from a different, unlabeled object.

- **Animals 3.** The main dog matched at .91 IoU. Three additional Dog proposals occurred in the background with no overlap with the only labeled dog. In Animals 2 both labeled pets matched, with one additional Dog proposal. These four proposals account for every animal FP.
- **Indoor 5.** A blue handled vessel is labeled Bottle. YOLO-World placed nearly coincident Cup (.44 confidence) and Bottle (.35) boxes around it. Bottle matched at .99 IoU. Cup counted as FP. The two mug photographs elsewhere in this project are labeled Cup. A project-specific convention for mugs, handled bottles and travel cups matters even when the object's outline is clear.
- **Street 2.** Both labeled cars matched. A third car proposal reached only .40 best same-class IoU. **Street 4** contained all three missed objects, background car boxes about 45–57 pixels wide in a 1920-pixel image. One extra Person proposal overlapped a previously matched person at .66 IoU. The overlay shows why both delete/reject and manual drawing remain necessary.

Across domains, seven FP had zero same-class overlap, three had nonzero best same-class IoU below .50, and one overlapped an already claimed same-class target above the threshold. These are comparisons with saved annotations. Incomplete labeling, overlapping category meanings and localization errors can all affect the counts. Several categories have only one or two labeled examples. Pretraining exposure to these public-source pictures is unknown. This convenience sample supplies neither a held-out accuracy estimate nor a human time measurement.

## Reproduce privately

The experiment reads the project exports in place. It verifies both weight digests before loading. The detector is the official Ultralytics assets v8.3.0 small World v2 release, **25,923,032 bytes**, SHA-256 `9b2c17ab6124a913e9b3a5c170617920d91b0f01111a8479da69f00e2cf27792`. Changing vocabulary also requires the OpenAI ViT-B/32 encoder, **353,976,522 bytes**, SHA-256 `40d365715913c9da98579312b702a82c18be219cc2a73407c4526f58eba950af`. Together these downloads are about 362 MiB. The run used the Ultralytics CLIP fork version 1.0 at commit `7ffa84b3bfa40c42ecc1c77147a855e69cb2dd40` and ftfy 6.3.1. [Ultralytics YOLO-World documentation](https://docs.ultralytics.com/models/yolo-world/)

From the repository root in PowerShell, prepare a separate Python 3.11 environment. Git is required for the pinned CLIP dependency. The two downloads below are one-time setup on a machine with network access.

```powershell
py -3.11 -m venv .venv/world
$py = '.\.venv\world\Scripts\python.exe'
& $py -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.12.1 torchvision==0.27.1
& $py -m pip install -r requirements-dev.txt -r requirements-training.txt numpy==2.4.6 Pillow==12.2.0 opencv-python==5.1.0.95 ftfy==6.3.1 "git+https://github.com/ultralytics/CLIP.git@7ffa84b3bfa40c42ecc1c77147a855e69cb2dd40"
curl.exe -fL https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8s-worldv2.pt -o model_weights/yolov8s-worldv2.pt
curl.exe -fL https://openaipublic.azureedge.net/clip/models/40d365715913c9da98579312b702a82c18be219cc2a73407c4526f58eba950af/ViT-B-32.pt -o model_weights/ViT-B-32.pt
$env:YOLO_CONFIG_DIR = (Resolve-Path .venv/world).Path
$exports = 'C:\Users\Deva\Documents\PCBGuard-Evaluation-Private\exports'
& $py scripts/evaluate_world_pilot.py --exports $exports --out reports/world-pilot/reproduction-01
```

For the measured run, the machine already had the detector runtime in `.venv/training`. Only CLIP and ftfy were installed using `pip install --no-deps --target .venv/world-deps` at the versions above. The exact execution was:

```powershell
$env:PYTHONPATH = (Resolve-Path .venv/world-deps).Path
$env:YOLO_CONFIG_DIR = (Resolve-Path .venv/training).Path
.\.venv\training\Scripts\python.exe scripts/evaluate_world_pilot.py --exports 'C:/Users/Deva/Documents/PCBGuard-Evaluation-Private/exports' --out reports/world-pilot/run-01
```

Choose a new output path on each run. The script disables Ultralytics online checks and auto-install and supplies the encoder by verified local path. `results.json` contains archive and weight provenance, per-project and per-category metrics, per-image matches, missed IDs, confidences and raw timings. The overlays are named by domain and COCO image ID. Both assets and outputs live under ignored paths.

## Integration assessment

Verification ran `python -m unittest discover -s tests -v` (4 passed) and `.\.venv\training\Scripts\python.exe -m pytest -q -o faulthandler_timeout=60` (63 passed, one existing Starlette deprecation warning). The new tests cover project-local mapping with reordered and sparse IDs, stale names, original-pixel geometry, invalid output, duplicates, the inclusive IoU boundary, wrong classes and empty detections. A separate read-back checked all 15 overlay files, original labels, matched IoUs, one-to-one assignments and 45 positive finite timing samples. Run 01's JSON field `threads` records the load setting. Subsequent runs label it `load_threads` and record the effective `predict_threads` separately.

The existing frontend can display, accept, reject, resize and reclassify a proposal. The FastAPI response already carries a stable proposal UUID, local zero-based class index, confidence, original-pixel bounds, duration and model digest. An adapter could produce this contract for eligible custom projects, explicitly map the prompt slot to the persisted project label, and derive a stable proposal ID scoped to image, vocabulary and model. The editor accepts boxes at least one pixel wide and high, so an adapter must enforce that rule too.

The current API intentionally rejects custom prediction and custom AI provenance. The UI checks readiness and exposes the suggestion controls only for PCB. A future opt-in implementation needs project-aware capability checks, permission to save reviewed generic proposals with AI provenance, and a separate model path. Cache validated vocabulary embeddings by ordered labels and encoder identity. Serialize vocabulary changes and prediction on a shared detector, or isolate instances. The successful sequential replay leaves concurrent project switching untested. Keep the six-class PCB route and threshold independent and exercise its existing real-model regression before shipping. Missing detector or encoder should disable generic suggestions with a clear setup message while manual editing and export remain available.

Ultralytics describes its distributed code and trained models as AGPL-3.0 by default and offers Enterprise terms. The pinned Ultralytics CLIP fork ships an AGPL-3.0 license. The original YOLO-World repository lists GPLv3 and OpenAI's original CLIP repository lists MIT. Review the terms for the actual bundled components, model assets and intended examiner access before distributing a build. The supplied image source register has only a header. Image and overlay redistribution permission remains unverified. [Ultralytics licensing](https://www.ultralytics.com/license) · [Pinned CLIP fork license](https://github.com/ultralytics/CLIP/blob/7ffa84b3bfa40c42ecc1c77147a855e69cb2dd40/LICENSE) · [Original YOLO-World](https://github.com/AILab-CVC/YOLO-World) · [OpenAI CLIP license](https://github.com/openai/CLIP/blob/main/LICENSE)
