from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app.main import create_app


def image_bytes(fmt="PNG", size=(24, 16)):
    buffer = BytesIO()
    Image.new("RGB", size, "white").save(buffer, format=fmt)
    return buffer.getvalue()


@pytest.fixture
def settings(tmp_path):
    return {
        "database_url": f"sqlite:///{(tmp_path / 'db' / 'test.db').as_posix()}",
        "upload_dir": tmp_path / "uploads",
        "max_upload_bytes": 1024,
    }


@pytest.fixture
def client(settings):
    with TestClient(create_app(**settings)) as client:
        yield client


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_predictions_validate_model_output_and_reuse_model(client, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    image = client.post("/api/images", files={"image": ("pcb.png", image_bytes())}).json()
    url = f"/api/images/{image['id']}/predict"
    rows = [[1.5, 2, 10, 16, 0.75, i] for i in range(6)]
    result = SimpleNamespace(orig_shape=(16, 24), boxes=SimpleNamespace(data=SimpleNamespace(
        tolist=lambda: rows)))
    model = Mock()
    model.predict.return_value = [result]
    loader = Mock(return_value=model)
    monkeypatch.setattr("backend.app.inference.load_model", loader)
    boxes = client.post(url).json()["predictions"]
    assert [box["class_id"] for box in boxes] == list(range(6))
    assert len({box["id"] for box in boxes}) == 6
    for box in boxes:
        assert [box[k] for k in ("x", "y", "width", "height", "confidence")] == [1.5, 2, 8.5, 14, .75]
    assert client.post(url).json()["predictions"] == boxes
    loader.assert_called_once()
    assert client.get("/api/model/readiness").json()["status"] == "ready"
    assert model.predict.call_count == 2
    rows.clear()
    assert client.post(url).json()["predictions"] == []
    for bad in ([0, 0, 1, 1, .5], [0, 0, 1, 2, float("nan"), 1],
                [0, 0, float("inf"), 3, .5, 1], [0, 0, 25, 2, .5, 1],
                [2, 2, 2, 4, .5, 1], [0, 0, 1, 1, 1.1, 1], [0, 0, 1, 1, .5, 1.5],
                [0, 0, 1, 1, .5, 6]):
        rows[:] = [bad]
        assert client.post(url).status_code == 500
    assert client.get(url.replace("predict", "annotations")).json() == {"annotations": []}


def test_unavailable_prediction_does_not_break_editor(settings, tmp_path, monkeypatch):
    path = tmp_path / "best.pt"
    monkeypatch.setenv("MODEL_PATH", str(path))
    with TestClient(create_app(**settings)) as client:
        assert client.post(f"/api/images/{uuid4()}/predict").status_code == 404
        image = client.post("/api/images", files={"image": ("pcb.png", image_bytes())}).json()
        url = f"/api/images/{image['id']}/predict"
        missing = client.post(url)
        readiness = client.get("/api/model/readiness")
        assert readiness.status_code == 503 and readiness.json() == missing.json()
        assert missing.status_code == 503 and "MODEL_PATH" in missing.json()["detail"]
        path.write_bytes(b"incompatible")
        wrong = client.post(url)
        readiness = client.get("/api/model/readiness")
        assert readiness.status_code == 503 and readiness.json() == wrong.json()
        assert wrong.status_code == 503 and "SHA-256" in wrong.json()["detail"]
        (settings["upload_dir"] / image["id"] / "tested.png").unlink()
        assert client.post(url).status_code == 409


def test_ai_source_migrates_legacy_annotations(settings):
    import sqlite3

    manual = {"id": str(uuid4()), "class_id": 0, "x": 1, "y": 0, "width": 2, "height": 2}
    with TestClient(create_app(**settings)) as client:
        image = client.post("/api/images", files={"image": ("pcb.png", image_bytes())}).json()
        url = f"/api/images/{image['id']}/annotations"
        assert client.put(url, json={"annotations": [manual]}).is_success
    with sqlite3.connect(settings["database_url"].removeprefix("sqlite:///")) as db:
        db.execute("ALTER TABLE annotations DROP COLUMN source")
    with TestClient(create_app(**settings)) as client:
        assert client.get(url).json()["annotations"] == [manual]
        ai = {**manual, "id": str(uuid4()), "source": "ai"}
        assert client.put(url, json={"annotations": [manual, ai]}).is_success
        assert client.get(url).json()["annotations"] == [manual, ai]


def test_pair_survives_restart(settings):
    tested, reference = image_bytes("JPEG"), image_bytes()
    with TestClient(create_app(**settings)) as client:
        response = client.post("/api/images", files={
            "image": ("../../outside.png", tested, "text/plain"),
            "reference": ("ref.jpg", reference, "image/jpeg"),
        })
        assert response.status_code == 201
        data = response.json()
        assert (data["width"], data["height"]) == (24, 16)
        assert data["created_at"].endswith("Z")
        assert {path.name for path in (settings["upload_dir"] / data["id"]).iterdir()} == {
            "tested.jpg", "reference.png"
        }
    with TestClient(create_app(**settings)) as restarted:
        assert restarted.get(f"/api/images/{data['id']}").json() == data
        for key, original, media_type in (
            ("image_url", tested, "image/jpeg"),
            ("reference_url", reference, "image/png"),
        ):
            response = restarted.get(data[key])
            assert response.status_code == 200
            assert response.content == original
            assert response.headers["content-type"] == media_type


def test_single_image_and_not_found(client):
    files = {"image": ("same.png", image_bytes(), "image/png")}
    first = client.post("/api/images", files=files)
    second = client.post("/api/images", files=files)
    assert first.status_code == second.status_code == 201
    data = first.json()
    assert data["id"] != second.json()["id"]
    assert data["reference_url"] is None
    assert client.get(f"/api/images/{data['id']}/reference").status_code == 404
    missing_url = f"/api/images/{uuid4()}"
    assert client.get(missing_url).status_code == 404
    assert client.get(f"{missing_url}/tested").status_code == 404
    assert client.get(f"/api/images/{data['id']}/other").status_code == 422


@pytest.mark.parametrize(("files", "status", "detail"), [
    ({"reference": ("ref.png", image_bytes())}, 422, "image"),
    ({"image": ("fake.png", b"not an image", "image/png")}, 415, "valid"),
    ({"image": ("empty.png", b"")}, 415, "valid"),
    ({"image": ("corrupt.png", image_bytes()[:50])}, 415, "valid"),
    ({"image": ("unsupported.png", image_bytes("GIF"))}, 415, "JPEG or PNG"),
    ({"image": ("too-large.png", b"x" * 1025)}, 413, "upload limit"),
    ({"image": ("tested.png", image_bytes()),
      "reference": ("bad.png", b"not an image")}, 415, "reference"),
    ({"image": ("tested.png", image_bytes()),
      "reference": ("large.png", b"x" * 1025)}, 413, "reference"),
    ({"image": ("tested.png", image_bytes()),
      "reference": ("ref.png", image_bytes(size=(25, 16)))}, 422, "dimensions"),
])
def test_invalid_upload_leaves_no_files(client, settings, files, status, detail):
    response = client.post("/api/images", files=files)
    assert response.status_code == status
    assert detail in str(response.json()["detail"])
    assert not list(settings["upload_dir"].iterdir())


def test_failed_storage_rolls_back_pair(client, settings, monkeypatch):
    original_open = Path.open

    def fail_reference(path, *args, **kwargs):
        if path.name == "reference.png":
            raise OSError("simulated write failure")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_reference)
    with pytest.raises(OSError, match="simulated write failure"):
        client.post("/api/images", files={
            "image": ("tested.png", image_bytes()),
            "reference": ("ref.png", image_bytes()),
        })
    assert not list(settings["upload_dir"].iterdir())


