"""What the AI Link's tools do (Datum Plan's assist.rs ``call``), on a project and the results of its last run.

The same code serves the window (the project open in CentriForge, sent by the window with each call; link.py) and the file
server (mcpfile.py). A tool never changes anything itself: it returns what to do, and the caller applies it.

  call(doc, name, args) -> {"result": …, "project": new project | absent, "what": words for the note and the Undo list,
                            "ui": window actions (open a project in a tab, the file was saved) | absent}

Every change is made on a copy of the project JSON and checked with the app's own model (core/model.py: ranges, units,
discharge above suction …) before it is returned; all changes of one call apply or none. Results are short and paged; units
are in the key names, as the app keeps them (bara, _c = °C, mm, m/s, rpm, kW, %), and are also given as unit strings.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from compsuite.ai import tools as T


class ToolError(Exception):
    """A message for the assistant that says what to do next."""


@dataclass
class Doc:
    project: Optional[dict]
    results: Optional[dict] = None
    stale: bool = False
    file_path: Optional[str] = None
    dirty: bool = False
    view: Optional[dict] = None
    runall: Optional[dict] = None
    mode: str = "window"                       # "window" or "file"
    undo: list = field(default_factory=list)   # file mode: older projects last
    redo: list = field(default_factory=list)
    ran_key: str = ""                          # file mode: the project the results belong to


# ---------------------------------------------------------------- units
_UNITS = [("_bara", "bara"), ("_barg", "barg"), ("_bar", "bar"), ("_kpa", "kPa"), ("_mpa", "MPa"), ("_gpa", "GPa"), ("_pa", "Pa"),
          ("_degc", "°C"), ("_c", "°C"), ("_k", "K"), ("_mm", "mm"), ("_um", "µm"), ("_m_s", "m/s"), ("_m3_h", "m³/h"),
          ("_am3_h", "Am³/h"), ("_kg_m3", "kg/m³"), ("_kgm2", "kg·m²"), ("_kg_s", "kg/s"), ("_kg_h", "kg/h"), ("_kg", "kg"),
          ("_m2", "m²"), ("_m", "m"), ("_rpm", "rpm"), ("_cpm", "cpm"), ("_hz", "Hz"), ("_kw", "kW"), ("_mw", "MW"), ("_w", "W"),
          ("_kj_kg", "kJ/kg"), ("_j_kg", "J/kg"), ("_pct", "%"), ("_deg", "°"), ("_n_m", "N/m"), ("_nm", "N·m"), ("_knm", "kN·m"),
          ("_n", "N"), ("_kn", "kN"), ("_s", "s"), ("_l_min", "L/min"), ("_ppm", "ppm"), ("_mol_pct", "mol %"), ("_kgm", "kg·m"),
          ("_nms_m", "N·s/m"), ("_ns_m", "N·s/m")]
_UNITS.sort(key=lambda u: -len(u[0]))
_NAMED = {"polytropic_efficiency": "-", "eta_p": "-", "surge_margin": "fraction", "speed_frac": "fraction", "logdec": "-",
          "logdec_with_qa": "-", "head_coefficient": "-", "flow_coefficient": "-", "mw": "kg/kmol", "z1": "-", "k1": "-",
          "stages": "-", "casings": "-", "af": "-"}


def unit_of(key: str, siblings: Optional[dict] = None) -> str:
    """The unit of a value from its key (the app keeps units in field names); '' when the key does not say."""
    k = str(key).lower()
    if siblings:
        if k == "flow_value" and siblings.get("flow_unit"):
            return str(siblings["flow_unit"])
        for base in ("suction_pressure", "discharge_pressure"):
            if k == base and siblings.get(base + "_unit"):
                return str(siblings[base + "_unit"])
        if k in ("suction_temperature", "discharge_temperature") and siblings.get("temperature_unit"):
            return str(siblings["temperature_unit"])
    if k in _NAMED:
        return _NAMED[k]
    for suf, u in _UNITS:
        if k.endswith(suf):
            return u
    return ""


def _num(v: Any, sig: int = 6) -> Any:
    if isinstance(v, float):
        if not math.isfinite(v):
            return None
        return float(f"{v:.{sig}g}")
    return v


# ---------------------------------------------------------------- the model: schema, limits, validation
_SCHEMA: dict = {}
_LIMITS: dict = {}


def _model():
    from compsuite.core import model
    return model


def _schema() -> dict:
    if not _SCHEMA:
        m = _model()
        _SCHEMA.update(m.Project.model_json_schema())
        for k in dir(m):
            c = getattr(m, k)
            pa = getattr(c, "__private_attributes__", None)
            if isinstance(pa, dict) and "_LIMITS" in pa:
                _LIMITS[k] = getattr(pa["_LIMITS"], "default", {}) or {}
    return _SCHEMA


def _deref(s: dict) -> tuple[dict, Optional[str]]:
    """Follows $ref and Optional (anyOf with null); returns the schema and its class name."""
    name = None
    for _ in range(6):
        if "$ref" in s:
            name = s["$ref"].rsplit("/", 1)[-1]
            s = _schema()["$defs"][name]
        elif "anyOf" in s:
            opts = [x for x in s["anyOf"] if x.get("type") != "null"]
            if len(opts) != 1:
                break
            s = {**{k: v for k, v in s.items() if k != "anyOf"}, **opts[0]}
        else:
            break
    return s, name


def field_info(tokens: list) -> dict:
    """Meaning, allowed range or values of the input at a path (from the model's schema and its physical limits)."""
    s, cls = _deref(_schema())
    parent_cls, last = None, None
    for t in tokens:
        if "properties" in s and str(t) in s["properties"]:
            parent_cls, last = cls, str(t)
            s, cls = _deref(s["properties"][str(t)])
        elif s.get("type") == "array" and "items" in s:
            s, cls = _deref(s["items"])
        elif isinstance(s.get("additionalProperties"), dict):
            parent_cls, last = cls, None
            s, cls = _deref(s["additionalProperties"])
        else:
            return {}
    out: dict = {}
    if s.get("description"):
        out["about"] = s["description"]
    lo = s.get("minimum", s.get("exclusiveMinimum"))
    hi = s.get("maximum", s.get("exclusiveMaximum"))
    lim = _LIMITS.get(parent_cls or "", {}).get(last or "")
    if lim:
        lo, hi = lim[0] if lo is None else max(lo, lim[0]), lim[1] if hi is None else min(hi, lim[1])
        out["limit_note"] = lim[2]
    if lo is not None or hi is not None:
        out["range"] = [lo, hi]
    if "enum" in s:
        out["one_of"] = s["enum"]
    elif "const" in s:
        out["one_of"] = [s["const"]]
    if s.get("type"):
        out["type"] = s["type"]
    return out


def validate(project: dict):
    """The project through the app's own model; a ToolError lists every problem with where it is."""
    from pydantic import ValidationError
    try:
        return _model().Project.model_validate(project)
    except ValidationError as exc:
        msgs = []
        for e in exc.errors()[:12]:
            loc = ".".join(str(x) for x in e.get("loc", ()))
            msg = str(e.get("msg", "")).replace("Value error, ", "")
            msgs.append(f"{loc}: {msg}" if loc else msg)
        raise ToolError("Not changed - the app's checks refused it: " + "; ".join(msgs)) from None


def defaults() -> dict:
    return _model().Project().model_dump(mode="json")


# ---------------------------------------------------------------- paths in the project / results JSON
_TOK = re.compile(r"\[([^\]]+)\]")


def split_path(path: str) -> list[str]:
    p = _TOK.sub(lambda m: "." + m.group(1), str(path or "").strip()).strip(".")
    return [t for t in p.split(".") if t != ""] if p else []


def _pick(lst: list, tok: str, what: str = "item") -> int:
    """A list item by number (from 0) or by its name."""
    if re.fullmatch(r"-?\d+", tok):
        i = int(tok)
        if -len(lst) <= i < len(lst):
            return i % len(lst)
        raise ToolError(f"No {what} {i}: there are {len(lst)} (numbered from 0)")
    low = tok.strip().lower()
    for i, x in enumerate(lst):
        if isinstance(x, dict) and any(str(x.get(k, "")).strip().lower() == low for k in ("name", "case", "label", "bundle")):
            return i
    names = [str(x.get("name") or x.get("case") or x.get("label")) for x in lst if isinstance(x, dict)]
    raise ToolError(f"No {what} '{tok}'. There are: {', '.join(names[:30]) or 'none'}")


def resolve(root: Any, tokens: list[str]) -> tuple[Any, list]:
    """The value at a path and the path with list items as numbers."""
    cur, real = root, []
    for t in tokens:
        if isinstance(cur, dict):
            if t not in cur:
                keys = ", ".join(list(cur)[:40])
                raise ToolError(f"'{t}' is not under {'.'.join(map(str, real)) or 'the top'}. Keys there: {keys}")
            cur = cur[t]
            real.append(t)
        elif isinstance(cur, list):
            i = _pick(cur, t)
            cur = cur[i]
            real.append(i)
        else:
            raise ToolError(f"{'.'.join(map(str, real))} is a value, not a group: nothing under it")
    return cur, real


def _set_at(root: dict, real: list, value: Any) -> None:
    cur = root
    for t in real[:-1]:
        cur = cur[t]
    cur[real[-1]] = value


def _real_for_set(root: dict, tokens: list[str]) -> list:
    """Like resolve, but the last key of a dict may be new (gas components, vendor values)."""
    if not tokens:
        raise ToolError("path is needed, e.g. 'design_basis.max_tip_speed_m_s'")
    parent, real = resolve(root, tokens[:-1])
    last = tokens[-1]
    if isinstance(parent, list):
        return real + [_pick(parent, last)]
    if not isinstance(parent, dict):
        raise ToolError(f"{'.'.join(map(str, real))} is a value, not a group")
    if last not in parent:
        info = field_info(real + [last])
        if not info and not _free_keys(real):
            raise ToolError(f"No input '{last}' in {'.'.join(map(str, real)) or 'the project'}. There are: {', '.join(list(parent)[:50])}")
    return real + [last]


def _free_keys(real: list) -> bool:
    """Dicts whose keys are the user's (gas components, vendor values, weights …)."""
    return bool(real) and str(real[-1]) in ("components", "vendor", "weights_kg", "materials", "test_tags", "test_doc", "dynamics", "source", "mapping")


def _dotted(real: list) -> str:
    return ".".join(str(x) for x in real)


# ---------------------------------------------------------------- results helpers
def compact(v: Any, depth: int = 0, maxlist: int = 12, maxdepth: int = 4) -> Any:
    """A short form of a result: no calculation records, long lists shortened, deep groups named only."""
    if isinstance(v, dict):
        if depth >= maxdepth:
            return f"{{{len(v)} keys: {', '.join(list(v)[:8])}{' …' if len(v) > 8 else ''}}}"
        out = {}
        for k, x in v.items():
            if k == "trace" and isinstance(x, dict):
                out["calculation"] = f"{x.get('module', '')}: {len(x.get('steps') or [])} steps (get_calculation_steps)"
                continue
            if str(k).startswith("_") or k in ("scene", "svg"):
                continue
            out[k] = compact(x, depth + 1, maxlist, maxdepth)
        return out
    if isinstance(v, list):
        if v and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v) and len(v) > maxlist:
            return {"n": len(v), "first": _num(v[0]), "last": _num(v[-1]), "min": _num(min(v)), "max": _num(max(v))}
        if len(v) > maxlist:
            return [compact(x, depth + 1, maxlist, maxdepth) for x in v[:maxlist]] + [f"… {len(v) - maxlist} more (address one by its number)"]
        return [compact(x, depth + 1, maxlist, maxdepth) for x in v]
    return _num(v)


