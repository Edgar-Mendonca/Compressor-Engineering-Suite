"""0.7.7 charts to Datum Plot: the .dplot written for the example project's charts (built here as the pages build them:
kmaps.tsx performance map, rotordynamics.tsx Campbell / critical speed map / Bode / mode shapes / stability, the
torsional Campbell) has Datum Plot's structure (format 1) and carries every value, axis, unit, colour and reference line."""

import json
import math

import pytest
from fastapi.testclient import TestClient

from compsuite import __version__
from compsuite.api.app import app
from compsuite.core.trace import jsonable
from compsuite.core.workflow import run_project
from compsuite.datum.plot import FORMAT, document, split_title
from compsuite.examples import export_gas

PC = ["#0072B2", "#D55E00", "#009E73", "#E69F00", "#7B4FA8", "#5B6878", "#56B4E9", "#000000"]


def pc(i):
    return PC[i % len(PC)]


def vline(v, color="#009E73", dash="dot"):
    return {"type": "line", "x0": v, "x1": v, "yref": "paper", "y0": 0, "y1": 1, "line": {"color": color, "dash": dash, "width": 1}}


@pytest.fixture(scope="module")
def res():
    return json.loads(json.dumps(jsonable(run_project(export_gas(), level="full")), default=str))


def perf_map(r, sm=0.1):
    """kmaps.tsx MapPage chart (head view)."""
    pm = r["performance_map"]
    yv = lambda p: p["head_kj_kg"]  # noqa: E731
    lines = [{"x": [p["q_am3_h"] for p in ln["points"]], "y": [yv(p) for p in ln["points"]], "mode": "lines",
              "name": f"{ln['speed_frac'] * 100:.0f} % ({ln['speed_rpm']:.0f} rpm)", "line": {"color": "#5B6878", "width": 2 if ln["speed_frac"] == 1 else 1.4}}
             for ln in pm["lines"]]
    surge = pm["surge_line"]
    marg = [{**p, "q_am3_h": p["q_am3_h"] * (1 + sm)} for p in surge]
    ops = [o for o in r["operating_points"] if o.get("q_am3_h") and o.get("head_kj_kg") is not None]
    data = [*lines,
            {"x": [p["q_am3_h"] for p in surge], "y": [yv(p) for p in surge], "name": "Surge line", "mode": "lines", "line": {"color": "#C0392B", "width": 2}},
            {"x": [p["q_am3_h"] for p in marg], "y": [yv(p) for p in marg], "name": "Min. surge margin 10 %", "mode": "lines",
             "line": {"color": "#C0392B", "width": 1.2, "dash": "dash"}},
            {"x": [p["q_am3_h"] for p in pm["stonewall_line"]], "y": [yv(p) for p in pm["stonewall_line"]], "name": "Stonewall", "mode": "lines",
             "line": {"color": "#7B4FA8", "width": 1.2, "dash": "dot"}},
            {"x": [o["q_am3_h"] for o in ops], "y": [o["head_kj_kg"] for o in ops], "text": [o["case"] for o in ops], "name": "Operating cases",
             "mode": "markers+text", "marker": {"color": "#E69F00", "size": 8, "symbol": "diamond", "line": {"color": "#5B3A00"}}},
            {"x": [ops[0]["q_am3_h"]], "y": [ops[0]["head_kj_kg"]], "name": f"Picked case {ops[0]['case']}", "mode": "markers",
             "marker": {"color": "none", "size": 15, "symbol": "circle", "line": {"color": "#0072B2"}}}]
    band = [[p["q_am3_h"], yv(p)] for p in surge] + [[p["q_am3_h"], yv(p)] for p in reversed(marg)]
    layout = {"xaxis": {"title": "Actual inlet flow Q₁ [m³/h]"}, "yaxis": {"title": "Polytropic head Hp [kJ/kg]"},
              "shapes": [{"type": "polygon", "points": band, "fillcolor": "#C0392B", "opacity": 0.1}]}
    return {"spec": {"data": data, "layout": layout}, "title": "Performance map", "sub": "Single section", "page": "Maps", "project": "Export gas example"}


