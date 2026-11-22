from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4
import os
import shutil
import json
from tempfile import SpooledTemporaryFile
from zipfile import ZipFile, ZIP_DEFLATED

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import ForeignKey, create_engine, delete, make_url, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from .inference import CLASSES, Detector, PredictionSet

FORMATS = {"JPEG": (".jpg", "image/jpeg"), "PNG": (".png", "image/png")}
MEDIA_TYPES = dict(FORMATS.values())
MAX_IMAGE_PIXELS = 16_000_000


class Base(DeclarativeBase):
    pass


class StoredImage(Base):
    __tablename__ = "images"

    id: Mapped[str] = mapped_column(primary_key=True)
    tested_path: Mapped[str]
    reference_path: Mapped[str | None]
    width: Mapped[int]
    height: Mapped[int]
    created_at: Mapped[str]


class Annotation(Base):
    __tablename__ = "annotations"
    image_id: Mapped[str] = mapped_column(ForeignKey("images.id"), primary_key=True)
    id: Mapped[str] = mapped_column(primary_key=True)
    position: Mapped[int]
    class_id: Mapped[int]
    x: Mapped[float]
    y: Mapped[float]
    width: Mapped[float]
    height: Mapped[float]
    source: Mapped[str | None]


class AnnotationBox(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")
    id: UUID
    class_id: int = Field(strict=True, ge=0, le=5)
    x: float = Field(ge=0, allow_inf_nan=False)
    y: float = Field(ge=0, allow_inf_nan=False)
    width: float = Field(ge=1, allow_inf_nan=False)
    height: float = Field(ge=1, allow_inf_nan=False)
    source: Literal["ai"] | None = None


class AnnotationSet(BaseModel):
    annotations: list[AnnotationBox]


class ImageMetadata(BaseModel):
    id: UUID
    width: int
    height: int
    created_at: datetime
    image_url: str
    reference_url: str | None


def validate_image(upload: UploadFile, field: str, limit: int) -> tuple[str, tuple[int, int]]:
    if upload.size is None or upload.size > limit:
        raise HTTPException(413, f"{field} exceeds the {limit}-byte upload limit")
    try:
        with Image.open(upload.file) as image:
            if image.format not in FORMATS or getattr(image, "n_frames", 1) != 1:
                raise HTTPException(415, f"{field} must be a single-frame JPEG or PNG")
            suffix, _ = FORMATS[image.format]
            size = image.size
            if size[0] * size[1] > MAX_IMAGE_PIXELS:
                raise HTTPException(413, f"{field} exceeds the {MAX_IMAGE_PIXELS}-pixel limit")
            image.verify()
        upload.file.seek(0)
        with Image.open(upload.file) as image:
            image.load()
    except Image.DecompressionBombError as exc:
        raise HTTPException(413, f"{field} exceeds the image pixel limit") from exc
    except (OSError, ValueError, SyntaxError) as exc:
        raise HTTPException(415, f"{field} is not a valid JPEG or PNG") from exc
    upload.file.seek(0)
    return suffix, size


def metadata(row: StoredImage) -> ImageMetadata:
    url = f"/api/images/{row.id}"
    return ImageMetadata(
        id=row.id, width=row.width, height=row.height, created_at=row.created_at,
        image_url=f"{url}/tested",
        reference_url=f"{url}/reference" if row.reference_path else None,
    )


def create_app(
    *, database_url: str | None = None, upload_dir: Path | None = None,
    max_upload_bytes: int | None = None,
    detector: Detector | None = None,
) -> FastAPI:
    url = make_url(database_url or os.getenv("DATABASE_URL", "sqlite:///./storage/pcbguard.db"))
    if url.get_backend_name() != "sqlite" or url.database in (None, "", ":memory:"):
        raise ValueError("DATABASE_URL must point to a SQLite file")
    storage = (upload_dir or Path(os.getenv("UPLOAD_DIR", "storage/uploads"))).resolve()
    limit = (max_upload_bytes if max_upload_bytes is not None
             else int(os.getenv("MAX_UPLOAD_MB", "25")) * 1024 * 1024)
    if limit <= 0:
        raise ValueError("Upload size limit must be positive")
    engine = create_engine(url)
    if detector is None:
        detector = Detector(Path(os.getenv("MODEL_PATH", "model_weights/best.pt")))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            storage.mkdir(parents=True, exist_ok=True)
            Path(url.database).parent.mkdir(parents=True, exist_ok=True)
            Base.metadata.create_all(engine)
            with engine.begin() as connection:
                connection.exec_driver_sql("BEGIN IMMEDIATE")
                columns = connection.exec_driver_sql("PRAGMA table_info(annotations)")
                if "source" not in {row.name for row in columns}:
                    connection.exec_driver_sql("ALTER TABLE annotations ADD COLUMN source VARCHAR")
            yield
        finally:
            engine.dispose()

    api = FastAPI(title="PCBGuard", lifespan=lifespan)

    @api.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @api.get("/api/export/coco")
    def export_coco() -> StreamingResponse:
        package = SpooledTemporaryFile(max_size=8 * 1024 * 1024)
        coco = {
            "images": [], "annotations": [],
            "categories": [{"id": i + 1, "name": name, "supercategory": "pcb_defect"}
                           for i, name in enumerate(CLASSES)],
        }
        try:
            with Session(engine) as session, session.begin(), ZipFile(package, "w", ZIP_DEFLATED) as archive:
                # Explicit SQLite read transaction keeps images and labels in one snapshot.
                session.connection().exec_driver_sql("BEGIN")
                images = session.scalars(select(StoredImage).order_by(StoredImage.id)).all()
                for image_id, image in enumerate(images, 1):
                    path = storage / image.tested_path
                    if not path.is_file():
                        raise HTTPException(409, f"Stored image file is missing: {image.id}")
                    filename = f"images/{image.id}{path.suffix}"
                    archive.write(path, filename)
                    coco["images"].append({
                        "id": image_id, "file_name": filename,
                        "width": image.width, "height": image.height,
                    })
                    boxes = session.scalars(select(Annotation).where(
                        Annotation.image_id == image.id
                    ).order_by(Annotation.position))
                    for box in boxes:
                        coco["annotations"].append({
                            "id": len(coco["annotations"]) + 1,
                            "image_id": image_id, "category_id": box.class_id + 1,
                            "bbox": [box.x, box.y, box.width, box.height],
                            "area": box.width * box.height, "iscrowd": 0,
                        })
                archive.writestr("annotations.json", json.dumps(coco, allow_nan=False))
        except Exception:
            package.close()
            raise
        package.seek(0)

        def chunks():
            try:
                while chunk := package.read(64 * 1024):
                    yield chunk
            finally:
                package.close()

        return StreamingResponse(chunks(), media_type="application/zip", headers={
            "Content-Disposition": 'attachment; filename="pcbguard-coco.zip"'
        })

    @api.post("/api/images", status_code=201)
    def upload_image(
        image: Annotated[UploadFile, File()],
        reference: Annotated[UploadFile | None, File()] = None,
    ) -> ImageMetadata:
        tested_suffix, size = validate_image(image, "image", limit)
        image_id = str(uuid4())
        tested_path = f"{image_id}/tested{tested_suffix}"
        files = [(tested_path, image)]
        reference_path = None
        if reference is not None:
            suffix, reference_size = validate_image(reference, "reference", limit)
            if reference_size != size:
                raise HTTPException(422, "reference dimensions must match image dimensions")
            reference_path = f"{image_id}/reference{suffix}"
            files.append((reference_path, reference))

        row = StoredImage(
            id=image_id, tested_path=tested_path, reference_path=reference_path,
            width=size[0], height=size[1], created_at=datetime.now(timezone.utc).isoformat(),
        )
        result = metadata(row)
        directory = storage / image_id
        directory.mkdir()
        try:
            for relative, upload in files:
                with (storage / relative).open("xb") as destination:
                    shutil.copyfileobj(upload.file, destination)
            with Session(engine) as session:
                session.add(row)
                session.commit()
        except Exception:
            for relative, _ in files:
                (storage / relative).unlink(missing_ok=True)
            directory.rmdir()
            raise
        return result

    def get_image(image_id: UUID) -> StoredImage:
        with Session(engine) as session:
            row = session.get(StoredImage, str(image_id))
        if row is None:
            raise HTTPException(404, "Image not found")
        return row

    @api.get("/api/images")
    def list_images() -> list[ImageMetadata]:
        with Session(engine) as session:
            return [metadata(row) for row in session.scalars(
                select(StoredImage).order_by(StoredImage.created_at.desc())
            )]

    @api.post("/api/images/{image_id}/predict")
    def predict(image_id: UUID) -> PredictionSet:
        image = get_image(image_id)
        return detector.predict(image_id, storage / image.tested_path, image.width, image.height)

    @api.get("/api/images/{image_id}/annotations", response_model_exclude_none=True)
    def read_annotations(image_id: UUID) -> AnnotationSet:
        get_image(image_id)
        with Session(engine) as session:
            rows = session.scalars(select(Annotation).where(
                Annotation.image_id == str(image_id)
            ).order_by(Annotation.position))
            return AnnotationSet(annotations=[AnnotationBox.model_validate(row) for row in rows])

    @api.put("/api/images/{image_id}/annotations", response_model_exclude_none=True)
    def save_annotations(image_id: UUID, payload: AnnotationSet) -> AnnotationSet:
        image = get_image(image_id)
        if len({box.id for box in payload.annotations}) != len(payload.annotations):
            raise HTTPException(422, "Annotation IDs must be unique within an image")
        for box in payload.annotations:
            if box.x + box.width > image.width or box.y + box.height > image.height:
                raise HTTPException(422, "Annotations must stay inside image boundaries")
        with Session(engine) as session, session.begin():
            session.execute(delete(Annotation).where(Annotation.image_id == str(image_id)))
            for position, box in enumerate(payload.annotations):
                session.add(Annotation(
                    image_id=str(image_id), position=position,
                    **box.model_dump(mode="json"),
                ))
        return payload

    @api.get("/api/images/{image_id}")
    def read_metadata(image_id: UUID) -> ImageMetadata:
        return metadata(get_image(image_id))

    @api.get("/api/images/{image_id}/{role}", response_class=FileResponse)
    def read_image(image_id: UUID, role: Literal["tested", "reference"]) -> FileResponse:
        row = get_image(image_id)
        relative = row.tested_path if role == "tested" else row.reference_path
        if relative is None or not (storage / relative).is_file():
            raise HTTPException(404, f"Stored {role} image not found")
        return FileResponse(storage / relative, media_type=MEDIA_TYPES[Path(relative).suffix],
                            headers={"X-Content-Type-Options": "nosniff"})

    return api


app = create_app()
