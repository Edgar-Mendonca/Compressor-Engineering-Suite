"""The AI Link's tools for the calculations that have a page of their own (0.7.8, round 2): the datasheet import, the
performance datasheet, the 3D impeller FEA, the shop tests, the mechanical running test, the PTC 10 test, the start-up and
trip transients and the optimiser's studies. Each runs the same engine code as its page (compsuite/api/app.py and
api/casebook.py), on the project of the call; the project changes only where the tool says so, through the window's Undo.

Results are short: the headline numbers, the acceptance criteria and checks, and a list of the result's parts; ``part`` reads
one part in full (paged), ``part: 'steps'`` its calculation record. Units are in the key names (_mpa, _um, _rpm, _kw, _c …)
and are listed as unit strings.
"""

from __future__ import annotations

import base64
import copy
import math
import os
from pathlib import Path
from typing import Any, Optional

from compsuite.ai import tools as T
from compsuite.ai.assist import (Doc, ToolError, _bundle, _case_ref, _need_project, _num, _page, browse, compact, runall_results, split_path,
                                 steps_view, unit_of, validate)


# ---------------------------------------------------------------- helpers
def _http(f, *args, **kw):
    """An engine endpoint function; its HTTP errors become a message for the assistant."""
    from fastapi import HTTPException
    try:
        return f(*args, **kw)
    except HTTPException as e:
        raise ToolError(str(e.detail)) from None


def _json(v: Any) -> Any:
    from compsuite.core.trace import jsonable
    return jsonable(v)


def _units(d: Any) -> dict:
    if not isinstance(d, dict):
        return {}
    return {k: u for k, x in d.items() if not isinstance(x, (dict, list)) for u in [unit_of(k, d)] if u}


def _rows(items: list, keep: Optional[tuple] = None) -> list:
    return [{k: _num(v) for k, v in it.items() if (keep is None or k in keep) and not isinstance(v, (dict, list))} if isinstance(it, dict) else _num(it)
            for it in items or []]


def _parts(out: dict) -> list:
    """The parts a result can be read by (``part``)."""
    ps = []
    for k, v in out.items():
        if str(k).startswith("_") or v is None:
            continue
        if k == "trace":
            ps.append({"part": "steps", "what": f"the calculation record ({len(v.get('steps') or [])} steps)"})
        elif isinstance(v, (dict, list)):
            ps.append({"part": k, "size": len(v)})
    return ps


def _view(out: dict, a: dict, head: dict, trace: Optional[dict] = None) -> dict:
    """The headline of an analysis, or one part of it in full (paged)."""
    part = str(a.get("part") or "").strip()
    if not part:
        return {**head, "parts": _parts(out), "next": "part: one of 'parts' for the details"}
    if part == "steps":
        tr = trace if trace is not None else out.get("trace")
        if not isinstance(tr, dict) or not tr.get("steps"):
            raise ToolError("This result has no calculation record")
        return steps_view(tr, a)
    return browse(out, split_path(part), a)


def _model(p: dict):
    return validate(p)


def _casing(a: dict) -> int:
    return max(0, int(a.get("casing") or 1) - 1)


# ---------------------------------------------------------------- datasheet import
IMPORT_TYPES = (".pdf", ".xlsx", ".xlsm")


def read_datasheet(path: str, client: Optional[str]) -> dict:
    """The extractor's output on a file the user names (the same as the Datasheet import page's)."""
    from compsuite.api.casebook import ImportReq, import_datasheet as imp
    f = Path(os.path.expanduser(str(path or "")))
    if not str(path or "").strip():
        raise ToolError("path is needed: the PDF or Excel datasheet the user names")
    if not f.is_absolute():
        raise ToolError("Give the full path of the datasheet")
    if f.suffix.lower() not in IMPORT_TYPES:
        raise ToolError("Only PDF and Excel datasheets (.pdf, .xlsx, .xlsm) are read")
    if not f.is_file():
        raise ToolError(f"No file {f}")
    if f.stat().st_size > 60e6:
        raise ToolError("File over 60 MB")
    data = f.read_bytes()
    return _http(imp, ImportReq(filename=f.name, data_b64=base64.b64encode(data).decode(), client=(client or "").strip() or None))


def _finding(x: dict) -> dict:
    keep = ("bundle", "case", "section", "field", "label", "value", "unit", "page", "source")
    return {k: _num(x.get(k)) for k in keep if x.get(k) not in (None, "")}


def import_datasheet(doc: Doc, a: dict) -> dict:
    r = read_datasheet(a.get("path"), a.get("client"))
    book = r["book"]
    bundles = [{"bundle": i + 1, "name": b.get("name"), "sections": b.get("section_names"),
                "cases": [c.get("name") for c in b.get("cases") or []], "construction_items": sum(1 for k, v in (b.get("construction") or {}).items() if v not in (None, "", [], {}) and k != "source")}
               for i, b in enumerate(book.get("bundles") or [])]
    show = str(a.get("show") or "findings")
    lists = {"findings": [_finding(x) for x in r.get("findings") or []],
             "missing": r.get("missing") or [],
             "unused": [{k: x.get(k) for k in ("label", "key", "page", "values") if x.get(k) not in (None, "")} for x in r.get("unused") or []],
             "checks": r.get("checks") or []}
    if show not in lists:
        raise ToolError("show is findings, missing, unused or checks")
    part, page = _page(lists[show], a, 50)
    stat: dict = {}
    for c in r.get("checks") or []:
        stat[str(c.get("status"))] = stat.get(str(c.get("status")), 0) + 1
    res = {"file": (book.get("source") or {}).get("file"), "kind": r.get("kind"), "client": (book.get("source") or {}).get("client") or None,
           "pages_used": [p.get("index") for p in r.get("pages") or [] if p.get("used")], "bundles": bundles,
           "counts": {"findings": len(lists["findings"]), "missing": len(lists["missing"]), "unused": len(lists["unused"]), "checks": stat},
           "barometer_bara": book.get("barometer_bara"), "show": show, show: part, **page}
    p = doc.project
    if a.get("use_cases"):
        if not book.get("bundles"):
            raise ToolError("No cases were read from this file: nothing to hand to the case book")
        _need_project(doc)
        new = copy.deepcopy(p)
        new["case_book"] = book
        validate(new)
        prev = len(((p or {}).get("case_book") or {}).get("bundles") or [])
        res["used"] = f"the {len(bundles)} bundle(s) are now the case book" + (f" (replacing {prev})" if prev else "")
        res["next"] = "list_cases, then run with scope all_cases, or set_scope to analyse one section"
        return {"result": res, "project": new, "what": f"used the cases of {res['file']}", "ui": {"view": "cases"}}
    res["next"] = ("The project is unchanged. The review is on the Datasheet import view: ask the user to check the values against the "
                   "pages, then import_datasheet again with use_cases when they agree.") if doc.mode == "window" else \
        "The project is unchanged. Show the user the values read; import_datasheet again with use_cases when they agree."
    return {"result": res, "ui": {"import": r}, "what": f"read {res['file']}"}