def lateral_campbell(r):
    lat = r["casings"][0]["lateral"]
    sp, camp = lat["speeds"], lat["campbell"]

    def pts(kind, damped):
        x, y = [], []
        for s, ms in zip(camp["speeds_rpm"], camp["modes"]):
            for m in ms:
                if (m["whirl"] == kind or (kind == "backward" and m["whirl"] == "mixed")) and (m["logdec"] > 1) == damped:
                    x.append(s)
                    y.append(m["freq_hz"] * 60)
        return {"x": x, "y": y}
    cmax = max(camp["speeds_rpm"]) * 2
    data = [{**pts("forward", False), "name": "Forward whirl", "mode": "markers", "marker": {"color": pc(0), "size": 6}},
            {**pts("backward", False), "name": "Backward whirl", "mode": "markers", "marker": {"color": pc(5), "size": 6, "symbol": "square"}},
            {**pts("forward", True), "name": "Forward, well damped (δ > 1)", "mode": "markers", "marker": {"color": pc(0), "size": 5, "opacity": 0.25}},
            {"x": camp["speeds_rpm"], "y": camp["speeds_rpm"], "name": "1X running speed", "mode": "lines", "line": {"color": pc(3)}}]
    layout = {"xaxis": {"title": "Rotor speed N [rpm]"}, "yaxis": {"title": "Damped natural frequency [cpm]", "range": [0, cmax]},
              "shapes": [vline(v) for v in (sp["min_rpm"], sp["mcs_rpm"], sp["trip_rpm"])],
              "annotations": [{"x": v, "y": cmax * 0.96, "text": f" {t}", "color": "#009E73", "scale": 0.8}
                              for v, t in ((sp["min_rpm"], "min"), (sp["mcs_rpm"], "MCS"), (sp["trip_rpm"], "trip"))]}
    return {"spec": {"data": data, "layout": layout}, "title": "Campbell diagram", "page": "Lateral › Campbell", "project": "Export gas example"}


def critical_map(r):
    lat = r["casings"][0]["lateral"]
    b = lat["bearing_cases"][0]
    cm = lat["undamped_critical_map"]
    data = [{"x": cm["k_n_m"], "y": [row[j] for row in cm["critical_speeds_rpm"]], "name": f"Mode {j + 1}", "mode": "lines", "line": {"color": pc(j)}} for j in range(4)]
    data += [{"x": b["stiffness_curve"][kk], "y": b["stiffness_curve"]["speeds_rpm"], "name": "Kxx" if kk == "kxx" else "Kyy", "mode": "lines+markers",
              "line": {"color": pc(6), "dash": "dash" if i else "solid"}, "marker": {"color": pc(6)}} for i, kk in enumerate(("kxx", "kyy"))]
    sp = lat["speeds"]
    layout = {"xaxis": {"title": "Bearing stiffness K [N/m]", "type": "log"}, "yaxis": {"title": "Speed N [rpm]", "type": "log"},
              "shapes": [{"type": "line", "xref": "paper", "x0": 0, "x1": 1, "y0": v, "y1": v, "line": {"color": pc(2), "dash": "dot"}} for v in (sp["mcs_rpm"], sp["min_rpm"])]}
    return {"spec": {"data": data, "layout": layout}, "title": "Undamped critical speed map", "sub": b["label"], "page": "Lateral", "project": "Export gas example"}


def bode(r, log=False):
    lat = r["casings"][0]["lateral"]
    uc = lat["bearing_cases"][0]["unbalance"][0]
    sp = lat["speeds"]
    data = [{"x": uc["speeds_rpm"], "y": d["amp_pp_um"], "name": name, "mode": "lines", "line": {"color": pc(i)}} for i, (name, d) in enumerate(uc["bode"].items())]
    layout = {"xaxis": {"title": "Rotor speed N [rpm]"}, "yaxis": {"title": "Amplitude [µm pk-pk]", **({"type": "log"} if log else {})},
              "shapes": [vline(v) for v in (sp["min_rpm"], sp["mcs_rpm"], sp["trip_rpm"])]}
    return {"spec": {"data": data, "layout": layout}, "title": "Unbalance response · amplitude", "page": "Lateral › Unbalance response", "project": "Export gas example"}


