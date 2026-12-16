"""The drawings of a between-bearing machine, made from the geometry model (results["geometry"]) and the rotor:
general arrangement, cross-section, rotor, stator and the nozzle schedule. Each returns a Layout of views and tables.

Model coordinates are mm: z along the shaft from the coupling end, y up (or x across in the plan view).
"""

from __future__ import annotations

import math

from shapely.geometry import box as sbox
from shapely.ops import unary_union

from compsuite.drawings import detail as D
from compsuite.drawings.sheet import Layout, Pen, Table, View, clamp_round

TITLES = {"gad": "General arrangement", "section": "Cross-section", "rotor": "Rotor", "stator": "Stator (diaphragms and flow path)",
          "assembly": "Rotor-stator assembly", "impeller": "Impeller", "nozzles": "Nozzle schedule"}
PAGE_TITLES = {"rotor": ["Rotor assembly", "Shaft"]}
TITLES_TYPES = {"stator": "Stator (suction cover, volute)", "assembly": "Rotor-stator assembly"}     # overhung and integrally geared
CODES = {"gad": "GA-001", "section": "XS-001", "rotor": "RT-001", "stator": "ST-001", "assembly": "AS-001", "impeller": "IM-001",
         "nozzles": "NZ-001"}


def _f(x, n=0):
    return f"{x:,.{n}f}".replace(",", " ")


def _mat(x) -> str:
    if isinstance(x, dict):
        return str(x.get("key") or x.get("name") or "-")
    return str(getattr(x, "key", None) or getattr(x, "name", None) or x or "-")


class M:
    """Everything the drawings need, in mm."""

    def __init__(self, project, res, pinion: dict | None = None):
        g = dict(res["geometry"])
        cas = res["casings"][0]
        self.speed = res["sizing"]["speed_rpm"]
        if pinion:                                             # one pinion of an integrally geared machine
            g["outline"] = pinion["outline"]
            g["_gas_path"] = pinion.get("_gas_path")
            g["stages"] = [s for s in g["stages"] if s.get("pinion") == pinion["pinion"]]
            g["rotor_model"] = pinion["rotor_model"]
            self.speed = pinion["speed_rpm"]
        self.pin = pinion
        self.p, self.res, self.g = project, res, g
        self.c = g["casing"]
        self.ro, self.imps = g.get("rotor_model") or cas["rotor"], cas["impellers"]["impellers"]
        self.secs = [{**s, "z0": s["z0_m"] * 1e3, "z1": s["z1_m"] * 1e3, "od": s["od_m"] * 1e3} for s in self.ro["sections"]]
        self.z_end = max(s["z1"] for s in self.secs)
        self.OD, self.ID = self.c["outer_diameter_mm"], self.c["inner_diameter_mm"]
        self.z0, self.z1 = self.c["z0_mm"], self.c["z1_mm"]
        self.Hc = clamp_round(self.OD / 2 + 150, 50)          # shaft centre height above the baseplate top
        self.tb = 200.0                                       # baseplate depth
        self.dj = self.ro["journal_diameter_m"] * 1e3
        self.Lj = self.ro["journal_length_m"] * 1e3
        self.bz = [z * 1e3 for z in self.ro["bearing_z_m"]]
        self.shaft_mat, self.imp_mat = _mat(cas.get("_shaft_material")), _mat(cas.get("_imp_mat"))
        self.base = (min(-180.0, self.bz[0] - 250), max(self.z_end + 120, self.bz[1] + 250))
        self.bw = self.OD / 2 + 250                           # baseplate half width
        for n in g["nozzles"]:
            n["fl"] = n["bore_mm"] + 2 * max(60.0, 0.35 * n["bore_mm"])    # flange outside diameter (approximate)
            n["h"] = 1.4 * n["bore_mm"]

    def nozzle_side(self, n) -> int:
        o = (n.get("orientation") or "Top").lower()
        return -1 if o.startswith("bot") or o.startswith("down") else 1

    def mass(self):
        return self.g["masses"]["total_kg"]


def _shaft_runs(m: M):
    """Merge adjacent rotor sections of the same diameter."""
    runs = []
    for s in m.secs:
        if runs and abs(runs[-1]["od"] - s["od"]) < 0.5:
            runs[-1]["z1"] = s["z1"]
        else:
            runs.append({"z0": s["z0"], "z1": s["z1"], "od": s["od"], "label": s["label"]})
    return runs