# ---------------------------------------------------------------- performance datasheet
def _runall(doc: Doc) -> dict:
    return doc.runall or runall_results(_need_project(doc))


def _sheet_case(p: dict, a: dict) -> tuple[int, int, dict, Optional[str]]:
    bi, b = _bundle(p, a.get("bundle"))
    si = int(a.get("section") or 1) - 1
    if not 0 <= si < len(b.get("section_names") or []):
        raise ToolError(f"No section {si + 1} in bundle {bi + 1} ({len(b.get('section_names') or [])} sections)")
    case = a.get("case")
    name = None
    if case not in (None, ""):
        name = b["cases"][_case_ref(b.get("cases") or [], case)]["name"]
    return bi, si, b, name


def get_performance_datasheet(doc: Doc, a: dict) -> dict:
    from compsuite.casebook.datasheet import build
    p = _need_project(doc)
    bi, si, b, case = _sheet_case(p, a)
    ra = _runall(doc)
    try:
        ds = build(_model(p), ra, bi, si, case)
    except ValueError as e:
        raise ToolError(str(e)) from None
    vendors = ds["vendors"]
    lines = [{"key": ln["key"], "group": ln["group"], "label": ln["label"], "unit": ln["unit"], "specified": _num(ln["specified"]),
              "centriforge": _num(ln["ours"]), "vendors": {v: ln["vendors"][j] for j, v in enumerate(vendors) if j < len(ln["vendors"]) and ln["vendors"][j] not in (None, "")},
              **({"custom": True} if ln["custom"] else {})} for ln in ds["lines"]]
    g = str(a.get("group") or "").strip().lower()
    if g:
        lines = [ln for ln in lines if ln["group"].lower() == g]
    part, page = _page(lines, a, 60)
    dsp = p.get("datasheet") or {}
    return {"bundle": ds["bundle"], "section": ds["section"], "case": ds["case"], "cases": ds["cases"], "vendors": vendors,
            "units_shown": ds["units"], "machine_sized_on": ds.get("machine_from"), "lines": part, **page,
            "checks": ds["checks"], "hidden_lines": dsp.get("hidden") or [], "notes": dsp.get("notes") or "",
            "note": "Values in SI (each line's unit); vendor values are as typed (text). The first vendor column falls back to the "
                    "vendor values of the case book."}


def _vendor_text(v: Any) -> Optional[str]:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, bool):
        raise ToolError("A vendor value is a number or a text")
    if isinstance(v, (int, float)):
        if not math.isfinite(float(v)):
            raise ToolError("A vendor value must be finite")
        return format(float(v), ".9g")
    return str(v).strip()


def _slug(t: str) -> str:
    import re
    return re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_") or "line"


def set_performance_datasheet(doc: Doc, a: dict) -> dict:
    from compsuite.casebook.datasheet import LINES, key
    p = _need_project(doc)
    new = copy.deepcopy(p)
    ds = new.setdefault("datasheet", {})
    for k, v in (("units", "SI"), ("vendors", []), ("custom", []), ("hidden", []), ("values", {}), ("notes", "")):
        ds.setdefault(k, copy.deepcopy(v))
    std = {ln[0] for ln in LINES}
    done: list = []
    if a.get("vendors") is not None:
        vs = [str(v).strip() for v in a["vendors"]]
        if len(vs) > 4 or any(not v for v in vs):
            raise ToolError("vendors: up to 4 names, none empty")
        n = len(vs)
        ds["vendors"] = vs
        ds["values"] = {k: (arr + [None] * n)[:n] for k, arr in ds["values"].items()}
        done.append(f"vendor columns: {', '.join(vs) or 'none'}")
    for ln in a.get("add_lines") or []:
        label = str((ln or {}).get("label") or "").strip()
        if not label:
            raise ToolError("Each added line needs a label")
        taken = std | {c.get("key") or c.get("label") for c in ds["custom"]}
        k, n = _slug(label), 2
        while k in taken:
            k, n = f"{_slug(label)}_{n}", n + 1
        ds["custom"].append({"key": k, "label": label, "unit": str(ln.get("unit") or "").strip(), "group": str(ln.get("group") or "").strip() or "Additional"})
        done.append(f"added line {label} ({k})")
    for k in a.get("remove_lines") or []:
        if not any((c.get("key") or c.get("label")) == k for c in ds["custom"]):
            raise ToolError(f"No custom line '{k}'" + (" (standard lines are hidden, not removed: hide_lines)" if k in std else ""))
        ds["custom"] = [c for c in ds["custom"] if (c.get("key") or c.get("label")) != k]
        ds["values"] = {vk: v for vk, v in ds["values"].items() if not vk.endswith(f"|{k}")}
        done.append(f"removed line {k}")
    for k in a.get("hide_lines") or []:
        if k not in std:
            raise ToolError(f"No standard line '{k}'. Lines: {', '.join(sorted(std))}")
        if k not in ds["hidden"]:
            ds["hidden"].append(k)
        done.append(f"hid {k}")
    for k in a.get("show_lines") or []:
        ds["hidden"] = [x for x in ds["hidden"] if x != k]
        done.append(f"showed {k}")
    if a.get("units"):
        if a["units"] not in ("SI", "US"):
            raise ToolError("units is SI or US")
        ds["units"] = a["units"]
        done.append(f"shown in {a['units']} units")
    if a.get("notes") is not None:
        ds["notes"] = str(a["notes"])
        done.append("notes")
    vals = a.get("values") or []
    if vals:
        bi, si, b, case = _sheet_case(new, a)
        if case is None:
            raise ToolError("case is needed for vendor values (the case of the datasheet: name or number from 1)")
        lines = std | {c.get("key") or c.get("label") for c in ds["custom"]}
        vendors = ds["vendors"] or []
        for v in vals:
            ln = str(v.get("line") or "")
            if ln not in lines:
                raise ToolError(f"No line '{ln}'. Lines: {', '.join(sorted(lines))}")
            ref = v.get("vendor")
            if not vendors:
                raise ToolError("Name the vendor columns first (vendors)")
            j = _case_ref([{"name": n} for n in vendors], ref, "vendor")
            kk = key(b["name"], b["section_names"][si], case, ln)
            arr = list(ds["values"].get(kk) or [])
            arr += [None] * (len(vendors) - len(arr))
            arr[j] = _vendor_text(v.get("value"))
            ds["values"][kk] = arr
        done.append(f"{len(vals)} vendor value(s) of {b['name']} › {b['section_names'][si]} › {case}")
    if not done:
        raise ToolError("Nothing to change: give vendors, values, add_lines, remove_lines, hide_lines, show_lines, units or notes")
    validate(new)
    what = str(a.get("what") or "").strip() or "changed the performance datasheet"
    return {"result": {"changed": done, "vendors": ds["vendors"], "next": "get_performance_datasheet to see the sheet and its checks"},
            "project": new, "what": what}


