"""Verify the deployed PCB checkpoint with an in-memory CPU prediction."""
from contextlib import redirect_stdout
import json
import os
import sys
from tempfile import TemporaryDirectory

from fastapi import HTTPException

from .inference import Detector


def main() -> int:
    detector = Detector()
    try:
        # Keep library settings and cache writes out of the project and user profile.
        with TemporaryDirectory() as temp, redirect_stdout(sys.stderr):
            os.environ.update(YOLO_CONFIG_DIR=temp, YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false")
            result = detector.verify()
        print(json.dumps(result))
    except HTTPException as exc:
        print(f"{detector.path}: {exc.detail}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