def test_annotation_persistence_and_atomic_validation(settings):
    box = {"id": str(uuid4()), "class_id": 0, "x": 1.5, "y": 2, "width": 5, "height": 6}
    with TestClient(create_app(**settings)) as client:
        image = client.post('/api/images', files={'image': ('pcb.png', image_bytes())}).json()
        url = f"/api/images/{image['id']}/annotations"
        assert client.get(url).json() == {'annotations': []}
        assert client.put(url, json={'annotations': [box]}).status_code == 200
        for patch in [{'class_id': 6}, {'class_id': -1}, {'x': -1}, {'width': 0}, {'height': -2}, {'x': 23}, {'y': 15}]:
            assert client.put(url, json={'annotations': [box, {**box, 'id': str(uuid4()), **patch}]}).status_code == 422
            assert client.get(url).json() == {'annotations': [box]}
        assert client.put(url, json={'annotations': [box, box]}).status_code == 422
    with TestClient(create_app(**settings)) as client:
        assert client.get('/api/images').json()[0]['id'] == image['id']
        assert client.get(url).json() == {'annotations': [box]}
        assert client.put(url, json={'annotations': []}).status_code == 200
        assert client.get(url).json() == {'annotations': []}
        missing = f'/api/images/{uuid4()}/annotations'
        assert client.get(missing).status_code == 404
        assert client.put(missing, json={'annotations': []}).status_code == 404


