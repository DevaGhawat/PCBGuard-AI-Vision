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
from pydantic import ValidationError
from PIL import Image
from sqlalchemy import create_engine, func, make_url, select
from sqlalchemy.orm import Session
from .inference import CLASSES, Detector, PredictionSet
from .world_inference import WorldDetector, WorldPredictionSet

from .models import Base, StoredImage, Annotation, AnnotationBox, AnnotationSet, ImageMetadata, metadata, replace_annotations
from .models import CategoryEdit, Project, ProjectDefinition, ProjectImage
from .study import study_router, assignment_for, Trial
from .validate_coco import validate_archive

ExportScope = Literal["uploads", "completed-study", "all"]


def project_info(db: Session, project_id: str):
    if project_id == "pcb":
        return dict(id="pcb", name="PCB defects", categories=CLASSES)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    return dict(id=project.id, name=project.name, categories=project.categories)


def project_images(project_id: str):
    if project_id == "pcb":
        return select(StoredImage).where(~StoredImage.id.in_(select(ProjectImage.image_id)))
    return select(StoredImage).join(ProjectImage).where(ProjectImage.project_id == project_id)


def export_images(scope: ExportScope, project_id: str):
    if project_id != "pcb" and scope != "uploads":
        raise HTTPException(422, "Study export scopes belong to the PCB preset")
    query = project_images(project_id)
    if scope == "uploads":
        return query.where(~select(Trial.id).where(Trial.image_id == StoredImage.id).exists())
    if scope == "completed-study":
        return query.join(Trial, Trial.image_id == StoredImage.id).where(Trial.status == "complete")
    return query

FORMATS = {"JPEG": (".jpg", "image/jpeg"), "PNG": (".png", "image/png")}
MEDIA_TYPES = dict(FORMATS.values())
MAX_IMAGE_PIXELS = 16_000_000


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


