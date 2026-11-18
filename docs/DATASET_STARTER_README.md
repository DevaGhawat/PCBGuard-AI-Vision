# PCBGuard — DeepPCB dataset starter

Two standalone Python scripts to audit the **official DeepPCB** and prepare a training-ready YOLO dataset. These scripts are original starter code; they do not fork or wrap an annotation tool.

## Why the filename resolver matters

The official `PCBData/trainval.txt` and `PCBData/test.txt` list paths such as:

```text
group20085/20085/20085000.jpg group20085/20085_not/20085000.txt
```

On disk the paired images are `20085000_test.jpg` (defective board) and `20085000_temp.jpg` (defect-free template), in the same image directory. Scripts resolve these suffixes explicitly. Source: https://github.com/tangsanli5201/DeepPCB

## Setup

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
# Obtain DeepPCB separately; images are NOT distributed with these scripts.
git clone --depth 1 https://github.com/tangsanli5201/DeepPCB.git
```

## Audit before conversion

```bash
python scripts/audit_dataset.py \
  --root DeepPCB \
  --output reports/data_audit \
  --near-threshold 4
```

Outputs: `summary.json`, `issues.csv`, `image_inventory.csv`, `exact_duplicates.csv`, and `near_duplicate_candidates.csv`.

- Reported near duplicates are **screening candidates**, not proven leakage. dHash can give false positives for repeated traces and board layouts.
- Exact cross-split duplicates cause preparation to stop, but group overlap alone is noted rather than silently changing the published benchmark.
- Keep the original `trainval.txt` and `test.txt` files unchanged.

## Convert for YOLO

```bash
python scripts/prepare_deeppcb.py \
  --root DeepPCB \
  --output data/processed/deeppcb \
  --seed 42 --validation 150
```

Expected on the full official dataset: **850 train / 150 val / 500 test** image pairs, provided all source files pass validation. The scripts also create a `references/` directory for your reference-guided QA module, `split_manifest.csv/json`, and a `deeppcb.yaml` for Ultralytics.

### Class mapping

| DeepPCB | YOLO | Name |
|---:|---:|---|
| 1 | 0 | open |
| 2 | 1 | short |
| 3 | 2 | mousebite |
| 4 | 3 | spur |
| 5 | 4 | copper |
| 6 | 5 | pin-hole |

DeepPCB annotation rows are `x1,y1,x2,y2,type` (some files use whitespace). Coordinates are absolute pixels; YOLO files are normalized `class x_center y_center width height`.

## Train detector

Install a supported Ultralytics version in your training environment, then:

```bash
yolo detect train \
  model=yolo11n.pt data=data/processed/deeppcb/deeppcb.yaml \
  imgsz=640 epochs=80 batch=16 patience=15 seed=42 device=0
```

The YOLO Nano checkpoint is your first feasible baseline, not an expected accuracy guarantee.

## Run automated tests

```bash
python -m unittest discover -s tests -v
```

Tests generate **synthetic** temporary PCB-like files; no DeepPCB images are embedded. Tests verify official-manifest resolution, split integrity, YOLO class conversion, and invalid box handling. These tests do **not** replace a full run on the real DeepPCB repository.

## Interpretation and limits

- Official `test.txt` remains held out. Validation is *group-stratified*, **not** board-group-disjoint, within the 1,000 official training images.
- The audit records board groups present in both official splits. Group overlap does not by itself prove leakage.
- DeepPCB includes artificially added defects, and its README restricts images to research use. Obtain consent/clarification before sharing images publicly; keep raw and processed data outside the public Git repository.
- The outputs are preprocessing assets, not the completed PCBGuard application. You still need FastAPI inference, UI annotation, COCO export, QA, and proper human timing experiments.