def _units_of(d: dict) -> dict:
    return {k: u for k, x in d.items() if not isinstance(x, (dict, list)) for u in [unit_of(k, d)] if u}


def check_id(item: dict) -> str:
    return "c" + hashlib.sha1(f"{item.get('category', '')}|{item.get('check', '')}".encode()).hexdigest()[:7]


def walk_traces(o: Any, path: list | None = None, out: list | None = None, ctx: str = "", depth: int = 0) -> list:
    """Every calculation record in the results: (where, record, case or casing it belongs to)."""
    out = [] if out is None else out
    path = path or []
    if depth > 14:
        return out
    if isinstance(o, dict):
        here = str(o.get("case") or o.get("label") or o.get("name") or ctx) if isinstance(o.get("case") or o.get("label") or o.get("name") or "", str) else ctx
        tr = o.get("trace")
        if isinstance(tr, dict) and isinstance(tr.get("steps"), list) and isinstance(tr.get("module"), str):
            out.append((_dotted(path + ["trace"]), tr, here))
        for k, v in o.items():
            if k != "trace" and not str(k).startswith("_") and k not in ("scene",):
                walk_traces(v, path + [k], out, here, depth + 1)
    elif isinstance(o, list):
        for i, v in enumerate(o):
            walk_traces(v, path + [i], out, ctx, depth + 1)
    return out


def _page(items: list, args: dict, default: int = 50) -> tuple[list, dict]:
    off = max(0, int(args.get("offset") or 0))
    lim = max(1, min(200, int(args.get("limit") or default)))
    part = items[off:off + lim]
    more = max(0, len(items) - off - len(part))
    return part, {"total": len(items), "offset": off, "returned": len(part), "more": more}


def _need_results(doc: Doc) -> dict:
    if not doc.results:
        raise ToolError("No results yet: run the project first (run).")
    return doc.results


def _results_note(doc: Doc) -> dict:
    return {"results": "stale: the inputs changed since this run; run again for current values"} if doc.stale else {}


# ---------------------------------------------------------------- the project
def _need_project(doc: Doc) -> dict:
    if not doc.project:
        raise ToolError("No project is open. Ask the user to open one, or use new_project / open_project.")
    return doc.project


def _changed(doc: Doc, new: dict, what: str, result: Any) -> dict:
    validate(new)
    return {"result": result, "project": new, "what": what}


def _case_ref(lst: list, ref: Any, what: str = "case") -> int:
    if ref is None or ref == "":
        raise ToolError(f"{what} is needed (a name or a number from 1; see list_cases)")
    s = str(ref).strip()
    if re.fullmatch(r"\d+", s):
        i = int(s) - 1
        if 0 <= i < len(lst):
            return i
        raise ToolError(f"No {what} {s}: there are {len(lst)} (numbered from 1)")
    return _pick(lst, s, what)


def _bundle(p: dict, b: Any) -> tuple[int, dict]:
    bundles = (p.get("case_book") or {}).get("bundles") or []
    if not bundles:
        raise ToolError("This project has no case book (it is filled by importing a datasheet: File › Import).")
    i = 0 if b in (None, "") else int(b) - 1
    if not 0 <= i < len(bundles):
        raise ToolError(f"No bundle {b}: the case book has {len(bundles)} (numbered from 1)")
    return i, bundles[i]


def _with_units(d: dict) -> dict:
    return {"values": {k: _num(v) for k, v in d.items()}, "units": _units_of(d)}