def test_save_at_image_edges_clamps_only_roundoff(settings):
    import json
    from zipfile import ZipFile

    with TestClient(create_app(**{**settings, "max_upload_bytes": 100_000})) as client:
        image = client.post("/api/images", files={"image": ("edge.png", image_bytes(size=(1536, 1152)))}).json()
        url = f"/api/images/{image['id']}/annotations"
        box = dict(id=str(uuid4()), class_id=0, source="ai", x=1292.5371861928775,
                   width=243.4628138071227, y=1151, height=1.0000005)
        expected = {**box, "width": 1536 - box["x"], "height": 1}
        assert box["x"] + box["width"] > 1536
        for supplied in (box, expected):
            saved = client.put(url, json={"annotations": [supplied]})
            assert saved.status_code == 200
            assert saved.json() == client.get(url).json() == {"annotations": [expected]}
        with ZipFile(BytesIO(client.get("/api/export/coco").content)) as archive:
            assert json.loads(archive.read("annotations.json"))["annotations"][0]["bbox"] == [
                expected[k] for k in ("x", "y", "width", "height")]
        for patch in ({"width": expected["width"] + .000002}, {"height": 1.000002},
                      {"x": -.000002}, {"y": -.000002}, {"width": 0}, {"height": -1}):
            assert client.put(url, json={"annotations": [{**box, **patch}]}).status_code == 422
            assert client.get(url).json() == {"annotations": [expected]}
        for x, y, snapped_x, snapped_y in [(-5e-7, -5e-7, 0, 0), (1535.0000005, 1151.0000005, 1535, 1151)]:
            unit = {**box, "x": x, "y": y, "width": 1, "height": 1}
            assert client.put(url, json={"annotations": [unit]}).json() == {
                "annotations": [{**unit, "x": snapped_x, "y": snapped_y}]}


def test_coco_export_validates_with_parser(settings, tmp_path):
    import json
    from zipfile import ZipFile
    from pycocotools.coco import COCO

    expected = {}
    with TestClient(create_app(**settings)) as client:
        for index, suffix in enumerate(('png', 'jpg', 'png')):
            size = (24 + index, 16)
            tested = image_bytes('JPEG' if suffix == 'jpg' else 'PNG', size)
            upload = client.post('/api/images', files={
                'image': ('same.png', tested),
                'reference': ('reference.png', image_bytes(size=size)),
            })
            assert upload.status_code == 201
            image_id = upload.json()['id']
            classes = list(range(index * 3, min(index * 3 + 3, 6)))
            boxes = [{'id': str(uuid4()), 'class_id': c, 'x': c + 0.5, 'y': 2.5, 'width': 5, 'height': 6}
                     for c in classes]
            if boxes:
                assert client.put(f'/api/images/{image_id}/annotations', json={'annotations': boxes}).status_code == 200
            expected[f'images/{image_id}.{suffix}'] = (tested, size, classes)
    with TestClient(create_app(**settings)) as client:
        response = client.get('/api/export/coco')
    assert response.status_code == 200
    assert response.headers['content-type'] == 'application/zip'
    with ZipFile(BytesIO(response.content)) as archive:
        assert archive.testzip() is None
        data = json.loads(archive.read('annotations.json'))
        assert len(archive.namelist()) == 4
        assert set(archive.namelist()) == {'annotations.json', *expected}
        for item in data['images']:
            tested, size, _ = expected[item['file_name']]
            assert (item['width'], item['height']) == size
            assert archive.read(item['file_name']) == tested
        assert len(data['images']) == 3 and len(data['annotations']) == 6
        assert {a['category_id'] for a in data['annotations']} == set(range(1, 7))
        assert len({a['id'] for a in data['annotations']}) == 6
        for annotation in data['annotations']:
            assert annotation['bbox'] == [annotation['category_id'] - 0.5, 2.5, 5, 6]
            assert annotation['area'] == 30 and annotation['iscrowd'] == 0
        target = tmp_path / 'annotations.json'
        target.write_bytes(archive.read('annotations.json'))
        coco = COCO(str(target))
        assert len(coco.getImgIds()) == 3 and len(coco.getAnnIds()) == 6
        assert [category['name'] for category in coco.loadCats(list(range(1, 7)))] == [
            'open', 'short', 'mousebite', 'spur', 'copper', 'pin-hole',
        ]
        for item in coco.loadImgs(coco.getImgIds()):
            _, _, classes = expected[item['file_name']]
            annotations = coco.loadAnns(coco.getAnnIds(imgIds=[item['id']]))
            assert sorted(box['category_id'] for box in annotations) == [c + 1 for c in classes]


