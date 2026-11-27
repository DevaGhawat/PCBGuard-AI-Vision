from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
import os
from pathlib import Path
from threading import Barrier
from time import sleep
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

from fastapi import HTTPException
from fastapi.testclient import TestClient
import numpy as np
from PIL import Image
import pytest

from backend.app.main import create_app
from backend.app import world_inference as world


def custom_image(client, names, content):
    project = client.post("/api/projects", json={"name": names[0], "categories": names})
    assert project.status_code == 201
    scope = {"project_id": project.json()["id"]}
    image = client.post("/api/images", params=scope, files={"image": ("sample", content)})
    assert image.status_code == 201
    return "/api/images/" + image.json()["id"], scope


def result(labels, rows, shape=(24, 36)):
    return SimpleNamespace(names=list(labels), orig_shape=shape, boxes=SimpleNamespace(data=np.asarray(rows)))


def test_concurrent_projects_switch_vocabulary_and_review(tmp_path, monkeypatch):
    animals = ["Dog", "Cat", "Bird"]
    indoor = ["Cup", "Bottle", "Chair"]

    class MutableModel:
        def set_classes(self, labels):
            self.labels = list(labels)

        def predict(self, image, **settings):
            assert settings["device"] == "cpu" and settings["conf"] == .25
            sleep(.04)  # Let the other HTTP worker attempt to change the active vocabulary.
            slot = 2 if self.labels == animals else 1
            return [result(self.labels, [[1, 3, 11, 13, .9, slot]], image.size[::-1])]

    loads = []
    def load(*_):
        loads.append(True)
        return MutableModel()

    monkeypatch.setattr(world, "load_world", load)
    with TestClient(create_app(database_url=f"sqlite:///{tmp_path.as_posix()}/db", upload_dir=tmp_path / "uploads")) as c:
        stream = BytesIO()
        Image.new("RGB", (36, 24)).save(stream, "PNG")
        a, b = [custom_image(c, labels, stream.getvalue()) for labels in (animals, indoor)]
        assert c.get("/api/model/readiness", params=a[1]).json()["model_sha256"] == world.WORLD_SHA256
        barrier = Barrier(2)
        def concurrent_predict(item):
            barrier.wait(timeout=5)
            response = c.post(item[0]+"/predict", params=item[1])
            assert response.status_code == 200, response.text
            return response.json()["predictions"][0]
        with ThreadPoolExecutor(max_workers=2) as pool:
            bird, bottle = pool.map(concurrent_predict, [a, b])
        assert len(loads) == 1
        assert [bird["class_id"], bottle["class_id"]] == [2, 1]
        assert c.post(a[0]+"/predict", params=b[1]).status_code == 404
        assert c.post(a[0]+"/predict", params=a[1]).json()["predictions"] == [bird]
        assert c.get(a[0]+"/annotations", params=a[1]).json() == {"annotations": []}
        assert c.get("/api/export/coco/preview", params=a[1]).json()["annotations"] == 0
        corrected = {k: v for k, v in bird.items() if k != "confidence"}
        corrected.update(source="ai", class_id=0, width=15)
        manual = dict(id=str(uuid4()), x=0, y=1, width=2, height=5, class_id=2)
        payload = {"annotations": [corrected, manual]}
        assert c.put(a[0]+"/annotations", params=a[1], json=payload).status_code == 200
        assert c.get(a[0]+"/annotations", params=a[1]).json() == payload
        assert c.get(b[0]+"/annotations", params=b[1]).json() == {"annotations": []}
        edit = f"/api/projects/{a[1]['project_id']}/categories"
        assert c.patch(edit, json={"name": "Rabbit"}).is_success
        assert c.patch(edit, json={"category_id": 1, "name": "Kitten"}).is_success
        updated = ["Dog", "Kitten", "Bird", "Rabbit"]
        assert c.get("/api/model/readiness", params=a[1]).json()["categories"] == updated
        fresh = c.post(a[0]+"/predict", params=a[1]).json()
        assert fresh["categories"] == updated and fresh["predictions"][0]["class_id"] == 1
        assert len(loads) == 1
        with ZipFile(BytesIO(c.get("/api/export/coco", params=a[1]).content)) as z:
            doc = json.loads(z.read("annotations.json"))
            assert [entry["name"] for entry in doc["categories"]] == updated
            assert [(box["category_id"], box["bbox"]) for box in doc["annotations"]] == [
                (1, [1, 3, 15, 10]), (3, [0, 1, 2, 5])]


