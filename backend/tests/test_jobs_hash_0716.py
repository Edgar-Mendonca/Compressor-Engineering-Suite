"""0.7.16, audit CF-019 and CF-023: Cancel stops the server's calculation (not just the window's wait), with the stage
readable while it runs; and one definition of the inputs a result depends on, shared by the run cache, every result and
the window's "inputs changed" marker."""
import threading
import time

from fastapi.testclient import TestClient

from compsuite.api.app import app
from compsuite.core import jobs
from compsuite.core.model import Project
from compsuite.core.trace import input_hash

c = TestClient(app)


def _project(tag):
    p = Project().model_dump(mode="json")
    p["name"] = f"jobs test {tag} {time.time()}"     # a new name: never served from the run cache
    return p


def test_cancel_stops_a_running_full_run():
    out = {}

    def go():
        out["r"] = c.post("/api/run", json={"project": _project("a"), "level": "full", "job_id": "t-cancel"})
    th = threading.Thread(target=go)
    th.start()
    for _ in range(100):
        if jobs.status("t-cancel").get("state") == "running":
            break
        time.sleep(0.05)
    time.sleep(1.0)
    assert c.get("/api/run/status/t-cancel").json()["state"] == "running"
    t = time.time()
    c.post("/api/run/cancel", json={"job_id": "t-cancel"})
    th.join(60)
    assert out["r"].status_code == 409 and "cancelled" in out["r"].text
    assert time.time() - t < 10, "the run did not stop at the next checkpoint"
    assert c.get("/api/run/status/t-cancel").json()["state"] == "cancelled"


def test_cancel_before_the_run_starts():
    c.post("/api/run/cancel", json={"job_id": "t-early"})
    r = c.post("/api/run", json={"project": _project("b"), "level": "fast", "job_id": "t-early"})
    assert r.status_code == 409


def test_finished_job_reports_done_with_stage_and_time():
    r = c.post("/api/run", json={"project": _project("c"), "level": "fast", "job_id": "t-done"})
    assert r.status_code == 200
    s = c.get("/api/run/status/t-done").json()
    assert s["state"] == "done" and s["stage"] == "Verification" and s["elapsed_s"] > 0


def test_runs_without_a_job_are_unchanged():
    jobs.checkpoint("no job")                      # a no-op outside a job
    assert c.post("/api/run", json={"project": _project("d"), "level": "fast"}).status_code == 200
    assert c.get("/api/run/status/nope").json()["state"] == "unknown"


# ------------------------------------------------------------------ CF-023
def test_server_hash_matches_the_results_hash():
    p = _project("e")
    h = c.post("/api/inputs/hash", json={"project": p}).json()["hash"]
    r = c.post("/api/run", json={"project": p, "level": "fast"}).json()
    assert h == r["input_hash"]


def _h(p):
    return input_hash(Project.model_validate(p))


def test_report_and_datasheet_fields_do_not_change_the_hash():
    p = _project("f")
    base = _h(p)
    for k, v in (("report", {"document_number": "X-1"}), ("test_tags", {"pt1": "PT-101"}), ("datasheet", {"values": {"a|b": ["1"]}})):
        q = dict(p)
        q[k] = {**(p.get(k) or {}), **v}
        assert _h(q) == base, k


def test_inputs_that_change_results_change_the_hash():
    p = _project("g")
    base = _h(p)
    q = dict(p, cases=[dict(p["cases"][0], flow_value=61.0)] + p["cases"][1:])
    assert _h(q) != base
    q = dict(p, case_book=dict(p["case_book"], pseudo=[{"name": "C7+", "mw": 110, "liquid_density_kg_m3": 750}]))
    assert _h(q) != base, "case-book pseudo-components reach case gases even outside bundle analysis"
    q = dict(p, case_book=dict(p["case_book"], active_case=0, source={"file": "x.pdf"}))
    assert _h(q) == base
