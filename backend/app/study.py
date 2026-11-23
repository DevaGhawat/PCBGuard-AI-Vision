"""Transactional single-annotator pilot. Only prepared pixels enter the app."""
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import JSON, ForeignKey, and_, func, or_, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from .models import AnnotationBox, AnnotationSet, Base, StoredImage, metadata, replace_annotations


class Trial(Base):
    __tablename__ = "study_sessions"
    id: Mapped[str] = mapped_column(primary_key=True)
    original_id: Mapped[str] = mapped_column(unique=True)
    image_id: Mapped[str] = mapped_column(ForeignKey("images.id"), unique=True)
    condition: Mapped[str]
    status: Mapped[str]
    started_at: Mapped[str | None]
    completed_at: Mapped[str | None]
    active_ms: Mapped[int] = mapped_column(default=0)
    uncertain: Mapped[bool] = mapped_column(default=False)
    seq: Mapped[int] = mapped_column(default=0)
    history: Mapped[dict] = mapped_column(JSON)
    proposals: Mapped[list | None] = mapped_column(JSON)
    rejected: Mapped[list] = mapped_column(JSON)
    final_count: Mapped[int | None]


class Event(Base):
    __tablename__ = "study_events"
    session_id: Mapped[str] = mapped_column(ForeignKey("study_sessions.id"), primary_key=True)
    seq: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[str]
    kind: Mapped[str]
    credited_ms: Mapped[int]
    payload: Mapped[dict] = mapped_column(JSON)
    ai_edit: Mapped[bool]
    class_change: Mapped[bool]


class StudyBox(AnnotationBox):
    class_id: int = Field(strict=True, ge=0, le=5)


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seq: int = Field(strict=True, ge=1)
    kind: Literal["start", "resume", "recover", "pause", "heartbeat", "draw", "edit", "delete",
                  "suggest", "accept", "reject", "undo", "redo", "complete"]
    elapsed_ms: int = Field(strict=True, ge=0)
    box: StudyBox | None = None
    target: UUID | None = None


def assignment_for(db, image_id):
    return db.scalar(select(Trial).where(Trial.image_id == image_id))


def state(db, trial):
    return dict(id=trial.id, image=metadata(db.get(StoredImage, trial.image_id)),
                original_id=trial.original_id, condition=trial.condition, status=trial.status,
                seq=trial.seq, history=trial.history, predictions=trial.proposals or [],
                suggested=trial.proposals is not None, rejected=trial.rejected, uncertain=trial.uncertain, active_ms=trial.active_ms)