def _shaft_outline(pen: Pen, m: M, layer="VISIBLE", z_lo=-1e9, z_hi=1e9):
    for r in _shaft_runs(m):
        a, b = max(r["z0"], z_lo), min(r["z1"], z_hi)
        if b > a:
            pen.rect(a, -r["od"] / 2, b, r["od"] / 2, layer)


# --------------------------------------------------------------------------------------------- general arrangement
def gad(m: M, first: bool) -> Layout:
    c, g = m.c, m.g
    top = m.OD / 2 + max((n["h"] + 0.15 * n["fl"] for n in g["nozzles"] if m.nozzle_side(n) > 0), default=0)
    bot = -(m.Hc + m.tb)
    barrel = c["type"] == "barrel"
    pull = 0.95 * (m.z1 - m.z0) if barrel else 0

    def elevation(pen: Pen):
        pen.line((m.base[0] - 60, 0), (max(m.base[1], m.z1 + pull) + 60, 0), "CENTRE")
        pen.rect(m.z0, -m.OD / 2, m.z1, m.OD / 2)
        th = c["end_cover_mm"]
        pen.line((m.z0 + th, -m.OD / 2), (m.z0 + th, m.OD / 2), "THIN")
        pen.line((m.z1 - th, -m.OD / 2), (m.z1 - th, m.OD / 2), "THIN")
        _shaft_outline(pen, m, z_hi=m.z0)
        _shaft_outline(pen, m, z_lo=m.z1)
        for zb in m.bz:                                   # bearing housings
            hh = 0.75 * m.dj + 60
            pen.rect(zb - m.Lj / 2 - 40, -hh, zb + m.Lj / 2 + 40, hh)
            pen.rect(zb - m.Lj / 2 - 60, -m.Hc, zb + m.Lj / 2 + 60, -hh, "THIN")
        dc = m.ro["coupling_diameter_m"] * 1e3 * 1.8      # coupling hub
        pen.rect(-110, -dc / 2, 0, dc / 2, "THIN")
        pen.text((-55, dc / 2 + 40), "Coupling", 2.2)
        for zf in (m.z0 + 0.12 * (m.z1 - m.z0), m.z1 - 0.12 * (m.z1 - m.z0)):   # casing feet at the centre line
            pen.rect(zf - 80, -m.Hc, zf + 80, -0.35 * m.OD)
        pen.rect(m.base[0], -m.Hc - m.tb, m.base[1], -m.Hc)
        for i, n in enumerate(g["nozzles"]):
            sd = m.nozzle_side(n)
            y0, y1 = sd * m.OD / 2 * math.cos(math.asin(min(n["bore_mm"] / m.OD, 0.99))), sd * (m.OD / 2 + n["h"])
            pen.poly([(n["z_mm"] - n["bore_mm"] / 2, y0), (n["z_mm"] - n["bore_mm"] / 2, y1)])
            pen.poly([(n["z_mm"] + n["bore_mm"] / 2, y0), (n["z_mm"] + n["bore_mm"] / 2, y1)])
            ft = 0.12 * n["fl"] + 20
            npart = next((p for p in g.get("parts", []) if p.features.get("nozzle", {}).get("mark") == f"N{i + 1}"), None)
            if npart:                                     # flanged branch from the parts: neck, weld neck, flange; bolt holes hidden
                nf = npart.features["nozzle"]
                bi = n["bore_mm"] / 2                     # outside view: the branch filled across its bore
                D.draw_geom(pen, unary_union([npart.poly, sbox(n["z_mm"] - bi, nf["r_base"], n["z_mm"] + bi, nf["r_top"])]), sd)
                for x in (-bi, bi):
                    pen.line((n["z_mm"] + x, sd * nf["r_base"]), (n["z_mm"] + x, sd * nf["r_top"]), "HIDDEN")
                for x in (-nf["bolt_circle_mm"] / 2, nf["bolt_circle_mm"] / 2):
                    pen.line((n["z_mm"] + x, sd * (nf["r_top"] - nf["t_mm"])), (n["z_mm"] + x, sd * nf["r_top"]), "HIDDEN")
                y1, ft = sd * nf["r_top"], 0.0
            else:
                pen.rect(n["z_mm"] - n["fl"] / 2, y1, n["z_mm"] + n["fl"] / 2, y1 + sd * ft)
            pen.line((n["z_mm"], y1 + sd * (ft + 30)), (n["z_mm"], y0), "CENTRE")
            yb = y1 + sd * (ft + 7 * pen.s)
            pen.circle((n["z_mm"], yb), 3.5 * pen.s, "THIN")
            pen.text((n["z_mm"], yb), f"N{i + 1}", 2.8)
        for zl in (m.z0 + 0.3 * (m.z1 - m.z0), m.z1 - 0.3 * (m.z1 - m.z0)):   # lifting points
            pen.poly([(zl - 40, m.OD / 2), (zl, m.OD / 2 + 70), (zl + 40, m.OD / 2)], "THIN", True)
        pen.text((m.z0 + 0.3 * (m.z1 - m.z0), m.OD / 2 + 70 + 4 * pen.s), "LP", 2.2)
        if barrel:
            pen.rect(m.z1, -m.ID / 2, m.z1 + pull, m.ID / 2, "HIDDEN")
            pen.text((m.z1 + pull / 2, 0.25 * m.ID), "Bundle withdrawal space", 2.5)
        zg = g["masses"]["casing_cog_z_mm"]                # centre of gravity
        pen.circle((zg, 0), 4 * pen.s, "MARK")
        pen.text((zg, -6 * pen.s), "CoG", 2.2)
        lvl = (top - m.OD / 2) / pen.s + 14
        for k, n in enumerate(sorted(g["nozzles"], key=lambda n: n["z_mm"])):
            pen.dim((m.z0, m.OD / 2), (n["z_mm"], m.OD / 2), lvl + 7 * k)
        pen.dim((m.z0, m.OD / 2), (m.z1, m.OD / 2), lvl + 7 * len(g["nozzles"]))
        pen.dim((m.base[0], -m.Hc - m.tb), (m.base[1], -m.Hc - m.tb), -10)
        pen.dim((m.base[0], -m.Hc), (m.base[0], 0), -12, vertical=True)
        pen.dim((m.base[0], -m.Hc - m.tb), (m.base[0], top), -24, vertical=True)
        pen.dim((m.bz[0], -m.Hc - m.tb), (m.bz[1], -m.Hc - m.tb), -18)

    def plan(pen: Pen):
        pen.line((m.base[0] - 60, 0), (max(m.base[1], m.z1 + pull) + 60, 0), "CENTRE")
        pen.rect(m.base[0], -m.bw, m.base[1], m.bw, "THIN")
        pen.rect(m.z0, -m.OD / 2, m.z1, m.OD / 2)
        _shaft_outline(pen, m, z_hi=m.z0)
        _shaft_outline(pen, m, z_lo=m.z1)
        for zb in m.bz:
            pen.rect(zb - m.Lj / 2 - 60, -(0.75 * m.dj + 80), zb + m.Lj / 2 + 60, 0.75 * m.dj + 80)
        cp = next((p for p in g.get("parts", []) if p.features.get("split_bolts")), None)
        if cp:                                            # horizontal split flange and its bolts
            sb = cp.features["split_bolts"]
            for sx in (-1, 1):
                pen.rect(m.z0, sx * m.OD / 2, m.z1, sx * sb["y"] + sx * 1.2 * sb["d_mm"], "VISIBLE")
                for zb in sb["z"]:
                    pen.circle((zb, sx * sb["y"]), sb["d_mm"] / 2)
            pen.text((m.z0 + 0.5 * (m.z1 - m.z0), sb["y"] + 1.2 * sb["d_mm"] + 5 * pen.s), f"Split flange: {2 * sb['n_per_side']} x M{sb['d_mm']:.0f}", 2.2)
        for n in g["nozzles"]:
            if m.nozzle_side(n) > 0:
                pen.circle((n["z_mm"], 0), n["fl"] / 2)
                pen.circle((n["z_mm"], 0), n["bore_mm"] / 2, "THIN")
                pen.line((n["z_mm"], -n["fl"] / 2 - 40), (n["z_mm"], n["fl"] / 2 + 40), "CENTRE")
        bolts = [(m.base[0] + 80, -m.bw + 80), (m.base[1] - 80, -m.bw + 80), (m.base[0] + 80, m.bw - 80), (m.base[1] - 80, m.bw - 80),
                 ((m.base[0] + m.base[1]) / 2, -m.bw + 80), ((m.base[0] + m.base[1]) / 2, m.bw - 80)]
        for b in bolts:
            pen.circle(b, 18, "VISIBLE")
        pen.dim((m.base[0] + 80, -m.bw + 80), (m.base[1] - 80, -m.bw + 80), -80 / pen.s - 8)
        pen.dim((m.base[1], -m.bw), (m.base[1], m.bw), 10, vertical=True)
        pen.dim((m.base[1] - 80, -m.bw + 80), (m.base[1] - 80, m.bw - 80), (80 / pen.s) + 22, vertical=True)
        pen.text(((m.base[0] + m.base[1]) / 2, -m.bw + 40), f"{len(bolts)} anchor bolts", 2.2)

    def end(pen: Pen):
        pen.line((-m.bw - 60, 0), (m.bw + 60, 0), "CENTRE")
        pen.line((0, bot - 40), (0, top + 40), "CENTRE")
        pen.circle((0, 0), m.OD / 2)
        nde = [s for s in m.secs if s["z0"] >= m.z1]
        if nde:
            pen.circle((0, 0), max(s["od"] for s in nde) / 2)
        pen.rect(-m.bw, -m.Hc - m.tb, m.bw, -m.Hc)
        for sx in (-1, 1):
            pen.rect(sx * (m.OD / 2 - 40), -m.Hc, sx * (m.OD / 2 + 80), 0, "VISIBLE")
        for n in g["nozzles"]:
            sd = m.nozzle_side(n)
            y0, y1 = sd * m.OD / 2 * 0.9, sd * (m.OD / 2 + n["h"])
            pen.poly([(-n["bore_mm"] / 2, y0), (-n["bore_mm"] / 2, y1)], "HIDDEN")
            pen.poly([(n["bore_mm"] / 2, y0), (n["bore_mm"] / 2, y1)], "HIDDEN")
            pen.rect(-n["fl"] / 2, y1, n["fl"] / 2, y1 + sd * (0.12 * n["fl"] + 20), "HIDDEN")
        pen.dim((-m.bw, -m.Hc - m.tb), (m.bw, -m.Hc - m.tb), -10)
        pen.dim((m.bw, -m.Hc), (m.bw, 0), 10, vertical=True)

    ext = (m.base[0] - 80, max(m.base[1], m.z1 + pull) + 80)
    v_el = View("Elevation", ext[0], bot, ext[1], top + 180, elevation, (30, 10, 22, 18 + 7 * (len(g["nozzles"]) + 2)))
    v_pl = View("Plan", ext[0], -m.bw, ext[1], m.bw, plan, (10, 34, 24, 10))
    v_end = View("View from the non-drive end", -m.bw - 60, bot, m.bw + 60, top + 60, end, (10, 18, 18, 10))
    # ISO 128: first angle puts the plan below the elevation and the view from the right on its left; third angle the reverse
    rows = [[v_end, v_el], [v_pl]] if first else [[v_pl], [v_el, v_end]]
    noz = Table("Nozzles", [("Mark", 12), ("Service", 44), ("Size", 14), ("Class", 14), ("Facing", 14), ("Orient.", 16), ("Pos. z mm", 18)],
                [[f"N{i + 1}", n["service"], f"{n['nps_in']}\"", n["class"], (n.get("vendor") or {}).get("facing") or "RF", n.get("orientation") or "Top",
                  _f(n["z_mm"] - m.z0)] for i, n in enumerate(g["nozzles"])])
    ms, sz = g["masses"], m.res["sizing"]
    data = Table("Data", [("Item", 52), ("Value", 38)], [
        ["Casing", "Barrel (radial split)" if barrel else "Horizontally split"], ["Arrangement", g["arrangement"].replace("_", "-")],
        ["Impellers", str(len(g["stages"]))], ["Rated speed", f"{_f(sz['speed_rpm'])} rpm"], ["Shaft power", f"{_f(sz['shaft_power_kw'])} kW"],
        ["Design pressure / temp.", f"{c['design_pressure_bara']:g} bara / {c['design_temperature_c']:g} °C"],
        ["Rotor mass", f"{_f(ms['rotor_kg'])} kg"], ["Bundle mass", f"{_f(ms['bundle_kg'])} kg"], ["Total mass (approx.)", f"{_f(ms['total_kg'])} kg"],
        ["CoG from casing DE face", f"{_f(ms['casing_cog_z_mm'] - m.z0)} mm"], ["Shaft centre height", f"{_f(m.Hc)} mm"]])
    notes = Table("Notes", [("", 120)], [["Dimensions in mm. Preliminary arrangement from CentriForge sizing."],
                                         ["Nozzle positions from the casing drive-end face."],
                                         ["Foundation loads and anchor bolts to be confirmed by the vendor."]])
    return Layout(rows, [noz, data, notes], target=20)


