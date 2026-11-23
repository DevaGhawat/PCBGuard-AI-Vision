"""Validate a PCBGuard COCO ZIP without extracting or changing its files."""
import argparse
import json
import math
import re
from io import BytesIO
from pathlib import Path
from typing import BinaryIO
from zipfile import BadZipFile, ZipFile

from PIL import Image

from .inference import CLASSES


def indexed(document: dict, field: str) -> dict[int, dict]:
    rows = document.get(field)
    if not isinstance(rows, list):
        raise ValueError(f"Missing or invalid {field} array")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] < 1 or row["id"] in result:
            raise ValueError(f"Invalid or duplicate {field} ID")
        result[row["id"]] = row
    return result


def validate_archive(source: str | Path | BinaryIO, expected_categories=CLASSES) -> tuple[int, int]:
    try:
        with ZipFile(source) as archive:
            members = set(archive.namelist())
            if len(members) != len(archive.infolist()) or "annotations.json" not in members:
                raise ValueError("Duplicate ZIP members or missing annotations.json")
            doc = json.loads(archive.read("annotations.json"))
            if not isinstance(doc, dict):
                raise ValueError("Expected a COCO object")
            categories = indexed(doc, "categories")
            if {i: c.get("name") for i, c in categories.items()} != dict(enumerate(expected_categories, 1)):
                raise ValueError("Incorrect project category mapping")
            images = indexed(doc, "images")
            annotations = indexed(doc, "annotations")
            expected = {"annotations.json"}
            for image in images.values():
                name = image.get("file_name")
                if (not isinstance(name, str) or not re.fullmatch(r"images/[\w-]+\.(jpg|png)", name)
                        or name in expected or name not in members):
                    raise ValueError(f"Invalid, repeated or missing image member: {name}")
                expected.add(name)
                if any(type(image.get(k)) is not int or image[k] < 1 for k in ("width", "height")):
                    raise ValueError(f"Invalid image dimensions: {name}")
                # Reading the member in full also checks its ZIP CRC.
                with Image.open(BytesIO(archive.read(name))) as pixels:
                    fmt = "JPEG" if name.endswith(".jpg") else "PNG"
                    if pixels.format != fmt or pixels.size != (image["width"], image["height"]):
                        raise ValueError(f"Stored image format or size mismatch: {name}")
                    pixels.load()
            if members != expected:
                raise ValueError("Archive contains unlisted files")
            for box in annotations.values():
                if (type(box.get("image_id")) is not int or box["image_id"] not in images
                        or type(box.get("category_id")) is not int or box["category_id"] not in categories):
                    raise ValueError(f"Invalid image or category reference in annotation {box['id']}")
                bbox = box.get("bbox")
                if not isinstance(bbox, list) or len(bbox) != 4 or not all(
                    type(n) in (float, int) and math.isfinite(n) for n in bbox
                ):
                    raise ValueError(f"Invalid bbox in annotation {box['id']}")
                x, y, w, h = bbox
                image = images[box["image_id"]]
                if (min(x, y) < 0 or min(w, h) <= 0 or x + w > image["width"] or y + h > image["height"]
                        or type(box.get("area")) not in (int, float) or box["area"] != w * h
                        or type(box.get("iscrowd")) is not int or box["iscrowd"] != 0):
                    raise ValueError(f"Invalid bounds, area or iscrowd in annotation {box['id']}")
            return len(images), len(annotations)
    except (BadZipFile, OSError, OverflowError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError(f"Unreadable COCO archive or image: {exc}") from exc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--categories", nargs="+", default=CLASSES, help="Expected names in project order (default: PCB preset)")
    args = parser.parse_args()
    try:
        images, boxes = validate_archive(args.archive, args.categories)
    except ValueError as error:
        parser.exit(1, f"FAIL: {error}\n")
    print(f"PASS: {images} images, {boxes} saved annotations, {len(args.categories)} categories")
