"""The compressor train as a Datum Schema process flow diagram (0.7.7): one ``.dschema`` file (Datum Schema's project file,
format 4: an SQLite database) with a PFD sheet per train, written in Datum Schema's own object / tag / attribute model and
drawn with the symbols of its own library (``crates/core/src/symbols.rs``). One-way copy: nothing comes back.

What is drawn, per train (a bundle of the case book, else the machine the project designs), left to right:
  feed battery limit -> suction scrubber -> section 1 -> intercooler -> knockout drum -> section 2 -> ... -> discharge cooler ->
  check valve -> discharge battery limit; anti-surge recycle valves (one loop per section or one round the train, as the project
  has them), the hot-gas bypass when the project's dynamic model has one, a liquid outlet or a side-stream inlet at a knockout
  drum where the net mass flow changes between sections, and one driver (and gearbox) for the train, on one shaft line under every casing.

Every piece of equipment and every stream is an object carrying its data in Datum Schema's attribute keys and SI base units:
sections (mass and inlet volume flow, polytropic head, efficiency, gas power, power at the coupling, speed), coolers (duty,
outlet temperature), vessels (operating pressure and temperature), drivers (power), and the streams (mass flow, volume flow,
pressure, temperature, density, enthalpy flow, molecular weight and the gas composition). The design case is the active case;
every other case is kept the way Datum Schema keeps cases ("~case:<case>:<key>" for its per-case keys, ``cases.rs``).

Assumptions (stated on the sheet and in the reply):
  * Pressures are gauge in Datum Schema: p_g = p_abs - the site barometer of the case book (1.01325 bar unless set).
  * The polytropic head is shown in metres of head as Datum Schema's "head" quantity asks: H[m] = H_p[J/kg] / g0.
  * Stream enthalpies come from CentriForge's gas model (Peng-Robinson, ideal-gas enthalpy from the same reference temperature for
    every component), so the enthalpy flows of streams of different compositions can be added; the heat balance Datum Schema checks
    at a piece of equipment is then the duty (coolers) or the gas power (sections).
  * The "power" of a section on the PFD is the gas power, the enthalpy rise of the gas it compresses (what a stream heat balance
    can check); the power at the coupling with the leakage, seal and bearing losses is the attribute "shaft_power".
  * A cooler cools to the next section's suction temperature at its suction pressure; the discharge cooler to the design basis'
    intercooler outlet temperature with its pressure drop (CentriForge holds no other value for it).
  * A drop of the net mass flow from one section to the next leaves the knockout drum as liquid (or a side draw: the case book
    cannot tell them apart); a rise enters as a side stream at the knockout drum, at its temperature and pressure. Their
    composition is the difference of the component molar flows, written only when every component comes out positive.
  * Recycle loops take dry gas after the cooler and its knockout drum and return to the section's own scrubber (cooled recycle);
    the overall loop takes gas after the discharge cooler back to the suction scrubber.
  * Several bundles of one case book are drawn as separate trains, one sheet each: the case book does not say whether they run in
    series, in parallel or as alternative bundles of one casing.
"""

from __future__ import annotations

import datetime as _dt
import json
import math
import os
import sqlite3
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from compsuite.core.units import G0

FORMAT = 4                       # Datum Schema project file format written (crates/core/src/model.rs FORMAT)
APPLICATION_ID = 1146308451      # PRAGMA application_id of a .dschema file
TARGET = "Datum Schema 0.11.25"  # the version whose reader the files were checked with
CASE_KEYS = ("flow", "mflow", "oper_p", "oper_t", "density", "viscosity", "press", "temp", "vfrac", "hflow", "head", "power", "duty",
             "dp_design", "relieving_rate", "relieving_t")   # cases.rs KEYS: the values Datum Schema keeps per case
MAX_CASES = 12                   # cases.rs normalize
TOL = 0.005                      # relative change of the net mass flow between sections taken as a liquid outlet / side stream

# Symbols of Datum Schema's library used here: ports (in the library's order, so a port index is its position) and the class
# the library gives objects drawn with them (classes.json).
SYMBOLS = {
    "battery_limit": (["in", "out"], "BatteryLimit"),
    "ko_drum": (["top", "bottom", "left upper", "left lower", "right upper", "right lower"], "Separator"),
    "comp_cent": (["suction", "discharge"], "CentrifugalCompressor"),
    "air_cooler": (["inlet", "outlet"], "AirCoolingSystem"),
    "check": (["in", "out"], "CheckValve"),
    "cv_pneu": (["in", "out", "signal"], "OperatedValve"),
    "motor": (["power"], "ElectricMotor"),
    "turbine": (["steam in", "exhaust"], "SteamTurbine"),
    "gas_turbine": (["air in", "exhaust", "fuel"], "GasTurbine"),
    "gearbox": ([], "Gearbox"),
}
DRIVERS = {"vfd_motor": ("motor", "M", "Electric motor (variable speed drive)"),
           "fixed_speed_motor_gearbox": ("motor", "M", "Electric motor, fixed speed"),
           "steam_turbine": ("turbine", "ST", "Steam turbine"), "gas_turbine": ("gas_turbine", "GT", "Gas turbine")}

USER_ATTRS = [  # attributes this file adds to Datum Schema's classes (Options > Classes there)
    ("Stream", "mw", "Molecular weight, kg/kmol", "", "number"),
    ("Stream", "comp_mol", "Composition, mol %", "", "text"),
    ("Stream", "other_cases", "Molecular weight in the other cases", "", "text"),
    ("Compressor", "mflow", "Mass flow", "mflow", "number"),
    ("Compressor", "shaft_power", "Power at the coupling (with losses)", "power", "number"),
    ("Compressor", "pratio", "Pressure ratio", "", "number"),
    ("Compressor", "casing", "Casing (one rotor)", "", "text"),
    ("Compressor", "other_cases", "Efficiency and speed in the other cases", "", "text"),
    ("Gearbox", "ratio", "Gear ratio", "", "number"),
]


# ------------------------------------------------------------------------------------------------------------- the train
@dataclass
class Fluid:
    """A stream in one case: mass flow (kg/s), T (K), P (Pa abs), composition (mol %), liquid part (mass flow kg/s and its
    composition) when it is two-phase; MW and properties filled by ``props``."""
    m: float
    T: float
    P: float
    comp: dict | None
    liq_m: float = 0.0
    liq_comp: dict | None = None
    liquid: bool = False          # the stream is all liquid (a knockout drum's outlet)
    note: str = ""