# ---------------------------------------------------------------------------------------------------------- rotor
def rotor(m: M, first: bool) -> Layout:
    runs = _shaft_runs(m)
    rmax = max(s["D2_mm"] for s in m.g["stages"]) / 2
    imp_shapes = [s for s in m.g["outline"] if s["layer"] == "IMPELLER"]

    def draw(pen: Pen):
        pen.line((-60, 0), (m.z_end + 60, 0), "CENTRE")
        _shaft_outline(pen, m)
        for s in imp_shapes:
            for sgn in (1, -1):
                pen.poly([(z, sgn * r) for z, r in s["pts"]], "VISIBLE", True)
        tc = next((s for s in m.secs if s["label"] == "Thrust collar"), None)
        if tc:
            dcol = 1.9 * m.dj
            pen.rect(tc["z0"] + 10, -dcol / 2, tc["z1"] - 10, dcol / 2)
        # chain of lengths below, overall length, diameters above
        yb = -rmax
        for i, r in enumerate(runs):
            pen.dim((r["z0"], -r["od"] / 2), (r["z1"], -r["od"] / 2), -(rmax - r["od"] / 2) / pen.s - 8 - (6 if i % 2 else 0))
        pen.dim((runs[0]["z0"], yb), (runs[-1]["z1"], yb), -24)
        for i, r in enumerate(runs):
            if (r["z1"] - r["z0"]) / pen.s > 4:
                zc = (r["z0"] + r["z1"]) / 2
                pen.dim((zc, -r["od"] / 2), (zc, r["od"] / 2), 0, vertical=True, prefix="%%c")
        for zb, lab in zip(m.bz, ("Journal DE", "Journal NDE")):
            pen.text((zb, rmax + 12 * pen.s), lab, 2.2)
            for dz in (-(m.Lj / 2 + 40), m.Lj / 2 + 40):
                pen.poly([(zb + dz, m.dj / 2), (zb + dz, m.dj / 2 + 6 * pen.s)], "MARK")
        zi = [s["z_center_mm"] for s in m.g["stages"]]
        for zc, lab in ((min(zi), "BP1"), (max(zi), "BP2")):              # balance planes at the outermost impellers
            pen.poly([(zc, rmax + 2 * pen.s), (zc, rmax + 7 * pen.s)], "MARK")
            pen.text((zc, rmax + 9 * pen.s), lab, 2.2)
        pen.dim((m.bz[0], rmax), (m.bz[1], rmax), 22 + 6)

    v = View("Rotor assembly", -80, -rmax, m.z_end + 80, rmax, draw, (14, 20, 34, 34))
    rows = [[x["label"], _f(x["mass_kg"], 1), _f(x["z_m"] * 1e3)] for x in m.ro["masses"]]
    shaft_kg = m.g["masses"]["rotor_kg"] - sum(x["mass_kg"] for x in m.ro["masses"])
    tot = m.g["masses"]["rotor_kg"]
    cog = (sum(x["mass_kg"] * x["z_m"] * 1e3 for x in m.ro["masses"]) + shaft_kg * m.z_end / 2) / max(tot, 1e-9)
    rows += [["Shaft", _f(shaft_kg, 1), _f(m.z_end / 2)], ["Total rotor", _f(tot, 1), _f(cog)]]
    t1 = Table("Masses", [("Item", 40), ("Mass kg", 22), ("z mm", 22)], rows)
    t2 = Table("Data", [("Item", 44), ("Value", 40)], [
        ["Shaft material", str(m.shaft_mat)], ["Impeller material", str(m.imp_mat)],
        ["Shaft at impellers", f"%%c{_f(m.ro['shaft_diameter_impellers_m'] * 1e3)} mm"], ["Journals", f"%%c{_f(m.dj)} x {_f(m.Lj)} mm"],
        ["Bearing span", f"{_f(m.ro['bearing_span_m'] * 1e3)} mm"], ["Rated speed", f"{_f(m.speed)} rpm"],
        ["Balance planes", "BP1, BP2 (API 617)"], ["Probe locations", "Marked at each journal"]])
    return Layout([[v]], [t1, t2], target=5)