def study_router(engine, storage, inputs: Path, detector):
    router = APIRouter(prefix="/api/study")

    warmed = False

    @router.post("/warmup")
    def warmup():
        nonlocal warmed
        if not warmed:
            try:
                plan = json.loads((inputs / "plan.json").read_text())
                sample = plan["warmup"]
                key = sample["original_id"]
                checksum = sample["tested_sha256"]
                if (not re.fullmatch(r"[a-zA-Z0-9_]+", key) or key not in plan["excluded_ids"] or
                    any(r["original_id"] == key or checksum in (r["tested_sha256"], r["reference_sha256"])
                        for r in plan["assignments"])):
                    raise ValueError("Warm-up must be excluded from both conditions")
                path = inputs / f"{key}-tested.jpg"
                if hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
                    raise ValueError("Warm-up checksum mismatch")
                with Image.open(path) as image:
                    width, height = image.size
            except (OSError, KeyError, TypeError, ValueError) as exc:
                raise HTTPException(409, "Verify the excluded warm-up image and regenerate the study bundle.") from exc
            detector.predict(uuid4(), path, width, height)
            warmed = True
        return {"status": "ready"}

    def next_assignment(db):
        try:
            rows = json.loads((inputs / "plan.json").read_text())["assignments"]
            ids = [row["original_id"] for row in rows]
            if (not rows or len(ids) != len(set(ids)) or
                any(not re.fullmatch(r"[a-zA-Z0-9_]+", key) for key in ids) or
                any(row["condition"] not in ("A", "B") for row in rows)):
                raise ValueError()
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise HTTPException(503, "Prepare the study image bundle before opening the pilot.") from exc
        trials = {t.original_id: t for t in db.scalars(select(Trial))}
        for row in rows:
            trial = trials.get(row["original_id"])
            if trial and trial.condition != row["condition"]:
                raise HTTPException(409, "Study plan differs from the existing session.")
            if trial is None or trial.status != "complete":
                return row, trial
        return None, None

    @router.get("/next")
    def next_image():
        with Session(engine) as db:
            row, trial = next_assignment(db)
            return dict(assignment={k: row[k] for k in ("original_id", "condition")} if row else None,
                        session=state(db, trial) if trial else None)

    @router.post("/open/{original_id}")
    def prepare(original_id: str):
        with Session(engine) as db, db.begin():
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            row, trial = next_assignment(db)
            if not row or row["original_id"] != original_id:
                raise HTTPException(409, "Open the next assigned image in the frozen order.")
            if trial:
                return state(db, trial)
            files = {}
            sizes = []
            for role in ("tested", "reference"):
                path = inputs / f"{original_id}-{role}.jpg"
                try:
                    pixels = path.read_bytes()
                except OSError as exc:
                    raise HTTPException(409, "Prepared image is unavailable.") from exc
                if hashlib.sha256(pixels).hexdigest() != row[f"{role}_sha256"]:
                    raise HTTPException(409, "Prepared image missing or checksum mismatch.")
                with Image.open(BytesIO(pixels)) as im:
                    sizes.append(im.size)
                    im.verify()
                files[role] = pixels
            if sizes[0] != sizes[1]:
                raise HTTPException(409, "Study image dimensions differ.")
            image_id = str(uuid4())
            directory = storage / image_id
            directory.mkdir()
            try:
                for role, pixels in files.items():
                    (directory / f"{role}.jpg").write_bytes(pixels)
                image = StoredImage(id=image_id, tested_path=f"{image_id}/tested.jpg",
                                    reference_path=f"{image_id}/reference.jpg", width=sizes[0][0],
                                    height=sizes[0][1], created_at=datetime.now(timezone.utc).isoformat())
                db.add(image)
                db.flush()
                trial = Trial(id=str(uuid4()), original_id=original_id, image_id=image_id,
                              condition=row["condition"], status="ready", proposals=None, rejected=[],
                              history=dict(past=[], present=[], future=[]))
                db.add(trial)
                db.flush()
                opened = state(db, trial)
                db.commit()
                return opened
            except Exception:
                for role in files:
                    (directory / f"{role}.jpg").unlink(missing_ok=True)
                directory.rmdir()
                raise

    @router.post("/{session_id}/events")
    def record(session_id: UUID, action: Action):
        with Session(engine) as db, db.begin():
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            trial = db.get(Trial, str(session_id))
            if trial is None:
                raise HTTPException(404, "Unknown study session.")
            payload = action.model_dump(mode="json", exclude_none=True)
            old = db.get(Event, (trial.id, action.seq))
            if old and old.payload == payload:
                return state(db, trial)
            if action.seq != trial.seq + 1 or trial.status == "complete":
                raise HTTPException(409, "Session changed. Reload to recover the recorded draft.")
            kind = action.kind
            now = datetime.now(timezone.utc)
            image = db.get(StoredImage, trial.image_id)
            before = trial.history["present"]
            target = str(action.target)
            previous = next((b for b in before if b["id"] == target), None)
            new = action.box.model_dump(mode="json", exclude_none=True) if action.box else None
            if ((new is not None) != (kind in ("draw", "edit")) or
                (action.target is not None) != (kind in ("edit", "delete", "accept", "reject"))):
                raise HTTPException(422, "Invalid event arguments.")
            if kind in ("suggest", "accept", "reject") and trial.condition != "B":
                raise HTTPException(403, "Manual condition disables AI.")
            if trial.condition == "B" and kind in ("start", "resume", "recover", "suggest") and not warmed:
                raise HTTPException(409, "Warm up the study detector before starting or resuming AI assistance.")
            credit = 0
            if kind in ("start", "resume", "recover"):
                expected = {"start": "ready", "resume": "paused", "recover": "running"}[kind]
                if trial.status != expected or action.elapsed_ms:
                    raise HTTPException(409, "Invalid timer transition.")
                trial.status = "running"
                if kind == "start":
                    trial.started_at = now.isoformat()
                if kind == "recover":
                    trial.uncertain = True
            else:
                if trial.status != "running":
                    raise HTTPException(409, "Start or resume before annotating.")
                # Compare the whole active segment. Inference can queue multiple heartbeats.
                segment = db.scalar(select(Event).where(
                    Event.session_id == trial.id,
                    or_(Event.kind.in_(("start", "recover", "resume")),
                        and_(Event.credited_ms == 0, Event.payload["elapsed_ms"].as_integer() > 0))
                ).order_by(Event.seq.desc()).limit(1))
                prior_ms = db.scalar(select(func.sum(Event.credited_ms)).where(
                    Event.session_id == trial.id, Event.seq > segment.seq)) or 0
                wall_ms = (now - datetime.fromisoformat(segment.at)).total_seconds() * 1000
                drift = wall_ms - prior_ms - action.elapsed_ms
                if action.elapsed_ms > 15000 or drift < -2000 or drift > 15000:
                    trial.uncertain = True
                else:
                    credit = action.elapsed_ms
                trial.active_ms += credit
            after = None
            if new and (new["x"] + new["width"] > image.width or new["y"] + new["height"] > image.height):
                raise HTTPException(422, "Box exceeds image bounds.")
            if kind == "draw":
                if new.get("source") or any(b["id"] == new["id"] for b in before + (trial.proposals or [])):
                    raise HTTPException(422, "Invalid new manual box.")
                after = before + [new]
            elif kind in ("edit", "delete"):
                if previous is None:
                    raise HTTPException(409, "Unknown annotation.")
                if kind == "edit":
                    if new["id"] != target or new.get("source") != previous.get("source") or new == previous:
                        raise HTTPException(422, "Invalid edit.")
                    after = [new if b["id"] == target else b for b in before]
                else:
                    after = [b for b in before if b["id"] != target]
            elif kind == "suggest":
                if detector.confidence != 0.25:
                    raise HTTPException(503, "The study requires deployed confidence 0.25.")
                if trial.proposals is None:
                    result = detector.predict(UUID(image.id), storage / image.tested_path, image.width, image.height)
                    trial.proposals = [p.model_dump(mode="json") for p in result.predictions]
            elif kind in ("accept", "reject"):
                proposal = next((p for p in trial.proposals or [] if p["id"] == target), None)
                if not proposal or previous or target in trial.rejected:
                    raise HTTPException(409, "Proposal is unavailable.")
                if kind == "reject":
                    trial.rejected = trial.rejected + [target]
                else:
                    after = before + [dict(source="ai", **{k:v for k,v in proposal.items() if k != "confidence"})]
            elif kind in ("undo", "redo"):
                h = trial.history
                if kind == "undo" and h["past"]:
                    trial.history = dict(past=h["past"][:-1], present=h["past"][-1], future=[before]+h["future"])
                elif kind == "redo" and h["future"]:
                    trial.history = dict(past=h["past"]+[before], present=h["future"][0], future=h["future"][1:])
                else:
                    raise HTTPException(409, "History has no such step.")
            elif kind == "pause":
                trial.status = "paused"
            elif kind == "complete":
                if trial.condition == "B" and trial.proposals is None:
                    raise HTTPException(409, "Request AI suggestions before confirming this assisted trial.")
                reviewed = set(trial.rejected) | {box["id"] for box in before}
                if any(p["id"] not in reviewed for p in trial.proposals or []):
                    raise HTTPException(409, "Review all pending suggestions before confirming.")
                replace_annotations(db, image, AnnotationSet(annotations=before))
                trial.status, trial.completed_at, trial.final_count = "complete", now.isoformat(), len(before)
            if after is not None:
                trial.history = dict(past=trial.history["past"]+[before], present=after, future=[])
            db.add(Event(session_id=trial.id, seq=action.seq, at=now.isoformat(), kind=kind,
                         credited_ms=credit, payload=payload,
                         ai_edit=kind == "edit" and previous.get("source") == "ai",
                         class_change=kind == "edit" and new["class_id"] != previous["class_id"]))
            trial.seq = action.seq
            return state(db, trial)
    return router