def mode_shapes(r):
    lat = r["casings"][0]["lateral"]
    b = lat["bearing_cases"][0]
    z = lat["z_m"]
    data = [{"x": z, "y": m["shape"], "name": f"Mode {j + 1}: {m['freq_rpm']:.0f} rpm", "mode": "lines", "line": {"color": pc(j)}} for j, m in enumerate(b["undamped_modes"])]
    zb = r["casings"][0]["rotor"].get("bearing_z_m") or []
    return {"spec": {"data": data, "layout": {"xaxis": {"title": "Axial position z [m]"}, "yaxis": {"title": "Normalised deflection [–]"},
                                                "shapes": [vline(v, pc(5)) for v in zb]}}, "title": "Undamped mode shapes", "page": "Lateral", "project": "Export gas example"}


def stability(r):
    s2 = r["casings"][0]["lateral"]["stability_api617"]
    data = [{"x": [p[0] for p in row["sweep_kn_mm"]], "y": [p[1] for p in row["sweep_kn_mm"]], "name": row["label"], "mode": "lines+markers",
             "line": {"color": pc(i)}, "marker": {"color": pc(i)}} for i, row in enumerate(s2["level1"])]
    data.append({"x": [s2["qa_total_kn_mm"]] * len(s2["level1"]), "y": [row["delta_a"] for row in s2["level1"]], "name": "δA at QA", "mode": "markers",
                 "marker": {"size": 10, "color": pc(3)}})
    layout = {"xaxis": {"title": "Applied cross-coupling Q [kN/mm]"}, "yaxis": {"title": "Log decrement δ, first forward mode [–]"},
              "shapes": [{"type": "line", "xref": "paper", "x0": 0, "x1": 1, "y0": 0, "y1": 0, "line": {"color": "#000"}}, vline(s2["qa_total_kn_mm"], pc(3))]}
    return {"spec": {"data": data, "layout": layout}, "title": "Stability sensitivity", "page": "Lateral › Stability", "project": "Export gas example"}


def torsional_campbell(r):
    t = r["torsional"]
    modes, cb = t["tnf"], t["campbell"]
    max_cpm = max(max(e["cpm"]) for e in cb["excitations"]) * 1.1
    tline = lambda x, col, dash="solid": {"type": "line", "x0": x, "x1": x, "yref": "paper", "y0": 0, "y1": 1, "line": {"color": col, "dash": dash, "width": 1}}  # noqa: E731
    data = [{"x": [0, 120], "y": [q["freq_cpm"]] * 2, "mode": "lines", "name": "Natural frequencies", "showlegend": i == 0, "line": {"color": "#555555", "width": 1}}
            for i, q in enumerate(modes)]
    data += [{"x": cb["speed_pct"], "y": e["cpm"], "name": e["name"], "mode": "lines", "line": {"color": pc(i), "width": 1.5}} for i, e in enumerate(cb["excitations"])]
    shapes = [tline(x, pc(2)) for x in cb["operating_pct"]] + [tline(x, pc(2), "dash") for x in cb["margin_pct"]]
    shapes += [{"type": "rect", "x0": 0, "x1": 120, "y0": e["band_cpm"][0], "y1": e["band_cpm"][1], "fillcolor": pc(2), "opacity": 0.12} for e in cb["excitations"] if e.get("band_cpm")]
    layout = {"xaxis": {"title": "Speed [% of rated]", "range": [0, 120]}, "yaxis": {"title": "Frequency [cpm]", "range": [0, max_cpm]}, "shapes": shapes,
              "annotations": [{"x": cb["operating_pct"][0], "y": max_cpm * 0.96, "text": " min"}, {"x": cb["operating_pct"][-1], "y": max_cpm * 0.96, "text": " max"}]}
    return {"spec": {"data": data, "layout": layout}, "title": "Campbell diagram", "page": "Torsional", "project": "Export gas example"}