# ------------------------------------------------------------------------------------------------ nozzle schedule
def nozzles(m: M, first: bool) -> Layout:
    g, c = m.g, m.c
    rows = [[f"N{i + 1}", n["service"], f"{n['nps_in']}\"", n["class"], (n.get("vendor") or {}).get("facing") or "RF",
             n.get("orientation") or "Top", _f(n["bore_mm"]), _f(n["flow_m3_h"]), f"{n['velocity_m_s']:.1f}", f"{n['target_m_s']:g}",
             _f(n["z_mm"] - m.z0), (n.get("vendor") or {}).get("size") or "-"] for i, n in enumerate(g["nozzles"])]
    t = Table("Nozzle schedule", [("Mark", 12), ("Service", 46), ("Size", 13), ("Class", 13), ("Facing", 14), ("Orient.", 16), ("Bore mm", 16),
                                  ("Flow m³/h", 20), ("v m/s", 13), ("Target", 14), ("Pos. z mm", 18), ("Datasheet", 18)], rows)
    notes = Table("Notes", [("", 213)], [[f"Flanges ASME B16.5, class {c['flange_class']}, design {c['design_pressure_bara']:g} bara at {c['design_temperature_c']:g} °C."],
                                         ["Sizes: smallest NPS with the velocity at or below the target (suction 20 m/s, discharge 30 m/s by default)."],
                                         ["Positions from the casing drive-end face. Facing RF unless stated on the datasheet."]])
    return Layout([], [t, notes], fixed_size="A3")