@dataclass
class Section:
    tag: str
    name: str
    casing: str
    case: dict = field(default_factory=dict)     # case -> {m, q, head, eta, gas_kw, shaft_kw, speed, T1, P1, T2, P2, comp}


@dataclass
class Train:
    title: str
    number: str
    series: int                                  # 1 -> tags 1xx
    cases: list[str]
    design: str
    sections: list[Section]
    casings: list[tuple[str, list[int]]]         # (casing tag, section indices)
    recycle: str                                 # "section" | "overall"
    hot_bypass: bool
    driver: str                                  # design basis driver type
    gear: bool
    gear_ratio: float | None
    driver_kw: dict                              # case -> power at the driver, kW
    net: dict                                    # case -> [net mass flow kg/s per section]
    rec: dict                                    # case -> [recycle kg/s per loop]
    cooler_out: dict                             # case -> [(T K, P Pa) after each cooler]
    baro: float                                  # bara
    notes: list[str] = field(default_factory=list)


def _f(v):
    return float(v) if isinstance(v, (int, float)) and math.isfinite(v) else None


def _comp(c: dict | None) -> dict | None:
    if not c:
        return None
    c = {k: float(v) for k, v in c.items() if v and float(v) > 0}
    t = sum(c.values())
    return {k: v * 100.0 / t for k, v in c.items()} if t > 0 else None


def _labels(names: list[str]) -> list[str]:
    """Case names as Datum Schema keeps them: no ':' (its per-case key separator), at most 30 characters, unique."""
    out, seen = [], set()
    for n in names:
        s = n.replace(":", "-").strip() or "Case"
        if len(s) > 30:      # cut at a word where one is near the limit
            cut = s[:30].rsplit(" ", 1)[0].rstrip(" -")
            s = cut if len(cut) >= 18 else s[:30]
        base, i = s, 2
        while s.lower() in seen:
            s = f"{base[:26]} ({i})"
            i += 1
        seen.add(s.lower())
        out.append(s)
    return out


def _gear(project) -> tuple[bool, float | None]:
    r = project.train.gear_ratio
    gear = project.design_basis.driver_type == "fixed_speed_motor_gearbox" or abs(r - 1.0) > 1e-9
    return gear, (r if abs(r - 1.0) > 1e-9 else None)


def _keep(cases: list[str], design: str, only: str | None) -> tuple[list[str], list[str]]:
    """The cases written (the design case first among them when it is kept; at most Datum Schema's 12) and those left out."""
    if only:
        return [c for c in cases if c == only], [c for c in cases if c != only]
    keep = [design] + [c for c in cases if c != design]
    return keep[:MAX_CASES], keep[MAX_CASES:]


def trains_from_casebook(project, run: dict, only: str | None = None) -> list[Train]:
    """One train per bundle of the case book, from a run of every case (casebook.runall.run_all)."""
    from compsuite.casebook.machine import complete_cases
    book, db = project.case_book, project.design_basis
    gear, ratio = _gear(project)
    out = []
    for bi, b in enumerate(book.bundles):
        secs = sorted((s for s in run["sections"] if s["bundle_index"] == bi), key=lambda s: s["section_index"])
        bu = next((x for x in run["bundles"] if x["bundle_index"] == bi), {})
        n = len(secs)
        if not n:
            continue
        comps = [{oc.name: s.components for _, s, oc in complete_cases(book, b, si)} for si in range(n)]
        rows = [{r["case"]: r for r in s["cases"]} for s in secs]
        notes = []
        complete = []
        for name in [r["case"] for r in secs[0]["cases"]]:
            rs = [rw.get(name) for rw in rows]
            need = ("mass_flow_kg_h", "suction_bara", "suction_c", "discharge_bara", "discharge_c", "head_kj_kg", "gas_power_kw")
            if all(r is not None and all(_f(r.get(k)) is not None for k in need) for r in rs):
                complete.append(name)
            else:
                notes.append(f"{name}: not drawn (the case does not run on every section of the bundle)")
        design = next((s.get("design_case") for s in secs if s.get("design_case") in complete), complete[0] if complete else None)
        if design is None:
            continue
        keep, dropped = _keep(complete, design, only)
        if not keep:
            continue
        if dropped and not only:
            notes.append(f"Datum Schema keeps at most {MAX_CASES} cases: left out {', '.join(dropped)}")
        series = bi + 1
        casing = f"K-{series}01"
        sections = []
        for si, s in enumerate(secs):
            tag = casing if n == 1 else f"{casing}-{si + 1}"
            sec = Section(tag, s["section"], casing)
            for c in keep:
                r = rows[si][c]
                sec.case[c] = {"m": r["mass_flow_kg_h"] / 3600, "q": (_f(r.get("q_am3_h")) or 0) / 3600 or None, "head": r["head_kj_kg"] * 1e3,
                               "eta": _f(r.get("eta_p_pct")), "gas_kw": r["gas_power_kw"], "shaft_kw": _f(r.get("power_kw")),
                               "speed": _f(r.get("speed_rpm")), "T1": r["suction_c"] + 273.15, "P1": r["suction_bara"] * 1e5,
                               "T2": r["discharge_c"] + 273.15, "P2": r["discharge_bara"] * 1e5, "comp": _comp(comps[si].get(c))}
            sections.append(sec)
        arr = (bu.get("recycle") or {}).get("arrangement", "section")
        bcase = {x["case"]: x for x in bu.get("cases", [])}
        net, rec, cool, drv = {}, {}, {}, {}
        for c in keep:
            rs = [rows[si][c] for si in range(n)]
            r_s = [(_f(r.get("recycle_kg_h")) or 0.0) / 3600 for r in rs]
            m_s = [r["mass_flow_kg_h"] / 3600 for r in rs]
            if arr == "overall":
                rr = max(r_s)
                rec[c] = [rr]
                net[c] = [m - rr for m in m_s]
            else:
                rec[c] = r_s
                net[c] = [m - x for m, x in zip(m_s, r_s)]
            cool[c] = [(rs[i + 1]["suction_c"] + 273.15, rs[i + 1]["suction_bara"] * 1e5) for i in range(n - 1)]
            cool[c].append((db.intercooler_outlet_temperature_c + 273.15, (rs[-1]["discharge_bara"] - db.intercooler_pressure_drop_bar) * 1e5))
            drv[c] = _f((bcase.get(c) or {}).get("driver_power_kw")) or sum(sec.case[c]["shaft_kw"] or 0 for sec in sections)
        g = (bu.get("train_power") or {}).get("gear", gear)
        out.append(Train(title=f"{b.name}: compressor train", number=f"PFD-{series}00", series=series, cases=keep, design=keep[0],
                         sections=sections, casings=[(casing, list(range(n)))], recycle=arr, hot_bypass=False, driver=db.driver_type,
                         gear=g, gear_ratio=ratio if g else None, driver_kw=drv, net=net, rec=rec, cooler_out=cool, baro=book.barometer_bara,
                         notes=notes + [f"Anti-surge: {(bu.get('recycle') or {}).get('why', 'one loop per section')}"]))
    return out