# ---------------------------------------------------------------- 3D impeller FEA
MESH = {"coarse": 1, "medium": 2, "fine": 3}


def fea_opts(a: dict) -> dict:
    """The options as the Impeller FEA page sends them (so the engine's cache is shared with the page)."""
    o: dict = {"level": MESH.get(str(a.get("mesh") or "medium"), 2), "interference_um_per_mm": float(a.get("shrink_fit_um_per_mm") or 0),
               "diffuser_vanes": int(a.get("diffuser_vanes") or 0), "starts_per_year": int(a.get("starts_per_year") if a.get("starts_per_year") is not None else 300)}
    if a.get("mesh") not in (None, "") and a["mesh"] not in MESH:
        raise ToolError("mesh is coarse, medium or fine")
    if a.get("min_radial_interference_mm"):
        o["min_radial_interference_mm"] = float(a["min_radial_interference_mm"])
    if not 0 <= o["interference_um_per_mm"] <= 10 or not 0 <= o["diffuser_vanes"] <= 60 or not 0 <= o["starts_per_year"] <= 100000:
        raise ToolError("Out of range: shrink_fit_um_per_mm 0-10, diffuser_vanes 0-60, starts_per_year 0-100000")
    return o


def _impellers(p: dict, casing: int) -> int:
    from compsuite.api.app import _run_cached
    res = _http(_run_cached, _model(p), "full")
    try:
        return len(res["casings"][casing]["impellers"]["impellers"])
    except (IndexError, KeyError):
        raise ToolError(f"No casing {casing + 1}") from None


def impeller_fea(doc: Doc, a: dict) -> dict:
    from compsuite.api import app as A
    p = _need_project(doc)
    m, cas, o = _model(p), _casing(a), fea_opts(a)
    n = _impellers(p, cas)
    which = str(a.get("impeller") or "1").strip().lower()
    if which == "all":
        out = _json(_http(A.fea3d_batch, A.FEABatchRequest(project=m, casing=cas, opts=o)))
        rows = out["rows"]
        head = {"casing": cas + 1, "impellers": n, "qualified": out["qualified"], "mesh": a.get("mesh") or "medium",
                "rows": _rows(rows, ("impeller", "max_vm_mcs_mpa", "max_hoop_mcs_mpa", "max_vm_overspeed_scaled_mpa", "max_vm_overspeed_ep_mpa", "yield_mpa",
                                     "max_bore_ur_mm", "min_radial_interference_mm", "contact_length_pct", "fe_mass_kg", "qualified")),
                "fails": {f"impeller {r['impeller']}": r["fails"] for r in rows if r.get("fails")},
                "units": _units(rows[0]) if rows else {}, "next": "impeller_fea with one impeller for its acceptance, modes and SAFE diagram"}
        return head
    try:
        i = int(which) - 1
    except ValueError:
        raise ToolError("impeller is a number from 1, or 'all'") from None
    if not 0 <= i < n:
        raise ToolError(f"No impeller {i + 1}: casing {cas + 1} has {n}")
    r = _json(_http(A.fea3d, A.FEARequest(project=m, casing=cas, impeller=i, opts=o)))
    s = r["summary"]
    keys = ("peak_vm_mcs_mpa", "peak_zone", "peak_hoop_mcs_mpa", "peak_vm_overspeed_scaled_mpa", "peak_vm_overspeed_ep_mpa", "yield_utilisation_mcs",
            "min_safety_factor_mcs", "burst_speed_rpm", "burst_margin", "lift_off_rpm", "lift_off_ratio", "fit_interference_um", "contact_length_pct",
            "goodman_sf_min", "goodman_zone", "lcf_cycles", "lcf_required", "lcf_ratio", "permanent_bore_growth_um", "permanent_tip_growth_um",
            "max_bore_ur_mm", "min_radial_interference_mm", "fe_mass_kg", "convergence_error_pct", "elements", "nodes", "dof")
    head = {"casing": cas + 1, "impeller": r["impeller"], "impellers": n, "mesh": a.get("mesh") or "medium", "qualified": s.get("qualified"),
            "summary": {k: _num(s.get(k)) for k in keys if k in s}, "units": _units({k: s.get(k) for k in keys if k in s}),
            "acceptance": _rows(r.get("acceptance")), "checks": _rows(r.get("checks")), "material": r.get("material"), "speeds": _rows([r.get("speeds")])[0],
            "safe_hits_in_range": sum(1 for h in (r.get("safe") or {}).get("hits") or [] if h.get("in_range")),
            "validation": compact(r.get("validation"), 1, 6, 3)}
    mesh = _datum_mesh(a, A.FEARequest(project=m, casing=cas, impeller=i, opts=o))
    if mesh is not None:
        head.update(mesh["head"])
        if mesh.get("page"):
            r = {**r, "datum_mesh": mesh["page"]}
    return _view(r, a, head)


def _datum_mesh(a: dict, req) -> Optional[dict]:
    """0.7.9: the solver choice of impeller_fea. 'centriforge' is ours alone; 'datum_mesh' or 'both' also solve the impeller
    in Datum Mesh (full wheel of 10-node tetrahedra, about a minute) and judge the acceptance by that choice. Default: both
    when Datum Mesh is installed, else ours."""
    from compsuite.api import datum_mesh as AM
    from compsuite.datum import mesh as DM
    from compsuite.structural import mesh_link as L
    solver = str(a.get("solver") or "").strip().lower()
    if solver and solver not in ("centriforge", "datum_mesh", "both"):
        raise ToolError("solver is centriforge, datum_mesh or both")
    st = DM.status()
    if not solver:
        solver = "both" if st["available"] else "centriforge"
    if str(a.get("part") or "") not in ("", "datum_mesh", "acceptance") and st["available"] and solver != "centriforge":
        page = AM.solve(req) if AM.cached(req) else None      # reading another part: no new Datum Mesh solve
        return {"head": {"solver": solver}, "page": page} if page else {"head": {"solver": solver}}
    if solver == "centriforge":
        return {"head": {"solver": "centriforge", "datum_mesh": {"installed": st["available"], "version": st.get("version"),
                                                                  "how": "solver 'both' also solves this impeller in Datum Mesh" if st["available"]
                                                                  else f"Datum Mesh is not installed (download: {DM.DOWNLOAD})"}}}
    page = AM.solve(req)
    if not page.get("available"):
        return {"head": {"solver": "centriforge", "datum_mesh": {"installed": False, "message": page.get("message"), "download": page.get("download")}}}
    acc = L.with_solver(page["acceptance"], solver)
    rows = [{"case": x["case"], "quantity": x["quantity"], "unit": x["unit"], "centriforge": _num(x["centriforge"]), "datum_mesh": _num(x["datum_mesh"]),
             "diff_pct": _num(x["diff_pct"]), "tolerance_pct": x["tolerance_pct"], "agree": x["agree"]} for x in page["rows"]]
    d = page.get("disc") or {}
    head = {"solver": solver, "qualified": all(x["status"] == "pass" for x in acc),
            "acceptance": [{k: _num(x.get(k)) for k in ("criterion", "centriforge", "datum_mesh", "limit", "unit", "status_centriforge",
                                                         "status_datum_mesh", "status", "judged_by")} for x in acc],
            "datum_mesh": {"installed": True, "version": page["solver"].get("version"), "agree": page["agree"],
                           "agreeing": f"{page['n_agree']} of {page['n_rows']}", "comparison": rows,
                           "model": {k: _num(v) for k, v in page["model"].items()}, "seconds": _num(page.get("seconds")),
                           "disc_hand_check_error_pct": {k: {q: _num(v) for q, v in e.items()} for k, e in (d.get("error_pct") or {}).items()},
                           "not_in_its_model": "temperature, plasticity, modes and fatigue (CentriForge only)",
                           "more": "part 'datum_mesh' for the full result (cases, fit, load checks, assumptions)"}}
    return {"head": head, "page": page}


