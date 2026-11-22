# Stage 2 · YOLO11n training

Run from the repository root with Python 3.11 in a virtual environment. On SRH DataLab, request a GPU allocation and use a CUDA-enabled PyTorch and torchvision build compatible with the allocated driver. Confirm it with `nvidia-smi` and `python -c "import torch; print(torch.__version__, torch.version.cuda); assert torch.cuda.is_available()"`.

```sh
python -m pip install -r requirements-training.txt
curl -fL https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt -o model_weights/yolo11n.pt
python scripts/train_yolo11n.py check
```

Use `curl.exe` in Windows PowerShell. Preflight checks the YAML, the six classes in converter order (Open, Short, Mousebite, Spur, Copper, Pin-hole), and 850 training and 150 validation image-label pairs against the prepared split manifest. The run receives a generated YAML exposing train and validation only.

## Smoke, training and validation

```sh
python scripts/train_yolo11n.py smoke --device cpu --batch 4 --workers 0
python scripts/train_yolo11n.py smoke --device 0 --batch 4 --workers 0
python scripts/train_yolo11n.py train --device 0 --batch 16 --workers 0
python scripts/train_yolo11n.py train --device cpu --batch 4 --workers 0
python scripts/train_yolo11n.py validate --device cpu --batch 4 --workers 0 --weights model_weights/best.pt
```

Use one smoke command for your hardware. Smoke runs one epoch at 320 px on 2% of training images and validates on all 150 validation images. Its artifacts verify the pipeline. Full training uses 640 px images, up to 100 epochs, patience 20, seed 42, and batch 16 by default. Reduce the batch if memory is limited. Training uses FP32 and deterministic mode. Exact results can vary with hardware and package builds.

Each command prints its run directory under `runs/pcbguard/`. Preserve `provenance.json`, `packages.txt`, `dataset.yaml` and, for training, `fit/args.yaml` and `fit/results.csv`. Training writes `fit/weights/best.pt` and `fit/weights/last.pt`, then reloads `best.pt` for validation. Find aggregate precision, recall, mAP@50 and mAP@50:95 plus class-level precision, recall, AP@50 and AP@50:95 in `validation/metrics.json`. Validation saves plots and eight prediction overlays. The overlay confidence threshold of 0.25 applies only to the example images.

## Transfer to SRH DataLab

Replace `USER@DATALAB_HOST` with your assigned SSH endpoint. The commands assume a DataLab checkout at `~/PCBGuard-AI-Vision`. From the local repo root, ensure `reports/` exists, then send only train/validation assets and metadata:

```sh
tar -czf reports/deeppcb-trainval.tar.gz -C data/processed/deeppcb deeppcb.yaml split_manifest.csv images/train images/val labels/train labels/val
scp reports/deeppcb-trainval.tar.gz USER@DATALAB_HOST:~/
```

In a DataLab shell:

```sh
cd ~/PCBGuard-AI-Vision
mkdir -p data/processed/deeppcb
tar -xzf ~/deeppcb-trainval.tar.gz -C data/processed/deeppcb
sed -i 's/^path:.*/path: "."/' data/processed/deeppcb/deeppcb.yaml
python scripts/train_yolo11n.py check
```

Run the CUDA smoke command before launching full training. Substitute the printed full-run directory for `train-RUN_ID` in these local commands:

```sh
scp USER@DATALAB_HOST:~/PCBGuard-AI-Vision/runs/pcbguard/train-RUN_ID/fit/weights/best.pt model_weights/best.pt
scp USER@DATALAB_HOST:~/PCBGuard-AI-Vision/runs/pcbguard/train-RUN_ID/provenance.json reports/yolo11n-provenance.json
```

Compare the retrieved checkpoint's SHA-256 with the recorded `output_checkpoints` entry for `best.pt`. Keep data, checkpoints and artifacts private until their distribution terms have been checked.

## Milestone verification

The local Windows run used Python 3.11.9, PyTorch 2.12.1+cpu and Ultralytics 8.3.230. Preflight passed for the original prepared dataset and for a local extraction of the transfer archive. The CPU smoke command completed one epoch on 17 training images, validated on all 150 validation images, and produced both checkpoints, overall and six-class metrics, and eight prediction images.

The project owner completed CUDA smoke training and full fine-tuning on the SRH DataLab NVIDIA RTX A6000. Setting `--workers 0` resolved the DataLoader shared-memory issue by loading batches in the training process. The downloaded checkpoint records run `train-20261119T153615483792Z`, Ultralytics 8.3.230, device 0, batch 16, 640 px, seed 42, a 100-epoch budget and patience 20.

The seed-42 split of the official trainval set was board-group-stratified. The 850 training images and 150 validation images share board groups, so this split is **not board-group-disjoint**. These validation scores measure performance on held-out images from that split. The 500 official test images remain reserved for final evaluation.

| Validation metric stored in best.pt | Value |
|---|---:|
| Precision | 0.96566 |
| Recall | 0.96520 |
| mAP@50 | 0.98508 |
| mAP@50:95 | 0.80156 |

SHA-256 verified locally for `model_weights/best.pt` on 22 November 2026: `40c370c9958d83e5a3e0d3573bb8541b7dced8eb088ff7b23029e8141b06da35`.