# ---------------------------------------------------------------- tools
def project_summary(doc: Doc, a: dict) -> dict:
    p = doc.project
    if not p:
        return {"open": False, "note": "No project is open. Ask the user to open one, or use new_project / open_project."}
    book = p.get("case_book") or {}
    out: dict = {"open": True, "name": p.get("name"), "description": p.get("description"), "revision": p.get("revision"),
                 "file": doc.file_path, "unsaved_changes": doc.dirty,
                 "driver": (p.get("design_basis") or {}).get("driver_type"), "standard": (p.get("criteria") or {}).get("edition"),
                 "cases": [c.get("name") for c in p.get("cases") or []],
                 "design_case": next((c.get("name") for c in p.get("cases") or [] if c.get("is_design")), None)}
    if book.get("bundles"):
        out["case_book"] = {"bundles": [{"bundle": i + 1, "name": b.get("name"), "mode": b.get("mode"), "sections": b.get("section_names"),
                                         "cases": len(b.get("cases") or [])} for i, b in enumerate(book["bundles"])],
                            "active": {"bundle": (book.get("active_bundle") or 0) + 1, "section": (book.get("active_section") or 0) + 1,
                                       "case": (book.get("active_case") or 0) + 1}, "bundle_analysis": bool(book.get("bundle_analysis"))}
    r = doc.results
    if not r:
        out["run"] = "not run yet (use run)"
    else:
        out["run"] = ("stale: inputs changed since the last run" if doc.stale else "current") + f" (level {r.get('level', '?')})"
        s = {k: v for k, v in (r.get("summary") or {}).items() if k not in ("warnings",)}
        out["results"] = {k: _num(v) if not isinstance(v, list) else [_num(x) for x in v] for k, v in s.items()}
        out["units"] = _units_of(s)
        out["warnings"] = len((r.get("summary") or {}).get("warnings") or [])
    if doc.view:
        out["view"] = doc.view
    if doc.mode == "window":
        out["undo"] = "the window's Undo takes back each change (undo tool or Ctrl+Z)"
    return out