# ---------------------------------------------------------------- lube oil system (0.7.10)
def lube_oil_system(doc: Doc, a: dict) -> dict:
    from compsuite.ai.assist import _need_results, _results_note
    lu = (_need_results(doc) or {}).get("lube")
    if not lu:
        raise ToolError("The last run has no lube oil system result: run the project first (run).")
    out = _json(lu)
    pu, co, fi, rs, cd = (out.get(k) or {} for k in ("pumps", "coolers", "filters", "reservoir", "coastdown"))
    head = {**_results_note(doc),
            "console": [{"item": c["item"], "value": _num(c["value"]), "unit": c["unit"]} for c in out.get("console") or []],
            "consumers": _rows(out.get("consumers"), ("consumer", "kind", "loss_kw", "flow_l_min", "oil_out_c", "source")),
            "totals": {k: _num(out.get(k)) for k in ("normal_flow_l_min", "total_loss_kw", "cooler_duty_kw", "return_temperature_c", "pump_rated_flow_l_min")},
            "pumps": {k: _num(v) for k, v in pu.items()},
            "coolers": {k: _num(v) for k, v in co.items()},
            "filters": {k: _num(v) for k, v in fi.items()},
            "reservoir": {k: _num(v) for k, v in rs.items()},
            "coastdown": {k: _num(v) for k, v in cd.items() if not isinstance(v, (list, dict))},
            "instruments": _rows(out.get("instruments"), ("instrument", "service", "normal", "setpoint", "unit", "action")),
            "checks": _rows(out.get("checks"), ("check", "criterion", "value", "status", "reference")),
            "clauses": out.get("clauses"),
            "units": {"flow": "L/min", "loss, power, duty": "kW", "temperature": "°C", "pressure": "barg (dp: bar)", "volume": "L",
                      "time": "s (coast-down), min (rundown)"}}
    return _view(out, a, head)


# ---------------------------------------------------------------- shop tests
def shop_tests(doc: Doc, a: dict) -> dict:
    from compsuite.api import app as A
    p = _need_project(doc)
    m, cas = _model(p), _casing(a)
    _impellers(p, cas)
    kw: dict = {"project": m, "casing": cas}
    if a.get("residual"):
        r = dict(a["residual"])
        if len(r.get("angles_deg") or []) < 4 or len(r.get("angles_deg") or []) != len(r.get("amplitudes") or []):
            raise ToolError("residual: at least 4 angles with one amplitude each")
        if not r.get("trial_g_mm") or not r.get("allowable_g_mm"):
            base = _json(_http(A.shoptest, A.ShopTestRequest(project=m, casing=cas)))
            allow = base["rotor_balance"][0]["governing_g_mm"]
            r.setdefault("allowable_g_mm", allow)
            r["trial_g_mm"] = r.get("trial_g_mm") or round(allow * 1.5)
        kw["residual"] = r
    for k in ("influence", "running_readings", "overspeed_measured", "overspeed_allowable_um"):
        if a.get(k):
            kw[k] = a[k]
    try:
        out = _json(_http(A.shoptest, A.ShopTestRequest(**kw)))
    except (KeyError, ValueError, TypeError, IndexError) as e:
        raise ToolError(f"The readings could not be evaluated ({type(e).__name__}: {e}); check their fields") from None
    th = out.get("thrust") or {}
    head = {"casing": cas + 1, "speeds": _rows([out["speeds"]])[0], "rotor_class": out["rotor_class"],
            "component_balance": _rows(out["component_balance"], ("component", "mass_kg", "governing_g_mm", "eccentricity_um")),
            "rotor_balance": _rows(out["rotor_balance"], ("plane", "static_load_kg", "governing_g_mm", "eccentricity_um")),
            "thrust": {k: _num(th.get(k)) for k in ("residual_kn", "swing_kn", "bearing_load_kn", "bearing_rating_kn", "load_ratio", "balance_piston_kn", "centre_drum_kn")},
            "thrust_checks": _rows(th.get("checks")), "running_test": {"limit_um": _num(out["running_test"]["limit_um"]), "status": out["running_test"]["status"],
                                                                      "readings_evaluated": len(out["running_test"].get("evaluation") or [])},
            "overspeed": {"status": out["overspeed"]["status"], "rows": _rows(out["overspeed"]["rows"]), "allowable_um": out["overspeed"]["allowable_um"],
                          "predicted_um": {k: _num(v) for k, v in (out["overspeed"].get("predicted_um") or {}).items()}},
            "units": {"governing_g_mm": "g·mm", "mass_kg": "kg", "eccentricity_um": "µm", "thrust": "kN", "speeds": "rpm"}}
    if out.get("residual_check"):
        head["residual_check"] = {k: _num(v) for k, v in out["residual_check"].items() if not isinstance(v, (list, dict))}
    if out.get("influence"):
        head["influence"] = compact(out["influence"], 1)
    return _view(out, a, head)


# ---------------------------------------------------------------- mechanical running test
def mrt_req(p: dict, a: dict):
    from compsuite.api import app as A
    return A.MRTRequest(project=_model(p), casing=_casing(a), log=a.get("log") or [], coastdown=a.get("coastdown") or [], urt=a.get("urt") or None,
                        leak=a.get("leak") or None, options={"urt_multiple": 4, "runout_um": 4, **(a.get("options") or {})})