def train_from_design(project, res: dict, only: str | None = None) -> Train:
    """The machine the project designs (workflow.run_project): its sections and casings, each case on it."""
    from compsuite.casebook.machine import gas_of
    from compsuite.compression.process import schultz
    db = project.design_basis
    sz = res["sizing"]
    stage_casing = {i: ci for ci, idx in enumerate(sz.get("casings") or [list(range(sz["n_stages"]))]) for i in idx}
    ops = {o["case"]: o for o in res["operating_points"]}
    names = [c.name for c in project.cases]
    design = project.design_case().name
    notes = []
    ok = [c for c in names if ops.get(c) and ops[c].get("stages") and _f(ops[c].get("speed_rpm"))]
    for c in names:
        if c not in ok:
            notes.append(f"{c}: not drawn (the case has no operating point on the machine)")
    if design not in ok:
        raise ValueError("The design case has no operating point on the machine: run the design first")
    keep, dropped = _keep(ok, design, only)
    if not keep:
        raise ValueError(f"Case {only} has no operating point on the machine")
    if dropped and not only:
        notes.append(f"Datum Schema keeps at most {MAX_CASES} cases: left out {', '.join(dropped)}")
    # pieces: consecutive stages of one section in one casing
    st0 = ops[design]["stages"]
    pieces: list[tuple[int, int, list[int]]] = []
    for i, st in enumerate(st0):
        key = (stage_casing.get(i, 0), int(st.get("section", 0)))
        if pieces and pieces[-1][:2] == key:
            pieces[-1][2].append(i)
        else:
            pieces.append((key[0], key[1], [i]))
    ncas = max(p[0] for p in pieces) + 1
    casings = [(f"K-10{ci + 1}" if ncas < 10 else f"K-1{ci + 1:02d}", [k for k, p in enumerate(pieces) if p[0] == ci]) for ci in range(ncas)]
    n_sec = sz.get("n_sections", 1)
    sections = []
    for k, (ci, si, idx) in enumerate(pieces):
        cas = casings[ci][0]
        tag = cas if len(casings[ci][1]) == 1 else f"{cas}-{casings[ci][1].index(k) + 1}"
        name = f"Section {si + 1}" if n_sec > 1 else "Compressor"
        if sum(1 for p in pieces if p[1] == si) > 1:
            name += f" (stages {idx[0] + 1}-{idx[-1] + 1})"
        sections.append(Section(tag, name, cas))
    gear, ratio = _gear(project)
    net, rec, cool, drv = {}, {}, {}, {}
    for c in keep:
        op = ops[c]
        oc = next(x for x in project.cases if x.name == c)
        comp = _comp((oc.gas or project.gas).components)
        from compsuite.core.workflow import case_pseudo
        gas = gas_of(comp, project.gas.backend, case_pseudo(project, oc))
        m = float(op["mass_flow_kg_s"])
        r = (_f(op.get("recycle_kg_h")) or 0.0) / 3600
        sts = op["stages"]
        tot = 0.0
        for k, (_, _, idx) in enumerate(pieces):
            a, z = sts[idx[0]], sts[idx[-1]]
            T1, P1, T2, P2 = float(a["T_in"]), float(a["P_in"]), float(z["T_out"]), float(z["P_out"])
            sch = schultz(gas, T1, P1, T2, P2)
            dh = gas.h(T2, P2) - gas.h(T1, P1)
            gkw = m * dh / 1e3
            shaft = gkw * (1 + db.mechanical_loss_fraction)
            tot += shaft
            rho1 = gas.density(T1, P1)
            sections[k].case[c] = {"m": m, "q": m / rho1, "head": sch["head"], "eta": sch["eta_p"] * 100, "gas_kw": gkw, "shaft_kw": shaft,
                                   "speed": _f(op.get("speed_rpm")), "T1": T1, "P1": P1, "T2": T2, "P2": P2, "comp": comp}
        rec[c] = [r]
        net[c] = [m - r] * len(pieces)
        cool[c] = []
        for k in range(len(pieces) - 1):
            nx = sections[k + 1].case[c]
            cool[c].append((nx["T1"], nx["P1"]))
        last = sections[-1].case[c]
        cool[c].append((db.intercooler_outlet_temperature_c + 273.15, last["P2"] - db.intercooler_pressure_drop_bar * 1e5))
        drv[c] = tot * (1.015 if gear else 1.0)
    net_d = project.dynamics.get("network") if isinstance(project.dynamics, dict) else None
    hot = True if not net_d else any("hot" in str(x.get("label", "")).lower() for x in net_d.get("links", []))
    notes.append("Anti-surge: one loop round the machine (the design analysis recycles the same flow through every section)")
    if hot:
        notes.append("Hot-gas bypass from the last discharge to the suction scrubber, as in the project's dynamic model; closed in every case")
    # sections split between casings without a cooler: no cooler between pieces of the same section
    tr = Train(title=f"{project.name}: compressor train", number="PFD-100", series=1, cases=keep, design=keep[0], sections=sections,
               casings=casings, recycle="overall", hot_bypass=hot, driver=db.driver_type, gear=gear, gear_ratio=ratio, driver_kw=drv,
               net=net, rec=rec, cooler_out=cool, baro=project.case_book.barometer_bara, notes=notes)
    tr._cooled = [pieces[k][1] != pieces[k + 1][1] for k in range(len(pieces) - 1)] + [True]  # type: ignore[attr-defined]
    if drv and gear:
        tr.notes.append("Power at the driver = power at the coupling + gear losses (1.5 % of it, API 613 gear units)")
    return tr


# ------------------------------------------------------------------------------------------------------- properties
def _mw(comp: dict) -> float | None:
    from compsuite.casebook.convert import mw_of
    return mw_of(comp)


def _gas(comp: dict, backend: str = "pr"):
    from compsuite.casebook.machine import gas_of
    return gas_of(comp, backend)