def bars():
    """A chart over categories (bar traces): a grouped table drawn as bars."""
    return {"spec": {"data": [{"type": "bar", "x": ["Stage 1", "Stage 2", "Stage 3"], "y": [0.8, 0.6, 0.5], "name": "Eye seal", "marker": {"color": "#0072B2"}},
                              {"type": "bar", "x": ["Stage 1", "Stage 2", "Stage 3"], "y": [0.4, 0.3, None], "name": "Interstage", "marker": {"color": "#D55E00"}}],
                     "layout": {"yaxis": {"title": "Leakage share [% of ṁ]"}}}, "title": "Leakage by stage", "page": "Seals", "project": "Export gas example"}


CHARTS = {"perfmap": perf_map, "campbell": lateral_campbell, "critmap": critical_map, "bode": bode, "modes": mode_shapes, "stability": stability,
          "tcampbell": torsional_campbell}


def _check_structure(d):
    """What Datum Plot's reader (datum-core Project::from_json + normalize) needs, and keeps unchanged."""
    assert d["format"] == FORMAT == 1 and d["nextId"] == 3 and d["analyses"] == [] and d["layouts"] == []
    (t,), (g,) = d["tables"], d["graphs"]
    assert t["id"] == 1 and g["id"] == 2 and g["table"] == 1
    assert t["kind"] in ("xy", "grouped")
    assert len(t["cols"]) == 1 + len(t["sets"]), "X column + one column per data set (one replicate each)"
    assert all(len(c) == t["rows"] for c in t["cols"]) and len(t["rowTitles"]) == t["rows"]
    assert all(s["entry"] == "rep" and s["reps"] == 1 for s in t["sets"])
    assert [s["uid"] for s in t["sets"]] == list(range(1, len(t["sets"]) + 1))
    assert len(g["settings"]["sets"]) == len(t["sets"])
    assert len({s["title"] for s in t["sets"]}) == len(t["sets"]), "unique data set titles (the legend keys its entries by them)"
    for c in t["cols"]:
        assert all(v is None or (isinstance(v, float) and math.isfinite(v)) for v in c)
    s = g["settings"]
    for a in (s["x"], s["y"], s["y2"]):
        assert a["scale"] in ("lin", "log")
        if not a["auto"]:
            assert a["max"] > a["min"] and (a["scale"] == "lin" or a["min"] > 0)
    assert all(n["kind"] in ("text", "line", "vline", "box", "arrow") for n in s["notes"]) and len(s["notes"]) <= 500
    assert s["legend"]["loc"] in ("best", "outside")
    json.dumps(d, allow_nan=False)


def _points(t, k):
    """(x, y) of data set k as Datum Plot's summarize reads them: rows with an X and a value."""
    return [(t["cols"][0][r], t["cols"][k + 1][r]) for r in range(t["rows"]) if t["cols"][0][r] is not None and t["cols"][k + 1][r] is not None]


@pytest.mark.parametrize("name", list(CHARTS))
def test_example_charts_have_datum_plot_structure(res, name):
    ch = CHARTS[name](res)
    d = document(ch, today="2026-12-17")
    _check_structure(d)
    t, s = d["tables"][0], d["graphs"][0]["settings"]
    # every finite point of every trace is in the table, in order, for its own data set
    for k, tr in enumerate(ch["spec"]["data"]):
        want = [(float(x), float(y)) for x, y in zip(tr["x"], tr["y"]) if x is not None and y is not None and math.isfinite(x) and math.isfinite(y)]
        assert _points(t, k) == want, t["sets"][k]["title"]
    # the source in the notes
    assert d["info"]["experiment"] == f"CentriForge {__version__}, Export gas example, {ch['page']}"
    assert d["info"]["notes"].startswith(f"Source: CentriForge {__version__}, Export gas example, {ch['page']}.") and t["notes"] == d["info"]["notes"]
    assert s["title"] == ch["title"] and d["info"]["title"] == ch["title"]


