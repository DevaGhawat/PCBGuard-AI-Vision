import json
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.inference import CLASSES
from backend.app.main import create_app
from backend.app.models import Annotation, StoredImage
from backend.app.validate_coco import validate_archive


def pixels(fmt):
    buffer = BytesIO()
    Image.new("RGB", (64, 40), "green").save(buffer, format=fmt)
    return buffer.getvalue()


def test_custom_project_lifecycle_and_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("WORLD_MODEL_PATH", str(tmp_path / "missing-world.pt"))
    settings = dict(database_url=f"sqlite:///{tmp_path.as_posix()}/custom.db", upload_dir=tmp_path / "uploads")
    names = ["Leaf", "Bud", "Seed", "Fruit", "Root", "Branch", "Flower head"]
    box = dict(id=str(uuid4()), class_id=6, x=1.25, y=3, width=17, height=8)
    files = [pixels("JPEG"), pixels("PNG")]
    with TestClient(create_app(**settings)) as client:
        definition = dict(name="Orchard", categories=names)
        first = client.post("/api/projects", json=definition)
        assert first.status_code == 201
        project = first.json()
        scope = {"project_id": project["id"]}
        other = client.post("/api/projects", json=dict(name="Road", categories=["Car"])).json()
        for bad in [[], ["Tree", " tree "], [" "], ["x" * 121]]:
            assert client.post("/api/projects", json=dict(name="Example", categories=bad)).status_code == 422
        assert client.get("/api/projects/unknown").status_code == 404
        records = [client.post("/api/images", params=scope, files={"image": ("upload", data)}).json()
                   for data in files]
        image = "/api/images/" + records[0]["id"]
        for params in ({}, {"project_id": other["id"]}):
            for suffix in ("", "/tested", "/annotations"):
                assert client.get(image + suffix, params=params).status_code == 404
            assert client.put(image + "/annotations", params=params, json={"annotations": []}).status_code == 404
            assert client.post(image + "/predict", params=params).status_code == 404
            assert client.get("/api/images", params=params).json() == []
            assert client.get("/api/export/coco/preview", params=params).json()["images"] == 0
        for mode in ("all", "completed-study"):
            assert client.get("/api/export/coco", params={**scope, "scope": mode}).status_code == 422
        road = {"project_id": other["id"]}
        road_image = client.post("/api/images", params=road, files={"image": ("road.png", files[1])}).json()
        road_labels = f"/api/images/{road_image['id']}/annotations"
        assert client.put(road_labels, params=road, json={"annotations": [box]}).status_code == 422
        assert client.put(road_labels, params=road, json={"annotations": [{**box, "class_id": 0}]}).status_code == 200
        assert validate_archive(BytesIO(client.get("/api/export/coco", params=road).content), ["Car"]) == (1, 1)
        assert client.get("/api/export/coco/preview?scope=all").json()["images"] == 0
        response = client.post(image + "/predict", params=scope)
        assert response.status_code == 503 and "missing-world.pt" in response.json()["detail"]
        assert client.get("/api/model/readiness", params=scope).status_code == 503
        url = image + "/annotations"
        assert client.put(url, params=scope, json={"annotations": [box]}).status_code == 200
        for patch in ({"class_id": 7}, {"source": "unknown"}):
            assert client.put(url, params=scope, json={"annotations": [{**box, **patch}]}).status_code == 422

    with TestClient(create_app(**settings)) as client:
        assert project == {"id": scope["project_id"], **definition}
        assert project in client.get("/api/projects").json()
        assert client.get("/api/projects/" + project["id"]).json() == project
        assert client.get(url, params=scope).json() == {"annotations": [box]}
        assert client.get(records[0]["image_url"]).content == files[0]
        assert client.get("/api/export/coco/preview", params=scope).json() == dict(scope="uploads", images=2, annotations=1)
        result = client.get("/api/export/coco", params=scope)
        assert result.status_code == 200
        assert validate_archive(BytesIO(result.content), names) == (2, 1)
        with ZipFile(BytesIO(result.content)) as archive:
            doc = json.loads(archive.read("annotations.json"))
            assert [(c["id"], c["name"]) for c in doc["categories"]] == list(enumerate(names, 1))
            assert len(doc["annotations"]) == 1
            annotation = doc["annotations"][0]
            assert annotation["category_id"] == 7 and annotation["bbox"] == [1.25, 3, 17, 8]
            for record, original in zip(records, files):
                entry = next(i for i in doc["images"] if record["id"] in i["file_name"])
                assert archive.read(entry["file_name"]) == original
                if record == records[0]:
                    assert annotation["image_id"] == entry["id"]
        assert client.put(url, params=scope, json={"annotations": []}).status_code == 200
        assert client.get(url, params=scope).json() == {"annotations": []}