def _diff(m_a: float, comp_a: dict, m_b: float, comp_b: dict) -> dict | None:
    """The composition (mol %) of what makes stream a into stream b (b - a, component molar flows), or None when a component
    comes out negative beyond rounding (the compositions do not close)."""
    from compsuite.thermo.components import COMPONENTS
    ma, mb = _mw(comp_a), _mw(comp_b)
    if not ma or not mb:
        return None
    na, nb = m_a / ma, m_b / mb
    keys = set(comp_a) | set(comp_b)
    d = {k: nb * comp_b.get(k, 0) / 100 - na * comp_a.get(k, 0) / 100 for k in keys}
    scale = max(abs(nb - na), 1e-12)
    if any(v < -0.002 * max(na, nb) * max(comp_a.get(k, 0), comp_b.get(k, 0)) / 100 - 1e-9 for k, v in d.items()):
        return None
    d = {k: max(v, 0.0) for k, v in d.items() if v > 1e-6 * scale and k in COMPONENTS}
    return _comp(d)


def props(f: Fluid, backend: str = "pr") -> dict:
    """mw, rho (kg/m3), h (J/kg) of a stream; a two-phase stream as its vapour and liquid parts; {} when the gas model fails."""
    try:
        if f.liquid:
            g = _gas(f.comp, backend)
            return {"mw": g.mw(), "rho": g.density(f.T, f.P, "liquid"), "h": g.h(f.T, f.P, "liquid"), "vfrac": 0.0}
        g = _gas(f.comp, backend)
        if f.liq_m <= 0 or not f.liq_comp:
            return {"mw": g.mw(), "rho": g.density(f.T, f.P), "h": g.h(f.T, f.P), "vfrac": 1.0}
        lq = _gas(f.liq_comp, backend)
        mg = f.m - f.liq_m
        h = (mg * g.h(f.T, f.P) + f.liq_m * lq.h(f.T, f.P, "liquid")) / f.m
        v = mg / g.density(f.T, f.P) + f.liq_m / lq.density(f.T, f.P, "liquid")
        mw = f.m / (mg / g.mw() + f.liq_m / lq.mw())
        return {"mw": mw, "rho": f.m / v, "h": h, "vfrac": mg / f.m}
    except Exception:  # noqa: BLE001 - a stream the gas model cannot evaluate keeps its flow, T and P only
        return {}


def mass_fractions(comp: dict) -> dict:
    from compsuite.thermo.components import COMPONENTS
    w = {k: v * COMPONENTS[k].mw for k, v in comp.items() if k in COMPONENTS}
    t = sum(w.values())
    return {k: v / t for k, v in w.items()} if t > 0 else {}


def comp_name(k: str) -> str:
    from compsuite.thermo.components import COMPONENTS
    from compsuite.thermo.pseudo import PREFIX
    if k.startswith(PREFIX):
        return k[len(PREFIX):].strip()[:40]
    return (COMPONENTS[k].name if k in COMPONENTS else k)[:40].replace(":", "-")


