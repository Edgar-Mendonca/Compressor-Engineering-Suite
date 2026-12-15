"""Crash recovery endpoints (0.7.2): copies of unsaved documents per window session, offered back after an unclean exit."""

import json

from fastapi.testclient import TestClient

from compsuite.api import recovery
from compsuite.api.app import app
from compsuite.core.paths import data_dir

c = TestClient(app)
P = {"name": "Demo K-101", "revision": 3}


def _put(session, doc, **kw):
    r = c.put(f"/api/recovery/{session}/{doc}", json={"name": kw.get("name", "Demo"), "path": kw.get("path"), "project": kw.get("project", P)})
    assert r.status_code == 200, r.text


def test_live_session_is_not_offered_and_clean_close_clears():
    _put("winA", "d1")
    assert (data_dir() / "recovery" / "winA" / "d1.json").is_file()
    # the window itself and any other live window see nothing to restore
    assert all(x["session"] != "winA" for x in c.get("/api/recovery", params={"session": "winA"}).json()["items"])
    assert all(x["session"] != "winA" for x in c.get("/api/recovery", params={"session": "winB"}).json()["items"])
    # saved: the copy goes
    assert c.delete("/api/recovery/winA/d1").status_code == 200
    assert not (data_dir() / "recovery" / "winA" / "d1.json").exists()
    _put("winA", "d2")
    assert c.post("/api/recovery/winA/clear").status_code == 200
    assert not (data_dir() / "recovery" / "winA").exists()


def test_orphaned_session_is_offered_then_discarded():
    # a session of an earlier run of the app: files on disk, never heard of by this server process
    d = data_dir() / "recovery" / "crashed1"
    d.mkdir(parents=True, exist_ok=True)
    (d / "x1.json").write_text(json.dumps({"saved": 100.0, "name": "Old", "path": "C:/p/old.cfproj", "project": {"name": "Old"}}), encoding="utf-8")
    (d / "x2.json").write_text(json.dumps({"saved": 200.0, "name": "Newer", "path": None, "project": {"name": "Newer"}}), encoding="utf-8")
    (d / "bad.json").write_text("{not json", encoding="utf-8")
    items = [x for x in c.get("/api/recovery", params={"session": "winC"}).json()["items"] if x["session"] == "crashed1"]
    assert [x["name"] for x in items] == ["Newer", "Old"]            # newest first, the broken file skipped
    assert items[1]["path"] == "C:/p/old.cfproj" and items[0]["project"] == {"name": "Newer"}
    # a live session cannot be discarded by another window
    _put("winD", "d1")
    r = c.post("/api/recovery/discard", json={"sessions": ["crashed1", "winD"]}).json()
    assert r["removed"] == ["crashed1"]
    assert not d.exists() and (data_dir() / "recovery" / "winD" / "d1.json").is_file()
    c.post("/api/recovery/winD/clear")


def test_stale_session_of_this_process_is_offered(monkeypatch):
    _put("winE", "d1", name="Stale")
    monkeypatch.setitem(recovery._SEEN, "winE", 0.0)                  # no heartbeat for a long time
    names = [x["name"] for x in c.get("/api/recovery", params={"session": "winF"}).json()["items"] if x["session"] == "winE"]
    assert names == ["Stale"]
    c.post("/api/recovery/winE/clear")


def test_ids_are_checked():
    assert c.put("/api/recovery/..%2Fx/d1", json={"project": P}).status_code in (400, 404, 405)
    assert c.put("/api/recovery/a.b/d1", json={"project": P}).status_code == 400
    assert c.post("/api/recovery/discard", json={"sessions": ["../etc"]}).status_code == 400
    assert c.get("/api/recovery", params={"session": "a b"}).status_code == 400
