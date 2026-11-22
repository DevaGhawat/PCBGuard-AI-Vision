from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import ForeignKey, delete
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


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


def metadata(row: StoredImage) -> ImageMetadata:
    url = f"/api/images/{row.id}"
    return ImageMetadata(
        id=row.id, width=row.width, height=row.height, created_at=row.created_at,
        image_url=f"{url}/tested",
        reference_url=f"{url}/reference" if row.reference_path else None,
    )


def replace_annotations(session: Session, image: StoredImage, payload: AnnotationSet) -> None:
    if len({box.id for box in payload.annotations}) != len(payload.annotations):
        raise HTTPException(422, "Annotation IDs must be unique within an image")
    for box in payload.annotations:
        if box.x + box.width > image.width or box.y + box.height > image.height:
            raise HTTPException(422, "Annotations must stay inside image boundaries")
    session.execute(delete(Annotation).where(Annotation.image_id == image.id))
    for position, box in enumerate(payload.annotations):
        session.add(Annotation(
            image_id=image.id, position=position,
            **box.model_dump(mode="json"),
        ))