def _per_pinion(fn):
    """Integrally geared: one page per pinion."""
    return lambda m, first, page: fn(M(m.p, m.res, m.g["pinions"][page]), first)


def pages(m: M, kind: str) -> list:
    """The page functions (m, first, page) -> Layout of one drawing kind for the machine of m."""
    mt = m.g.get("machine_type", "between_bearing")
    one = lambda fn: [lambda m, first, page: fn(m, first)]                                  # noqa: E731
    if kind == "impeller":
        return [lambda m, first, page: D.impeller_sheet(m, first, page)] * len(D.impeller_groups(m))
    if kind == "nozzles":
        return one(nozzles)
    if kind == "assembly" and mt == "between_bearing":
        return one(D.assembly)
    if mt == "between_bearing":
        return {"gad": one(gad), "section": one(D.section), "rotor": one(D.rotor_assembly) + one(D.shaft_drawing),
                "stator": one(D.stator_bb)}[kind]
    from compsuite.drawings import geared_detail as G
    from compsuite.drawings import views_types as VT
    if mt == "overhung":
        return {"gad": one(VT.oh_gad), "section": one(D.section), "rotor": one(D.rotor_assembly) + one(D.shaft_drawing),
                "stator": one(G.stator), "assembly": one(G.assembly)}[kind]
    pin = lambda fn: [_per_pinion(fn)] * len(m.g["pinions"])                                # noqa: E731
    if kind == "gad":
        return one(VT.ig_gad)
    if kind == "section":                     # gearbox arrangement, then one longitudinal section per pinion
        return one(G.gearbox) + [lambda m, first, page: D.section(M(m.p, m.res, m.g["pinions"][page - 1]), first)] * len(m.g["pinions"])
    if kind == "rotor":                       # per pinion: rotor assembly, shaft
        return [lambda m, first, page: (D.rotor_assembly if page % 2 == 0 else D.shaft_drawing)(M(m.p, m.res, m.g["pinions"][page // 2]), first)] \
            * (2 * len(m.g["pinions"]))
    return pin({"stator": G.stator, "assembly": G.assembly}[kind])


def page_titles(m: M, kind: str) -> list | None:
    """Titles of the pages of one drawing kind where they differ from the drawing title (None: the drawing title)."""
    mt = m.g.get("machine_type", "between_bearing")
    if kind == "rotor" and mt != "integrally_geared":
        return PAGE_TITLES["rotor"]
    if mt != "integrally_geared":
        return None
    pins = [p["pinion"] for p in m.g["pinions"]]
    if kind == "section":
        return ["Gearbox arrangement"] + [f"Pinion {k} cross-section" for k in pins]
    if kind == "rotor":
        return [t for k in pins for t in (f"Pinion {k} rotor assembly", f"Pinion {k} shaft")]
    if kind in ("stator", "assembly"):
        return [f"Pinion {k} {'stator' if kind == 'stator' else 'rotor-stator assembly'}" for k in pins]
    return None
