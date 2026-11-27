import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from uuid import uuid4
from unittest.mock import Mock

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from backend.app.inference import Prediction, PredictionSet
from backend.app.main import create_app
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from analyze_study import analyze
from select_study import EXCLUDED, WARMUP_ID, digest, label_digest


@pytest.fixture
def pilot(tmp_path):
    rows = []
    for condition in "AB":
        key = "fixture" + condition
        row = dict(original_id=key, condition=condition)
        for role in ("tested", "reference"):
            path = tmp_path / f"{key}-{role}.jpg"
            Image.new("RGB", (20,20)).save(path)
            row[role+"_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        rows.append(row)
    manifest = "id,split,source_split,width,height,yolo_label,box_count\n"
    (tmp_path/"labels/val").mkdir(parents=True)
    for row in rows:
        key = row["original_id"]
        manifest += f"{key},val,trainval,20,20,labels/val/{key}.txt,1\n"
        (tmp_path/f"labels/val/{key}.txt").write_text("0 0.25 0.25 0.5 0.5\n")
    (tmp_path/"split_manifest.csv").write_bytes(manifest.encode())
    plan = dict(split="val", assignments=rows, manifest_sha256=hashlib.sha256(manifest.encode()).hexdigest())
    warmup = tmp_path / f"{WARMUP_ID}-tested.jpg"
    Image.new("RGB", (20,20), "white").save(warmup)
    plan.update(excluded_ids=[WARMUP_ID], warmup=dict(original_id=WARMUP_ID, tested_sha256=digest(warmup)))
    plan["labels_sha256"] = label_digest(tmp_path, rows)
    (tmp_path/"plan.json").write_text(json.dumps(plan))
    detector = Mock(confidence=.25)
    detector.predict.return_value = PredictionSet(predictions=[
        Prediction(id=uuid4(),class_id=i,confidence=.6,x=0,y=0,width=10,height=10) for i in (1,2)
    ], inference_ms=1)
    with TestClient(create_app(study_inputs=tmp_path,upload_dir=tmp_path/"uploads",
                    database_url=f"sqlite:///{tmp_path.as_posix()}/study.db",detector=detector)) as c:
        yield c, detector, plan


def event(c, s, kind, *, expected=200, elapsed=0, **args):
    body = dict(kind=kind,seq=s["seq"]+1,elapsed_ms=elapsed,**args)
    response = c.post(f"/api/study/{s['id']}/events",json=body)
    assert response.status_code == expected, response.text
    return response.json()


def test_order_recovery_and_integrity(pilot, tmp_path):
    c, detector, _ = pilot
    assert c.get("/api/study/next").json()["session"] is None
    assert c.post("/api/study/open/fixtureB").status_code == 409

    s = c.post("/api/study/open/fixtureA").json()
    image = f"/api/images/{s['image']['id']}"
    assert c.post(image+"/predict").status_code == 403
    assert c.put(image+"/annotations",json={"annotations":[]}).status_code == 409
    event(c,s,"heartbeat",expected=409)
    running = event(c,s,"start")
    assert event(c,s,"start") == running
    event(c,s,"resume",expected=409)
    event(c,running,"suggest",expected=403)
    detector.predict.assert_not_called()
    box = dict(id=str(uuid4()),class_id=0,x=0,y=0,width=10,height=10)
    event(c,running,"draw",box=dict(box,source="ai"),expected=422)
    event(c,running,"draw",box=dict(box,width=21),expected=422)
    event(c,running,"draw",box=dict(box,class_id=6),expected=422)
    edge = dict(box, x=10.0000005)
    s = event(c,running,"draw",box=edge)
    assert s["history"]["present"] == [dict(edge, width=20-edge["x"])]
    assert event(c,running,"draw",box=edge) == s
    assert c.get("/api/study/next").json()["session"] == s
    s = event(c,s,"recover")
    assert s["uncertain"]
    s = event(c,s,"heartbeat",elapsed=20000)
    assert s["active_ms"] == 0
    s = event(c,s,"pause")
    event(c,s,"delete",target=box["id"],expected=409)
    s = event(c,s,"resume")
    s = event(c,s,"delete",target=box["id"])
    s = event(c,s,"undo")
    s = event(c,s,"redo")
    s = event(c,s,"complete")
    event(c,s,"resume",expected=409)
    assert c.get(image+"/annotations").json()["annotations"] == []
    (tmp_path/"fixtureB-tested.jpg").write_bytes(b"changed")
    assert c.post("/api/study/open/fixtureB").status_code == 409


def test_export_scopes_in_one_database(pilot, tmp_path):
    from io import BytesIO
    from zipfile import ZipFile

    client, _, _ = pilot
    upload = client.post("/api/images", files={"image": ("ordinary.jpg", (tmp_path / "fixtureA-tested.jpg").read_bytes())})
    ordinary = upload.json()["id"]
    draft = client.post("/api/study/open/fixtureA").json()
    complete = draft["image"]["id"]
    running = event(client, draft, "start")
    event(client, event(client, running, "draw", box=dict(id=str(uuid4()), class_id=1, x=2, y=1, width=4, height=3)), "complete")
    unfinished = client.post("/api/study/open/fixtureB").json()["image"]["id"]
    for query, scope, ids, count in [
        ("", "uploads", {ordinary}, 0), ("?scope=uploads", "uploads", {ordinary}, 0),
        ("?scope=completed-study", "completed-study", {complete}, 1),
        ("?scope=all", "all", {ordinary, complete, unfinished}, 1),
    ]:
        assert client.get("/api/export/coco/preview" + query).json() == {
            "scope": scope, "images": len(ids), "annotations": count}
        response = client.get("/api/export/coco" + query)
        assert response.status_code == 200
        filename = "pcbguard-coco.zip" if scope == "uploads" else f"pcbguard-{scope}-coco.zip"
        assert response.headers["Content-Disposition"] == f'attachment; filename="{filename}"'
        assert response.headers["X-Export-Images"] == str(len(ids))
        assert response.headers["X-Export-Annotations"] == str(count)
        with ZipFile(BytesIO(response.content)) as archive:
            coco = json.loads(archive.read("annotations.json"))
            assert set(archive.namelist()) == {"annotations.json", *(f"images/{i}.jpg" for i in ids)}
            assert len(coco["annotations"]) == count
    for endpoint in ("/api/export/coco", "/api/export/coco/preview"):
        assert client.get(endpoint + "?scope=typo").status_code == 422


def test_review_coco_and_offline_quality(pilot,tmp_path,monkeypatch):
    from io import BytesIO
    from zipfile import ZipFile
    c, detector, plan = pilot
    def report():
        with sqlite3.connect(tmp_path/"study.db") as db:
            db.row_factory = sqlite3.Row
            return analyze(db,plan,tmp_path)
    assert report()["conditions"]["A"]["total_active_ms"] is None
    s = event(c,c.post("/api/study/open/fixtureA").json(),"start")
    s = event(c,s,"draw",box=dict(id=str(uuid4()),class_id=0,x=0,y=0,width=5,height=10))
    event(c,s,"complete",elapsed=10)
    assert report()["relative_time_savings_percent"] is None
    ready = c.post("/api/study/open/fixtureB").json()
    event(c,ready,"start",expected=409)
    assert c.post("/api/study/warmup").json() == {"status":"ready"}
    assert c.post("/api/study/warmup").json() == {"status":"ready"}
    detector.predict.assert_called_once()
    assert detector.predict.call_args.args[1] == tmp_path / f"{WARMUP_ID}-tested.jpg"
    assert c.get("/api/study/next").json()["session"] == ready
    detector.predict.reset_mock()
    s = event(c,ready,"start")
    event(c,s,"complete",expected=409)
    event(c,s,"accept",target=str(uuid4()),expected=409)
    s = event(c,s,"suggest")
    s = event(c,s,"suggest")
    event(c,s,"complete",expected=409)
    detector.predict.assert_called_once()
    first, second = s["predictions"]
    s = event(c,s,"accept",target=first["id"])
    event(c,s,"accept",target=first["id"],expected=409)
    s = event(c,s,"reject",target=second["id"])
    s = event(c,s,"edit",target=first["id"],box=dict(s["history"]["present"][0],class_id=0))
    s = event(c,s,"complete",elapsed=5)
    assert c.get("/api/study/next").json() == dict(assignment=None,session=None)
    with ZipFile(BytesIO(c.get("/api/export/coco?scope=completed-study").content)) as z:
        coco = json.loads(z.read("annotations.json"))
        assert len(coco["images"]) == len(coco["annotations"]) == 2
        assert all(z.read(im["file_name"]) for im in coco["images"])
        assert all(a["category_id"] == 1 for a in coco["annotations"])
    result = report()
    a,b = result["conditions"].values()
    assert a["tp"] == b["tp"] == a["f1"] == b["f1"] == 1
    assert a["manual_draws"] == b["accepted"] == b["rejected"] == b["ai_edits"] == b["class_corrections"] == 1
    assert result["relative_time_savings_percent"] == 50
    from analyze_study import main
    output = tmp_path/"offline"
    monkeypatch.setattr(sys, "argv", ["analyze_study", "--database",str(tmp_path/"study.db"),
                        "--output",str(output),"--data",str(tmp_path),"--plan",str(tmp_path/"plan.json")])
    main()
    assert json.loads((output/"summary.json").read_text())["conditions"] == result["conditions"]
    assert len((output/"per-image.csv").read_text().splitlines()) == 3

def test_reproducible_pixels_only_selection(tmp_path, monkeypatch):
    from select_study import main, select

    data = tmp_path/"data"
    for dirname in ("labels","images","references"):
        (data/dirname/"val").mkdir(parents=True)
    ids = list(EXCLUDED) + [f"synthetic{i%7}__{i}" for i in range(150-len(EXCLUDED))]
    manifest = ["id,group,split,source_split", "unused_test_image,unused,test,test"]
    for i,key in enumerate(ids):
        manifest.append(f"{key},{key.split('__')[0]},val,trainval")
        (data/f"labels/val/{key}.txt").write_text(f"{i%6} 0.5 0.5 0.5 0.5\n")
        for directory in ("images","references"):
            (data/directory/"val"/f"{key}.jpg").write_bytes(f"{directory}_{key}".encode())
    (data/"split_manifest.csv").write_text("\n".join(manifest))
    plan = select(data)
    assignments = plan["assignments"]
    assert plan == select(data)
    assert "".join(row["condition"] for row in assignments) == "ABBA"*6
    assert len({row["original_id"] for row in assignments}) == 24
    assert all(row["original_id"].startswith("synthetic") for row in assignments)
    from collections import Counter
    boards = [Counter(r["original_id"].split("__")[0] for r in assignments if r["condition"] == arm) for arm in "AB"]
    assert len(boards[0]) == 7 and boards[0] == boards[1]
    assert set(plan["excluded_ids"]) == set(EXCLUDED)
    assert plan["warmup"] == dict(original_id=WARMUP_ID, tested_sha256=digest(data/f"images/val/{WARMUP_ID}.jpg"))
    path = tmp_path/"plan.json"
    path.write_text(json.dumps(plan))
    bundle = tmp_path/"pixels"
    monkeypatch.setattr(sys, "argv", ["select_study", "bundle", "--plan", str(path),
                                      "--data",str(data),"--output",str(bundle)])
    main()
    assert {p.name for p in bundle.iterdir()} == {"plan.json",f"{WARMUP_ID}-tested.jpg"} | {
        f"{r['original_id']}-{role}.jpg" for r in assignments for role in ("tested","reference")}

def test_warmup_is_private_and_outside_sessions(pilot, tmp_path):
    c, detector, plan = pilot
    path = tmp_path/"plan.json"
    for change in (dict(tested_sha256="wrong"), dict(original_id="fixtureA"),
                   dict(tested_sha256=plan["assignments"][0]["tested_sha256"])):
        path.write_text(json.dumps(dict(plan, warmup=dict(plan["warmup"], **change))))
        assert c.post("/api/study/warmup").status_code == 409
    detector.predict.assert_not_called()
    path.write_text(json.dumps(plan))
    assert c.post("/api/study/warmup").json() == {"status":"ready"}
    assert c.get("/api/images").json() == []
    assert c.get("/api/study/next").json()["session"] is None
    with sqlite3.connect(tmp_path/"study.db") as db:
        assert db.execute("SELECT COUNT(*) FROM study_events").fetchone()[0] == 0

def test_frozen_board_balance_and_prior_exposures():
    from collections import Counter
    from select_study import PLAN

    plan = json.loads(PLAN.read_text())
    rows = plan["assignments"]
    keys = [r["original_id"] for r in rows]
    excluded = set(plan["excluded_ids"])
    assert len(excluded) == 35
    assert {"group44000__44000096", "group20085__20085161"} <= excluded
    assert excluded == set(EXCLUDED) and not excluded.intersection(keys)
    assert {"group13000__13000022", "group13000__13000028", "group13000__13000135",
            "group13000__13000180", "group77000__77000081", WARMUP_ID} <= excluded
    assert plan["seed"] == 42 and len(set(keys)) == 24
    assert "".join(r["condition"] for r in rows) == "ABBA"*6
    expected = {"group00041":1, "group13000":2, "group20085":4, "group44000":1,
                "group50600":1, "group77000":1, "group92000":2}
    for arm in "AB":
        assert Counter(r["original_id"].split("__")[0] for r in rows if r["condition"] == arm) == expected
    hashes = {r[k] for r in rows for k in ("tested_sha256", "reference_sha256")}
    assert len(hashes) == 48 and plan["warmup"]["tested_sha256"] not in hashes
