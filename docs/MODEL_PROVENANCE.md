# Model Provenance

Annotra integrates pretrained open-vocabulary detection
with an optional specialist PCB defect detector.

## Generic detector

- Model: YOLOv8s-World v2
- Filename: yolov8s-worldv2.pt
- Distribution: Ultralytics official assets, v8.3.0
- Licensing: Ultralytics AGPL-3.0 policy
- Size: 25923032 bytes
- SHA-256:
  9b2c17ab6124a913e9b3a5c170617920d91b0f01111a8479da69f00e2cf27792

Source:
https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8s-worldv2.pt

Original research repository:
https://github.com/AILab-CVC/YOLO-World

The generic detector is used without additional
fine-tuning and supports project-specific text labels.

## Text encoder

- Model: OpenAI CLIP ViT-B/32
- Filename: ViT-B-32.pt
- Size: 353976522 bytes
- SHA-256:
  40d365715913c9da98579312b702a82c18be219cc2a73407c4526f58eba950af

Source:
https://openaipublic.azureedge.net/clip/models/40d365715913c9da98579312b702a82c18be219cc2a73407c4526f58eba950af/ViT-B-32.pt

Original CLIP repository: MIT license.

The application uses the Ultralytics CLIP fork
at commit 7ffa84b3bfa40c42ecc1c77147a855e69cb2dd40,
which carries an AGPL-3.0 license.

Both generic model files are provisioned automatically
and verified against their expected SHA-256 digests.

## Optional PCB specialist

- Architecture: YOLO11n
- Filename: best.pt
- Dataset: DeepPCB
- Size: 5479258 bytes
- SHA-256:
  40c370c9958d83e5a3e0d3573bb8541b7dced8eb088ff7b23029e8141b06da35
- Training images: 850
- Validation images: 150
- Official test images: 500
- Editor confidence threshold: 0.25
- Frozen evaluation threshold: 0.55

Dataset source:
https://github.com/tangsanli5201/DeepPCB

Training and evaluation scripts are maintained in
the repository. See MODEL_EVALUATION.md for the
evaluation protocol and recorded results.

The evaluated checkpoint is available separately on [Hugging Face](https://huggingface.co/DevendraG1/Annotra-YOLO11n-DeepPCB) ([direct download](https://huggingface.co/DevendraG1/Annotra-YOLO11n-DeepPCB/resolve/main/best.pt)). The downloaded file was verified against the SHA-256 above. The original GitHub v1.0.0 release remains unchanged. The course supervisor accepted publication of the student-fine-tuned checkpoint; this is not independent upstream redistribution authorization. Applicable Ultralytics licensing and DeepPCB research-use terms remain relevant. No DeepPCB images are distributed with the checkpoint. Training scripts and evaluation records are provided for permitted research use. The generic annotation workflow does not require it.

## Verified application runtime

- PyTorch: 2.9.1+cpu
- Torchvision: 0.24.1+cpu
- Ultralytics: 8.3.230
- ftfy: 6.3.1

Historical evaluation environments may differ from
the current Docker runtime. Their original versions
are recorded in the corresponding evaluation reports.

## Limitations

Open-vocabulary detection does not guarantee accurate
recognition of arbitrary custom categories. Predictions
require human review. The PCB specialist is evaluated
on the DeepPCB official split; unseen board-design
generalization is not established.