def test_performance_map(res):
    ch = perf_map(res)
    d = document(ch, today="2026-12-17")
    t, s = d["tables"][0], d["graphs"][0]["settings"]
    names = [x["title"] for x in t["sets"]]
    n = len(res["performance_map"]["lines"])
    assert names[n:] == ["Surge line", "Min. surge margin 10 %", "Stonewall", "Operating cases", f"Picked case {res['operating_points'][0]['case']}", "Shaded region"]
    assert (t["kind"], t["xTitle"], t["xUnits"], t["yTitle"], t["yUnits"]) == ("xy", "Actual inlet flow Q₁", "m³/h", "Polytropic head Hp", "kJ/kg")
    st = dict(zip(names, s["sets"]))
    assert st["Surge line"] == {**st["Surge line"], "color": "#C0392B", "line": True, "symbol": "none", "width": 2.0}
    assert st["Operating cases"]["symbol"] == "diamond" and st["Operating cases"]["line"] is False and st["Operating cases"]["color"] == "#E69F00"
    pick = st[names[n + 4]]
    assert (pick["color"], pick["filled"], pick["symbol"]) == ("#0072B2", False, "circle"), "an open ring keeps its border colour"
    cm = dict(zip(names, t["sets"]))
    assert cm["Min. surge margin 10 %"]["comment"] == "dashed line in CentriForge" and cm["Stonewall"]["comment"] == "dotted line in CentriForge"
    # the control (margin) line lies 10 % in flow right of surge, at the same head: carried as plotted
    surge, marg = _points(t, n), _points(t, n + 1)
    assert all(abs(m[0] - 1.1 * q[0]) < 1e-9 * q[0] and m[1] == q[1] for q, m in zip(surge, marg))
    # operating points: case names as row titles and as labels beside the points
    cases = [o["case"] for o in res["operating_points"] if o.get("q_am3_h") and o.get("head_kj_kg") is not None]
    rows = [r for r in range(t["rows"]) if t["cols"][n + 4][r] is not None]
    assert [t["rowTitles"][r] for r in rows] == cases
    assert [x["text"] for x in s["notes"] if x["kind"] == "text"] == cases
    # the axes are fixed at what the chart shows (prism's limits), linear
    assert s["x"]["scale"] == s["y"]["scale"] == "lin" and not s["x"]["auto"] and s["x"]["min"] < min(x for x, _ in surge)
    assert "Not carried over" in d["info"]["notes"] and "drawn solid" in d["info"]["notes"]


def test_log_axes_and_reference_lines(res):
    d = document(critical_map(res), today="2026-12-17")
    s = d["graphs"][0]["settings"]
    assert s["x"]["scale"] == s["y"]["scale"] == "log" and s["x"]["min"] > 0 and s["y"]["min"] > 0
    sp = res["casings"][0]["lateral"]["speeds"]
    hl = [n for n in s["notes"] if n["kind"] == "line"]
    assert [n["y"] for n in hl] == [n["y2"] for n in hl] == [sp["mcs_rpm"], sp["min_rpm"]], "horizontal lines at MCS and minimum speed"
    assert all(n["x"] == s["x"]["min"] and n["x2"] == s["x"]["max"] for n in hl), "across the whole plot"
    t = d["tables"][0]
    assert (t["xTitle"], t["xUnits"], t["yTitle"], t["yUnits"]) == ("Bearing stiffness K", "N/m", "Speed N", "rpm")


def test_campbell_lines_and_labels(res):
    d = document(lateral_campbell(res), today="2026-12-17")
    s, t = d["graphs"][0]["settings"], d["tables"][0]
    sp = res["casings"][0]["lateral"]["speeds"]
    assert [n["x"] for n in s["notes"] if n["kind"] == "vline"] == [sp["min_rpm"], sp["mcs_rpm"], sp["trip_rpm"]]
    assert [n["text"].strip() for n in s["notes"] if n["kind"] == "text"] == ["min", "MCS", "trip"]
    assert s["y"]["min"] == 0 and s["y"]["max"] == pytest.approx(2 * max(res["casings"][0]["lateral"]["campbell"]["speeds_rpm"]))
    assert "35 % opacity" not in t["sets"][2]["comment"] and "25 % opacity" in t["sets"][2]["comment"]
    # 1X line: frequency in cpm equals speed in rpm
    one_x = _points(t, 3)
    assert one_x and all(x == y for x, y in one_x)


