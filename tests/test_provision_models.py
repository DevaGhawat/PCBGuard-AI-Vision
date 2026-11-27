import hashlib
from http.client import IncompleteRead
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

from backend.app import provision_models as models


CONTENT = b"verified test weights"
DIGEST = hashlib.sha256(CONTENT).hexdigest()
URL = "https://models.invalid/fixture"


@pytest.fixture
def network(monkeypatch):
    download = Mock()
    monkeypatch.setattr(models, "urlopen", download)
    monkeypatch.setattr(models.time, "sleep", Mock())
    return download


def test_download_and_offline_cache_hit(tmp_path, network):
    path = tmp_path / "cache" / "model.pt"
    network.return_value = BytesIO(CONTENT)
    models.provision(path, DIGEST, URL, allow_download=True)
    assert path.read_bytes() == CONTENT
    models.provision(path, DIGEST, URL, allow_download=False)
    network.assert_called_once_with(URL, timeout=60)
    assert list(path.parent.iterdir()) == [path]


def test_bad_download_cannot_publish_or_replace_cache(tmp_path, network):
    path = tmp_path / "model.pt"
    for prior in (None, b"corrupt cache"):
        if prior is not None:
            path.write_bytes(prior)
        network.side_effect = [BytesIO(b"wrong") for _ in range(3)]
        with pytest.raises(ValueError, match="download SHA-256"):
            models.provision(path, DIGEST, URL, allow_download=True)
        assert network.call_count == 3
        assert (path.read_bytes() if path.exists() else None) == prior
        assert not list(tmp_path.glob("*.part"))
        network.reset_mock()


def test_interrupted_stream_then_atomic_cache_repair(tmp_path, network, caplog):
    path = tmp_path / "model.pt"
    path.write_bytes(b"corrupt cache")

    class Interrupted(BytesIO):
        def read(self, size):
            assert size > 0 and path.read_bytes() == b"corrupt cache"
            if self.tell():
                raise IncompleteRead(b"")
            return super().read(4)

    network.side_effect = [Interrupted(CONTENT), BytesIO(CONTENT)]
    models.provision(path, DIGEST, URL, allow_download=True)
    assert "SHA-256" in caplog.text and "attempt 1/3 failed" in caplog.text
    assert network.call_count == 2 and path.read_bytes() == CONTENT
    assert not list(tmp_path.glob("*.part"))


def test_independent_path_overrides_and_modes(tmp_path, network, monkeypatch):
    cache = tmp_path / "cache"
    local = tmp_path / "local.pt"
    assets = (("WORLD_MODEL_PATH", "det.pt", DIGEST, URL), ("WORLD_CLIP_PATH", "clip.pt", DIGEST, URL))
    monkeypatch.setattr(models, "ASSETS", assets)
    monkeypatch.setenv("GENERIC_AI_MODE", "auto")
    monkeypatch.setenv("WORLD_MODEL_PATH", str(local))
    monkeypatch.delenv("WORLD_CLIP_PATH", raising=False)
    with pytest.raises(ValueError, match="missing model file"):
        models.main(cache)
    local.write_bytes(b"operator-owned")
    with pytest.raises(ValueError, match="SHA-256"):
        models.main(cache)
    assert local.read_bytes() == b"operator-owned"
    network.assert_not_called()
    local.write_bytes(CONTENT)
    network.return_value = BytesIO(CONTENT)
    models.main(cache)
    assert list(cache.iterdir()) == [cache / "clip.pt"]
    network.reset_mock()
    monkeypatch.setenv("WORLD_CLIP_PATH", str(local))
    monkeypatch.setenv("GENERIC_AI_MODE", "offline")
    models.main(cache)
    local.write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256"):
        models.main(cache)
    monkeypatch.setenv("GENERIC_AI_MODE", "manual")
    models.main(cache)
    network.assert_not_called()


def test_compose_gates_backend_and_shares_read_only_cache():
    compose = yaml.safe_load((Path(__file__).resolve().parents[1] / "compose.yaml").read_text())
    backend, init = (compose["services"][key] for key in ("backend", "model-provision"))
    assert backend["depends_on"]["model-provision"]["condition"] == "service_completed_successfully"
    assert "generic-models" in compose["volumes"]
    assert "generic-models:/model-cache" in init["volumes"]
    assert "generic-models:/model-cache:ro" in backend["volumes"]
    assert "./model_weights:/models:ro" in init["volumes"] and "./model_weights:/models:ro" in backend["volumes"]
    for key, value in init["environment"].items():
        assert backend["environment"][key] == value


def test_manual_mode_disables_world_before_reading_weights(tmp_path, monkeypatch):
    from fastapi import HTTPException
    from backend.app import world_inference

    monkeypatch.setenv("GENERIC_AI_MODE", "manual")
    with pytest.raises(HTTPException) as error:
        world_inference.load_world(tmp_path / "detector", tmp_path / "encoder")
    assert error.value.status_code == 503 and "GENERIC_AI_MODE=manual" in error.value.detail
