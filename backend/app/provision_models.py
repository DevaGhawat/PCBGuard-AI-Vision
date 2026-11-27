"""Verify generic AI assets and populate the Compose cache before backend startup."""
import hashlib
from http.client import HTTPException
import logging
import os
from pathlib import Path
import sys
import tempfile
import time
from urllib.request import urlopen


WORLD_SHA256 = "9b2c17ab6124a913e9b3a5c170617920d91b0f01111a8479da69f00e2cf27792"
CLIP_SHA256 = "40d365715913c9da98579312b702a82c18be219cc2a73407c4526f58eba950af"
ASSETS = (
    ("WORLD_MODEL_PATH", "yolov8s-worldv2.pt", WORLD_SHA256,
     "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8s-worldv2.pt"),
    ("WORLD_CLIP_PATH", "ViT-B-32.pt", CLIP_SHA256,
     f"https://openaipublic.azureedge.net/clip/models/{CLIP_SHA256}/ViT-B-32.pt"),
)
log = logging.getLogger(__name__)


def provision(path: Path, expected: str, url: str, *, allow_download: bool) -> None:
    if path.is_file():
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual == expected:
            log.info("Verified existing %s (SHA-256 %s)", path, actual)
            return
        problem = f"{path}: SHA-256 {actual}, expected {expected}"
    else:
        problem = f"{path}: missing model file"
    if not allow_download:
        raise ValueError(f"{problem}. Supply the verified file at this path.")
    log.warning("%s. Downloading a verified replacement.", problem)
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, 4):
        partial = None
        try:
            digest = hashlib.sha256()
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".",
                                             suffix=".part", delete=False) as stream:
                partial = Path(stream.name)
                with urlopen(url, timeout=60) as response:
                    while chunk := response.read(1024 * 1024):
                        stream.write(chunk)
                        digest.update(chunk)
            if digest.hexdigest() != expected:
                raise ValueError(f"download SHA-256 {digest.hexdigest()}, expected {expected}")
            partial.replace(path)
            log.info("Installed %s (SHA-256 %s)", path, expected)
            return
        except (OSError, HTTPException, ValueError) as exc:
            log.warning("%s attempt %d/3 failed: %s", path.name, attempt, exc)
            if attempt == 3:
                raise
        finally:
            if partial is not None:
                partial.unlink(missing_ok=True)
        time.sleep(2 ** (attempt - 1))


def main(cache: Path = Path("/model-cache")) -> None:
    mode = os.getenv("GENERIC_AI_MODE", "auto")
    if mode == "manual":
        log.info("Manual mode: skipping generic model provisioning.")
        return
    if mode not in ("auto", "offline"):
        raise ValueError("GENERIC_AI_MODE must be auto, offline or manual")
    for variable, filename, expected, url in ASSETS:
        default = cache / filename
        path = Path(os.getenv(variable) or default)
        # Explicit external files are operator-owned, including the read-only /models mount.
        provision(path, expected, url, allow_download=(mode == "auto" and path == default))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        main()
    except (OSError, HTTPException, ValueError) as error:
        sys.exit(f"Generic model provisioning failed: {error}")
