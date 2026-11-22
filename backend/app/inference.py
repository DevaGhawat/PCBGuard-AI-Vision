"""CPU inference with the verified SRH DataLab checkpoint."""
import hashlib
import logging
import math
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
    def __init__(self, path: Path, confidence: float = 0.25):
        self.path = path
        self.confidence = confidence
        self.model = None
        self.lock = Lock()

    def predict(self, image_id: UUID, path: Path, width: int, height: int) -> PredictionSet:
        if not path.is_file():
            raise HTTPException(409, "Stored tested image is missing.")
        # Ultralytics reuses mutable predictor state. Serialize loading and inference.
        with self.lock:
            try:
                if self.model is None:
                    self.model = load_model(self.path)
                with Image.open(path) as image:
                    if image.size != (width, height):
                        raise HTTPException(409, "Stored tested image dimensions changed.")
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
        return PredictionSet(predictions=predictions, inference_ms=elapsed)