def create_app(
    *, database_url: str | None = None, upload_dir: Path | None = None,
    max_upload_bytes: int | None = None,
    detector: Detector | None = None, study_inputs: Path | None = None,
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
        detector = Detector()
    world = WorldDetector()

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

    api.include_router(study_router(engine, storage, study_inputs or Path(os.getenv("STUDY_INPUT_DIR", "storage/study-inputs")), detector))

    @api.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @api.get("/api/model/readiness")
    def model_readiness(project_id: str = "pcb") -> dict[str, str | list[str]]:
        if project_id != "pcb":
            with Session(engine) as session:
                labels = project_info(session, project_id)["categories"]
            return {**world.verify(labels), "categories": labels}
        return detector.verify()

    @api.post("/api/projects", status_code=201)
    def create_project(definition: ProjectDefinition):
        with Session(engine) as db, db.begin():
            project = Project(id=str(uuid4()), **definition.model_dump())
            db.add(project)
            return dict(id=project.id, **definition.model_dump())

    @api.get("/api/projects")
    def list_projects():
        with Session(engine) as db:
            return [dict(id=p.id, name=p.name, categories=p.categories)
                    for p in db.scalars(select(Project).order_by(Project.name, Project.id))]

    @api.get("/api/projects/{project_id}")
    def read_project(project_id: str):
        with Session(engine) as db:
            return project_info(db, project_id)

    @api.patch("/api/projects/{project_id}/categories")
    def edit_category(project_id: str, edit: CategoryEdit):
        if project_id == "pcb":
            raise HTTPException(403, "The PCB preset has fixed categories.")
        with Session(engine) as db, db.begin():
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            project = db.get(Project, project_id)
            if project is None:
                raise HTTPException(404, "Project not found")
            labels = list(project.categories)
            if edit.expected_categories is not None and labels != edit.expected_categories:
                raise HTTPException(409, "Categories changed in another session. Reload the project before editing.")
            if edit.category_id is None:
                labels.append(edit.name)
            elif edit.category_id < len(labels):
                labels[edit.category_id] = edit.name
            else:
                raise HTTPException(422, "Category ID is outside this project's category list.")
            try:
                definition = ProjectDefinition(name=project.name, categories=labels)
            except ValidationError as exc:
                raise HTTPException(422, exc.errors()[0]["msg"]) from exc
            project.categories = definition.categories
            return dict(id=project.id, **definition.model_dump())

    @api.get("/api/export/coco/preview")
    def preview_export(scope: ExportScope = "uploads", project_id: str = "pcb"):
        images = export_images(scope, project_id).subquery()
        counts = select(func.count(func.distinct(images.c.id)), func.count(Annotation.id)).select_from(
            images.outerjoin(Annotation, Annotation.image_id == images.c.id))
        with Session(engine) as db:
            project_info(db, project_id)
            image_count, annotation_count = db.execute(counts).one()
        return {"scope": scope, "images": image_count, "annotations": annotation_count}

    @api.get("/api/export/coco")
    def export_coco(scope: ExportScope = "uploads", project_id: str = "pcb") -> StreamingResponse:
        package = SpooledTemporaryFile(max_size=8 * 1024 * 1024)
        coco = {
            "images": [], "annotations": [],
            "categories": [],
        }
        try:
            with Session(engine) as session, session.begin(), ZipFile(package, "w", ZIP_DEFLATED) as archive:
                # Explicit SQLite read transaction keeps images and labels in one snapshot.
                session.connection().exec_driver_sql("BEGIN")
                categories = project_info(session, project_id)["categories"]
                coco["categories"] = [{"id": i, "name": name, "supercategory": "pcb_defect" if project_id == "pcb" else "object"}
                                      for i, name in enumerate(categories, 1)]
                images = session.scalars(export_images(scope, project_id).order_by(StoredImage.id)).all()
                for image_id, image in enumerate(images, 1):
                    path = storage / image.tested_path
                    if (path.suffix not in MEDIA_TYPES or path.resolve() != storage / image.id / ("tested" + path.suffix)
                            or not path.is_file()):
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
            image_count, annotation_count = validate_archive(package, categories)
        except ValueError as exc:
            package.close()
            raise HTTPException(409, f"COCO export validation failed: {exc}") from exc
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

        filename = "pcbguard-coco.zip" if scope == "uploads" else f"pcbguard-{scope}-coco.zip"
        if project_id != "pcb":
            filename = f"project-{project_id}-coco.zip"
        return StreamingResponse(chunks(), media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Export-Images": str(image_count), "X-Export-Annotations": str(annotation_count),
        })

    @api.post("/api/images", status_code=201)
    def upload_image(
        image: Annotated[UploadFile, File()],
        reference: Annotated[UploadFile | None, File()] = None,
        project_id: str = "pcb",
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
        with Session(engine) as db:
            project_info(db, project_id)
        result = metadata(row, project_id)
        directory = storage / image_id
        directory.mkdir()
        try:
            for relative, upload in files:
                with (storage / relative).open("xb") as destination:
                    shutil.copyfileobj(upload.file, destination)
            with Session(engine) as session:
                session.add(row)
                if project_id != "pcb":
                    session.flush()
                    session.add(ProjectImage(image_id=image_id, project_id=project_id))
                session.commit()
        except Exception:
            for relative, _ in files:
                (storage / relative).unlink(missing_ok=True)
            directory.rmdir()
            raise
        return result

    def get_image(image_id: UUID, project_id: str) -> StoredImage:
        with Session(engine) as session:
            row = session.scalar(project_images(project_id).where(StoredImage.id == str(image_id)))
        if row is None:
            raise HTTPException(404, "Image not found")
        return row

    @api.get("/api/images")
    def list_images(project_id: str = "pcb") -> list[ImageMetadata]:
        with Session(engine) as session:
            project_info(session, project_id)
            return [metadata(row, project_id) for row in session.scalars(
                export_images("uploads", project_id).order_by(StoredImage.created_at.desc())
            )]

    @api.post("/api/images/{image_id}/predict")
    def predict(image_id: UUID, project_id: str = "pcb") -> WorldPredictionSet | PredictionSet:
        image = get_image(image_id, project_id)
        if project_id != "pcb":
            with Session(engine) as session:
                labels = project_info(session, project_id)["categories"]
            return world.predict(image_id, storage / image.tested_path, (image.width, image.height), labels)
        with Session(engine) as session:
            trial = assignment_for(session, image.id)
            if trial:
                raise HTTPException(403, "Manual condition disables AI." if trial.condition == "A"
                                    else "Request suggestions through the timed study session.")
        return detector.predict(image_id, storage / image.tested_path, image.width, image.height)

    @api.get("/api/images/{image_id}/annotations", response_model_exclude_none=True)
    def read_annotations(image_id: UUID, project_id: str = "pcb") -> AnnotationSet:
        get_image(image_id, project_id)
        with Session(engine) as session:
            rows = session.scalars(select(Annotation).where(
                Annotation.image_id == str(image_id)
            ).order_by(Annotation.position))
            return AnnotationSet(annotations=[AnnotationBox.model_validate(row) for row in rows])

    @api.put("/api/images/{image_id}/annotations", response_model_exclude_none=True)
    def save_annotations(image_id: UUID, payload: AnnotationSet, project_id: str = "pcb") -> AnnotationSet:
        image = get_image(image_id, project_id)
        with Session(engine) as session, session.begin():
            if assignment_for(session, image.id):
                raise HTTPException(409, "Use the study controls to record annotations.")
            replace_annotations(session, image, payload, category_count=len(project_info(session, project_id)["categories"]))
        return payload

    @api.get("/api/images/{image_id}")
    def read_metadata(image_id: UUID, project_id: str = "pcb") -> ImageMetadata:
        return metadata(get_image(image_id, project_id), project_id)

    @api.get("/api/images/{image_id}/{role}", response_class=FileResponse)
    def read_image(image_id: UUID, role: Literal["tested", "reference"], project_id: str = "pcb") -> FileResponse:
        row = get_image(image_id, project_id)
        relative = row.tested_path if role == "tested" else row.reference_path
        if relative is None or not (storage / relative).is_file():
            raise HTTPException(404, f"Stored {role} image not found")
        return FileResponse(storage / relative, media_type=MEDIA_TYPES[Path(relative).suffix],
                            headers={"X-Content-Type-Options": "nosniff"})

    return api


app = create_app()
