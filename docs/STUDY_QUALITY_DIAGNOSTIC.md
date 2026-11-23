# Annotation quality audit of the completed effort study

The frozen result reproduced exactly from the completed SQLite backup. Manual A scored 27 TP, 51 FP and 51 FN (micro-F1 0.34615). AI-assisted B scored 76 TP, 5 FP and 2 FN (micro-F1 0.95597). Each arm covered 12 images and 78 reference defects. A contained 78 confirmed boxes and B contained 81. All 24 sessions completed with eligible timing. Recorded active time was 814,996 ms in A and 471,791 ms in B, an observed reduction of 42.11125% for this annotator and allocation.

## Class and coordinate checks

The UI order is Open, Short, Mousebite, Spur, Copper, Pin-hole. SQLite and prepared YOLO labels use IDs 0 through 5 in that order. Original DeepPCB and the saved COCO export use IDs 1 through 6 in the same order. The original DeepPCB README gives the numeric mapping in its annotation-format paragraph. [DeepPCB source](https://github.com/tangsanli5201/DeepPCB/blob/08e98c4db5922613fb97176eb3d6497d48260cb1/README.md#image-annotation)

The audit checked all 156 original labels against the converted records, in order. Subtracting one from the original class ID reproduced the saved YOLO class. Denormalizing each YOLO box reproduced the original pixel corners within 0.00001 px. The tested and reference JPEG dimensions, manifest dimensions, SQLite dimensions and COCO image dimensions all agreed at 640 × 640. Exported tested pixels matched the frozen image SHA-256.

The editor reverses pan and zoom before drawing, and applies resizing in image coordinates. All 159 confirmed SQLite boxes had valid class IDs and positive in-bounds pixel extents. Their saved `[x, y, width, height]` and classes matched the COCO export for the corresponding image. Scoring used `[x, y, x + width, y + height]` directly. These checks cover all 78 manual boxes. They verify the stored coordinate frame; they cannot establish what boundary the annotator intended.

## Diagnostic sensitivity

Counts pool images within each condition. The frozen metric processes confirmed boxes in saved order, matching each to the highest-IoU unused same-class label in the same image. Thresholds are inclusive. Tied overlaps keep label-file order. The class-agnostic calculation uses identical geometry and ignores class during matching. Its F1 measures spatial agreement only.

| Condition | IoU | Class rule | TP | FP | FN | Precision | Recall | Micro-F1 |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| Manual | 0.25 | Same class | 67 | 11 | 11 | .85897 | .85897 | .85897 |
| Manual | 0.25 | Any class | 70 | 8 | 8 | .89744 | .89744 | .89744 |
| **Manual** | **0.50** | **Same class, primary** | **27** | **51** | **51** | **.34615** | **.34615** | **.34615** |
| Manual | 0.50 | Any class | 28 | 50 | 50 | .35897 | .35897 | .35897 |
| Manual | 0.75 | Same class | 4 | 74 | 74 | .05128 | .05128 | .05128 |
| Manual | 0.75 | Any class | 4 | 74 | 74 | .05128 | .05128 | .05128 |
| Assisted | 0.25 | Same class | 76 | 5 | 2 | .93827 | .97436 | .95597 |
| Assisted | 0.25 | Any class | 76 | 5 | 2 | .93827 | .97436 | .95597 |
| **Assisted** | **0.50** | **Same class, primary** | **76** | **5** | **2** | **.93827** | **.97436** | **.95597** |
| Assisted | 0.50 | Any class | 76 | 5 | 2 | .93827 | .97436 | .95597 |
| Assisted | 0.75 | Same class | 75 | 6 | 3 | .92593 | .96154 | .94340 |
| Assisted | 0.75 | Any class | 75 | 6 | 3 | .92593 | .96154 | .94340 |

Maximum-cardinality bipartite matching used augmenting paths on the eligible overlaps. Forward greedy, reverse greedy and maximum cardinality returned the same match **count for every image**, in both conditions at every listed threshold and class rule. Match identities can differ when boxes compete for one label, as on assisted image `group50600__50600031`. No image gained a TP by allowing reassignment. All follow-up thresholds are diagnostic.

## Class confusion among spatial matches

Rows are ground truth and columns are the confirmed class. Each table entry below is **manual / assisted**, conditional on a class-agnostic saved-order match at IoU ≥ 0.50. Unmatched boxes are accounted for separately.

| Truth ↓ / confirmed → | Open | Short | Mousebite | Spur | Copper | Pin-hole |
|---|---:|---:|---:|---:|---:|---:|
| Open | 7 / 16 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Short | 0 / 0 | 8 / 12 | 0 / 0 | **1 / 0** | 0 / 0 | 0 / 0 |
| Mousebite | 0 / 0 | 0 / 0 | 3 / 14 | 0 / 0 | 0 / 0 | 0 / 0 |
| Spur | 0 / 0 | 0 / 0 | 0 / 0 | 2 / 11 | 0 / 0 | 0 / 0 |
| Copper | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 3 / 11 | 0 / 0 |
| Pin-hole | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 4 / 12 |

At 0.50 the single off-diagonal pair was a Short confirmed as Spur on `group44000__44000110`. At 0.25, three manual spatial pairs had different classes (Open → Mousebite, Short → Spur, Spur → Open). All 76 assisted spatial matches at both thresholds had the correct class.

## What accounts for the discrepancy?

For every box left unmatched by class-agnostic matching at 0.50, the audit measured its best IoU with **any** box on the opposite side of that image, including already-used boxes.

| Unmatched side | Best IoU = 0 | (0, 0.25) | [0.25, 0.50) | [0.50, 0.75) | [0.75, 1] | Total |
|---|---:|---:|---:|---:|---:|---:|
| Manual confirmed boxes | 5 | 3 | 42 | 0 | 0 | 50 |
| Manual ground truth | 5 | 3 | 42 | 0 | 0 | 50 |
| Assisted confirmed boxes | 1 | 0 | 2 | 0 | 2 | 5 |
| Assisted ground truth | 2 | 0 | 0 | 0 | 0 | 2 |

**Manual box extent explains most of the shortfall against the dataset labels.** Of 50 spatially unmatched confirmed boxes, 45 overlapped a ground-truth defect. Every one of those 45 was smaller than its highest-overlap ground-truth box. The median confirmed-to-truth area ratio was 0.388. Of the 45, 43 lay entirely inside the corresponding ground-truth box and 43 had less than half its area. A box with less than half the target area cannot reach IoU 0.50 with that target even with perfect containment. The other five confirmed boxes had zero overlap with any label, and five labeled defects had zero overlap with any confirmed box. Equal overall counts therefore masked both misses and extras. One additional wrong-class spatial match accounts for the step from 50 spatial FP/FN to 51 primary FP/FN.

**Assisted errors had a different pattern.** Both missed ground-truth defects had zero overlap with any confirmed box. Of five extra boxes, one had zero overlap, two had best IoU in [0.25, 0.50), and two exceeded 0.75 against already-matched ground truth. The latter two were redundant under one-to-one scoring. The 76 matched classes were all correct.

### Three manual cases

| Original dataset ID | Confirmed / truth | Primary TP / FP / FN | Evidence |
|---|---:|---:|---|
| `group20085__20085094` | 5 / 5 | 0 / 5 / 5 | All five matched the correct class at 0.25. Their best IoUs ranged from 0.325 to 0.460. At 0.50 even class-agnostic matching found zero pairs. |
| `group13000__13000044` | 10 / 9 | 1 / 9 / 8 | At 0.25 all nine ground-truth boxes matched spatially and eight matched by class. One Spur was marked Open and one extra Mousebite had zero overlap. At 0.50 only one Mousebite qualified. |
| `group92000__92000013` | 5 / 6 | 5 / 0 / 1 | All five confirmed boxes matched by location and class at 0.50. One ground-truth Short had no overlapping confirmed box. |

The comparisons support a box-size mismatch with the dataset convention for many manual annotations. They provide no evidence of an ID offset, a global scale error or lost matches due to greedy assignment. The audit cannot infer the annotator's intent or establish a causal effect of assistance from one annotator working on disjoint images. The frozen primary F1 remains the reported study endpoint.

## Reproduce the private diagnostic

From the repository root, use the study analysis environment and the completed, offline SQLite backup. The command reads the existing COCO ZIP, final report files, frozen plan, and raw and prepared validation data. It verifies the complete primary JSON and per-image CSV before publishing new outputs.

```powershell
.venv/training/Scripts/python.exe scripts/diagnose_study.py
.venv/training/Scripts/python.exe -m pytest -q tests/test_study_diagnostic.py
```

The default destination is `reports/effort-diagnostic/`. A repeat run requires a fresh destination, e.g. `--output reports/effort-diagnostic-repeat`. The database connection is immutable and read-only. The private diagnostic JSON records the input checksums, per-image boxes and spatial partners, confusion counts, geometry summaries and comparison metrics. The CSV contains the pooled metrics for every matching method. Each of the 24 PNGs shows the tested PCB twice, with ground-truth and confirmed boxes in separate panels, alongside the defect-free reference. Pink means unmatched, yellow indicates a class disagreement and green indicates a same-class spatial match. Overlay box numbers start at one; JSON indices start at zero. Raw images, events, session identifiers and exports stay out of the committed report.
