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