def test_empty_coco_export(client):
    import json
    from zipfile import ZipFile
    with ZipFile(BytesIO(client.get('/api/export/coco').content)) as archive:
        data = json.loads(archive.read('annotations.json'))
        assert data['images'] == [] and data['annotations'] == []
        assert len(data['categories']) == 6


def test_coco_refuses_damaged_stored_image(client, settings):
    upload = client.post("/api/images", files={"image": ("fixture.png", image_bytes())}).json()
    path = settings["upload_dir"] / upload["id"] / "tested.png"
    path.write_bytes(image_bytes(size=(5, 5)))
    response = client.get("/api/export/coco")
    assert response.status_code == 409 and "size mismatch" in response.json()["detail"]
    path.unlink()
    assert client.get("/api/export/coco").status_code == 409


def test_readiness_rejects_incompatible_cpu_runtime(client, monkeypatch):
    from unittest.mock import Mock
    model = Mock()
    model.predict.side_effect = RuntimeError("unavailable CPU operator")
    monkeypatch.setattr("backend.app.inference.load_model", lambda path: model)
    response = client.get("/api/model/readiness")
    assert response.status_code == 503 and "CPU runtime" in response.json()["detail"]
    assert client.get("/api/health").json() == {"status": "ok"}


@pytest.mark.parametrize("contents,detail", [(None, "MODEL_PATH"), (b"wrong weights", "SHA-256")])
def test_checkpoint_command_fails_read_only(tmp_path, contents, detail):
    import os
    import subprocess
    import sys

    weights = tmp_path / "best.pt"
    if contents is not None:
        weights.write_bytes(contents)
    command = subprocess.run(
        [sys.executable, "-m", "backend.app.verify_checkpoint"],
        env={**os.environ, "MODEL_PATH": str(weights)}, capture_output=True, text=True,
    )
    assert command.returncode == 1 and detail in command.stderr
    assert not command.stdout
    assert (weights.read_bytes() if weights.exists() else None) == contents


def test_local_checkpoint_predicts_on_original_smoke_image(tmp_path):
    from backend.app.inference import Detector, MODEL_SHA256

    root = Path(__file__).resolve().parents[1]
    weights = root / "model_weights/best.pt"
    if not weights.is_file():
        pytest.skip("Optional private PCB checkpoint is absent")
    detector = Detector(weights)
    with TestClient(create_app(database_url=f"sqlite:///{tmp_path.as_posix()}/test.db",
                               upload_dir=tmp_path / "uploads", detector=detector)) as client:
        assert client.get("/api/model/readiness").json() == {
            "status": "ready", "device": "cpu", "model_sha256": MODEL_SHA256}
        pixels = (root / "tests/fixtures/examiner-board.png").read_bytes()
        upload = client.post("/api/images", files={"image": ("examiner-board.png", pixels, "image/png")})
        assert upload.status_code == 201
        result = client.post(f"/api/images/{upload.json()['id']}/predict")
        assert result.status_code == 200
        body = result.json()
        assert body["model_sha256"] == MODEL_SHA256 and body["inference_ms"] > 0
        assert body["predictions"]
        for box in body["predictions"]:
            assert box["class_id"] in range(6) and .25 <= box["confidence"] <= 1
            assert 0 <= box["x"] < box["x"] + box["width"] <= 640
            assert 0 <= box["y"] < box["y"] + box["height"] <= 640
