"""Optional CPU YOLO-World suggestions for a project's ordered vocabulary."""
import hashlib
import json
import logging
import math
import os
from pathlib import Path
from threading import Lock
from time import perf_counter
from uuid import UUID, uuid5

from fastapi import HTTPException
from PIL import Image

from .inference import Prediction, PredictionSet
from .provision_models import CLIP_SHA256, WORLD_SHA256


class WorldPredictionSet(PredictionSet):
    categories: tuple[str, ...]


def verified_file(path: Path, digest: str) -> str:
    if not path.is_file():
        raise HTTPException(503, f"YOLO-World requires the local {path.name} file. Check the model weights directory.")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise HTTPException(503, f"SHA-256 verification failed for {path.name}.")
    return str(path.resolve())


def load_world(detector_path: Path, encoder_path: Path):
    if os.getenv("GENERIC_AI_MODE") == "manual":
        raise HTTPException(503, "Generic AI is disabled by GENERIC_AI_MODE=manual.")
    detector = verified_file(detector_path, WORLD_SHA256)
    encoder = verified_file(encoder_path, CLIP_SHA256)
    # Check CLIP before Ultralytics can attempt optional dependency installation.
    import clip
    import torch
    from ultralytics import YOLOWorld
    from ultralytics.nn.text_model import CLIP

    model = YOLOWorld(detector)
    model.model.clip_model = CLIP(encoder, device=torch.device("cpu"))
    return model


def project_predictions(result, image_id: UUID, size: tuple[int, int], labels: tuple[str, ...]):
    expected = dict(enumerate(labels))
    reported = result.names if isinstance(result.names, dict) else dict(enumerate(result.names))
    if reported != expected or result.orig_shape != size[::-1] or result.boxes is None:
        raise HTTPException(500, "YOLO-World returned the wrong vocabulary or image geometry.")
    namespace = uuid5(image_id, WORLD_SHA256 + json.dumps(labels, ensure_ascii=False))
    boxes = []
    for row in result.boxes.data.tolist():
        if len(row) != 6 or not all(math.isfinite(n) for n in row):
            raise HTTPException(500, "YOLO-World returned malformed detections.")
        x, y, right, bottom, confidence, cls = row
        if not (cls in expected and .25 <= confidence <= 1 and
                0 <= x < right <= size[0] and 0 <= y < bottom <= size[1]):
            raise HTTPException(500, "YOLO-World returned an invalid class, confidence or box.")
        if right - x < 1 or bottom - y < 1:
            continue  # The editor and SQLite save API require at least one original pixel per side.
        boxes.append(Prediction(id=uuid5(namespace, f"{int(cls)}:{x}:{y}:{right}:{bottom}"),
                                class_id=int(cls), confidence=confidence, x=x, y=y, width=right-x, height=bottom-y))
    return boxes


class WorldDetector:
    def __init__(self):
        self.path = Path(os.getenv("WORLD_MODEL_PATH", "model_weights/yolov8s-worldv2.pt"))
        self.encoder_path = Path(os.getenv("WORLD_CLIP_PATH", "model_weights/ViT-B-32.pt"))
        self.lock = Lock()
        self.model = None
        self.active_labels = None

    def verify(self, categories: list[str]) -> dict[str, str]:
        labels = tuple(categories)
        with self.lock:
            if self.active_labels != labels:
                with Image.new("RGB", (640, 640)) as probe:
                    self._infer(UUID(int=0), probe, labels)
        return {"status": "ready", "device": "cpu", "model_sha256": WORLD_SHA256}

    def predict(self, image_id: UUID, path: Path, size: tuple[int, int], categories: list[str]) -> WorldPredictionSet:
        if not path.is_file():
            raise HTTPException(409, "Stored image is missing.")
        try:
            with self.lock, Image.open(path) as source:
                if source.size != size:
                    raise HTTPException(409, "Stored image dimensions changed.")
                return self._infer(image_id, source.convert("RGB"), tuple(categories))
        except OSError as exc:
            raise HTTPException(409, "Stored image is unreadable.") from exc

    def _infer(self, image_id, image, labels):
        # Both callers hold the same lock through set_classes, predict and conversion.
        try:
            if self.model is None:
                self.model = load_world(self.path, self.encoder_path)
            if self.active_labels != labels:
                self.active_labels = None
                self.model.set_classes(list(labels))
            started = perf_counter()
            result, = self.model.predict(image, device="cpu", imgsz=640, conf=.25, iou=.70,
                                         max_det=300, half=False, augment=False, verbose=False, save=False)
            elapsed = (perf_counter()-started)*1000
            boxes = project_predictions(result, image_id, image.size, labels)
            self.active_labels = labels
            return WorldPredictionSet(predictions=boxes, inference_ms=elapsed, model_sha256=WORLD_SHA256,
                                      categories=labels)
        except HTTPException:
            self.active_labels = None
            raise
        except Exception as exc:
            self.active_labels = None
            logging.getLogger(__name__).exception("YOLO-World inference unavailable")
            raise HTTPException(503, "YOLO-World could not load or run. Check the CPU runtime and CLIP installation.") from exc