def running_test(doc: Doc, a: dict) -> dict:
    from compsuite.api import app as A
    p = _need_project(doc)
    try:
        out = _json(_http(A.mrt, mrt_req(p, a)))
    except (KeyError, ValueError, TypeError, IndexError) as e:
        raise ToolError(f"The readings could not be evaluated ({type(e).__name__}: {e}); check their fields") from None
    pred = out["prediction"]
    head = {"casing": _casing(a) + 1, "status": out["status"], "speeds": _rows([out["speeds"]])[0], "vibration_limit_um": _num(out["limit_um"]),
            "runout_limit_um": _num(out["runout_limit_um"]), "bearing_temp_limit_c": _num(out["bearing_temp_limit_c"]),
            "critical_speeds": _rows(pred.get("critical_speeds")), "plan_duration_min": _num(out["plan"]["duration_min"]),
            "plan": _rows(out["plan"]["segments"], ("label", "n0_rpm", "n1_rpm", "t0_min", "t1_min", "oil_t", "oil_p"))[:12],
            "acceptance": _rows(out["acceptance"], ("check", "criterion", "limit", "predicted", "measured", "unit", "status", "reference")),
            "urt": {k: _num(out["urt"].get(k)) for k in ("trial_mass_g", "trial_g_mm", "predicted_critical_rpm", "test_speed_rpm", "status")},
            "leak": {k: _num(out["leak"].get(k)) for k in ("gas", "test_pressure_barg", "hold_min", "status")},
            "log": {"rows": len((out.get("log") or {}).get("rows") or []), **{k: _num(v) for k, v in (out.get("log") or {}).items() if not isinstance(v, (list, dict))}} if out.get("log") else None,
            "units": {"speeds": "rpm", "plan": "rpm, min", "acceptance": "see each row's unit"}}
    return _view(out, a, head)


# ---------------------------------------------------------------- PTC 10
def ptc_req(p: dict, a: dict):
    from compsuite.api import app as A
    o = {"test_type": 2, "method": "sandberg_colby", "speed_adjust_pct": 0, "test_suction_temperature_c": 35, "max_test_temperature_c": 200,
         "critical_margin_pct": 10, "reynolds_correction": True, "balance_leak_pct": 0, "selection": {}, **(a.get("options") or {})}
    if int(o.get("test_type") or 2) not in (1, 2):
        raise ToolError("test_type is 1 or 2")
    return A.PTCRequest(project=_model(p), options=o, logs=a.get("logs") or {})


def ptc10_test(doc: Doc, a: dict) -> dict:
    from compsuite.api import app as A
    p = _need_project(doc)
    try:
        out = _json(_http(A.ptc10, ptc_req(p, a)))
    except (KeyError, ValueError, TypeError, IndexError) as e:
        raise ToolError(f"The test could not be evaluated ({type(e).__name__}: {e}); check the options and readings") from None
    secs = out.get("sections") or []
    si = int(a.get("section") or 1) - 1
    if not 0 <= si < len(secs):
        raise ToolError(f"No section {si + 1}: the test has {len(secs)}")
    sec = secs[si]
    sel = sec.get("selected") or {}
    head = {"test_type": out["test_type"], "method": out["method"], "status": out["status"], "scope": out["scope"], "sections": len(secs),
            "section": si + 1, "simulated_log": sec.get("simulated"),
            "test_point": {k: _num(sel.get(k)) for k in ("gas", "P1_bara", "T1_c", "N_rpm", "speed_ratio", "qv_m3_h", "m_kg_s", "P2_bara", "T2_c",
                                                         "head_kj_kg", "power_kw", "mach", "reynolds", "phi", "rv", "qualified", "reason")} if sel else None,
            "test_gas": sec.get("test_gas"), "acceptance": _rows((sec.get("acceptance") or {}).get("checks")),
            "deviation_at_guarantee": compact(sec.get("deviation"), 1), "surge_line": _rows(sec.get("surge_line")),
            "speed_lines": [{"speed_frac": _num(ln["speed_frac"]), "N_test_rpm": _num(ln["N_test_rpm"]), "readings": len(ln.get("readings") or []),
                             "errors": sum(1 for x in ln.get("results") or [] if x.get("error"))} for ln in sec.get("lines") or []],
            "units": {"P1_bara": "bara", "T1_c": "°C", "N_rpm": "rpm", "qv_m3_h": "m³/h", "head_kj_kg": "kJ/kg", "power_kw": "kW", "acceptance": "each row's unit"}}
    return _view(sec, a, head, trace=sec.get("trace"))


# ---------------------------------------------------------------- transients
def _dyn_net(p: dict, reset: bool = False) -> dict:
    from compsuite.api import app as A
    return _http(A.dynamics_model, A.DynRequest(project=_model(p), reset=reset))


def _brief_net(net: dict) -> dict:
    def item(x: dict) -> dict:
        return {k: _num(v) for k, v in x.items() if k not in ("x", "y") and not isinstance(v, (dict, list))}
    return {"nodes": [item(n) for n in net.get("nodes") or []], "links": [item(n) for n in net.get("links") or []],
            "controllers": [item(n) for n in net.get("controllers") or []], "driver": item(net.get("driver") or {}),
            "gas": {k: _num(v) for k, v in (net.get("gas") or {}).items()}}