def test_existing_pcb_database_keeps_category_ids(tmp_path):
    database_url = f"sqlite:///{tmp_path.as_posix()}/legacy.db"
    engine = create_engine(database_url)
    image_id, box_id = str(uuid4()), str(uuid4())
    directory = tmp_path / image_id
    directory.mkdir()
    (directory / "tested.png").write_bytes(pixels("PNG"))
    # Build a pre-project fixture using just the two original tables.
    StoredImage.__table__.create(engine)
    Annotation.__table__.create(engine)
    with Session(engine) as db, db.begin():
        db.add(StoredImage(id=image_id, tested_path=f"{image_id}/tested.png", reference_path=None,
                           width=64, height=40, created_at="2026-01-02T00:00:00Z"))
        db.add(Annotation(image_id=image_id, id=box_id, class_id=5, position=0,
                          x=4, y=3, width=9, height=10, source="ai"))
    engine.dispose()
    with TestClient(create_app(database_url=database_url, upload_dir=tmp_path)) as client:
        assert client.get("/api/projects").json() == []
        assert client.get("/api/projects/pcb").json()["categories"] == list(CLASSES)
        image = client.get("/api/images").json()[0]
        assert image["id"] == image_id and image["image_url"] == f"/api/images/{image_id}/tested"
        url = f"/api/images/{image_id}/annotations"
        expected = dict(id=box_id, class_id=5, x=4, y=3, width=9, height=10, source="ai")
        assert client.get(url).json() == {"annotations": [expected]}
        assert client.put(url, json={"annotations": [{**expected, "class_id": 6}]}).status_code == 422
        assert client.get(url).json() == {"annotations": [expected]}
        archive = BytesIO(client.get("/api/export/coco").content)
        assert validate_archive(archive) == (1, 1)
        with ZipFile(archive) as package:
            assert json.loads(package.read("annotations.json"))["annotations"][0]["category_id"] == 6


def test_edit_categories_preserves_ids_annotations_and_exports(tmp_path):
    settings = dict(database_url=f"sqlite:///{tmp_path.as_posix()}/labels.db", upload_dir=tmp_path/"uploads")
    with TestClient(create_app(**settings)) as c:
        project = c.post("/api/projects", json={"name": "Garden", "categories": ["Leaf", "Bud"]}).json()
        url = "/api/projects/" + project["id"]
        edit = url + "/categories"
        scope = {"project_id": project["id"]}
        image = c.post("/api/images", params=scope, files={"image": ("garden.png", pixels("PNG"))}).json()
        annotations = f"/api/images/{image['id']}/annotations"
        box = dict(id=str(uuid4()), class_id=1, x=1, y=2, width=3, height=4, source="ai")
        assert c.put(annotations, params=scope, json={"annotations": [box]}).is_success
        assert c.patch(edit, json={"name": " Flower "}).json()["categories"] == ["Leaf", "Bud", "Flower"]
        assert c.patch(edit, json={"category_id": 1, "name": "Shoot"}).json()["categories"] == ["Leaf", "Shoot", "Flower"]
        assert c.patch(edit, json={"name": "Lost update", "category_id": 1,
                                   "expected_categories": project["categories"]}).status_code == 409
        for change in ({"name": "  "}, {"name": "x"*121}, {"name": " leaf "},
                       {"name": "FLOWER", "category_id": 1}, {"name": "x", "category_id": -1},
                       {"name": "x", "category_id": 3}, {"categories": ["Flower", "Shoot", "Leaf"]}):
            assert c.patch(edit, json=change).status_code == 422
        assert c.patch("/api/projects/pcb/categories", json={"name": "Extra"}).status_code == 403
        assert c.get("/api/projects/pcb").json()["categories"] == list(CLASSES)
        assert c.patch("/api/projects/missing/categories", json={"name": "Extra"}).status_code == 404
        full = c.post("/api/projects", json={"name": "Full", "categories": [str(i) for i in range(256)]}).json()
        assert c.patch(f"/api/projects/{full['id']}/categories", json={"name": "Extra"}).status_code == 422
    with TestClient(create_app(**settings)) as c:
        labels = ["Leaf", "Shoot", "Flower"]
        assert c.get(url).json()["categories"] == labels
        assert c.get(annotations, params=scope).json() == {"annotations": [box]}
        archive = BytesIO(c.get("/api/export/coco", params=scope).content)
        assert validate_archive(archive, labels) == (1, 1)
        with ZipFile(archive) as package:
            doc = json.loads(package.read("annotations.json"))
            assert [(x["id"], x["name"]) for x in doc["categories"]] == list(enumerate(labels, 1))
            assert doc["annotations"][0]["category_id"] == 2