# ----------------------------------------------------------------------------------------------------------- the file
class Doc:
    """The Datum Schema project being written: one id sequence for sheets, nodes, objects, items, lines and notes (model.rs)."""

    def __init__(self, name: str):
        self.name = name
        self.next = 1
        self.nodes, self.objects, self.sheets, self.items, self.lines, self.notes, self.drawings = [], {}, [], [], [], [], {}
        pl, un, ar = self.id(), self.id(), self.id()
        self.nodes = [(pl, 0, "plant", "Plant 1"), (un, pl, "unit", "Compression"), (ar, un, "area", "Area 1")]
        self.area = ar
        self.sheet = 0

    def id(self) -> int:
        i = self.next
        self.next += 1
        return i

    def obj(self, cls: str, tag: str = "", data: dict | None = None) -> int:
        i = self.id()
        self.objects[i] = {"id": i, "uid": str(uuid.uuid4()), "class": cls, "tag": tag, "node": self.area, "data": dict(data or {})}
        return i

    def item(self, sym: str, x: float, y: float, rot: int = 0, tag: str = "", data: dict | None = None) -> int:
        o = self.obj(SYMBOLS[sym][1], tag, data)
        i = self.id()
        self.items.append({"id": i, "sheet": self.sheet, "obj": o, "sym": sym, "x": round(x, 2), "y": round(y, 2), "rot": rot, "flip": 0,
                           "scale": 1.0, "link": 0, "base": ""})
        return i

    def obj_of(self, item: int) -> dict:
        return self.objects[next(x["obj"] for x in self.items if x["id"] == item)]

    def port(self, item: int, name: str) -> dict:
        sym = next(x["sym"] for x in self.items if x["id"] == item)
        return {"at": "port", "item": item, "port": SYMBOLS[sym][0].index(name)}

    def line(self, a: tuple, b: tuple, data: dict | None = None, kind: str = "major", pts: list | None = None) -> int:
        """A process line from port a to port b (flow a -> b); its own stream object (one stream per line)."""
        o = self.obj("Stream", "", data) if kind in ("major", "minor", "utility") else 0
        i = self.id()
        self.lines.append({"id": i, "sheet": self.sheet, "kind": kind, "a": self.port(*a), "b": self.port(*b),
                           "pts": [[round(x, 2), round(y, 2)] for x, y in (pts or [])], "flip": False, "obj": o})
        return i

    def note(self, x: float, y: float, text: str) -> None:
        self.notes.append({"id": self.id(), "sheet": self.sheet, "kind": "note", "x": round(x, 2), "y": round(y, 2), "w": 0.0, "h": 0.0,
                           "text": text[:4000], "to": [0.0, 0.0]})

    def shaft(self, pts: list) -> None:
        d = self.drawings.setdefault(self.sheet, {"layers": [{"name": "Shafts", "show": True, "lock": False}], "shapes": []})
        d["shapes"].append({"id": len(d["shapes"]) + 1, "layer": 0, "g": {"k": "l", "p": [[round(x, 2), round(y, 2)] for x, y in pts], "closed": False},
                            "s": {"stroke": 0, "w": 0.7}})

    def write(self, path: Path, meta: dict) -> None:
        c = sqlite3.connect(str(path))
        try:
            c.executescript(SQL)
            c.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            for k, v in meta.items():
                c.execute("INSERT INTO meta VALUES (?, ?)", (k, v))
            c.execute("INSERT INTO meta VALUES ('next', ?)", (str(self.next),))
            c.executemany("INSERT INTO nodes VALUES (?, ?, ?, ?)", self.nodes)
            for o in self.objects.values():
                c.execute("INSERT INTO objects VALUES (?, ?, ?, ?, ?)", (o["id"], o["uid"], o["class"], o["tag"], o["node"]))
                for k, v in sorted(o["data"].items()):
                    if v is None or (isinstance(v, float) and not math.isfinite(v)):
                        continue
                    num, txt = (float(v), None) if isinstance(v, (int, float)) and not isinstance(v, bool) else (None, str(v))
                    c.execute("INSERT INTO attributes VALUES (?, ?, ?, ?)", (o["id"], k, num, txt))
            for pos, s in enumerate(self.sheets):
                c.execute("INSERT INTO sheets VALUES (?, ?, ?)", (s["id"], pos, json.dumps(s)))
                if s["id"] in self.drawings:
                    c.execute("INSERT INTO drawings VALUES (?, ?)", (s["id"], json.dumps(self.drawings[s["id"]])))
            for it in self.items:
                c.execute("INSERT INTO items VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                          (it["id"], it["sheet"], it["obj"], it["sym"], it["x"], it["y"], it["rot"], it["flip"], it["scale"], it["link"], it["base"]))
            for ln in self.lines:
                c.execute("INSERT INTO lines VALUES (?, ?, ?, ?)", (ln["id"], ln["sheet"], ln["obj"], json.dumps(ln)))
            for n in self.notes:
                c.execute("INSERT INTO notes VALUES (?, ?, ?)", (n["id"], n["sheet"], json.dumps(n)))
            c.commit()
        finally:
            c.close()


SQL = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE nodes (id INTEGER PRIMARY KEY, parent INTEGER NOT NULL, level TEXT NOT NULL, name TEXT NOT NULL);
CREATE TABLE objects (id INTEGER PRIMARY KEY, uid TEXT NOT NULL, class TEXT NOT NULL, tag TEXT NOT NULL, node INTEGER NOT NULL);
CREATE TABLE attributes (object INTEGER NOT NULL, name TEXT NOT NULL, number REAL, text TEXT, PRIMARY KEY (object, name));
CREATE TABLE sheets (id INTEGER PRIMARY KEY, position INTEGER NOT NULL, sheet TEXT NOT NULL);
CREATE TABLE items (id INTEGER PRIMARY KEY, sheet INTEGER NOT NULL, object INTEGER NOT NULL, symbol TEXT NOT NULL, x REAL NOT NULL, y REAL NOT NULL, rot INTEGER NOT NULL, flip INTEGER NOT NULL, scale REAL NOT NULL, link INTEGER NOT NULL, base TEXT NOT NULL DEFAULT '');
CREATE TABLE lines (id INTEGER PRIMARY KEY, sheet INTEGER NOT NULL, object INTEGER NOT NULL, line TEXT NOT NULL);
CREATE TABLE underlays (sheet INTEGER PRIMARY KEY, draw TEXT NOT NULL, rest TEXT NOT NULL DEFAULT '');
CREATE TABLE drawings (sheet INTEGER PRIMARY KEY, drawing TEXT NOT NULL);
CREATE TABLE snapshots (sheet INTEGER NOT NULL, rev TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY (sheet, rev));
CREATE TABLE notes (id INTEGER PRIMARY KEY, sheet INTEGER NOT NULL, note TEXT NOT NULL);
CREATE TABLE issues (seq INTEGER PRIMARY KEY, object INTEGER NOT NULL, rev TEXT NOT NULL, status TEXT NOT NULL, date TEXT NOT NULL, issued_by TEXT NOT NULL, note TEXT NOT NULL, snapshot TEXT NOT NULL);
CREATE TABLE history (seq INTEGER PRIMARY KEY, time INTEGER NOT NULL, user TEXT NOT NULL, what TEXT NOT NULL, object INTEGER NOT NULL, uid TEXT NOT NULL, name TEXT NOT NULL, old TEXT NOT NULL, new TEXT NOT NULL);
CREATE VIEW object_attributes AS SELECT o.tag, o.class, a.name, coalesce(a.number, a.text) AS value FROM objects o JOIN attributes a ON a.object = o.id;
"""


# --------------------------------------------------------------------------------------------------- per-case values
class Values:
    """Per-case values of the objects: the active (design) case in the plain keys, the others as "~case:<case>:<key>" for the
    keys Datum Schema keeps per case (cases.rs KEYS); other keys hold the active case only."""

    def __init__(self, cases: list[str], labels: list[str], active: str):
        self.cases, self.labels, self.active = cases, dict(zip(cases, labels)), active

    def put(self, obj: dict, case: str, key: str, val) -> None:
        if val is None or (isinstance(val, float) and not math.isfinite(val)):
            return
        if isinstance(val, float):
            val = float(f"{val:.6g}")
        if case == self.active:
            obj["data"][key] = val
        elif key in CASE_KEYS:
            obj["data"][f"~case:{self.labels[case]}:{key}"] = val


def _num(v, nd=1):
    return "-" if v is None else f"{v:,.{nd}f}"


# ------------------------------------------------------------------------------------------------------------ the sheet
def draw_train(doc: Doc, tr: Train, vals: Values, comps: list[str], backend: str) -> dict:
    """One PFD sheet with the train; returns counts for the reply."""
    sid = doc.id()
    doc.sheet = sid
    today = _dt.date.today().strftime("%d-%b-%y")
    doc.sheets.append({"id": sid, "number": tr.number, "title": tr.title[:120], "size": "A1", "rev": "", "date": today, "scale": "NTS",
                       "revs": [], "legend": False, "underlay": None, "pfd": True, "snaps": [], "clouds": "", "status": ""})
    n = len(tr.sections)
    S = tr.series
    cooled = getattr(tr, "_cooled", [True] * n)
    baro = tr.baro * 1e5
    stream_no = [0]

    def gauge(P):
        return P - baro

    # ---------------------------------------------------------------- layout (mm on an A1 sheet, y down)
    y_main, yc = 236.0, 214.0
    seq = [("bl", None, 4), ("V", 0, 20)]
    for i in range(n):
        seq.append(("K", i, 16))
        if i < n - 1:
            if cooled[i]:
                seq += [("E", i, 40), ("V", i + 1, 20)]
        else:
            seq += [("E", i, 40), ("CK", None, 8), ("bl2", None, 4)]
    x_lo, x_hi = 70.0, 780.0
    wsum = sum(w for *_, w in seq)
    gap = min(62.0, max(26.0, (x_hi - x_lo - wsum) / (len(seq) - 1)))
    span = wsum + gap * (len(seq) - 1)
    x = x_lo + max(0.0, (x_hi - x_lo - span) / 2)
    pos = {}
    for kind, i, w in seq:
        pos[(kind, i)] = x + w / 2
        x += w + gap

    # ---------------------------------------------------------------- equipment
    drum_of = {}            # section index -> its suction drum item
    k_items, e_items = {}, {}
    feed = doc.item("battery_limit", pos[("bl", None)], y_main)
    for (kind, i), xx in pos.items():
        if kind == "V":
            tag = f"V-{S}{i + 1:02d}"
            svc = "Suction scrubber" if i == 0 else f"Knockout drum, {tr.sections[i].name} suction"
            drum_of[i] = doc.item("ko_drum", xx, y_main + 8, 0, tag, {"service": svc})
        elif kind == "K":
            sec = tr.sections[i]
            k_items[i] = doc.item("comp_cent", xx, yc, 0, sec.tag, {"service": sec.name, "casing": sec.casing, "type": "Centrifugal"})
        elif kind == "E":
            last = i == n - 1
            tag = f"E-{S}{i + 1:02d}"
            e_items[i] = doc.item("air_cooler", xx, yc + 5, 0, tag, {"service": "Discharge cooler" if last else f"Intercooler after {tr.sections[i].name}",
                                                                     "tube_fluid": "Process gas"})
    ck = doc.item("check", pos[("CK", None)], yc)
    prod = doc.item("battery_limit", pos[("bl2", None)], yc)

    # one driver (and gearbox) for the train: one shaft line under every casing (tandem casings on one string)
    y_s = y_main + 72
    dsym, dpre, dname = DRIVERS.get(tr.driver, DRIVERS["vfd_motor"])
    xs = [pos[("K", i)] for _, idx in tr.casings for i in idx]
    x0 = min(xs) - (52 if tr.gear else 30)
    num = f"{S}01"
    cas_tags = ", ".join(cas for cas, _ in tr.casings)
    d = doc.item(dsym, x0, y_s, 0, f"{dpre}-{num}", {"service": f"Driver of {cas_tags}"[:40], "type": dname})
    drivers = [d]
    pts = [(x0 + 6, y_s)]
    if tr.gear:
        doc.item("gearbox", x0 + 24, y_s, 0, f"GB-{num}", {"service": f"Gearbox, {cas_tags}"[:40], "ratio": tr.gear_ratio})
        doc.shaft([(x0 + 6, y_s), (x0 + 16, y_s)])
        pts = [(x0 + 32, y_s)]
    doc.shaft(pts + [(max(xs), y_s)])
    for xx in xs:
        doc.shaft([(xx, yc + 22), (xx, y_s)])     # from below the section's tag and data

    # ---------------------------------------------------------------- streams
    def stream(a, b, name, per_case: dict, phase="Vapour", kind="major", pts=None):
        """per_case: case -> Fluid."""
        stream_no[0] += 1
        o_line = doc.line(a, b, {"number": str(S * 100 + stream_no[0]), "name": name[:13], "service": name, "phase": phase}, kind, pts)
        obj = doc.objects[doc.lines[-1]["obj"]]
        others = []
        for c in tr.cases:
            f = per_case.get(c)
            if f is None:
                continue
            pr = props(f, backend) if f.comp else {}
            vals.put(obj, c, "mflow", f.m)
            vals.put(obj, c, "temp", f.T)
            vals.put(obj, c, "press", gauge(f.P))
            if pr:
                vals.put(obj, c, "density", pr["rho"])
                vals.put(obj, c, "flow", f.m / pr["rho"])
                vals.put(obj, c, "hflow", f.m * pr["h"])
                vals.put(obj, c, "vfrac", pr["vfrac"])
            if c == vals.active:
                if pr:
                    obj["data"]["mw"] = round(pr["mw"], 3)
                    if 0 < pr["vfrac"] < 1:
                        obj["data"]["phase"] = "Two-phase"
                    elif pr["vfrac"] == 0:
                        obj["data"]["phase"] = "Liquid"
                tot = f.comp
                if f.liq_m > 0 and f.liq_comp and pr:
                    wg, wl = mass_fractions(f.comp), mass_fractions(f.liq_comp)
                    mg = f.m - f.liq_m
                    w = {k: (mg * wg.get(k, 0) + f.liq_m * wl.get(k, 0)) / f.m for k in set(wg) | set(wl)}
                    tot = None
                else:
                    w = mass_fractions(f.comp) if f.comp else {}
                for k, v in sorted(w.items(), key=lambda kv: -kv[1]):
                    if v > 0:
                        obj["data"][f"x:{comp_name(k)}"] = round(v, 6)
                        if comp_name(k) not in comps:
                            comps.append(comp_name(k))
                if tot:
                    obj["data"]["comp_mol"] = ", ".join(f"{comp_name(k)} {v:.3g}" for k, v in sorted(tot.items(), key=lambda kv: -kv[1]))
                if f.note:
                    obj["data"]["note"] = f.note
            elif pr:
                others.append(f"{vals.labels[c]} {pr['mw']:.2f}")
        if others:
            obj["data"]["other_cases"] = "; ".join(others)
        return o_line

    sec = tr.sections
    C = tr.cases

    def st(c, i):
        return sec[i].case[c]

    def comp_after(c, i):       # composition entering section i
        return st(c, i)["comp"]

    # feed and the suction of each section
    stream((feed, "out"), (drum_of[0], "left upper"), "Feed gas",
           {c: Fluid(tr.net[c][0], st(c, 0)["T1"], st(c, 0)["P1"], comp_after(c, 0)) for c in C})
    liquid_streams = 0
    side_streams = 0
    for i in range(n):
        # drum (if any) -> section i
        if i in drum_of:
            stream((drum_of[i], "top"), (k_items[i], "suction"), f"{sec[i].tag} in",
                   {c: Fluid(st(c, i)["m"], st(c, i)["T1"], st(c, i)["P1"], comp_after(c, i)) for c in C})
        # section i discharge
        nxt_cooled = cooled[i] if i < n - 1 else True
        if nxt_cooled:
            stream((k_items[i], "discharge"), (e_items[i], "inlet"), f"{sec[i].tag} out",
                   {c: Fluid(st(c, i)["m"], st(c, i)["T2"], st(c, i)["P2"], comp_after(c, i)) for c in C})
        else:
            stream((k_items[i], "discharge"), (k_items[i + 1], "suction"), f"{sec[i].tag} out",
                   {c: Fluid(st(c, i)["m"], st(c, i)["T2"], st(c, i)["P2"], comp_after(c, i)) for c in C})
            continue
        # cooler i
        e_obj = doc.obj_of(e_items[i])
        cool_out: dict = {}
        liq: dict = {}
        side: dict = {}
        for c in C:
            T, P = tr.cooler_out[c][i]
            s_i = st(c, i)
            if i < n - 1:
                dn = tr.net[c][i + 1] - tr.net[c][i]
                ref = max(tr.net[c][i], 1e-9)
                nx = comp_after(c, i + 1)
                if dn < -TOL * ref:
                    lc = _diff(tr.net[c][i + 1], nx, tr.net[c][i], s_i["comp"]) if s_i["comp"] and nx else None
                    liq[c] = Fluid(-dn, T, P, lc, liquid=True,
                                   note="" if lc else "Composition not derived: the case book's compositions do not close round the drum")
                    if lc:
                        cool_out[c] = Fluid(s_i["m"], T, P, nx, liq_m=-dn, liq_comp=lc)
                    else:
                        cool_out[c] = Fluid(s_i["m"], T, P, s_i["comp"])
                elif dn > TOL * ref:
                    sc = _diff(tr.net[c][i], s_i["comp"], tr.net[c][i + 1], nx) if s_i["comp"] and nx else None
                    side[c] = Fluid(dn, T, P, sc, note="" if sc else "Composition not derived: the case book's compositions do not close round the drum")
                    cool_out[c] = Fluid(s_i["m"], T, P, s_i["comp"])
                else:
                    cool_out[c] = Fluid(s_i["m"], T, P, s_i["comp"])
            else:
                cool_out[c] = Fluid(s_i["m"], T, P, s_i["comp"])
            # duty = enthalpy flow in - out (heat removed), from the same gas model as the streams
            hin = props(Fluid(s_i["m"], s_i["T2"], s_i["P2"], s_i["comp"]), backend) if s_i["comp"] else {}
            hout = props(cool_out[c], backend) if cool_out[c].comp else {}
            duty = s_i["m"] * hin["h"] - cool_out[c].m * hout["h"] if hin and hout else None
            vals.put(e_obj, c, "duty", duty)
            if c == vals.active:
                e_obj["data"].update({"tube_t_in": round(s_i["T2"], 3), "tube_t_out": round(T, 3), "tube_p": round(gauge(s_i["P2"]), 1),
                                      "tube_dp": round(s_i["P2"] - P, 1), "tube_flow": round(s_i["m"], 5)})
        # cooler outlet
        if i < n - 1:
            two = any(f.liq_m > 0 for f in cool_out.values())
            stream((e_items[i], "outlet"), (drum_of[i + 1], "left upper"), f"E-{S}{i + 1:02d} out", cool_out, "Two-phase" if two else "Vapour",
                   pts=[(pos[("V", i + 1)] - 16, yc), (pos[("V", i + 1)] - 16, y_main)])
            d_obj = doc.obj_of(drum_of[i + 1])
            for c in C:
                T, P = tr.cooler_out[c][i]
                vals.put(d_obj, c, "oper_p", gauge(P))
                vals.put(d_obj, c, "oper_t", T)
            if any(f.m > 0 for f in liq.values()):
                y_l = y_main + 56
                bl = doc.item("battery_limit", pos[("V", i + 1)], y_l, 1)
                stream((drum_of[i + 1], "bottom"), (bl, "in"), f"V-{S}{i + 2:02d} liquid",
                       {c: liq.get(c, Fluid(0.0, *tr.cooler_out[c][i], None, liquid=True)) for c in C}, "Liquid", "minor")
                liquid_streams += 1
            if any(f.m > 0 for f in side.values()):
                bl = doc.item("battery_limit", pos[("V", i + 1)] + 22, y_main - 58, 1)
                stream((bl, "out"), (drum_of[i + 1], "right upper"), f"Side stream {i + 1}",
                       {c: side.get(c, Fluid(0.0, *tr.cooler_out[c][i], None)) for c in C})
                side_streams += 1
        else:
            prod_flow = {c: Fluid(tr.net[c][-1], *tr.cooler_out[c][-1], st(c, n - 1)["comp"]) for c in C}
            stream((e_items[i], "outlet"), (ck, "in"), f"E-{S}{n:02d} out", prod_flow)
            stream((ck, "out"), (prod, "in"), "Product gas", prod_flow)
    d_obj = doc.obj_of(drum_of[0])
    for c in C:
        vals.put(d_obj, c, "oper_p", gauge(st(c, 0)["P1"]))
        vals.put(d_obj, c, "oper_t", st(c, 0)["T1"])

    # ---------------------------------------------------------------- anti-surge recycle (cooled), hot-gas bypass
    loops = []
    if tr.recycle == "overall":
        loops.append((n - 1, 0))
    else:
        loops = [(i, i) for i in range(n) if (i == n - 1 or cooled[i])]
    for li, (src, dst) in enumerate(loops):
        # take-off: the dry gas after the cooler of section src (its knockout drum, else the discharge cooler outlet)
        if src < n - 1:
            take = (drum_of[src + 1], "top")
            x_take = pos[("V", src + 1)]
        else:
            take = (e_items[src], "outlet")
            x_take = pos[("E", src)] + 20
        x_ret = pos[("V", dst)]
        y_r = yc - 62 - 16 * (li % 2)
        tag = f"FV-{S}{src + 1:02d}" if tr.recycle != "overall" else f"FV-{S}01"
        v = doc.item("cv_pneu", (x_take + x_ret) / 2, y_r, 2, tag, {"service": "Anti-surge recycle", "fail": "FO"})
        flows_a, flows_b = {}, {}
        for c in C:
            r = tr.rec[c][li] if li < len(tr.rec[c]) else 0.0
            T, P = tr.cooler_out[c][src]
            if src < n - 1:
                T, P = st(c, src + 1)["T1"], st(c, src + 1)["P1"]
                comp = comp_after(c, src + 1)
            else:
                comp = st(c, src)["comp"]
            flows_a[c] = Fluid(r, T, P, comp)
            P1 = st(c, dst)["P1"]
            T2 = T
            try:   # through the valve at constant enthalpy (Joule-Thomson cooling)
                if comp:
                    g = _gas(comp, backend)
                    T2 = g.T_from_hP(g.h(T, P), P1, T)
            except Exception:  # noqa: BLE001
                T2 = T
            flows_b[c] = Fluid(r, T2, P1, comp)
            vals.put(doc.obj_of(v), c, "dp_design", P - P1)
        lbl = "Recycle" + (f" {src + 1}" if len(loops) > 1 else "")
        stream(take, (v, "in"), lbl, flows_a)
        stream((v, "out"), (drum_of[dst], "left lower"), lbl + " ret", flows_b,
               pts=[(x_ret - 26, y_r), (x_ret - 26, y_main + 16)])
    if tr.hot_bypass:
        hv = doc.item("cv_pneu", (pos[("V", 0)] + pos[("K", n - 1)]) / 2, yc - 34, 2, f"HV-{S}01",
                      {"service": "Hot-gas bypass", "fail": "FC"})
        z = {c: Fluid(0.0, st(c, n - 1)["T2"], st(c, n - 1)["P2"], st(c, n - 1)["comp"]) for c in C}
        z2 = {c: Fluid(0.0, st(c, n - 1)["T2"], st(c, 0)["P1"], st(c, n - 1)["comp"]) for c in C}
        stream((k_items[n - 1], "discharge"), (hv, "in"), "Hot bypass", z)
        stream((hv, "out"), (drum_of[0], "right lower"), "Hot bypass ret", z2)

    # ---------------------------------------------------------------- data of the sections and the drivers
    for i, s in enumerate(sec):
        o = doc.obj_of(k_items[i])
        others = []
        for c in C:
            d = s.case[c]
            vals.put(o, c, "mflow", d["m"])
            vals.put(o, c, "flow", d["q"])
            vals.put(o, c, "head", d["head"] / G0)
            vals.put(o, c, "power", d["gas_kw"] * 1e3)
            if c == vals.active:
                o["data"].update({"efficiency": round(d["eta"], 2) if d["eta"] else None, "speed": round(d["speed"]) if d["speed"] else None,
                                  "shaft_power": round(d["shaft_kw"] * 1e3, 1) if d["shaft_kw"] else None,
                                  "pratio": round(d["P2"] / d["P1"], 4), "oper_p": round(gauge(d["P1"]), 1), "oper_t": round(d["T1"], 3),
                                  "driver": dname.split(" (")[0].split(",")[0]})
            else:
                others.append(f"{vals.labels[c]}: {_num(d['eta'])} %, {_num(d['speed'], 0)} rpm")
        o["data"] = {k: v for k, v in o["data"].items() if v is not None}
        if others:
            o["data"]["other_cases"] = "; ".join(others)
    for d in drivers:
        o = doc.obj_of(d)
        for c in C:
            vals.put(o, c, "power", (tr.driver_kw.get(c) or 0) * 1e3 or None)

    # ---------------------------------------------------------------- notes
    shown = vals.labels[tr.design]
    lines = [f"{tr.title} - from CentriForge, case {shown} shown"
             + (" (the design case; the others: Process > Cases)." if len(C) > 1 else " (this case only).")]
    lines += [f"Pressures gauge (site barometer {tr.baro:.4g} bar a). Head in metres = polytropic head / g. Section power = gas power; "
              f"power at the coupling with losses in the section's data.",
              "Coolers cool to the next section's suction; the discharge cooler to the design basis outlet temperature. "
              "Recycle valves closed unless the case recycles."]
    lines += tr.notes
    doc.note(40.0, 40.0, "\n".join(lines))
    return {"sheet": tr.number, "sections": n, "streams": stream_no[0], "cases": [vals.labels[c] for c in C], "liquid_outlets": liquid_streams,
            "side_streams": side_streams, "recycle": tr.recycle, "hot_bypass": tr.hot_bypass}


# ---------------------------------------------------------------------------------------------------------- the entry
def trains(project, case: str | None = None, run: dict | None = None, design: dict | None = None) -> list[Train]:
    """The trains of a project: the case book's bundles when it has any (run: casebook.runall.run_all), else the designed
    machine (design: workflow.run_project). ``case``: write that case only."""
    if project.case_book.bundles:
        if run is None:
            from compsuite.casebook.runall import run_all
            from compsuite.core.trace import jsonable
            run = jsonable(run_all(project, with_maps=False))
        return trains_from_casebook(project, run, case)
    if design is None:
        from compsuite.core.workflow import run_project
        design = run_project(project, level="fast")
    return [train_from_design(project, design, case)]


def build(project, case: str | None = None, run: dict | None = None, design: dict | None = None) -> tuple[bytes, dict]:
    """The .dschema file of the project's compressor train(s) and a summary {sheets, cases, components, notes, format}."""
    trs = trains(project, case, run, design)
    if not trs:
        raise ValueError("Nothing to draw: no case runs on the machine" + (f" (case {case})" if case else ""))
    doc = Doc(project.name or "CentriForge")
    all_cases: list[str] = []
    for t in trs:
        for c in t.cases:
            if c not in all_cases:
                all_cases.append(c)
    labels = _labels(all_cases)
    if len(labels) > MAX_CASES:
        labels = labels[:MAX_CASES]
    active = trs[0].design
    vals = Values(all_cases[:MAX_CASES], labels, active)
    comps: list[str] = []
    backend = project.gas.backend
    sheets = [draw_train(doc, t, vals, comps, backend) for t in trs]
    settings = {
        "cases": labels, "case": vals.labels[active], "components": comps[:40],
        "user_attrs": [{"class": c, "attr": {"key": k, "label": lab, "q": q, "type": ty, "choices": [], "dexpi": "", "required": False,
                                             "group": "CentriForge", "from": ""}} for c, k, lab, q, ty in USER_ATTRS],
        "labels": [{"class": "Compressor", "keys": ["power"]}, {"class": "HeatExchanger", "keys": ["duty"]}, {"class": "Driver", "keys": ["power"]}],
    }
    r = project.report
    meta = {"format": str(FORMAT), "app": f"CentriForge (written for {TARGET})", "name": (project.name or "CentriForge")[:120], "units": "SI",
            "title": json.dumps({"company": r.company, "project": project.name, "client": r.client, "unit": "Compression", "by": r.prepared_by,
                                 "checked": r.checked_by, "approved": r.approved_by, "extra": {"Source": "CentriForge"}}),
            "settings": json.dumps(settings), "symbols": "[]", "comments": "[]", "bin": "[]", "virtual": "[]"}
    fd, tmp = tempfile.mkstemp(suffix=".dschema")
    os.close(fd)
    os.unlink(tmp)
    try:
        doc.write(Path(tmp), meta)
        data = Path(tmp).read_bytes()
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    notes = [n for t in trs for n in t.notes]
    return data, {"sheets": sheets, "cases": labels, "active": vals.labels[active], "components": comps, "format": FORMAT, "target": TARGET,
                  "objects": len(doc.objects), "items": len(doc.items), "lines": len(doc.lines), "notes": notes}