def test_torsional_campbell_excitations(res):
    d = document(torsional_campbell(res), today="2026-12-17")
    t, s = d["tables"][0], d["graphs"][0]["settings"]
    cb = res["torsional"]["campbell"]
    nm = len(res["torsional"]["tnf"])
    assert [x["title"] for x in t["sets"]][nm:] == [e["name"] for e in cb["excitations"]]
    assert s["legend"]["entries"] == [{"key": f"Natural frequencies ({i + 1})", "text": "", "show": False, "group": 0} for i in range(1, nm)]
    boxes = [n for n in s["notes"] if n["kind"] == "box"]
    assert [(b["y"], b["y2"]) for b in boxes] == [tuple(e["band_cpm"]) for e in cb["excitations"] if e.get("band_cpm")]
    # operating range solid (line notes across the plot), margins dashed (vertical-line notes, which Datum Plot draws dashed)
    assert [n["x"] for n in s["notes"] if n["kind"] == "vline"] == cb["margin_pct"]
    assert [n["x"] for n in s["notes"] if n["kind"] == "line" and n["x"] == n["x2"] and (n["y"], n["y2"]) == (s["y"]["min"], s["y"]["max"])] == cb["operating_pct"]
    assert (s["x"]["min"], s["x"]["max"]) == (0, 120)


def test_shared_x_and_right_axis():
    ch = {"spec": {"data": [{"x": [1, 2, 3], "y": [2, 4, 3], "name": "a", "mode": "lines+markers"},
                            {"x": [1, 2, 3], "y": [10, 20, 15], "name": "b", "mode": "lines", "yaxis": "y2", "line": {"dash": "dash"}}],
                   "layout": {"xaxis": {"title": "Speed (rpm)", "type": "log"}, "yaxis": {"title": "Log decrement δ [–]"}, "yaxis2": {"title": "Frequency [cpm]"}}},
          "opts": {"series": {"0": {"name": "renamed", "color": "#ff0000"}}}, "title": "T", "project": "P", "page": "Pg"}
    d = document(ch, today="2026-12-17")
    _check_structure(d)
    t, s = d["tables"][0], d["graphs"][0]["settings"]
    assert t["rows"] == 3 and t["cols"] == [[1.0, 2.0, 3.0], [2.0, 4.0, 3.0], [10.0, 20.0, 15.0]], "one shared X column"
    assert (t["xTitle"], t["xUnits"], t["yTitle"], t["yUnits"]) == ("Speed", "rpm", "Log decrement δ", "")
    assert [x["title"] for x in t["sets"]] == ["renamed", "b"] and s["sets"][0]["color"] == "#ff0000", "the user's own edits win"
    assert s["sets"][1]["right"] and s["y2"]["title"] == "Frequency (cpm)" and t["sets"][1]["units"] == "cpm" and s["x"]["scale"] == "log"


def test_bars_become_a_grouped_table():
    d = document(bars(), today="2026-12-17")
    _check_structure(d)
    t, s = d["tables"][0], d["graphs"][0]["settings"]
    assert t["kind"] == "grouped" and t["rowTitles"] == ["Stage 1", "Stage 2", "Stage 3"] and s["column"] == "bars"
    assert t["cols"][1:] == [[0.8, 0.6, 0.5], [0.4, 0.3, None]] and (t["yTitle"], t["yUnits"]) == ("Leakage share", "% of ṁ")


def test_split_title():
    assert split_title("Actual inlet flow Q₁ [m³/h]") == ("Actual inlet flow Q₁", "m³/h")
    assert split_title("Speed N (rpm)") == ("Speed N", "rpm")
    assert split_title("Normalised deflection [–]") == ("Normalised deflection", "")
    assert split_title("Region (A or B)") == ("Region (A or B)", "")


def test_api_writes_and_reports(res, tmp_path, monkeypatch):
    monkeypatch.setenv("CENTRIFORGE_NO_LAUNCH", "1")
    c = TestClient(app)
    r = c.post("/api/datum/plot", json={"chart": json.loads(json.dumps(bode(res)))})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["app"] == "Datum Plot" and j["opened"] is False and j["path"].endswith(".dplot")
    with open(j["path"], encoding="utf-8") as f:
        d = json.load(f)
    _check_structure(d)
    assert d["name"] == "Export gas example - Unbalance response · amplitude"
    assert c.post("/api/datum/plot", json={"chart": {"spec": {"data": "x"}}}).status_code == 422
