"""0.7.7: the compressor train as a Datum Schema process flow diagram (.dschema, format 4). Golden structure of the file and the
physics carried in it. Invented data only: the sample datasheet fixture and the built-in examples."""

import json
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from compsuite.casebook.extract import extract
from compsuite.casebook.runall import run_all
from compsuite.casebook.tokens import read
from compsuite.core.model import Project
from compsuite.core.trace import jsonable
from compsuite.datum.schema import APPLICATION_ID, CASE_KEYS, FORMAT, SYMBOLS, build
from compsuite.examples import EXAMPLES

sys.path.insert(0, str(Path(__file__).parent))
from fixtures.sample_datasheet import pdf  # noqa: E402

G0 = 9.80665
TABLES = {"meta", "nodes", "objects", "attributes", "sheets", "items", "lines", "underlays", "drawings", "snapshots", "notes", "issues", "history"}


class Doc:
    """The .dschema file read back with plain SQLite."""

    def __init__(self, data: bytes, tmp: Path, name: str):
        p = tmp / f"{name}.dschema"
        p.write_bytes(data)
        self.db = sqlite3.connect(p)
        q = self.db.execute
        self.meta = dict(q("select key, value from meta"))
        self.settings = json.loads(self.meta["settings"])
        self.obj = {i: {"class": c, "tag": t, "data": {}} for i, c, t in q("select id, class, tag from objects")}
        for o, n, num, txt in q("select object, name, number, text from attributes"):
            self.obj[o]["data"][n] = num if num is not None else txt
        self.items = {i: {"object": o, "symbol": s, "sheet": sh} for i, sh, o, s in q("select id, sheet, object, symbol from items")}
        self.lines = [json.loads(t) for (t,) in q("select line from lines")]

    def tags(self, cls=None):
        return sorted(o["tag"] for o in self.obj.values() if o["tag"] and (cls is None or o["class"] == cls))

    def by_tag(self, tag):
        return next(o for o in self.obj.values() if o["tag"] == tag)

    def item_of(self, tag):
        return next(i for i, it in self.items.items() if self.obj[it["object"]]["tag"] == tag)

    def streams_at(self, item):
        """(ins, outs): the stream data of the lines that end / start at the item."""
        ins = [self.obj[ln["obj"]]["data"] for ln in self.lines if ln["b"].get("item") == item]
        outs = [self.obj[ln["obj"]]["data"] for ln in self.lines if ln["a"].get("item") == item]
        return ins, outs

    def val(self, d, key, case):
        """A value in one case: the plain key for the active case, the ~case key for the others."""
        return d.get(key) if case == self.settings["case"] else d.get(f"~case:{case}:{key}")


@pytest.fixture(scope="module")
def book_project():
    p = Project()
    p.case_book = extract(read(pdf(), "sample.pdf"), {}).book
    return p


@pytest.fixture(scope="module")
def book_run(book_project):
    return jsonable(run_all(book_project, with_maps=False))


@pytest.fixture(scope="module")
def fixture_doc(book_project, book_run, tmp_path_factory):
    data, info = build(book_project, run=book_run)
    return Doc(data, tmp_path_factory.mktemp("ds"), "fixture"), info


@pytest.fixture(scope="module")
def export_doc(tmp_path_factory):
    p = EXAMPLES["export_gas"]["build"]()
    data, info = build(p)
    return Doc(data, tmp_path_factory.mktemp("ds"), "export"), info, p


def test_file_format(export_doc):
    d, info, _ = export_doc
    assert {r[0] for r in d.db.execute("select name from sqlite_master where type='table'")} >= TABLES
    assert d.db.execute("pragma application_id").fetchone()[0] == APPLICATION_ID
    assert d.meta["format"] == str(FORMAT) == "4" and info["format"] == 4 and info["target"] == "Datum Schema 0.11.25"
    assert int(d.meta["next"]) > max(list(d.obj) + list(d.items) + [ln["id"] for ln in d.lines])
    sheets = [json.loads(s) for (s,) in d.db.execute("select sheet from sheets")]
    assert len(sheets) == 1 and sheets[0]["pfd"] is True


def test_golden_structure_example(export_doc):
    d, info, _ = export_doc
    assert [(c, t) for t in d.tags() for c in [d.by_tag(t)["class"]]] == [
        ("AirCoolingSystem", "E-101"), ("OperatedValve", "FV-101"), ("Gearbox", "GB-101"), ("OperatedValve", "HV-101"),
        ("CentrifugalCompressor", "K-101"), ("ElectricMotor", "M-101"), ("Separator", "V-101")]
    assert sorted(it["symbol"] for it in d.items.values()) == sorted(
        ["battery_limit", "ko_drum", "comp_cent", "air_cooler", "check", "battery_limit", "motor", "gearbox", "cv_pneu", "cv_pneu"])
    assert d.settings["cases"] == ["Rated", "Normal", "Turndown"] and d.settings["case"] == "Rated"
    assert info["sheets"][0]["recycle"] == "overall" and info["sheets"][0]["hot_bypass"] is True


