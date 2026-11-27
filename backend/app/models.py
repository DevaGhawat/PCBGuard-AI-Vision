from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import ForeignKey, JSON, delete
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "annotation_projects"
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    categories: Mapped[list[str]] = mapped_column(JSON)


class ProjectImage(Base):
    __tablename__ = "project_images"
    image_id: Mapped[str] = mapped_column(ForeignKey("images.id"), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("annotation_projects.id"), index=True)


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class CategoryEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    category_id: int | None = Field(default=None, strict=True, ge=0)
    expected_categories: list[Name] | None = Field(default=None, min_length=1, max_length=256)


class ProjectDefinition(BaseModel):
    name: Name
    categories: list[Name] = Field(min_length=1, max_length=256)

    @field_validator("categories")
    @classmethod
    def unique_names(cls, names: list[str]) -> list[str]:
        if len({name.casefold() for name in names}) != len(names):
            raise ValueError("Category names must be distinct")
        return names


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


BOUNDARY_EPSILON_PX = 1e-6


def bounded_axis(start: float, length: float, limit: int) -> tuple[float, float]:
    if start < -BOUNDARY_EPSILON_PX or start + length > limit + BOUNDARY_EPSILON_PX:
        raise HTTPException(422, "Annotations must stay inside image boundaries")
    # A one-pixel box at the far edge must still be one pixel after snapping.
    start = max(0.0, min(start, limit - 1))
    return start, min(length, limit - start)


class AnnotationBox(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")
    id: UUID
    class_id: int = Field(strict=True, ge=0)
    x: float = Field(ge=-BOUNDARY_EPSILON_PX, allow_inf_nan=False)
    y: float = Field(ge=-BOUNDARY_EPSILON_PX, allow_inf_nan=False)
    width: float = Field(ge=1, allow_inf_nan=False)
    height: float = Field(ge=1, allow_inf_nan=False)
    source: Literal["ai"] | None = None

    def clamp_to_image(self, image: StoredImage) -> None:
        self.x, self.width = bounded_axis(self.x, self.width, image.width)
        self.y, self.height = bounded_axis(self.y, self.height, image.height)


class AnnotationSet(BaseModel):
    annotations: list[AnnotationBox]


class ImageMetadata(BaseModel):
    id: UUID
    width: int
    height: int
    created_at: datetime
    image_url: str
    reference_url: str | None


def metadata(row: StoredImage, project_id: str = "pcb") -> ImageMetadata:
    url = f"/api/images/{row.id}"
    query = "" if project_id == "pcb" else f"?project_id={project_id}"
    return ImageMetadata(
        id=row.id, width=row.width, height=row.height, created_at=row.created_at,
        image_url=f"{url}/tested{query}",
        reference_url=f"{url}/reference{query}" if row.reference_path else None,
    )


def replace_annotations(session: Session, image: StoredImage, payload: AnnotationSet, *, category_count: int = 6) -> None:
    if len({box.id for box in payload.annotations}) != len(payload.annotations):
        raise HTTPException(422, "Annotation IDs must be unique within an image")
    for box in payload.annotations:
        if box.class_id >= category_count:
            raise HTTPException(422, "Category ID is outside this project's category list")
        box.clamp_to_image(image)
    session.execute(delete(Annotation).where(Annotation.image_id == image.id))
    for position, box in enumerate(payload.annotations):
        session.add(Annotation(
            image_id=image.id, position=position,
            **box.model_dump(mode="json"),
        ))
