import json
from io import BytesIO
from zipfile import ZipFile

import pytest
from PIL import Image

from backend.app.validate_coco import CLASSES, validate_archive


@pytest.mark.parametrize("damage", [
    "missing array", "duplicate id", "missing category", "unknown image", "unknown category",
    "missing bbox", "nonfinite bbox", "out of bounds", "zero width", "wrong area", "missing iscrowd",
    "missing image", "extra file", "pixel mismatch", "corrupt image", "duplicate member",
])
def test_invalid_archives_fail(damage):
    image = dict(id=1, width=8, height=8, file_name="images/fixture.png")
    box = dict(id=1, image_id=1, category_id=1, bbox=[0, 0, 1, 1], area=1, iscrowd=0)
    doc = dict(images=[image], annotations=[box], categories=[
        dict(id=i, name=name) for i, name in enumerate(CLASSES, 1)])
    changes = {
        "missing array": lambda: doc.pop("images"), "duplicate id": lambda: doc["annotations"].append(box),
        "missing category": lambda: doc["categories"].pop(), "unknown image": lambda: box.update(image_id=2),
        "unknown category": lambda: box.update(category_id=7), "missing bbox": lambda: box.pop("bbox"),
        "nonfinite bbox": lambda: box.update(bbox=[float("nan"), 0, 1, 1]),
        "out of bounds": lambda: box.update(bbox=[8, 0, 1, 1]), "zero width": lambda: box.update(bbox=[0, 0, 0, 1]),
        "wrong area": lambda: box.update(area=2), "missing iscrowd": lambda: box.pop("iscrowd"),
        "pixel mismatch": lambda: image.update(width=7),
    }
    if damage in changes:
        changes[damage]()
    pixels = BytesIO()
    Image.new("RGB", (8, 8)).save(pixels, "PNG")
    package = BytesIO()
    with ZipFile(package, "w") as archive:
        archive.writestr("annotations.json", json.dumps(doc))
        if damage != "missing image":
            archive.writestr(image["file_name"], b"broken" if damage == "corrupt image" else pixels.getvalue())
        if damage == "extra file":
            archive.writestr("reference.png", pixels.getvalue())
        if damage == "duplicate member":
            with pytest.warns(UserWarning, match="Duplicate name"):
                archive.writestr(image["file_name"], pixels.getvalue())
    with pytest.raises(ValueError):
        validate_archive(package)