def test_golden_structure_casebook(fixture_doc):
    d, info = fixture_doc
    assert [s["sheet"] for s in info["sheets"]] == ["PFD-100", "PFD-200"]   # one sheet per bundle
    assert d.tags("CentrifugalCompressor") == ["K-101-1", "K-101-2", "K-201-1", "K-201-2"]
    assert d.tags("Separator") == ["V-101", "V-102", "V-201", "V-202"]
    assert d.tags("AirCoolingSystem") == ["E-101", "E-102", "E-201", "E-202"]
    assert d.tags("OperatedValve") == ["FV-101", "FV-102", "FV-201", "FV-202"]   # one anti-surge loop per section
    assert d.tags("ElectricMotor") == ["M-101", "M-201"]                           # one driver per train
    assert d.settings["case"] == info["active"] and info["active"] in d.settings["cases"]
    assert len(d.settings["cases"]) <= 12 and all(":" not in c and len(c) <= 30 for c in d.settings["cases"])


def test_ports_numbers_and_case_keys(fixture_doc, export_doc):
    for d in (fixture_doc[0], export_doc[0]):
        nums = [d.obj[ln["obj"]]["data"]["number"] for ln in d.lines]
        assert len(nums) == len(set(nums)), "stream numbers unique in the file"
        tags = d.tags()
        assert len(tags) == len(set(tags))
        for ln in d.lines:
            assert d.obj[ln["obj"]]["class"] == "Stream"
            for end in (ln["a"], ln["b"]):
                assert end["at"] == "port"
                ports = SYMBOLS[d.items[end["item"]]["symbol"]][0]
                assert 0 <= end["port"] < len(ports)
        for it in d.items.values():
            assert d.obj[it["object"]]["class"] == SYMBOLS[it["symbol"]][1]
        for o in d.obj.values():
            for k in o["data"]:
                if k.startswith("~case:"):
                    _, case, key = k.split(":")
                    assert key in CASE_KEYS and case in d.settings["cases"] and case != d.settings["case"]


def test_mass_balance_and_fractions(fixture_doc, export_doc):
    for d in (fixture_doc[0], export_doc[0]):
        comps = d.settings["components"]
        for case in d.settings["cases"]:
            for tag in d.tags("Separator") + d.tags("CentrifugalCompressor") + d.tags("AirCoolingSystem"):
                ins, outs = d.streams_at(d.item_of(tag))
                m_in = sum(d.val(s, "mflow", case) or 0 for s in ins)
                m_out = sum(d.val(s, "mflow", case) or 0 for s in outs)
                if m_in or m_out:
                    assert m_out == pytest.approx(m_in, rel=1e-3), (tag, case)
        for ln in d.lines:
            s = d.obj[ln["obj"]]["data"]
            x = [s[f"x:{c}"] for c in comps if f"x:{c}" in s]
            if x:
                assert sum(x) == pytest.approx(1.0, abs=2e-3)


def test_physics_against_casebook(fixture_doc, book_run, book_project):
    d, _ = fixture_doc
    baro = book_project.case_book.barometer_bara
    case = d.settings["case"]
    secs = sorted((s for s in book_run["sections"] if s["bundle_index"] == 0), key=lambda s: s["section_index"])
    for i, s in enumerate(secs):
        row = next(r for r in s["cases"] if r["case"].startswith(case))   # the label may be cut to 30 characters
        k = d.by_tag(f"K-101-{i + 1}")["data"]
        assert k["head"] == pytest.approx(row["head_kj_kg"] * 1e3 / G0, rel=2e-3)          # head in m of fluid
        assert k["mflow"] == pytest.approx(row["mass_flow_kg_h"] / 3600, rel=2e-3)          # kg/s
        assert k["speed"] == pytest.approx(row["speed_rpm"], rel=1e-3)
        ins, _ = d.streams_at(d.item_of(f"K-101-{i + 1}"))
        assert ins[0]["press"] == pytest.approx((row["suction_bara"] - baro) * 1e5, rel=2e-3)  # gauge Pa
        assert ins[0]["temp"] == pytest.approx(row["suction_c"] + 273.15, abs=0.05)          # K
    for tag in ("E-101", "E-102"):      # the active case runs on bundle 1 (sheet PFD-100)
        e = d.by_tag(tag)["data"]
        ins, outs = d.streams_at(d.item_of(tag))
        assert e["duty"] == pytest.approx(ins[0]["hflow"] - outs[0]["hflow"], rel=5e-3)     # W, enthalpy difference


def test_one_case(book_project, book_run, tmp_path):
    name = book_run["sections"][0]["cases"][-1]["case"]
    data, info = build(book_project, case=name, run=book_run)
    d = Doc(data, tmp_path, "one")
    assert d.settings["cases"] == [info["active"]] and len(info["sheets"]) == 1
    assert not any(k.startswith("~case:") for o in d.obj.values() for k in o["data"])
    with pytest.raises(ValueError):
        build(book_project, case="No such case", run=book_run)


def test_api(monkeypatch, tmp_path):
    monkeypatch.setenv("CENTRIFORGE_NO_LAUNCH", "1")
    monkeypatch.setenv("CENTRIFORGE_HOME", str(tmp_path))
    from compsuite.api.app import app
    c = TestClient(app)
    pj = EXAMPLES["export_gas"]["build"]().model_dump(mode="json")
    r = c.post("/api/datum/schema", json={"project": pj})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["app"] == "Datum Schema" and j["opened"] is False and j["path"].endswith(".dschema") and Path(j["path"]).is_file()
    assert j["cases"] == ["Rated", "Normal", "Turndown"] and j["active"] == "Rated"
    assert Path(j["path"]).read_bytes()[:16] == b"SQLite format 3\x00"
    r = c.post("/api/datum/schema", json={"project": pj, "case": "Normal", "all": False})
    assert r.status_code == 200 and r.json()["cases"] == ["Normal"]
    assert c.post("/api/datum/schema", json={"project": pj, "case": "Nope", "all": False}).status_code == 422