def list_input_groups(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    props = _schema()["properties"]
    out = []
    for k, v in p.items():
        info = props.get(k, {})
        n = len(_leaves(v, [k])) if isinstance(v, (dict, list)) else 1
        out.append({"group": k, "title": info.get("title") or k.replace("_", " "), "about": info.get("description", ""), "values": n})
    return {"groups": out, "next": "get_inputs with a group, e.g. design_basis"}


def _leaves(v: Any, path: list, out: list | None = None, depth: int = 0) -> list:
    out = [] if out is None else out
    if isinstance(v, dict) and v and depth < 8:
        for k, x in v.items():
            _leaves(x, path + [k], out, depth + 1)
    elif isinstance(v, list) and v and depth < 8 and any(isinstance(x, (dict, list)) for x in v):
        for i, x in enumerate(v):
            _leaves(x, path + [i], out, depth + 1)
    else:
        out.append((path, v))
    return out


def get_inputs(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    toks = split_path(a.get("group") or "")
    if not toks:
        raise ToolError("group is needed (list_input_groups)")
    v, real = resolve(p, toks)
    leaves = _leaves(v, real)
    part, page = _page(leaves, a, 60)
    rows = []
    for path, val in part:
        parent, _ = resolve(p, [str(x) for x in path[:-1]]) if len(path) > 1 else (p, None)
        row = {"path": _dotted(path), "value": _num(val) if not isinstance(val, list) else [_num(x) for x in val]}
        u = unit_of(path[-1], parent if isinstance(parent, dict) else None)
        if not u and len(path) >= 2 and str(path[-2]) == "components":
            u = "mol (normalised)"
        if u:
            row["unit"] = u
        info = field_info(path)
        for k in ("about", "range", "limit_note", "one_of"):
            if k in info:
                row[k] = info[k]
        rows.append(row)
    return {"group": _dotted(real), "inputs": rows, **page, "how": "set_inputs with {path, value} to change; null = 'estimate it' where allowed"}


def set_inputs(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    changes = a.get("changes") or []
    if not isinstance(changes, list) or not changes:
        raise ToolError("changes is needed: a list of {path, value}")
    new = copy.deepcopy(p)
    done = []
    for c in changes:
        if not isinstance(c, dict) or "path" not in c:
            raise ToolError("Each change is {path, value}")
        real = _real_for_set(new, split_path(c["path"]))
        try:
            old, _ = resolve(new, [str(x) for x in real])
        except ToolError:
            old = None
        _set_at(new, real, c.get("value"))
        done.append((real, old))
    model = validate(new)
    dump = model.model_dump(mode="json")
    rows = []
    for real, old in done:
        try:   # the value as the model took it (a number given as text becomes a number)
            val, _ = resolve(dump, [str(x) for x in real])
            _set_at(new, real, val)
        except ToolError:
            val, _ = resolve(new, [str(x) for x in real])
        parent = resolve(new, [str(x) for x in real[:-1]])[0] if len(real) > 1 else new
        row = {"path": _dotted(real), "old": _num(old), "new": _num(val)}
        u = unit_of(real[-1], parent if isinstance(parent, dict) else None)
        if u:
            row["unit"] = u
        info = field_info(real)
        if "range" in info:
            row["range"] = info["range"]
        rows.append(row)
    what = str(a.get("what") or "").strip() or (f"set {rows[0]['path']}" if len(rows) == 1 else f"set {len(rows)} inputs")
    return {"result": {"changed": rows, "note": "Results are now stale: run to update them."}, "project": new, "what": what}


def list_examples(doc: Doc, a: dict) -> dict:
    from compsuite.examples import catalogue
    return {"examples": catalogue(), "blank": "new_project with a name and no example"}


def get_theory(doc: Doc, a: dict) -> dict:
    d = Path(__file__).resolve().parent.parent / "data" / "theory"
    page = str(a.get("page") or "").strip()
    if not page:
        out = []
        for f in sorted(d.glob("*.md")):
            out.append({"page": f.stem, "title": f.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip()})
        return {"pages": out}
    f = d / f"{page}.md"
    if not re.fullmatch(r"[a-z0-9_]+", page) or not f.is_file():
        raise ToolError(f"No theory page '{page}' (get_theory without a page lists them)")
    text = f.read_text(encoding="utf-8")
    off = max(0, int(a.get("offset") or 0))
    return {"page": page, "text": text[off:off + 20000], "more": max(0, len(text) - off - 20000)}


def get_results_summary(doc: Doc, a: dict) -> dict:
    r = _need_results(doc)
    s = dict(r.get("summary") or {})
    warnings = s.pop("warnings", [])
    ops = []
    for op in r.get("operating_points") or []:
        row = {k: _num(op.get(k)) for k in ("case", "feasible", "speed_rpm", "power_kw", "head_kj_kg", "eta_p", "discharge_bara",
                                             "discharge_c", "q_am3_h", "mass_flow_kg_s", "surge_margin", "recycle_kg_h") if k in op}
        if op.get("notes"):
            row["notes"] = op["notes"][:4]
        ops.append(row)
    return {**_results_note(doc), "level": r.get("level"), "software_version": r.get("software_version"),
            "summary": {k: _num(v) if not isinstance(v, list) else [_num(x) for x in v] for k, v in s.items()}, "units": _units_of(s),
            "operating_points": ops, "operating_point_units": _units_of(ops[0]) if ops else {},
            "warnings": warnings[:20], "warnings_total": len(warnings),
            "next": "get_checklist (status 'problems'), get_results for a module, list_calculations"}


def get_checklist(doc: Doc, a: dict) -> dict:
    r = _need_results(doc)
    items = (r.get("checklist") or {}).get("items") or []
    st = str(a.get("status") or "").lower().strip()
    cat, mod, q = (str(a.get(k) or "").lower().strip() for k in ("category", "module", "search"))
    rows = []
    for it in items:
        s = str(it.get("status", "")).lower()
        if st == "problems" and s not in ("fail", "attention", "warn"):
            continue
        if st and st != "problems" and s != st:
            continue
        if cat and cat not in str(it.get("category", "")).lower():
            continue
        if mod and mod not in str(it.get("module", "")).lower():
            continue
        if q and q not in (str(it.get("check", "")) + " " + str(it.get("note", ""))).lower():
            continue
        rows.append({"id": check_id(it), **{k: it.get(k) for k in ("category", "check", "criterion", "value", "status", "reference", "module", "note") if it.get(k) not in (None, "")}})
    part, page = _page(rows, a)
    return {**_results_note(doc), "counts": (r.get("checklist") or {}).get("counts"), "checks": part, **page}


def list_calculations(doc: Doc, a: dict) -> dict:
    r = _need_results(doc)
    want = str(a.get("module") or "").lower().strip()
    seen: dict = {}
    out = []
    for where, tr, ctx in walk_traces(r):
        m = tr["module"]
        i = seen.get(m, 0)
        seen[m] = i + 1
        if want and want not in m.lower():
            continue
        out.append({"module": m, "index": i, "method": tr.get("method", ""), "steps": len(tr.get("steps") or []),
                    "warnings": len(tr.get("warnings") or []), "for": ctx, "where": where})
    part, page = _page(out, a, 200)
    return {**_results_note(doc), "calculations": part, **page}


def _find_trace(r: dict, module: str, index: Optional[int]) -> tuple[str, dict, str]:
    ts = walk_traces(r)
    exact = [t for t in ts if t[1]["module"] == module]
    pick = exact or [t for t in ts if module.lower() in t[1]["module"].lower()]
    if not pick:
        mods = sorted({t[1]["module"] for t in ts})
        raise ToolError(f"No calculation record '{module}'. Records: {', '.join(mods)}")
    if not exact and len({t[1]["module"] for t in pick}) > 1:
        raise ToolError(f"'{module}' matches several records: {', '.join(sorted({t[1]['module'] for t in pick}))}")
    i = int(index or 0)
    if not 0 <= i < len(pick):
        raise ToolError(f"'{module}' has {len(pick)} records (index 0 to {len(pick) - 1})")
    return pick[i]


def get_calculation_steps(doc: Doc, a: dict) -> dict:
    r = _need_results(doc)
    where, tr, ctx = _find_trace(r, str(a.get("module") or ""), a.get("index"))
    return {**_results_note(doc), **steps_view(tr, a, ctx, where)}


def steps_view(tr: dict, a: dict, ctx: str = "", where: str = "") -> dict:
    """The steps of a calculation record, paged: formula, values with units, result and unit."""
    steps = []
    for k, s in enumerate(tr.get("steps") or []):
        given = {sym: ({"value": _num(x[0]), "unit": x[1]} if isinstance(x, (list, tuple)) and len(x) == 2 else _num(x))
                 for sym, x in (s.get("given") or {}).items()}
        row = {"step": k, "name": s.get("name"), "formula": s.get("formula"), "given": given, "result": _num(s.get("result")) if not isinstance(s.get("result"), (list, dict)) else compact(s.get("result")),
               "unit": s.get("unit"), "symbol": s.get("symbol")}
        if s.get("note"):
            row["note"] = s["note"]
        steps.append(row)
    part, page = _page(steps, a, 40)
    out = {"module": tr.get("module"), "for": ctx, "where": where, "method": tr.get("method"),
           "assumptions": tr.get("assumptions") or [], "references": tr.get("references") or [], "warnings": tr.get("warnings") or [],
           "steps": part, **page}
    return {k: v for k, v in out.items() if v not in ("", None)} if not where else out


def get_results(doc: Doc, a: dict) -> dict:
    r = _need_results(doc)
    toks = split_path(a.get("path") or "")
    if not toks:
        secs = [{"section": k, "kind": type(v).__name__, "size": len(v) if isinstance(v, (list, dict)) else None}
                for k, v in r.items() if not k.startswith("_") and k not in ("scene", "project")]
        cas = r.get("casings") or []
        return {**_results_note(doc), "sections": secs,
                "casings": [{"casing": i, "label": c.get("label"), "parts": [k for k in c if not k.startswith("_")]} for i, c in enumerate(cas)],
                "next": "get_results with a path, e.g. 'sizing' or 'casings.0.lateral'"}
    return {**_results_note(doc), **browse(r, toks, a)}


def get_bearings(doc: Doc, a: dict) -> dict:
    """Journal (THD) and thrust bearing results of one casing, the supports and the oil interface."""
    r = _need_results(doc)
    cas_all = r.get("casings") or []
    i = max(0, int(a.get("casing") or 1) - 1)
    if i >= len(cas_all):
        raise ToolError(f"No casing {i + 1} (the machine has {len(cas_all)})")
    c = cas_all[i]
    keep = ("model", "load_n", "unit_load_mpa", "eccentricity", "h_min_m", "babbitt_temperature_est_c", "babbitt_75_75_c", "babbitt_peak_c",
            "babbitt_pad", "power_loss_kw", "oil_flow_l_min", "oil_flow_required_l_min", "oil_out_c", "reynolds_number", "viscosity_pa_s",
            "kxx", "kxy", "kyx", "kyy", "cxx", "cxy", "cyx", "cyy", "converged")
    journal = []
    for name, b in (c.get("bearing_rated") or {}).items():
        row = {"bearing": name, **{k: _num(b.get(k)) for k in keep if k in b}}
        if "h_min_m" in row and row["h_min_m"] is not None:
            row["h_min_um"] = _num(b["h_min_m"] * 1e6)
            row.pop("h_min_m")
        if a.get("pads") and b.get("pads"):
            row["pads"] = [{k: _num(v) for k, v in p.items() if not k.startswith(("k_", "c_"))} for p in b["pads"]]
        journal.append(row)
    th = (c.get("thrust") or {}).get("film") or {}
    thrust = None
    if th:
        tk = ("load_kn", "capacity_kn", "load_fraction", "governs", "h_min_um", "babbitt_75_75_c", "babbitt_peak_c", "loss_kw", "unit_load_mpa")
        thrust = {"geometry": {k: _num(v) for k, v in th["geometry"].items() if not isinstance(v, dict)}, "sources": th["geometry"].get("sources"),
                  "limits": th.get("limits"), "active": {k: _num(th["active"].get(k)) for k in tk},
                  "reverse": {k: _num(th["reverse"].get(k)) for k in tk},
                  **{k: _num(th.get(k)) for k in ("loss_kw", "oil_flow_lpm", "oil_out_c")}}
    sup = (c.get("lateral") or {}).get("supports") or {}
    return {**_results_note(doc), "casing": i + 1, "journal": journal, "thrust": thrust,
            "supports": {k: _num(v) for k, v in sup.items()} if sup else None,
            "oil_interface": [{k: _num(v) for k, v in x.items()} for x in r.get("bearing_oil") or [] if x.get("casing", i) == i],
            "units": {"load_n": "N", "unit_load_mpa": "MPa", "h_min_um": "µm", "babbitt": "°C", "loss_kw": "kW", "oil_flow": "L/min",
                      "k": "N/m", "c": "N·s/m", "load_kn": "kN", "supports.k_n_m": "N/m", "supports.m_kg": "kg"},
            "next": "get_checklist (category Bearings), get_calculation_steps (module bearings)"}


def browse(r: Any, toks: list, a: dict) -> dict:
    """The value at a path of a result, short and paged, with the units of its keys."""
    v, real = resolve(r, toks)
    out: dict = {"path": _dotted(real)}
    if isinstance(v, dict):
        keys = [k for k in v if not str(k).startswith("_") and k not in ("scene",)]
        part, page = _page(keys, a, 40)
        sub = {k: v[k] for k in part}
        out["values"] = compact(sub)
        u = _units_of(sub)
        if u:
            out["units"] = u
        out.update(page)
    elif isinstance(v, list):
        part, page = _page(v, a, 20)
        out["items"] = compact(part, 1)
        if part and isinstance(part[0], dict):
            u = _units_of(part[0])
            if u:
                out["units"] = u
        out.update(page)
    else:
        out["value"] = _num(v)
        u = unit_of(real[-1]) if real else ""
        if u:
            out["unit"] = u
    out["units_rule"] = "units are in the key names (_bara, _c = °C, _mm, _m_s, _rpm, _kw, _pct …)"
    return out


def run_results(project: dict, level: str = "full") -> dict:
    """The analysis of a project (as the window's Run all) and its results as JSON (the engine's cache is shared with the app)."""
    from compsuite.api.app import _run_cached
    from compsuite.core.trace import jsonable
    from fastapi import HTTPException
    m = validate(project)
    try:
        return jsonable(_run_cached(m, level))
    except HTTPException as e:
        raise ToolError(str(e.detail)) from None


def run_key(project: dict) -> str:
    return json.dumps(project, sort_keys=True, default=str)


def run(doc: Doc, a: dict) -> dict:
    """File mode: the window runs itself (frontend ai.tsx)."""
    p = _need_project(doc)
    out: dict = {}
    case = a.get("case")
    if case not in (None, ""):
        book = p.get("case_book") or {}
        names = [c.get("name") for c in p.get("cases") or []]
        if book.get("bundle_analysis") and book.get("bundles"):
            b = book["bundles"][book.get("active_bundle") or 0]
            i = _case_ref(b.get("cases") or [], case)
            new = copy.deepcopy(p)
            new["case_book"]["active_case"] = i
            out = {"project": new, "what": f"made {b['cases'][i]['name']} the active case"}
            p = new
        elif names:
            _case_ref(p.get("cases") or [], case)   # checks it exists: every case is in the results
    if a.get("only_if_changed") and doc.results and not doc.stale and "project" not in out:
        return {"result": {"ran": False, "note": "Nothing changed since the last run."}}
    level = a.get("level") or "full"
    if (a.get("scope") or "analysis") == "all_cases":
        ra = runall_results(p)
        out["result"] = {"ran": "all_cases", **runall_brief(ra)}
        out["runall"] = ra
        return out
    res = run_results(p, level)
    out["results"] = res
    sub = Doc(project=p, results=res, mode=doc.mode)
    out["result"] = {"ran": level, **get_results_summary(sub, {})}
    return out


def runall_results(project: dict) -> dict:
    from compsuite.casebook.runall import run_all
    from compsuite.core.trace import jsonable
    m = validate(project)
    if not m.case_book.bundles:
        raise ToolError("Running every case needs a case book (import a datasheet: File › Import).")
    try:
        return jsonable(run_all(m, with_maps=False))
    except ValueError as e:
        raise ToolError(f"Run of all cases failed: {e}") from None


def runall_brief(ra: dict) -> dict:
    secs = ra.get("sections") or []
    rows = sum(len(s.get("cases") or []) for s in secs)
    feas = sum(1 for s in secs for c in s.get("cases") or [] if c.get("feasible"))
    checks = ra.get("checks") or []
    by: dict = {}
    for c in checks:
        by[str(c.get("status"))] = by.get(str(c.get("status")), 0) + 1
    return {"sections": len(secs), "case_rows": rows, "feasible": feas, "checks": by,
            "vendor": (ra.get("vendor_comparison") or {}).get("summary", {}).get("compared"),
            "next": "compare_with_vendor for the vendor comparison"}


def what_if(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    vals = a.get("values") or []
    if not isinstance(vals, list) or not vals:
        raise ToolError("values is needed: a list of values to try")
    if len(vals) > 8:
        raise ToolError("At most 8 values at a time")
    toks = split_path(a.get("path") or "")
    real = _real_for_set(p, toks)
    level = a.get("level") or "fast"
    base, _ = resolve(p, [str(x) for x in real])
    keys = ("speed_rpm", "impeller_diameter_mm", "tip_speed_m_s", "stages", "polytropic_efficiency", "shaft_power_kw",
            "driver_rating_kw", "discharge_temperature_c", "critical_speeds_rpm", "logdec_with_qa", "min_shaft_fatigue_safety")
    rows = []
    for v in [base] + list(vals):
        new = copy.deepcopy(p)
        _set_at(new, real, v)
        row: dict = {"value": _num(v)} if v is not base else {"value": _num(v), "now": True}
        try:
            r = run_results(new, level)
            s = r.get("summary") or {}
            row.update({k: (_num(s.get(k)) if not isinstance(s.get(k), list) else [_num(x) for x in s.get(k)]) for k in keys if k in s})
            row["checks"] = s.get("checklist")
            row["failing"] = [it.get("check") for it in (r.get("checklist") or {}).get("items", []) if it.get("status") == "fail"][:8]
            row["min_surge_margin"] = _num(min((op.get("surge_margin") for op in r.get("operating_points") or [] if op.get("surge_margin") is not None), default=None))
        except ToolError as e:
            row["error"] = str(e)
        rows.append(row)
    parent = resolve(p, [str(x) for x in real[:-1]])[0] if len(real) > 1 else p
    return {"path": _dotted(real), "unit": unit_of(real[-1], parent if isinstance(parent, dict) else None), "level": level, "rows": rows,
            "units": {k: unit_of(k) for k in keys if unit_of(k)}, "note": "The project was not changed. min_surge_margin is a fraction of the flow."}


# ---- cases and the case book
def list_cases(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    out: dict = {"cases": [{"case": i + 1, **{k: c.get(k) for k in ("name", "is_design", "suction_pressure_bara", "suction_temperature_c",
                                                                      "discharge_pressure_bara", "flow_value", "flow_unit", "polytropic_efficiency")}}
                           for i, c in enumerate(p.get("cases") or [])],
                 "units": {"suction_pressure_bara": "bara", "suction_temperature_c": "°C", "discharge_pressure_bara": "bara", "flow_value": "flow_unit"}}
    book = p.get("case_book") or {}
    if book.get("bundles"):
        out["case_book"] = {"active": {"bundle": (book.get("active_bundle") or 0) + 1, "section": (book.get("active_section") or 0) + 1,
                                       "case": (book.get("active_case") or 0) + 1}, "bundle_analysis": bool(book.get("bundle_analysis")),
                            "bundles": [{"bundle": i + 1, "name": b.get("name"), "mode": b.get("mode"), "sections": b.get("section_names"),
                                         "design_case": b.get("design_case"),
                                         "cases": [{"case": j + 1, "name": c.get("name"), "group": c.get("group"), "use": c.get("use"),
                                                    "vendor_values": sum(len(s.get("vendor") or {}) for s in c.get("sections") or [])}
                                                   for j, c in enumerate(b.get("cases") or [])]} for i, b in enumerate(book["bundles"])]}
    return out


def get_case(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    if a.get("bundle") in (None, ""):
        i = _case_ref(p.get("cases") or [], a.get("case"))
        c = p["cases"][i]
        return {"case": i + 1, "path": f"cases.{i}", **_with_units({k: v for k, v in c.items() if k != "gas"}),
                "gas": "the project gas" if not c.get("gas") else c["gas"]}
    bi, b = _bundle(p, a.get("bundle"))
    j = _case_ref(b.get("cases") or [], a.get("case"))
    c = b["cases"][j]
    secs = []
    for k, s in enumerate(c.get("sections") or []):
        name = (b.get("section_names") or [])[k] if k < len(b.get("section_names") or []) else f"Section {k + 1}"
        secs.append({"section": k + 1, "name": name, "path": f"case_book.bundles.{bi}.cases.{j}.sections.{k}",
                     **_with_units({x: y for x, y in s.items() if x not in ("components", "vendor")}),
                     "components_mol_pct": s.get("components") or {}, "vendor": _with_units(s.get("vendor") or {})})
    return {"bundle": bi + 1, "case": j + 1, "name": c.get("name"), "group": c.get("group"), "use": c.get("use"), "sections": secs}


def add_case(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    name = str(a.get("name") or "").strip()
    if not name:
        raise ToolError("name is needed")
    vals = a.get("values") or {}
    if not isinstance(vals, dict):
        raise ToolError("values is an object of field -> value")
    new = copy.deepcopy(p)
    if a.get("bundle") in (None, ""):
        lst = new.setdefault("cases", [])
        if any(str(c.get("name", "")).lower() == name.lower() for c in lst):
            raise ToolError(f"There is a case '{name}' already")
        base = copy.deepcopy(lst[_case_ref(lst, a["like"])]) if a.get("like") else copy.deepcopy(lst[0]) if lst else {}
        base.update({"is_design": False, "gas_note": base.get("gas_note", "")})
        base.update(vals)
        base["name"] = name
        lst.append(base)
        return _changed(doc, new, f"added case {name}", {"added": name, "case": len(lst), "path": f"cases.{len(lst) - 1}"})
    bi, _ = _bundle(new, a.get("bundle"))
    b = new["case_book"]["bundles"][bi]
    lst = b.setdefault("cases", [])
    if any(str(c.get("name", "")).lower() == name.lower() for c in lst):
        raise ToolError(f"Bundle {bi + 1} has a case '{name}' already")
    n = len(b.get("section_names") or [1])
    base = copy.deepcopy(lst[_case_ref(lst, a["like"])]) if a.get("like") else {"group": "", "use": True, "sections": [{} for _ in range(n)]}
    secs = vals.pop("sections", None) if isinstance(vals, dict) else None
    base.update(vals)
    base["name"] = name
    if isinstance(secs, list):
        base["sections"] = (base.get("sections") or [{} for _ in range(n)]) + [{}] * 0
        for k, s in enumerate(secs[:n]):
            if isinstance(s, dict):
                while len(base["sections"]) <= k:
                    base["sections"].append({})
                base["sections"][k] = {**base["sections"][k], **s}
    lst.append(base)
    return _changed(doc, new, f"added case {name} to {b.get('name')}", {"added": name, "bundle": bi + 1, "case": len(lst)})


def set_case(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    vals = a.get("values") or {}
    if not isinstance(vals, dict) or not vals:
        raise ToolError("values is needed: field -> value")
    if a.get("bundle") in (None, ""):
        i = _case_ref(p.get("cases") or [], a.get("case"))
        base = f"cases.{i}"
    else:
        bi, b = _bundle(p, a.get("bundle"))
        j = _case_ref(b.get("cases") or [], a.get("case"))
        base = f"case_book.bundles.{bi}.cases.{j}"
        if a.get("section") not in (None, ""):
            k = int(a["section"]) - 1
            if not 0 <= k < len(b["cases"][j].get("sections") or []):
                raise ToolError(f"No section {a['section']} in this case")
            base += f".sections.{k}"
    changes = [{"path": f"{base}.{k}", "value": v} for k, v in vals.items()]
    out = set_inputs(doc, {"changes": changes, "what": a.get("what") or f"changed case {a.get('case')}"})
    if any(k == "is_design" and v for k, v in vals.items()) and base.startswith("cases."):
        i = int(base.split(".")[1])     # one design case: the others lose the flag
        for k, c in enumerate(out["project"]["cases"]):
            if k != i:
                c["is_design"] = False
    return out


def delete_case(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    new = copy.deepcopy(p)
    if a.get("bundle") in (None, ""):
        lst = new.get("cases") or []
        if len(lst) < 2:
            raise ToolError("The project needs at least one operating case")
        i = _case_ref(lst, a.get("case"))
        gone = lst.pop(i)
        if gone.get("is_design"):
            lst[0]["is_design"] = True
        return _changed(doc, new, f"deleted case {gone.get('name')}", {"deleted": gone.get("name"), "cases_left": [c.get("name") for c in lst]})
    bi, _ = _bundle(new, a.get("bundle"))
    b = new["case_book"]["bundles"][bi]
    i = _case_ref(b.get("cases") or [], a.get("case"))
    gone = b["cases"].pop(i)
    book = new["case_book"]
    if (book.get("active_case") or 0) >= len(b["cases"]):
        book["active_case"] = max(0, len(b["cases"]) - 1)
    return _changed(doc, new, f"deleted case {gone.get('name')} of {b.get('name')}", {"deleted": gone.get("name"), "bundle": bi + 1})


VENDOR_KEYS = ("power_kw", "head_kj_kg", "eta_p_pct", "speed_rpm", "surge_flow_m3_h", "turndown_pct", "train_power_kw",
               "discharge_temperature_c", "inlet_flow_am3_h", "recycle_kg_h", "gas_power_kw", "driver_power_kw", "mass_flow_kg_h")


def set_vendor_data(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    vals = a.get("values") or {}
    if not isinstance(vals, dict) or not vals:
        raise ToolError("values is needed: key -> value, keys: " + ", ".join(VENDOR_KEYS))
    new = copy.deepcopy(p)
    bi, b = _bundle(new, a.get("bundle"))
    j = _case_ref(b.get("cases") or [], a.get("case"))
    k = int(a.get("section") or 1) - 1
    secs = b["cases"][j].setdefault("sections", [])
    if not 0 <= k < len(secs):
        raise ToolError(f"No section {k + 1} in case {b['cases'][j].get('name')} ({len(secs)} sections)")
    ven = secs[k].setdefault("vendor", {})
    rows = []
    for key, v in vals.items():
        if v is None:
            rows.append({"key": key, "old": ven.pop(key, None), "new": None})
            continue
        try:
            fv = float(v)
        except (TypeError, ValueError):
            raise ToolError(f"{key}: a number is needed, not {v!r}") from None
        if not math.isfinite(fv):
            raise ToolError(f"{key}: a finite number is needed")
        rows.append({"key": key, "old": ven.get(key), "new": fv, "unit": unit_of(key)})
        ven[key] = fv
    unknown = [r["key"] for r in rows if r["key"] not in VENDOR_KEYS]
    out = _changed(doc, new, f"set vendor data of {b['cases'][j].get('name')}",
                   {"bundle": bi + 1, "case": b["cases"][j].get("name"), "section": k + 1, "changed": rows})
    if unknown:
        out["result"]["note"] = f"Keys the comparison does not read: {', '.join(unknown)} (it reads {', '.join(VENDOR_KEYS[:7])})"
    return out


def _nonempty(d: dict) -> dict:
    return {k: v for k, v in d.items() if v not in (None, "", [], {}) and k != "source"}


def get_construction(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    bi, b = _bundle(p, a.get("bundle"))
    con, det = b.get("construction") or {}, b.get("construction_detail") or {}
    out = {"bundle": bi + 1, "name": b.get("name"), "mode": b.get("mode"), "construction": _with_units(_nonempty(con)),
           "detail": _with_units(_nonempty(det)), "empty_fields": [k for k, v in con.items() if v in (None, "", [], {}) and k != "source"]}
    try:
        from compsuite.casebook.construction import construction_use
        rows = construction_use(validate(p), bi)
        part, page = _page(rows, a, 60)
        out["use"] = part
        out["use_page"] = page
    except (ToolError, ValueError, KeyError, IndexError) as e:
        out["use"] = f"not available: {e}"
    return out


def set_construction(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    vals = a.get("values") or {}
    if not isinstance(vals, dict) or not vals:
        raise ToolError("values is needed: construction field -> value (get_construction)")
    bi, b = _bundle(p, a.get("bundle"))
    m = _model()
    con_f, det_f = set(m.Construction.model_fields), set(m.ConstructionDetail.model_fields)
    changes = []
    for k, v in vals.items():
        where = "construction" if k in con_f else "construction_detail" if k in det_f else None
        if where is None:
            raise ToolError(f"No construction field '{k}'. Fields: {', '.join(sorted((con_f | det_f) - {'source'}))}")
        changes.append({"path": f"case_book.bundles.{bi}.{where}.{k}", "value": v})
    return set_inputs(doc, {"changes": changes, "what": f"changed construction data of {b.get('name')}"})


def compare_with_vendor(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    _bundle(p, 1)
    ra = doc.runall or runall_results(p)
    vc = ra.get("vendor_comparison") or {}
    rows = vc.get("rows") or []
    if a.get("bundle") not in (None, ""):
        bi, _ = _bundle(p, a.get("bundle"))
        rows = [r for r in rows if r.get("bundle_index") == bi]
    st = str(a.get("status") or "").lower().strip()
    if st:
        rows = [r for r in rows if str(r.get("status")).lower() == st]
    keep = ("bundle", "section", "case", "item", "ours", "vendor", "unit", "diff", "diff_unit", "limit", "status", "basis")
    part, page = _page([{k: _num(r.get(k)) for k in keep} for r in rows], a)
    summ = vc.get("summary") or {}
    return {"summary": {k: summ.get(k) for k in ("compared", "within", "attention", "review", "worst")},
            "by_bundle": [{"bundle": x.get("bundle"), **{k: (x.get("summary") or {}).get(k) for k in ("compared", "within", "attention")}} for x in vc.get("bundles") or []],
            "rows": part, **page, "notes": vc.get("notes") or [],
            "status": "pass = within the tolerance, attention = outside it, review = we have no value to compare"}


def set_scope(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    bi, b = _bundle(p, a.get("bundle"))
    si = int(a.get("section") or 1) - 1
    if not 0 <= si < len(b.get("section_names") or []):
        raise ToolError(f"No section {si + 1} in bundle {bi + 1} ({len(b.get('section_names') or [])} sections)")
    from compsuite.casebook.convert import apply
    m = validate(p)
    if a.get("bundle_analysis") is not None:
        m.case_book.bundle_analysis = bool(a["bundle_analysis"])
    try:
        nm, notes = apply(m, bi, si)
    except (ValueError, IndexError) as e:
        raise ToolError(str(e)) from None
    new = nm.model_dump(mode="json")
    new["case_book"]["active_case"] = 0
    return {"result": {"bundle": bi + 1, "section": si + 1, "name": f"{b.get('name')} › {b['section_names'][si]}", "notes": notes,
                       "next": "run to analyse it"}, "project": new, "what": f"analysing {b.get('name')} › {b['section_names'][si]}"}


# ---- files
def downloads() -> Path:
    if os.environ.get("CENTRIFORGE_DOWNLOADS"):
        d = Path(os.environ["CENTRIFORGE_DOWNLOADS"])
    else:
        d = Path.home() / "Downloads"
        if not d.is_dir():
            from compsuite.core.paths import data_dir
            d = data_dir() / "Exports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def target(path: Optional[str], name: str, ext: str, overwrite: bool) -> Path:
    """Where a file goes: the path the user gave (with the right extension; never over a file unless overwrite), or a new
    name in Downloads."""
    if path:
        f = Path(os.path.expanduser(str(path)))
        if not f.is_absolute():
            raise ToolError("Give a full path (e.g. C:\\Users\\me\\Documents\\study.pdf), or leave path out for Downloads")
        if f.suffix.lower() != ext.lower():
            f = f.with_name(f.name + ext)
        if f.exists() and not overwrite:
            raise ToolError(f"{f} exists. Replace it only if the user said so (overwrite: true), or choose another path.")
        if not f.parent.is_dir():
            raise ToolError(f"The folder {f.parent} does not exist")
        return f
    safe = re.sub(r"[^\w .()-]+", "_", name).strip() or "CentriForge"
    f = downloads() / (safe if safe.lower().endswith(ext.lower()) else safe + ext)
    i = 2
    stem = f.name[: -len(ext)] if f.name.lower().endswith(ext.lower()) else f.stem
    while f.exists():
        f = f.with_name(f"{stem} ({i}){ext}")
        i += 1
    return f


def write_bytes(f: Path, data: bytes) -> str:
    tmp = f.with_name(f.name + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, f)
    return str(f)


def project_text(project: dict) -> str:
    return json.dumps({"format": "centriforge-project", "version": 1, "project": project}, indent=1)


def read_project(path: str) -> dict:
    f = Path(os.path.expanduser(str(path or "")))
    if not str(path or "").strip():
        raise ToolError("path is needed (the .cfproj file the user names)")
    if f.suffix.lower() not in (".cfproj", ".json"):
        raise ToolError("Only CentriForge project files (.cfproj) are opened")
    if not f.is_file():
        raise ToolError(f"No file {f}")
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ToolError(f"{f} could not be read as a project: {e}") from None
    p = d.get("project") if isinstance(d, dict) and d.get("format") == "centriforge-project" else d
    if not isinstance(p, dict):
        raise ToolError(f"{f} is not a CentriForge project")
    full = {**defaults(), **p}
    validate(full)
    return full


def new_project(doc: Doc, a: dict) -> dict:
    from compsuite.examples import EXAMPLES, blank
    ex = str(a.get("example") or "").strip()
    if ex:
        if ex not in EXAMPLES:
            raise ToolError(f"No example '{ex}'. Examples: {', '.join(EXAMPLES)}")
        p = EXAMPLES[ex]["build"]().model_dump(mode="json")
    else:
        p = blank(str(a.get("name") or "New compressor project")).model_dump(mode="json")
    if a.get("name") and ex:
        p["name"] = str(a["name"])
    return _open(doc, a, p, None, f"new project {p['name']}")


def open_project(doc: Doc, a: dict) -> dict:
    path = str(a.get("path") or "")
    p = read_project(path)
    return _open(doc, a, p, str(Path(os.path.expanduser(path)).resolve()), f"opened {Path(path).name}")


def _open(doc: Doc, a: dict, p: dict, path: Optional[str], what: str) -> dict:
    if doc.mode == "file":
        if doc.dirty and not a.get("discard"):
            raise ToolError("The project open has unsaved changes. Ask the user: save_project first, or discard: true.")
        return {"result": {"opened": p.get("name"), "file": path, "cases": [c.get("name") for c in p.get("cases") or []]},
                "open": {"project": p, "path": path}, "what": what}
    return {"result": {"opened": p.get("name"), "file": path, "where": "a new tab of the window (nothing open was changed)"},
            "ui": {"open": {"project": p, "path": path}}, "what": what}


def save_project(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    if not doc.file_path:
        raise ToolError("This project has no file yet: ask the user where to save it and use save_project_as with that path.")
    f = Path(doc.file_path)
    if f.suffix.lower() not in (".cfproj", ".json"):
        raise ToolError("The project's file is not a .cfproj file; use save_project_as")
    validate(p)
    write_bytes(f, project_text(p).encode("utf-8"))
    return {"result": {"saved": str(f)}, "ui": {"saved": str(f)}, "what": f"saved {f.name}"}


def save_project_as(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    if not a.get("path"):
        raise ToolError("path is needed: ask the user where to save the project (.cfproj)")
    f = target(str(a["path"]), "", ".cfproj", bool(a.get("overwrite")))
    validate(p)
    write_bytes(f, project_text(p).encode("utf-8"))
    return {"result": {"saved": str(f)}, "ui": {"saved": str(f)}, "what": f"saved as {f.name}"}


def _cd_name(resp, fallback: str) -> str:
    cd = resp.headers.get("content-disposition", "") if hasattr(resp, "headers") else ""
    m = re.search(r'filename="?([^";]+)"?', cd)
    return m.group(1) if m else fallback


def export_bytes(project: dict, kind: str, options: Optional[dict] = None) -> tuple[bytes, str]:
    """The file of an export, made by the same code as the window's Export buttons."""
    from fastapi import HTTPException
    from compsuite.ai.pages import page_export
    from compsuite.api import app as A
    m = validate(project)
    got = page_export(project, kind, options or {})
    if got is not None:
        return got
    stem = re.sub(r"[^\w-]+", "_", m.name)[:60] or "project"
    try:
        if kind.startswith("drawings."):
            fmt = kind.split(".")[1]
            r = A.drawing_export(fmt, A.DrawingReq(project=m, level="fast"))
            return r.body, _cd_name(r, f"{stem}_drawings.{fmt}")
        if kind.startswith("model3d."):
            fmt = kind.split(".")[1]
            r = A.model3d_export(fmt, A.Model3dReq(project=m, level="fast"))
            return r.body, _cd_name(r, f"{stem}_3D.{fmt}")
        if kind.startswith("casebook."):
            from compsuite.api.casebook import RunAllReq, report
            fmt = kind.split(".")[1]
            if not m.case_book.bundles:
                raise ToolError("The performance report of all cases needs a case book: import a datasheet first.")
            r = report(fmt, RunAllReq(project=project))
            return r.body, _cd_name(r, f"{stem}_performance_all_cases.{fmt}")
        if kind == "material-selection.pdf":
            r = A.export_material_report(A.RunRequest(project=m, level="full"))
            return r.body, _cd_name(r, f"{stem}_material_selection.pdf")
        if kind not in A.EXPORTS:
            raise ToolError(f"No export '{kind}'. Kinds: {', '.join(T.EXPORT_KINDS)}")
        r = A.export(kind, A.RunRequest(project=m, level="full"))
        body = r.body
        name = f"{stem}_rev{m.revision}_{kind}"
        return body, name
    except HTTPException as e:
        raise ToolError(str(e.detail)) from None


def export_file(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    kind = str(a.get("kind") or "")
    if kind not in T.EXPORT_KINDS:
        raise ToolError(f"kind is one of: {', '.join(T.EXPORT_KINDS)}")
    if a.get("options") is not None and not isinstance(a.get("options"), dict):
        raise ToolError("options is an object")
    data, name = export_bytes(p, kind, a.get("options"))
    ext = "." + name.rsplit(".", 1)[-1] if "." in name else "." + kind.rsplit(".", 1)[-1]
    f = target(a.get("path"), name, ext, bool(a.get("overwrite")))
    write_bytes(f, data)
    return {"result": {"exported": T.EXPORT_KINDS[kind], "file": str(f), "bytes": len(data)}, "ui": {"file": str(f)},
            "what": f"exported {T.EXPORT_KINDS[kind]}"}


def write_file(doc: Doc, a: dict) -> dict:
    """A file the window made (print preview PDF) written where the assistant asked (internal: _write)."""
    name, ext = str(a.get("name") or "CentriForge"), str(a.get("ext") or ".pdf")
    if ext not in (".pdf", ".png", ".svg", ".csv"):
        raise ToolError("Only PDF, PNG, SVG and CSV files are written this way")
    f = target(a.get("path"), name, ext, bool(a.get("overwrite")))
    write_bytes(f, base64.b64decode(a.get("b64") or ""))
    return {"result": {"file": str(f)}, "ui": {"file": str(f)}}


def open_in_datum_calc(doc: Doc, a: dict) -> dict:
    r = _need_results(doc)
    from compsuite.api.datum_calc import CalcReq, to_calc
    from fastapi import HTTPException
    p = doc.project or {}
    mod = str(a.get("module") or "").strip()
    if mod:
        _, tr, ctx = _find_trace(r, mod, a.get("index"))
        req = CalcReq(module=tr["module"], scope="page", traces=[tr], title=tr.get("method") or tr["module"],
                      project_name=p.get("name", ""), cases=[ctx if ctx != p.get("name") else ""])
    else:
        trs = walk_traces(r)
        req = CalcReq(module="all", scope="all", traces=[t[1] for t in trs], project_name=p.get("name", ""))
    try:
        out = to_calc(req)
    except HTTPException as e:
        raise ToolError(str(e.detail)) from None
    return {"result": {k: out.get(k) for k in ("app", "path", "paths", "opened", "steps", "translated")}, "ui": {"file": out.get("path")},
            "what": f"opened in {out.get('app')}"}


def open_in_datum_schema(doc: Doc, a: dict) -> dict:
    p = _need_project(doc)
    from compsuite.api.datum_schema import SchemaReq, open_schema
    from fastapi import HTTPException
    case = a.get("case")
    if case not in (None, ""):
        book = p.get("case_book") or {}
        if book.get("bundles"):
            names = [c.get("name") for b in book["bundles"] for c in b.get("cases") or []]
            s = str(case)
            case = names[int(s) - 1] if re.fullmatch(r"\d+", s) and 0 < int(s) <= len(names) else s
        else:
            case = p["cases"][_case_ref(p.get("cases") or [], case)]["name"]
    try:
        out = open_schema(SchemaReq(project=p, case=case or None, all=not case))
    except HTTPException as e:
        raise ToolError(str(e.detail)) from None
    return {"result": {k: v for k, v in out.items() if k in ("app", "path", "opened", "cases", "streams", "equipment")},
            "ui": {"file": out.get("path")}, "what": f"opened the train in {out.get('app')}"}


def undo(doc: Doc, a: dict) -> dict:
    if not doc.undo:
        raise ToolError("Nothing to undo")
    return {"result": {"undone": True, "undo_left": len(doc.undo) - 1}, "undo": True, "what": "undo"}


def redo(doc: Doc, a: dict) -> dict:
    if not doc.redo:
        raise ToolError("Nothing to redo")
    return {"result": {"redone": True, "redo_left": len(doc.redo) - 1}, "redo": True, "what": "redo"}


HANDLERS = {
    "project_summary": project_summary, "list_input_groups": list_input_groups, "get_inputs": get_inputs, "set_inputs": set_inputs,
    "list_examples": list_examples, "get_theory": get_theory, "run": run, "get_results_summary": get_results_summary,
    "get_checklist": get_checklist, "list_calculations": list_calculations, "get_calculation_steps": get_calculation_steps,
    "get_results": get_results, "get_bearings": get_bearings, "what_if": what_if, "list_cases": list_cases, "get_case": get_case, "add_case": add_case,
    "set_case": set_case, "delete_case": delete_case, "set_vendor_data": set_vendor_data, "get_construction": get_construction,
    "set_construction": set_construction, "compare_with_vendor": compare_with_vendor, "set_scope": set_scope,
    "new_project": new_project, "open_project": open_project, "save_project": save_project, "save_project_as": save_project_as,
    "export_file": export_file, "open_in_datum_calc": open_in_datum_calc, "open_in_datum_schema": open_in_datum_schema,
    "undo": undo, "redo": redo, "_write": write_file,
    "_runall_brief": lambda doc, a: {"ran": "all_cases", **runall_brief(doc.runall or {})},
}
INTERNAL = {"_write", "_runall_brief"}   # the window's own calls (link.py /api/ai/exec), never offered to the assistant

from compsuite.ai import pages as _pages  # noqa: E402  (the pages' tools use the helpers above)

HANDLERS.update(_pages.HANDLERS)


def call(doc: Doc, name: str, args: Optional[dict] = None) -> dict:
    """Runs one tool on a document; {"result", "project"?, "what"?, "ui"?, …}. Raises ToolError with what to do next."""
    a = args if isinstance(args, dict) else {}
    f = HANDLERS.get(name)
    if f is None or (doc.mode == "file" and T.WHERE.get(name) == "window"):
        raise ToolError(f"No tool '{name}'" + (" without the window" if T.WHERE.get(name) == "window" else ""))
    try:
        out = f(doc, a)
    except ToolError:
        raise
    except (ValueError, TypeError, KeyError, IndexError, AttributeError) as e:   # a bug or an odd input: an error, not a crash
        raise ToolError(f"{name} failed: {type(e).__name__}: {e}") from None
    return out if "result" in out else {"result": out}
