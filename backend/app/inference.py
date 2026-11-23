"""CPU inference with the verified SRH DataLab checkpoint."""
import hashlib
import logging
import math
import os
from pathlib import Path
from threading import Lock
from time import perf_counter
from uuid import UUID, uuid5

from fastapi import HTTPException
from PIL import Image
from pydantic import BaseModel


CLASSES = ("open", "short", "mousebite", "spur", "copper", "pin-hole")
MODEL_SHA256 = "40c370c9958d83e5a3e0d3573bb8541b7dced8eb088ff7b23029e8141b06da35"


class Prediction(BaseModel):
    id: UUID
    class_id: int
    confidence: float
    x: float
    y: float
    width: float
    height: float


class PredictionSet(BaseModel):
    predictions: list[Prediction]
    inference_ms: float
    model_sha256: str = MODEL_SHA256


def load_model(path: Path):
    if not path.is_file():
        raise HTTPException(503, "Inference unavailable: mount best.pt or set MODEL_PATH.")
    with path.open("rb") as checkpoint:
        if hashlib.file_digest(checkpoint, "sha256").hexdigest() != MODEL_SHA256:
            raise HTTPException(503, "Inference unavailable: checkpoint SHA-256 differs from the verified model.")
    from ultralytics import YOLO

    model = YOLO(str(path))
    if model.task != "detect" or model.names != dict(enumerate(CLASSES)):
        raise HTTPException(503, "Inference unavailable: expected the six DeepPCB detection classes.")
    return model


class Detector:
    def __init__(self, path: Path | None = None, confidence: float = 0.25):
        self.path = path if path is not None else Path(os.getenv("MODEL_PATH", "model_weights/best.pt"))
        self.confidence = confidence
        self.model = None
        self.lock = Lock()
        self._verified = False

    def verify(self) -> dict[str, str]:
        with self.lock:
            if not self._verified:
                with Image.new("RGB", (640, 640)) as probe:
                    self._infer(UUID(int=0), probe)
        return {"status": "ready", "device": "cpu", "model_sha256": MODEL_SHA256}

    def predict(self, image_id: UUID, path: Path, width: int, height: int) -> PredictionSet:
        if not path.is_file():
            raise HTTPException(409, "Stored tested image is missing.")
        try:
            with Image.open(path) as image, self.lock:
                if image.size != (width, height):
                    raise HTTPException(409, "Stored tested image dimensions changed.")
                return self._infer(image_id, image)
        except OSError as exc:
            raise HTTPException(409, "Stored tested image is unreadable.") from exc

    def _infer(self, image_id: UUID, image: Image.Image) -> PredictionSet:
        # Caller holds the lock because Ultralytics reuses mutable predictor state.
        self._verified = False
        width, height = image.size
        try:
            if self.model is None:
                self.model = load_model(self.path)
            started = perf_counter()
            result, = self.model.predict(image.convert("RGB"), device="cpu", imgsz=640,
                                         conf=self.confidence, iou=0.7, max_det=300,
                                         verbose=False, save=False)
            elapsed = (perf_counter() - started) * 1000
        except HTTPException:
            raise
        except Exception as exc:
            logging.getLogger(__name__).exception("Detector unavailable")
            raise HTTPException(503, "Inference unavailable: check the model and CPU runtime.") from exc

        predictions = []
        if result.orig_shape != (height, width) or result.boxes is None:
            raise HTTPException(500, "Model returned incompatible detection output.")
        for row in result.boxes.data.tolist():
            if len(row) != 6 or not all(map(math.isfinite, row)):
                raise HTTPException(500, "Model returned malformed detection values.")
            x1, y1, x2, y2, confidence, cls = row
            if (cls not in range(len(CLASSES)) or not 0 <= confidence <= 1
                    or not 0 <= x1 < x2 <= width or not 0 <= y1 < y2 <= height
                    or x2 - x1 < 1 or y2 - y1 < 1):
                raise HTTPException(500, "Model returned an invalid class, confidence or bounding box.")
            key = f"{int(cls)}:{x1}:{y1}:{x2}:{y2}"
            predictions.append(Prediction(id=uuid5(image_id, key), class_id=int(cls),
                                          confidence=confidence, x=x1, y=y1, width=x2-x1, height=y2-y1))
        self._verified = True
        return PredictionSet(predictions=predictions, inference_ms=elapsed)