def get_transient_model(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    m = _dyn_net(p)
    own = bool((p.get("dynamics") or {}).get("network"))
    return {"network": _brief_net(m["network"]), "source": "the project's own (edited)" if own else "the default, built from the design",
            "scenarios": [{"scenario": k, "title": v.get("title"), "duration_s": v.get("duration_s"), "events": v.get("events"), **({"initial": v["initial"]} if v.get("initial") else {})}
                          for k, v in m["scenarios"].items()],
            "units": {"P_bara": "bara", "T_c": "°C", "V_m3": "m³", "Cv": "US gpm/psi^0.5", "open": "fraction", "stroke_s": "s", "J_kgm2": "kg·m²",
                      "rated_kw": "kW", "margin": "fraction of flow", "ti_s": "s", "ramp_frac_s": "fraction/s", "design_kg_s": "kg/s", "L_m": "m", "A_m2": "m²"}}


def set_transient_network(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    new = copy.deepcopy(p)
    if a.get("reset"):
        new.setdefault("dynamics", {})
        new["dynamics"] = {**(new.get("dynamics") or {}), "network": None}
        validate(new)
        return {"result": {"network": "the default, built from the design"}, "project": new, "what": "reset the transient network"}
    changes = a.get("changes") or []
    if not changes:
        raise ToolError("changes is needed: [{id, field, value}], or reset")
    net = copy.deepcopy(_dyn_net(p)["network"])
    rows = []
    for c in changes:
        iid, fld = str(c.get("id") or ""), str(c.get("field") or "")
        if iid.lower() == "driver":
            it = net.get("driver") or {}
        else:
            it = next((x for grp in ("nodes", "links", "controllers") for x in net.get(grp) or [] if x.get("id") == iid), None)
            if it is None:
                ids = [x.get("id") for grp in ("nodes", "links", "controllers") for x in net.get(grp) or []]
                raise ToolError(f"No item '{iid}'. Items: {', '.join(ids)}, driver")
        if fld in ("id", "type", "from", "to", "x", "y", "compressor", "valve") or fld not in it:
            raise ToolError(f"'{fld}' cannot be set on {iid}. Fields: {', '.join(k for k in it if k not in ('id', 'type', 'from', 'to', 'x', 'y', 'compressor', 'valve'))}")
        old, v = it[fld], c.get("value")
        if isinstance(old, bool):
            if not isinstance(v, bool):
                raise ToolError(f"{iid}.{fld} is true or false")
        elif isinstance(old, (int, float)):
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise ToolError(f"{iid}.{fld} is a number") from None
            if not math.isfinite(v):
                raise ToolError(f"{iid}.{fld} must be finite")
            if fld in ("open",) and not 0 <= v <= 1:
                raise ToolError(f"{iid}.open is a fraction from 0 to 1")
            if fld in ("Cv", "V_m3", "stroke_s", "J_kgm2", "rated_kw", "tau_s", "ti_s", "L_m", "A_m2", "design_kg_s") and v <= 0:
                raise ToolError(f"{iid}.{fld} must be above 0")
        elif isinstance(old, str):
            v = str(v)
        it[fld] = v
        rows.append({"item": iid, "field": fld, "old": _num(old), "new": _num(v), **({"unit": u} if (u := unit_of(fld)) else {})})
    new["dynamics"] = {**(new.get("dynamics") or {}), "network": net}
    validate(new)
    return {"result": {"changed": rows, "next": "run_transient to simulate"}, "project": new,
            "what": f"changed the transient network ({len(rows)} value{'s' if len(rows) != 1 else ''})"}


def _dyn_req(p: dict, a: dict):
    from compsuite.api import app as A
    sc: Any = str(a.get("scenario") or "esd")
    if a.get("events"):
        sc = {"title": "Assistant's scenario", "duration_s": float(a.get("duration_s") or 40), "events": a["events"]}
    elif sc not in T.SCENARIOS:
        raise ToolError(f"No scenario '{sc}'. Scenarios: {', '.join(T.SCENARIOS)}")
    return A.DynRequest(project=_model(p), scenario=sc, all=bool(a.get("all")))


def _dyn_summary(s: dict) -> dict:
    return {k: (_num(v) if not isinstance(v, (list, dict)) else (compact(v, 1) if k != "surge_times_s" else [_num(x) for x in v][:10])) for k, v in s.items()}


def run_transient(doc: Doc, a: dict) -> dict:
    from compsuite.api import app as A
    from compsuite.dynamics import network as DN
    from compsuite.dynamics.engine import simulate
    p = _need_project(doc)
    req = _dyn_req(p, a)
    if a.get("all"):
        _, net, _ = _http(A._dyn, req)
        rows = []
        for k in DN.SCENARIOS:
            try:
                s = simulate(net, DN.scenario(k, net))["summary"]
                rows.append({"scenario": k, "title": DN.SCENARIOS[k]["title"], **{x: _num(s.get(x)) for x in
                             ("verdict", "surge", "reverse_flow", "min_surge_margin_pct", "max_discharge_c", "max_pressure_bara", "settle_out_bara", "stop_time_s")}})
            except (KeyError, StopIteration, ValueError) as e:
                rows.append({"scenario": k, "error": str(e)})
        return {"scenarios": rows, "units": {"min_surge_margin_pct": "%", "max_discharge_c": "°C", "max_pressure_bara": "bara", "settle_out_bara": "bara", "stop_time_s": "s"}}
    r = _json(_http(A.dynamics_run, req))
    comp = r.get("compressor") or {}
    out = {**r, "series": {"t_s": r.get("t"), **comp}}
    head = {"scenario": r["scenario"].get("title"), "duration_s": r["scenario"].get("duration_s"), "events": r["scenario"].get("events"),
            "summary": _dyn_summary(r.get("summary") or {}),
            "units": {"min_surge_margin_pct": "%", "time_below_control_line_s": "s", "max_discharge_c": "°C", "max_pressure_bara": "bara",
                      "settle_out_bara": "bara", "stop_time_s": "s", "final_speed_frac": "fraction", "series": "t_s s, q_am3_h Am³/h, head_kj_kg kJ/kg, power_kw kW, T_out_c °C"}}
    return _view({k: v for k, v in out.items() if k not in ("t", "compressor", "map")}, a, head)


# ---------------------------------------------------------------- studies
DEFAULT_METRICS = ["efficiency", "shaft_power_kw", "logdec_with_qa", "min_film_um", "checklist_fails"]
SENS_VARS = ["bearings.length_to_diameter", "bearings.radial_clearance_ratio", "bearings.preload", "design_basis.head_coefficient",
             "design_basis.max_tip_speed_m_s"]
METRIC_UNITS = {"efficiency": "-", "shaft_power_kw": "kW", "speed_rpm": "rpm", "stages": "-", "tip_speed_m_s": "m/s", "rotor_mass_kg": "kg",
                "bearing_span_mm": "mm", "logdec_with_qa": "-", "logdec_no_qa": "-", "q0_over_qa": "-", "min_mode_separation": "fraction",
                "shaft_fatigue_safety": "-", "impeller_overspeed_ratio": "-", "bearing_loss_kw": "kW", "min_film_um": "µm",
                "torsional_first_mode_hz": "Hz", "min_surge_margin": "fraction", "checklist_fails": "-"}


def _metrics(a: dict) -> list:
    ms = a.get("metrics") or DEFAULT_METRICS
    bad = [m for m in ms if m not in T.STUDY_METRICS]
    if bad:
        raise ToolError(f"Unknown metrics {bad}. Metrics: {', '.join(T.STUDY_METRICS)}")
    return list(ms)


def _var(m, path: str) -> Any:
    from compsuite.optimization.studies import get_path
    try:
        return get_path(m, path)
    except (AttributeError, IndexError, ValueError, TypeError):
        raise ToolError(f"No input '{path}' (a dotted path of the project, e.g. bearings.preload)") from None


def _set_ok(m, path: str, v: float) -> None:
    """The value at a path, checked by the app's model (a study value out of range is refused before any run)."""
    from compsuite.optimization.studies import set_path
    try:
        validate(set_path(m, path, v).model_dump(mode="json"))
    except ToolError as e:
        raise ToolError(f"{path} = {v}: {str(e).replace('Not changed - ', '')}") from None


def parametric_study(doc: Doc, a: dict) -> dict:
    from compsuite.optimization.studies import parametric_study as run
    p = _need_project(doc)
    m, var, ms = _model(p), str(a.get("variable") or ""), _metrics(a)
    vals = a.get("values") or []
    if not vals or len(vals) > 12:
        raise ToolError("values: 1 to 12 numbers")
    base = _var(m, var)
    for v in vals:
        _set_ok(m, var, float(v))
    r = run(m, var, [float(v) for v in vals], ms)
    return {"variable": var, "now": _num(base), "unit": unit_of(var.rsplit(".", 1)[-1]), "level": "fast",
            "rows": [{"value": _num(x["value"]), "ok": x.get("ok"), **({"error": x["error"]} if x.get("error") else {}), **{k: _num(x.get(k)) for k in ms}} for x in r["rows"]],
            "units": {k: METRIC_UNITS[k] for k in ms}, "note": "The project was not changed. Confirm a chosen value with set_inputs and a full run."}


def sensitivity_study(doc: Doc, a: dict) -> dict:
    from compsuite.optimization.studies import sensitivity
    p = _need_project(doc)
    m, ms = _model(p), _metrics(a)
    vs = a.get("variables") or SENS_VARS
    for v in vs:
        _var(m, v)
    step = float(a.get("rel_step") or 0.05)
    if not 0.005 <= step <= 0.3:
        raise ToolError("rel_step is from 0.005 to 0.3")
    r = sensitivity(m, list(vs), ms, step)
    return {"base": {k: _num(v) for k, v in r["base"].items()}, "rel_step": step, "level": "fast",
            "sensitivities": [{k: _num(v) for k, v in row.items()} for row in r["sensitivities"]],
            "meaning": "S = % change of the metric per % change of the input (central difference); null where a run failed or the input is estimated",
            "units": {k: METRIC_UNITS[k] for k in ms}}


def optimise_design(doc: Doc, a: dict) -> dict:
    from compsuite.optimization.studies import optimize, set_path
    p = _need_project(doc)
    m = _model(p)
    vs = a.get("variables") or []
    if not vs or len(vs) > 4:
        raise ToolError("variables: 1 to 4 inputs with bounds")
    for v in vs:
        _var(m, v["path"])
        lo, hi = float(v["lower"]), float(v["upper"])
        if not lo < hi:
            raise ToolError(f"{v['path']}: lower must be below upper")
        _set_ok(m, v["path"], lo)
        _set_ok(m, v["path"], hi)
    obj = str(a.get("objective") or "")
    cons = a.get("constraints") or []
    _metrics({"metrics": [obj] + [c.get("metric") for c in cons]})
    if any(c.get("op") not in (">=", "<=") for c in cons):
        raise ToolError("Each constraint's op is >= or <=")
    sense = a.get("sense") or "max"
    if sense not in ("max", "min"):
        raise ToolError("sense is max or min")
    n = min(40, max(2, int(a.get("max_evals") or 12)))
    r = optimize(m, [{"path": v["path"], "lower": float(v["lower"]), "upper": float(v["upper"])} for v in vs], obj, sense,
                 [{"metric": c["metric"], "op": c["op"], "value": float(c["value"])} for c in cons], n)
    best = r["best"]
    ms = sorted({obj} | {c["metric"] for c in cons})
    res = {"objective": obj, "sense": sense, "feasible": r["feasible"], "evaluations": r["evaluations"], "message": r["message"],
           "now": {v["path"]: _num(_var(m, v["path"])) for v in vs}, "best_inputs": {k: _num(x) for k, x in best["x"].items()},
           "best_metrics": {k: _num(best.get(k)) for k in ms}, "units": {k: METRIC_UNITS[k] for k in ms},
           "history": [{"inputs": {k: _num(x) for k, x in h["x"].items()}, **{k: _num(h.get(k)) for k in ms}} for h in r["history"]][:40],
           "level": "fast"}
    if not a.get("apply"):
        res["next"] = "The project was not changed. optimise_design again with apply, or set_inputs, when the user agrees; then run at full level."
        return res
    q = m
    for k, x in best["x"].items():
        q = set_path(q, k, float(x))
    new = q.model_dump(mode="json")
    validate(new)
    res["applied"] = True
    res["next"] = "run (level full) to confirm the optimum"
    return {"result": res, "project": new, "what": f"applied the optimum of {obj}"}


# ---------------------------------------------------------------- exports of the pages (export_file kinds)
def page_export(project: dict, kind: str, o: dict) -> Optional[tuple[bytes, str]]:
    """The file of a page's export (impeller FEA, CFD-lite, running test, PTC 10, transients, analysis reports); None for other kinds."""
    from compsuite.api import app as A
    o = o or {}
    m = _model(project)
    cas = max(0, int(o.get("casing") or 1) - 1)
    imp = max(0, int(o.get("impeller") or 1) - 1)

    def body(r):
        cd = r.headers.get("content-disposition", "")
        import re
        mm = re.search(r'filename="?([^";]+)"?', cd)
        return r.body, (mm.group(1) if mm else kind)
    if kind.startswith("impeller-fea."):
        n = _impellers(project, cas)
        if imp >= n:
            raise ToolError(f"No impeller {imp + 1}: casing {cas + 1} has {n}")
        return body(_http(A.fea3d_export, kind.split(".")[1], A.FEARequest(project=m, casing=cas, impeller=imp, opts=fea_opts(o))))
    if kind.startswith("impeller-cfd."):
        req = A.CfdRequest(project=m, casing=cas, impeller=imp)
        return body(_http(A.cfd_report if kind.endswith(".pdf") else A.cfd_export, req))
    if kind in ("lateral-analysis.pdf", "stability-analysis.pdf", "torsional-analysis.pdf"):
        return body(_http(A.rotordynamics_report, kind.split("-")[0], A.RDReportRequest(project=m, casing=cas)))
    if kind == "running-test.pdf":
        return body(_http(A.mrt_pdf, mrt_req(project, o)))
    if kind == "ptc10.pdf":
        return body(_http(A.ptc10_pdf, ptc_req(project, o)))
    if kind == "dynamics.pdf":
        return body(_http(A.dynamics_report, _dyn_req(project, o)))
    return None


# ---------------------------------------------------------------- seals (0.7.10)
def _thrust_balance(cas: dict) -> dict:
    """What balances the impeller thrust (0.7.11): the separate balance piston or, back-to-back with the piston read as the centre
    drum, the drum between the two sections."""
    ro = cas.get("rotor") or {}
    th = ro.get("thrust") or {}
    cd = ro.get("centre_drum")
    out = {"element": th.get("balance_element", "balance_piston"), "gross_kn": _num(th.get("gross_impeller_n", math.nan) / 1e3),
           "residual_kn": _num(th.get("residual_n", math.nan) / 1e3), "units": {"force": "kN", "diameter": "mm", "area": "m²"}}
    if cd:
        out["centre_drum"] = {"diameter_mm": _num(cd["diameter_m"] * 1e3), "area_m2": _num(cd["area_m2"]), "hub_diameter_mm": _num(cd["hub_diameter_m"] * 1e3),
                              "force_kn": _num(cd["force_n"] / 1e3), "dp_bar": _num(cd["dp_pa"] / 1e5), "source": cd["source"],
                              "high_pressure_section": cd["high_section"]}
    elif ro.get("balance_piston_diameter_m"):
        out["balance_piston"] = {"diameter_mm": _num(ro["balance_piston_diameter_m"] * 1e3), "force_kn": _num(th.get("balance_piston_n", math.nan) / 1e3)}
    return out


def get_seals(doc: Doc, a: dict) -> dict:
    """Mechanical › Seals of one casing from the last run: every seal with its type, clearance, pressures and leakage, the
    balance-piston reading the vendor data are compared with, and the stiffness and damping against whirl frequency."""
    from compsuite.ai.assist import _need_results, _results_note
    r = _need_results(doc)
    ci = _casing(a)
    cas = r.get("casings") or []
    if ci >= len(cas):
        raise ToolError(f"No casing {ci + 1}: the machine has {len(cas)}")
    se = cas[ci].get("seals") or {}
    if not se:
        raise ToolError("No seal results in this run")
    lk = se.get("leakage") or {}
    rows = []
    for x in se.get("labyrinths") or []:
        rows.append({"seal": f"Eye seal {x['stage']}", "type": "labyrinth", "clearance_mm": _num(x.get("eye_clearance_mm")),
                     "p_up_bara": _num(x.get("eye_p_up_bara")), "p_down_bara": _num(x.get("eye_p_down_bara")),
                     "leakage_kg_s": _num(x.get("eye_leakage_kg_s")), "leakage_pct": _num(x.get("eye_leakage_pct")),
                     "core_rotation_K": _num(x.get("core_rotation_eye")), "reversed": bool(x.get("eye_reversed"))})
        if x.get("interstage_leakage_kg_s") is not None:
            rows.append({"seal": f"Interstage {x['stage']}", "type": x.get("interstage_seal_type") or "labyrinth",
                         "clearance_mm": _num(x.get("interstage_clearance_mm")), "p_up_bara": _num(x.get("interstage_p_up_bara")),
                         "p_down_bara": _num(x.get("interstage_p_down_bara")), "leakage_kg_s": _num(x.get("interstage_leakage_kg_s")),
                         "leakage_pct": _num(x.get("interstage_leakage_pct")), "core_rotation_K": _num(x.get("core_rotation_back")),
                         "reversed": bool(x.get("interstage_reversed"))})
    for x in se.get("section_seals") or []:
        rows.append({"seal": x["name"], "type": x.get("seal_type", "labyrinth"), "role": x.get("role"), "clearance_mm": _num(x.get("clearance_mm")),
                     "p_up_bara": _num(x.get("p_up_bara")), "p_down_bara": _num(x.get("p_down_bara")), "leakage_kg_s": _num(x.get("leakage_kg_s")),
                     "leakage_pct": _num(x.get("leakage_pct")), "pct_of_kg_s": _num(x.get("leakage_basis_kg_s")),
                     "leakage_2x_clearance_kg_s": _num(x.get("mass_flow_2x_clearance_kg_s")), "choked": bool(x.get("choked")), "goes": x.get("goes"),
                     **({"limit_pct": _num(x["limit_pct"]), "basis": x.get("basis"), "balances_thrust": bool(x.get("balances_thrust"))}
                        if x.get("limit_pct") is not None else {})})
    bp = se.get("balance_piston") or {}
    if bp.get("present", True):
        rows.append({"seal": "Balance piston", "type": bp.get("seal_type", "labyrinth"), "role": bp.get("role"), "clearance_mm": _num(bp.get("clearance_mm")),
                     "p_up_bara": _num(bp.get("p_up_bara")), "p_down_bara": _num(bp.get("p_down_bara")), "leakage_kg_s": _num(bp.get("mass_flow_kg_s")),
                     "leakage_pct": _num(bp.get("leakage_pct")), "leakage_2x_clearance_kg_s": _num(bp.get("mass_flow_2x_clearance_kg_s")),
                     "choked": bool(bp.get("last_tooth_choked"))})
    coef = [{"seal": c["label"], "type": c["seal_type"], "running_hz": _num(c["running_hz"]),
             "rows": [{"whirl_ratio": _num(q["ratio"]), "f_hz": _num(q["f_hz"]), "K_mn_m": _num(q["K"] / 1e6), "k_mn_m": _num(q["k"] / 1e6),
                       "C_kn_s_m": _num(q["C"] / 1e3), "c_kn_s_m": _num(q["c"] / 1e3), "C_eff_kn_s_m": _num(q["C_eff"] / 1e3)} for q in c["rows"]]}
            for c in se.get("coefficients") or []]
    want = str(a.get("show") or "seals")
    out: dict = {**_results_note(doc), "casing": ci + 1, "seal_types": se.get("seal_types"), "balance_piston_role": se.get("piston_role"),
                 "vendor_balance_piston": ({"seal": se["vendor_piston"]["seal"], "role": se["vendor_piston"]["role"],
                                            "kg_h": _num(se["vendor_piston"]["kg_s"] * 3600),
                                            "kg_h_2x_clearance": _num((se["vendor_piston"].get("kg_s_2x") or math.nan) * 3600)}
                                           if se.get("vendor_piston") else None),
                 "eye_interstage": {"worst_stage": lk.get("worst_stage"), "worst_pct": _num(lk.get("eye_interstage_pct")),
                                    "all_stages_pct": _num(lk.get("total_pct")), "limit_pct": _num(lk.get("limit_pct")), "status": lk.get("status")},
                 "internal_recirculation_kg_s": _num(se.get("internal_recirculation_kg_s")),
                 "thrust_balance": _thrust_balance(cas[ci]),
                 "note": "Labyrinths: Neumann carry-over with Chaplygin contraction tooth by tooth (last tooth may choke); damper seals "
                         "(hole-pattern, honeycomb): isothermal bulk flow with cell storage; pocket damper: partitioned pockets. Leakage % "
                         "is of the compressor flow, the division wall's (centre drum) of the section it passes again, held to its own limit "
                         "(criteria.seal_centre_drum_leakage_max_pct). A back-to-back rotor whose balance piston is the centre drum has no "
                         "separate piston: thrust_balance gives the drum's diameter, area and force. Coefficients at rated speed, "
                         "nominal clearance, forward whirl; C_eff = C - k/Omega. The Level II stability (get_results "
                         "casings.N.lateral.stability_api617) takes damper seals at the first forward mode's frequency."}
    if want == "coefficients":
        out["coefficients"] = coef
    else:
        part, page = _page(rows, a, 40)
        out.update({"seals": part, **page, "coefficient_sweeps": [c["seal"] for c in coef],
                    "next": "get_seals with show 'coefficients' for stiffness and damping against whirl frequency"})
    return out


HANDLERS = {"get_seals": get_seals, "import_datasheet": import_datasheet, "get_performance_datasheet": get_performance_datasheet,
            "set_performance_datasheet": set_performance_datasheet, "impeller_fea": impeller_fea, "shop_tests": shop_tests, "lube_oil_system": lube_oil_system,
            "running_test": running_test, "ptc10_test": ptc10_test, "get_transient_model": get_transient_model,
            "set_transient_network": set_transient_network, "run_transient": run_transient, "parametric_study": parametric_study,
            "sensitivity_study": sensitivity_study, "optimise_design": optimise_design}