def test_response_guard_and_empty_detections():
    labels = ("Cup", "Bottle")
    ident = uuid4()
    for output in (result(labels, [[0, 0, 1, float("inf"), .7, 0]]),
                   result(labels, [[0, 0, 37, 9, .9, 1]]), result(labels, [[0, 0, 8, 9, .9, 2]]),
                   result(labels[::-1], []), result(labels, [], (36, 24))):
        with pytest.raises(HTTPException) as err:
            world.project_predictions(output, ident, (36, 24), labels)
        assert err.value.status_code == 500
    for rows in ([], [[0, 0, .5, 1, .9, 0]]):
        assert world.project_predictions(result(labels, rows), ident, (36, 24), labels) == []


def test_wrong_weights_fail_before_deserialization(tmp_path):
    bad = tmp_path / "bad.pt"
    bad.write_bytes(b"wrong")
    with pytest.raises(HTTPException, match="SHA-256") as err:
        world.load_world(bad, bad)
    assert err.value.status_code == 503


def test_encoder_verification_and_recovery_after_failed_switch(tmp_path, monkeypatch):
    detector_file = tmp_path / "fixture.pt"
    detector_file.write_bytes(b"detector")
    monkeypatch.setattr(world, "WORLD_SHA256", world.hashlib.sha256(b"detector").hexdigest())
    encoder = tmp_path / "encoder.pt"
    with pytest.raises(HTTPException, match="encoder.pt"):
        world.load_world(detector_file, encoder)
    encoder.write_bytes(b"wrong encoder")
    with pytest.raises(HTTPException, match="SHA-256"):
        world.load_world(detector_file, encoder)

    class FailingSwitch:
        def set_classes(self, labels):
            self.labels = labels
            if labels == ["Bottle"]:
                raise RuntimeError("encoder failed after changing state")

        def predict(self, image, **kwargs):
            return [result(self.labels, [], image.size[::-1])]

    detector = world.WorldDetector()
    detector.model = FailingSwitch()
    assert detector.verify(["Bird"])["status"] == "ready"
    with pytest.raises(HTTPException) as err:
        detector.verify(["Bottle"])
    assert err.value.status_code == 503
    assert detector.verify(["Bird"])["status"] == "ready"
    assert detector.model.labels == ["Bird"]


def test_real_cpu_custom_vocabularies(tmp_path):
    exports = os.getenv("PCBGUARD_WORLD_PILOT_EXPORTS")
    if not exports:
        pytest.skip("Set PCBGUARD_WORLD_PILOT_EXPORTS to the private fixture directory for the real CPU test")
    # Smoke images from the frozen pilot, read into independent temporary upload projects.
    with TestClient(create_app(database_url=f"sqlite:///{tmp_path.as_posix()}/db", upload_dir=tmp_path / "uploads")) as c:
        checks = []
        for domain, examples in [("animals", [(2, {"Dog", "Cat"}), (5, {"Bird"})]),
                                 ("indoor", [(1, {"Chair"}), (2, {"Cup"}), (4, {"Bottle"})])]:
            with ZipFile(Path(exports) / f"{domain}-pilot-gt.zip") as z:
                doc = json.loads(z.read("annotations.json"))
                names = [cat["name"] for cat in doc["categories"]]
                response = c.post("/api/projects", json={"name": domain, "categories": names})
                scope = {"project_id": response.json()["id"]}
                assert c.get("/api/model/readiness", params=scope).status_code == 200
                for index, expected in examples:
                    item = next(im for im in doc["images"] if im["id"] == index)
                    upload = c.post("/api/images", params=scope, files={"image": ("smoke.jpg", z.read(item["file_name"]))})
                    url = f"/api/images/{upload.json()['id']}/predict"
                    response = c.post(url, params=scope)
                    assert response.status_code == 200, response.text
                    body = response.json()
                    assert body["model_sha256"] == world.WORLD_SHA256 and body["inference_ms"] > 0
                    assert expected <= {names[b["class_id"]] for b in body["predictions"]}
                    checks.append((url, scope, body["predictions"]))
        url, scope, first = checks[0]
        assert c.post(url, params=scope).json()["predictions"] == first
