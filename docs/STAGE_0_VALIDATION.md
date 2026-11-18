# Stage 0 validation

Run these PowerShell commands from the project root. The dataset is from the [official DeepPCB repository](https://github.com/tangsanli5201/DeepPCB), whose README limits dataset use to research.

```powershell
git rev-parse --show-toplevel
python -m unittest discover -s tests -v
git init -b main
git clone --depth 1 https://github.com/tangsanli5201/DeepPCB.git data/raw/DeepPCB
git -C data/raw/DeepPCB rev-parse HEAD
Get-Content data/raw/DeepPCB/PCBData/trainval.txt,data/raw/DeepPCB/PCBData/test.txt -TotalCount 2
python scripts/audit_dataset.py --root data/raw/DeepPCB --output reports/data_audit --max-near-pairs 500000
python scripts/prepare_deeppcb.py --root data/raw/DeepPCB --output data/processed/deeppcb --seed 42 --validation 150
python scripts/verify_deeppcb.py
git -C data/raw/DeepPCB status --porcelain
git -C data/raw/DeepPCB diff --exit-code HEAD -- PCBData
Import-Csv data/processed/deeppcb/split_manifest.csv | Group-Object split,source_split | Select-Object Count,Name
git check-ignore -v data/raw/DeepPCB/PCBData/trainval.txt data/processed/deeppcb/deeppcb.yaml reports/data_audit/summary.json
python -m unittest discover -s tests -v
git diff --cached --name-only
git status --short --branch
git remote -v
```

The initial Git check found no enclosing repository. The first clone attempt failed to resolve GitHub in the sandbox. The network-enabled retry checked out commit `08e98c4db5922613fb97176eb3d6497d48260cb1`. Check that revision before comparing a fresh audit with these results. The source dataset checkout was clean.

The audit resolved all 1,000 official trainval and 500 official test manifest rows to same-sized tested/template pairs and valid labels. All pairs were 640 × 640. There were zero missing files, invalid boxes, manifest ID overlaps, audit errors, or audit warnings. The tested images had zero byte-identical official trainval/test matches. The dHash screen returned 17 cross-split candidates at distances 0–4. Seven board groups occur in both official splits. These findings limit claims of board-independent generalization, and the official test membership was preserved.

| Original ID | YOLO ID | Class | Official trainval | Official test |
|---:|---:|---|---:|---:|
| 1 | 0 | open | 1283 | 659 |
| 2 | 1 | short | 1028 | 478 |
| 3 | 2 | mousebite | 1379 | 586 |
| 4 | 3 | spur | 1142 | 483 |
| 5 | 4 | copper | 1010 | 464 |
| 6 | 5 | pin-hole | 1031 | 470 |

The converter produced `deeppcb.yaml`, CSV and JSON manifests, and 850 train, 150 validation, and 500 test pairs under `data/processed/deeppcb/`. The audit CSVs and summary are local under `reports/data_audit/`. All three existing tests passed before and after data preparation. The local `main` branch has an empty index, no commits, and no remote.

The verifier checked every YOLO box against the source class and reconstructed pixel coordinates, and checked byte identity for all 3,000 tested and reference copies. It found one exact duplicate group comprising three reference images, all in training. The split CSV grouped to 850 and 150 from official trainval and 500 from official test. The generated YAML points at the corresponding image directories and lists all six classes.

The two `yolo_samples_*.png` sheets contain 10 training and 10 validation examples selected with seed 42. Visual inspection found the boxes positioned over the visible labeled features without a systematic offset. Sample IDs and converted class counts are in `conversion_verification.json`, and exact duplicate membership is in `exact_image_groups.json`. The 17 perceptual matches remain unadjudicated screening candidates. The prepared data is ready for YOLO11n training once that stage is authorized.
