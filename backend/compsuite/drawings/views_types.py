"""Drawings of overhung and integrally geared machines (0.6.5): general arrangement, sections, rotors and volutes.
The nozzle schedule is shared with the between-bearing machine."""

from __future__ import annotations

import math

from compsuite.drawings.sheet import Layout, Pen, Table, View
from compsuite.drawings.views import M, _f, _shaft_outline, rotor as bb_rotor

TITLES = {"stator": "Volutes", "section": "Cross-section"}
HATCH = {"CASING": (45, 1.4), "IMPELLER": (135, 0.6), "SEAL": (135, 0.6), "BEARING": (45, 0.8)}


def _ext(shapes) -> tuple[float, float, float, float]:
    zs = [p[0] for s in shapes for p in s["pts"]]
    rs = [p[1] for s in shapes for p in s["pts"]]
    return min(zs), -max(rs), max(zs), max(rs)


def _outline_view(m: M, name: str, mirror_nozzles: bool = False) -> tuple[View, list]:
    """Half-section outline mirrored, hatched by part, balloons from the part labels. Returns the view and the parts found."""
    shapes = [s for s in m.g["outline"] if s["pts"]]
    z0, y0, z1, y1 = _ext(shapes)
    labels = []
    for s in shapes:
        lab = (s.get("label") or "").split(":")[0]
        if s["closed"] and lab and not lab.startswith(("Suction ", "Discharge ")) and lab not in [x[0] for x in labels]:
            labels.append((lab.rstrip("0123456789 ") if lab.startswith("Impeller") else lab, s))
    parts = []
    for lab, s in labels:
        if lab not in [p[0] for p in parts]:
            parts.append((lab, s))
    parts.sort(key=lambda p: p[1]["pts"][len(p[1]["pts"]) // 2][0])       # numbered along the shaft

    def draw(pen: Pen):
        pen.line((z0 - 40, 0), (z1 + 40, 0), "CENTRE")
        for sgn in (1, -1):
            for s in shapes:
                if s["layer"] == "CENTRE" or (s["layer"] == "NOZZLE" and sgn < 0 and not mirror_nozzles):
                    continue
                pts = [(z, sgn * r) for z, r in s["pts"]]
                pen.poly(pts, "VISIBLE", s["closed"])
                if s["closed"] and s["layer"] in HATCH:
                    a, sp = HATCH[s["layer"]]
                    pen.hatch(pts, a if sgn > 0 else 180 - a, sp)
        xs = []
        for k, (lab, s) in enumerate(parts):
            p = s["pts"][len(s["pts"]) // 2]
            q = pen.P(*p)
            xb = max(q[0], xs[-1] + 9) if xs else q[0]
            xs.append(xb)
            yb = pen.oy + y1 / pen.s + 14
            pen.msp.add_line((xb, yb - 3.5), q, dxfattribs={"layer": "THIN"})
            pen.msp.add_circle((xb, yb), 3.5, dxfattribs={"layer": "VISIBLE"})
            pen.text((xb, yb), str(k + 1), 2.8, paper=True)
        pen.dim((z0, y0), (z1, y0), -8)
        pen.dim((z1, y0), (z1, y1), 10, vertical=True, prefix="%%c")

    return View(name, z0 - 60, y0, z1 + 60, y1, draw, (12, 22, 18, 26)), [p[0] for p in parts]


def _parts_table(parts: list, m: M, qty: dict | None = None) -> Table:
    mat = {"Volute casing": m.p.casing_material, "Suction cover": m.p.casing_material, "Bearing housing": "Cast steel / ductile iron",
           "Impeller": m.imp_mat, "Gear": m.shaft_mat}
    return Table("Parts list", [("Item", 12), ("Description", 50), ("Qty", 12), ("Material", 46)],
                 [[k + 1, p, (qty or {}).get(p, 1), mat.get(p, "-")] for k, p in enumerate(parts)])


def _spiral_xy(e: dict) -> list:
    """Spiral from the tongue at the left, clockwise over the top: the largest section is back at the left, where the
    discharge leaves upward, tangentially."""
    return [(r * math.cos(math.radians(180 - th)), r * math.sin(math.radians(180 - th))) for th, r in e["spiral"]]


def _volute_end(pen: Pen, e: dict, cx: float = 0.0, cy: float = 0.0, layer: str = "VISIBLE", nozzle: dict | None = None):
    """End view of a volute: spiral outer wall, diffuser circle, impeller tip, tangential discharge at the top."""
    pts = [(cx + x, cy + y) for x, y in _spiral_xy(e)]
    pen.poly(pts, layer)
    pen.circle((cx, cy), e["D3_mm"] / 2, "THIN")
    pen.circle((cx, cy), e["D2_mm"] / 2, "HIDDEN")
    pen.circle((cx, cy), e["eye_mm"] / 2, "THIN")
    r_out = e["volute_outer_mm"] / 2
    if nozzle:
        b, h = nozzle["bore_mm"], 1.4 * nozzle["bore_mm"]
        x0 = cx - (e["D3_mm"] / 2 + e["volute_section_mm"] / 2)       # discharge leaves tangentially at the left, upward
        pen.poly([(x0 - b / 2, cy), (x0 - b / 2, cy + r_out + h)], layer)
        pen.poly([(x0 + b / 2, cy + e["D3_mm"] / 2), (x0 + b / 2, cy + r_out + h)], layer)
        fl = b + 2 * max(60.0, 0.35 * b)
        pen.rect(x0 - fl / 2, cy + r_out + h, x0 + fl / 2, cy + r_out + h + 0.12 * fl + 20, layer)
    pen.line((cx - r_out - 30, cy), (cx + r_out + 30, cy), "CENTRE")
    pen.line((cx, cy - r_out - 30), (cx, cy + r_out + 30), "CENTRE")


def _noz(m: M, stage: int, svc: str) -> dict | None:
    return next((n for n in m.g["nozzles"] if n["service"] == f"{svc} – stage {stage}"), None)


def _data(m: M, extra: list) -> Table:
    ms, c = m.g["masses"], m.c
    return Table("Data", [("Item", 52), ("Value", 40)], extra + [
        ["Design pressure / temp.", f"{c['design_pressure_bara']:g} bara / {c['design_temperature_c']:g} °C"],
        ["Flange class", f"ASME B16.5 class {c['flange_class']}"], ["Rotor mass", f"{_f(ms['rotor_kg'])} kg"],
        ["Total mass (approx.)", f"{_f(ms['total_kg'])} kg"]])


def _nozzle_table(m: M) -> Table:
    return Table("Nozzles", [("Mark", 12), ("Service", 44), ("Size", 14), ("Class", 14), ("Orient.", 16)],
                 [[f"N{i + 1}", n["service"], f"{n['nps_in']}\"", n["class"], n["orientation"]] for i, n in enumerate(m.g["nozzles"])])


def _volute_table(m: M) -> Table:
    return Table("Stages and volutes (mm)", [("Stage", 12), ("Pinion", 13), ("D2", 13), ("b2", 12), ("Eye", 13), ("D3", 13), ("Throat mm²", 20),
                                             ("Section Ø", 17), ("Volute OD", 18)],
                 [[e["stage"], e.get("pinion") or "-", _f(e["D2_mm"]), _f(e["b2_mm"], 1), _f(e["eye_mm"]), _f(e["D3_mm"]), _f(e["volute_throat_mm2"]),
                   _f(e["volute_section_mm"]), _f(e["volute_outer_mm"])] for e in m.g["stages"]])


# ------------------------------------------------------------------------------------------------------------ overhung
def oh_gad(m: M, first: bool) -> Layout:
    e = m.g["stages"][0]
    rv = e["volute_outer_mm"] / 2
    nd, ns = _noz(m, e["stage"], "Discharge"), _noz(m, e["stage"], "Suction")
    hb = m.dj * 0.85 + 60
    Hc = max(rv, hb) + 150
    tb = 200.0
    zs, zb0 = e["z_suction_mm"], min(m.bz) - m.Lj / 2 - 40
    top = rv + 1.4 * nd["bore_mm"] + 0.12 * nd["fl"] + 20

    def elevation(pen: Pen):
        pen.line((-180, 0), (zs + 120, 0), "CENTRE")
        _shaft_outline(pen, m, z_hi=zb0)
        pen.rect(zb0, -hb, e["back_mm"], hb)                                            # bearing housing
        zv0, zv1 = e["z_exit_mm"] - e["volute_section_mm"] / 2 - e["diaphragm_wall_mm"], e["z_exit_mm"] + e["volute_section_mm"] / 2 + e["diaphragm_wall_mm"]
        pen.rect(min(zv0, e["back_mm"]), -rv, zv1, rv)                                   # volute casing seen from the side
        ri = max(e["eye_mm"] / 2, ns["bore_mm"] / 2)
        pen.rect(zv1, -ri - 12, zs, ri + 12)                                            # suction pipe and flange
        pen.rect(zs, -ns["fl"] / 2, zs + 0.12 * ns["fl"] + 20, ns["fl"] / 2)
        x0 = e["z_exit_mm"]
        pen.rect(x0 - nd["bore_mm"] / 2, rv, x0 + nd["bore_mm"] / 2, rv + 1.4 * nd["bore_mm"])
        pen.rect(x0 - nd["fl"] / 2, rv + 1.4 * nd["bore_mm"], x0 + nd["fl"] / 2, top)
        pen.rect(-110, -m.ro["coupling_diameter_m"] * 900, 0, m.ro["coupling_diameter_m"] * 900, "THIN")
        pen.rect(zb0 + 40, -Hc, e["back_mm"] - 40, -hb)                                 # pedestal
        pen.rect(-200, -Hc - tb, zs + 200, -Hc)                                         # baseplate
        pen.dim((-200, -Hc - tb), (zs + 200, -Hc - tb), -10)
        pen.dim((-200, -Hc), (-200, 0), -12, vertical=True)
        pen.dim((zb0, top), (zs, top), 10)
        pen.dim((m.bz[0], -hb), (m.bz[1], -hb), -6)

    def end(pen: Pen):
        _volute_end(pen, e, nozzle=nd)
        pen.rect(-rv - 100, -Hc - tb, rv + 100, -Hc)
        for sx in (-1, 1):
            pen.rect(sx * (rv * 0.6), -Hc, sx * (rv * 0.6 + 120), -rv * 0.6, "VISIBLE")
        pen.dim((-rv - 100, -Hc - tb), (rv + 100, -Hc - tb), -10)

    v_el = View("Elevation", -260, -Hc - tb, zs + 260, top, elevation, (24, 10, 20, 18))
    v_end = View("View from the suction end", -rv - 160, -Hc - tb, rv + 160, top, end, (10, 10, 20, 18))
    rows = [[v_end, v_el]] if first else [[v_el, v_end]]
    return Layout(rows, [_nozzle_table(m), _data(m, [["Machine", "Overhung, single stage"], ["Rated speed", f"{_f(m.speed)} rpm"],
                                                    ["Overhang (bearing to impeller)", f"{_f(m.g['rotor']['overhang_mm'])} mm"]])], target=10)


def oh_section(m: M, first: bool) -> Layout:
    v, parts = _outline_view(m, "Longitudinal section")
    return Layout([[v]], [_parts_table(parts, m, {"Journal bearing": 2, "Outboard journal bearing": 1, "Inboard journal bearing": 1})], target=5)


def volutes(m: M, first: bool) -> Layout:
    es = m.g["stages"]
    views = []
    for e in es:
        r = e["volute_outer_mm"] / 2
        nd = _noz(m, e["stage"], "Discharge")
        top = r + (1.4 * nd["bore_mm"] + 0.12 * nd["fl"] + 20 if nd else 0)
        views.append(View(f"Stage {e['stage']} volute", -r - 60, -r - 40, r + 60, top,
                          lambda pen, e=e, nd=nd: _volute_end(pen, e, nozzle=nd), (8, 8, 8, 8)))
    rows = [views[i:i + 4] for i in range(0, len(views), 4)]
    return Layout(rows, [_volute_table(m)], target=10)


# ---------------------------------------------------------------------------------------------------- integrally geared
def ig_gad(m: M, first: bool) -> Layout:
    gb, pins, es = m.g["gearbox"], m.g["pinions"], m.g["stages"]
    W, H, D = gb["width_mm"] / 2, gb["height_mm"] / 2, gb["depth_mm"] / 2
    Hc = H + 150
    tb = 200.0
    vol_max = max(e["volute_outer_mm"] for e in es) / 2
    top = H + vol_max + 300
    zmax = max(p["rotor_model"]["length_m"] * 1e3 for p in pins) / 2 + 150

    def front(pen: Pen):
        pen.rect(-W, -H, W, H)                                                           # gearbox
        pen.line((-W - 60, 0), (W + 60, 0), "CENTRE")                                    # split line
        pen.circle((0, 0), gb["bull_gear_mm"] / 2, "HIDDEN")
        pen.circle((0, 0), 60, "VISIBLE")
        for p in pins:
            pen.circle((p["x_mm"], p["y_mm"]), p["pitch_diameter_mm"] / 2, "HIDDEN")
            e = next(s for s in es if s.get("pinion") == p["pinion"])
            _volute_end(pen, e, p["x_mm"], p["y_mm"], "VISIBLE", _noz(m, e["stage"], "Discharge"))
            pen.text((p["x_mm"], p["y_mm"] - e["volute_outer_mm"] / 2 - 12 * pen.s), f"Pinion {p['pinion']}", 2.5)
        pen.rect(-W - 100, -Hc - tb, W + 100, -Hc)
        for sx in (-1, 1):
            pen.rect(sx * (W - 150), -Hc, sx * W, -H)
        pen.dim((-W - 100, -Hc - tb), (W + 100, -Hc - tb), -10)
        pen.dim((-W - 100, -Hc), (-W - 100, 0), -12, vertical=True)

    def plan(pen: Pen):
        pen.rect(-W, -D, W, D)
        pen.line((0, -zmax - 200), (0, D + 40), "CENTRE")
        pen.rect(-80, -zmax - 200, 80, -D, "THIN")                                       # bull gear shaft to the driver
        pen.text((0, -zmax - 230), "To driver", 2.2)
        for p in pins:
            L = p["rotor_model"]["length_m"] * 1e3
            zg = p["gear_z_mm"]
            x = p["x_mm"]
            pen.line((x, -L / 2 - 60 + 0 * zg), (x, L / 2 + 60), "CENTRE")
            for e in (s for s in es if s.get("pinion") == p["pinion"]):
                zc = (e["z_exit_mm"] - zg)
                r = e["volute_outer_mm"] / 2
                w = e["volute_section_mm"] / 2 + e["diaphragm_wall_mm"]
                pen.rect(x - r, zc - w, x + r, zc + w)
                zs = e["z_suction_mm"] - zg
                ns = _noz(m, e["stage"], "Suction")
                pen.rect(x - ns["bore_mm"] / 2 - 12, min(zc, zs), x + ns["bore_mm"] / 2 + 12, max(zc, zs))
                pen.text((x + r + 30 * pen.s / 10, zc), f"S{e['stage']}", 2.5)
        pen.dim((W, -D), (W, D), 10, vertical=True)
        pen.dim((-W, D), (W, D), 8)

    v_f = View("Front view (along the pinion axes)", -W - 160, -Hc - tb, W + 160, top, front, (24, 10, 20, 12))
    v_p = View("Plan", -W - 120, -zmax - 260, W + 120, zmax, plan, (10, 20, 10, 14))
    rows = [[v_f], [v_p]] if first else [[v_p], [v_f]]
    pt = Table("Pinions", [("Pinion", 13), ("Stages", 15), ("Speed rpm", 20), ("Ratio", 13), ("D2 mm", 24), ("Pitch Ø mm", 20)],
               [[p["pinion"], ", ".join(map(str, p["stages"])), _f(p["speed_rpm"]), f"{p['ratio']:.2f}", " / ".join(_f(d) for d in p["D2_mm"]),
                 _f(p["pitch_diameter_mm"])] for p in pins])
    data = _data(m, [["Machine", f"Integrally geared, {len(pins)} pinion(s)"], ["Bull gear", f"%%c{_f(gb['bull_gear_mm'])} x {_f(gb['face_width_mm'])} mm"],
                     ["Bull gear speed", f"{_f(gb['bull_gear_rpm'])} rpm"], ["Pitch-line velocity", f"{gb['pitch_velocity_m_s']:.0f} m/s"]])
    notes = Table("Notes", [("", 110)], [["Intercoolers between the stages are not shown."], ["Pinion positions on the horizontal split where possible."]])
    return Layout(rows, [pt, _nozzle_table(m), data, notes], target=10)


def ig_section(m: M, first: bool) -> Layout:
    views, parts = [], []
    for p in m.g["pinions"]:
        v, pp = _outline_view(M(m.p, m.res, p), f"Pinion {p['pinion']} section", mirror_nozzles=False)
        views.append(v)
        parts += [x for x in pp if x not in parts]
    rows = [[v] for v in views]
    return Layout(rows, [_parts_table(parts, m, {"Journal bearing": 2 * len(m.g["pinions"]), "Impeller": len(m.g["stages"]),
                                                  "Volute casing": len(m.g["stages"])})], target=5)


def ig_rotor(m: M, first: bool) -> Layout:
    views = []
    for p in m.g["pinions"]:
        lay = bb_rotor(M(m.p, m.res, p), first)
        v = lay.rows[0][0]
        v.name = f"Pinion {p['pinion']} rotor ({_f(p['speed_rpm'])} rpm)"
        views.append(v)
    t = Table("Pinions", [("Pinion", 13), ("Speed rpm", 20), ("Ratio", 13), ("Power kW", 18), ("Journal Ø mm", 22), ("Length mm", 20)],
              [[p["pinion"], _f(p["speed_rpm"]), f"{p['ratio']:.2f}", _f(p["power_kw"]), _f(p["rotor_model"]["journal_diameter_m"] * 1e3),
                _f(p["rotor_model"]["length_m"] * 1e3)] for p in m.g["pinions"]])
    return Layout([[v] for v in views], [t], target=5)


BUILD = {"overhung": {"gad": oh_gad, "section": oh_section, "rotor": bb_rotor, "stator": volutes},
         "integrally_geared": {"gad": ig_gad, "section": ig_section, "rotor": ig_rotor, "stator": volutes}}
