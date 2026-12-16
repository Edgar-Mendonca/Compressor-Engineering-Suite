"""Parts-based drawings of overhung and integrally geared machines (0.7.4): stator (suction cover, diffuser back wall, volute and
eye seal in half-section, volute end view), rotor-stator assembly with balloons, parts list, detail views and the measured
clearance table, and the gearbox arrangement of an integrally geared machine (bull gear and pinions; centre distances from the
gear model). An integrally geared machine gets one sheet of each per pinion; the rotor and shaft sheets are the 0.7.1 ones,
one pair per pinion.

Drafting rules as in detail.py (ISO 128-50 hatching, ISO 129 dimensions). Gear teeth are not sectioned (ISO 2203): the tooth
zone is drawn in outline with the pitch line chain-dotted.
"""

from __future__ import annotations

import math

from shapely import affinity
from shapely.geometry import LineString
from shapely.geometry import Point as SPoint
from shapely.geometry import box as sbox
from shapely.ops import unary_union

from compsuite.drawings import detail as D
from compsuite.drawings.sheet import Layout, Pen, Table, View
from compsuite.geometry.parts import FLOAT_MM, volute_envelopes, volute_interference

ROW_H = D.ROW_H
PINION_TEETH = 30          # drafting proportion: module of the tooth zone = smallest pinion pitch diameter / 30 (tooth data from the vendor, API 613)
BULL_RIM = 2.5             # rim thickness below the root / module
BULL_WEB = 0.30            # web thickness / face width
BULL_HUB = 1.8             # hub outside diameter / bull gear shaft diameter
GB_WALL = 30.0             # mm, gearbox wall (the 0.6.5 mass estimate uses 30 mm plate)
BULL_LD = 0.5              # bull gear journal bearing length / diameter (drawing proportion; low-speed wheel bearings are short)


def _f(x, n=0):
    return f"{x:,.{n}f}".replace(",", " ")


def _noz(m, stage: int, svc: str) -> dict | None:
    return next((n for n in m.g["nozzles"] if n["service"] == f"{svc} – stage {stage}"), None)


# -------------------------------------------------------------------------------------------------------------- stator
def labyrinth_table(m) -> Table:
    labs = [p for p in D.parts_of(m) if p.features.get("labyrinth")]
    return Table("Labyrinths", [("Item", 10), ("Location", 46), ("Ø mm", 14), ("Teeth", 12), ("Pitch", 12), ("c mm", 13), ("Material", 30)],
                 [[p.item, p.name, _f(p.features["labyrinth"]["diameter_mm"], 1), p.features["labyrinth"]["teeth"],
                   f"{p.features['labyrinth']['pitch_mm']:.1f}", f"{p.features['labyrinth']['clearance_mm']:.3f}", p.material]
                  for p in sorted(labs, key=lambda q: q.item)], ROW_H)


def volute_table(m) -> Table:
    return Table("Stages and volutes (mm)", [("Stage", 12), ("D2", 13), ("b2", 12), ("Eye", 13), ("D3", 13), ("Throat mm²", 20), ("Section Ø", 17),
                                             ("Volute OD", 18), ("v m/s", 13)],
                 [[e["stage"], _f(e["D2_mm"]), _f(e["b2_mm"], 1), _f(e["eye_mm"]), _f(e["D3_mm"]), _f(e["volute_throat_mm2"]), _f(e["volute_section_mm"]),
                   _f(e["volute_outer_mm"]), f"{e['volute_velocity_m_s']:.0f}"] for e in m.g["stages"]], ROW_H)


def stator(m, first: bool) -> Layout:
    """Stator of an overhung rotor (or of one pinion): suction covers, diffuser back walls, volute casings, suction flanges and
    the labyrinths in half-section with the impellers in phantom; eye seal detail; end view of each volute (view A-A)."""
    from compsuite.drawings.views_types import _volute_end
    sp = [p for p in D.parts_of(m) if ("stator" in p.views or p.features.get("nozzle")) and not p.rotating]
    ip = [p for p in D.parts_of(m) if "imp-" in p.id]
    z0, _, z1, rt = D._bounds(sp)
    es = sorted(m.g["stages"], key=lambda e: e["z_center_mm"])
    cuts = D._nozzle_cuts(m, sp).get(1)
    letters = iter("ABCDEFGH")
    vl = {e["stage"]: next(letters) for e in es}
    wins = [(next(letters), t, w) for t, w in D._windows(m, bearing=False) if t == "Eye seal"]

    def draw(pen: Pen):
        pen.line((z0 - 30, 0), (z1 + 30, 0), "CENTRE")
        for p in sp:
            if D._side(p) < 0:
                continue
            g = p.poly.difference(cuts) if cuts is not None and p.kind in ("casing", "stationary") and not D._side(p) else p.poly
            D.draw_part(pen, p, geom=g)
        for p in ip:
            D.draw_geom(pen, p.poly, 1, "PHANTOM")
        for e in es:                                         # section mark through the volute (view A-A of each stage)
            ze = e["z_exit_mm"]
            for y in (rt + 4 * pen.s, -3 * pen.s):
                pen.line((ze, y), (ze, y + 5 * pen.s), "VISIBLE")
            pen.text((ze + 2.5 * pen.s, rt + 9 * pen.s), vl[e["stage"]], 3.5)
        for k, t, w in wins:                                 # detail marks
            b = w.bounds
            pen.circle(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), 0.5 * math.hypot(b[2] - b[0], b[3] - b[1]) + 2 * pen.s, "THIN")
            pen.text((b[2] + 2 * pen.s, b[1] - 2 * pen.s), k, 3.5)
        D.item_balloons(pen, [p for p in sp if D._side(p) >= 0], pen.P(0, rt)[1] + 12, pen.P(0, 0)[1] - 34,
                        pen.P(z0 - 20, 0)[0], pen.P(z1 + 20, 0)[0], row_of=lambda p, k: 1)
        for k, e in enumerate(es):
            sd = -1 if e["direction"] > 0 else 1                # dimension lines on the side away from the volute discharge
            pen.dim((e["z_center_mm"], 0), (e["z_center_mm"], e["D2_mm"] / 2), sd * 12, vertical=True, prefix="%%c", factor=2)
            pen.dim((e["z_exit_mm"], 0), (e["z_exit_mm"], e["D3_mm"] / 2), -sd * 12, vertical=True, prefix="%%c", factor=2)
            ns = _noz(m, e["stage"], "Suction")
            if ns:
                pen.dim((e["z_suction_mm"], -6), (e["z_exit_mm"], -6), -14 - 8 * k)
        pen.dim((z0, -4), (z1, -4), -8)

    views = [View((f"Pinion {m.pin['pinion']}: " if m.pin else "") + "Stator in half-section (impellers phantom)", z0 - 40, -10, z1 + 40, rt, draw,
                  (24, 24, 26 + 8 * len(es), 34))]
    for e in es:
        nd = _noz(m, e["stage"], "Discharge")
        r = e["volute_outer_mm"] / 2
        top = r + (1.4 * nd["bore_mm"] + 0.12 * nd["fl"] + 20 if nd else 0)

        def aa(pen: Pen, e=e, nd=nd, r=r):
            _volute_end(pen, e, nozzle=nd)
            pen.dim((0, 0), (0, e["D3_mm"] / 2), (r + 40) / pen.s, vertical=True, prefix="%%c", factor=2)
            pen.dim((0, 0), (0, -r), -(r + 40) / pen.s, vertical=True, prefix="%%c", factor=2)
            pen.text((0, -r - 20 - 4 * pen.s), f"Throat {_f(e['volute_throat_mm2'])} mm², tongue at the left", 2.0)
        views.append(View(f"View {vl[e['stage']]}-{vl[e['stage']]}: stage {e['stage']} volute", -r - 60, -r - 40, r + 60, top, aa, (16, 16, 14, 8),
                          scale=10.0 if r > 250 else 5.0))
    dets = [D.detail_view(m, k, t, w, D.parts_of(m)) for k, t, w in wins]
    rows = [views[:1], views[1:] + dets]
    notes = Table("Notes", [("", 120)], [["Impellers in phantom; stator parts hatched ISO 128-50, flanges cut through their axes."],
                                         ["Volute: circular section growing linearly with the angle from the tongue (throat area from"],
                                         ["the discharge flow at the volute velocity); vaneless diffuser to D3."]], ROW_H)
    return Layout(rows, [D.parts_table(sp, "Stator parts"), labyrinth_table(m), volute_table(m), notes], target=5)


# ------------------------------------------------------------------------------------------------------------ assembly
def assembly(m, first: bool) -> Layout:
    """Rotor in its stator (overhung rotor or one pinion), upper half: balloons, parts list, eye seal / end seal / bearing details,
    axial positions from the thrust collar face (overhung) or the gear mid-plane (pinion), measured clearance table."""
    ps = [p for p in D.parts_of(m, "assembly") if p.kind != "fastener" or "nut" in p.name.lower()]
    ps += [p for p in D.parts_of(m) if p.kind == "bearing" and p not in ps]
    z0, _, z1, rt = D._bounds(ps)
    col = next((p for p in ps if p.id.endswith("collar")), None)
    sh = next((p for p in ps if p.id.endswith("shaft")), None)
    gear = (sh.features.get("gear") if sh else None)
    imps = sorted([p for p in ps if "imp-" in p.id], key=lambda q: q.features["z_center"])
    if col:
        z_ref, ref = col.poly.bounds[0], "thrust collar face"
    elif gear:
        z_ref, ref = 0.5 * (gear["z0"] + gear["z1"]), "gear mid-plane"
    else:
        z_ref, ref = z0, "shaft end"
    nd = len(imps)

    low = [p for p in ps if p.rotating or p.kind in ("bearing", "fastener")]
    rb = max(p.poly.bounds[3] for p in low)

    def draw(pen: Pen):
        pen.line((z0 - 30, 0), (z1 + 30, 0), "CENTRE")
        for p in ps:
            D.draw_part(pen, p)
        for p in low:                                       # lower half: the rotor and its bearings only
            D.draw_part(pen, p, -1)
        if sh:
            D.gear_mark(pen, m, sh)
        for k, p in enumerate(imps):
            pen.dim((z_ref, rt), (p.features["z_exit"], rt), 8 + 6 * k)
        if len(m.bz) > 1:
            pen.dim((m.bz[0], rt), (m.bz[1], rt), 8 + 6 * nd)
        pen.dim((z0, -rb), (z1, -rb), -14)
        D.item_balloons(pen, ps, pen.P(0, rt)[1] + 8 + 6 * (nd + 1), pen.P(0, -rb)[1] - 18, pen.P(z0 - 20, 0)[0], pen.P(z1 + 20, 0)[0],
                        row_of=lambda p, k: -1 if p in low else 1)

    name = (f"Pinion {m.pin['pinion']}: rotor in the stator" if m.pin else "Rotor in the stator") + " (upper half)"
    v = View(name.replace("(upper half)", "(stator upper half)"), z0 - 40, -rb, z1 + 40, rt, draw, (14, 14, 36, 34 + 6 * (nd + 1)))
    allp = D.parts_of(m)
    dets = [D.detail_view(m, "ABCDE"[k], t, w, allp) for k, (t, w) in enumerate(D._windows(m, bearing=True))]
    notes = Table("Notes", [("", 148)], [[f"Axial positions from the {ref} (rotor at the middle of its {FLOAT_MM:g} mm float)."],
                                         ["Radial clearances: Shapely distance between rotating and stationary profiles, against the"],
                                         ["seal analysis (eye and process-side labyrinths) and the bearing module (journal bearings)."],
                                         ["Axial gaps: free travel of each impeller toward the stator, cold and at both float ends."]], ROW_H)
    return Layout([[v], dets] if dets else [[v]], [D.parts_table(ps, "Parts list"), D.clearance_table(m), notes], target=5)


# -------------------------------------------------------------------------------------------------- gearbox arrangement
def gear_data(m) -> dict:
    """Bull gear and tooth-zone proportions for the drawing (the sizes come from the geometry and gear models)."""
    from compsuite.geometry.geared import _shaft_d
    gb, pins = m.g["gearbox"], m.g["pinions"]
    mod = min(p["pitch_diameter_mm"] for p in pins) / PINION_TEETH
    P = sum(p["power_kw"] for p in pins)
    ds = _shaft_d(P, gb["bull_gear_rpm"]) * 1e3
    return {"module": mod, "shaft_d": ds, "hub_d": BULL_HUB * ds, "b": gb["face_width_mm"], "D": gb["bull_gear_mm"], "power_kw": P,
            "wall_z": gb["depth_mm"] / 2 - GB_WALL}


def _bull_profile(gd: dict, z_lo: float, z_hi: float) -> dict:
    """Bull gear in (z, r): rim to the root circle and web and hub (hatched), the tooth zone (outline) and the shaft."""
    b, R, mod, rs, rh = gd["b"], gd["D"] / 2, gd["module"], gd["shaft_d"] / 2, gd["hub_d"] / 2
    r_root, r_tip = R - 1.25 * mod, R + mod
    rim_in = r_root - BULL_RIM * mod - 0.04 * R
    web = BULL_WEB * b
    body = unary_union([sbox(-b / 2, rim_in, b / 2, r_root), sbox(-web / 2, rh, web / 2, rim_in), sbox(-0.9 * b / 2, rs, 0.9 * b / 2, rh)])
    teeth = sbox(-b / 2, r_root, b / 2, r_tip)
    shaft = sbox(z_lo, 0, z_hi, rs)
    Lb = BULL_LD * gd["shaft_d"]
    zw = gd["wall_z"]                                  # inner face of the gearbox side walls
    zb = [-(zw + GB_WALL - Lb / 2 + 10), zw + GB_WALL - Lb / 2 + 10]
    t = 0.12 * gd["shaft_d"] + 8
    brg = unary_union([sbox(z - Lb / 2, rs + 0.15, z + Lb / 2, rs + t) for z in zb])
    boss = unary_union([sbox(z - Lb / 2 - 10, rs + t, z + Lb / 2 + 10, rs + t + 0.25 * gd["shaft_d"]) for z in zb])
    return {"body": body, "teeth": teeth, "shaft": shaft, "bearings": brg, "boss": boss, "r_root": r_root, "r_tip": r_tip, "R": R, "z_brg": zb,
            "Lb": Lb}


def _text_box(e):
    """Paper-space box of a TEXT or MTEXT (about 0.62 h per character), honouring its alignment and rotation."""
    if e.dxftype() == "MTEXT":
        txt, h, (x, y) = e.plain_text(), e.dxf.char_height, (e.dxf.insert.x, e.dxf.insert.y)
        ap = e.dxf.get("attachment_point", 1)
        col, row, rot = (ap - 1) % 3, (ap - 1) // 3, e.get_rotation()
    else:
        txt, h = e.dxf.text, e.dxf.height
        al, p1, _ = e.get_placement()
        x, y = p1.x, p1.y
        n = al.name
        col = 0 if "LEFT" in n else 2 if "RIGHT" in n else 1
        row = 0 if "TOP" in n else 1 if "MIDDLE" in n else 2
        rot = e.dxf.get("rotation", 0.0)
    w = 0.62 * h * len(txt)
    x0, y0 = x - col * w / 2, y - (2 - row) * h / 2
    return affinity.rotate(sbox(x0, y0, x0 + w, y0 + h), rot, origin=(x, y))


def _ink(pen: Pen, start: int) -> list:
    """Paper-space shapes of the dimensions (their lines, arrows and texts one by one, so a sloping dimension does not block
    its whole bounding box) and texts drawn since entity `start`; obstacles for label placement."""
    from ezdxf import bbox
    out = []

    def add(e):
        if e.dxftype() == "LINE":
            out.append(LineString([(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)]).buffer(0.3))
        elif e.dxftype() in ("TEXT", "MTEXT"):
            out.append(_text_box(e))
        elif e.dxftype() == "SOLID":
            ext = bbox.extents([e], fast=True)
            if ext.has_data:
                out.append(sbox(ext.extmin.x, ext.extmin.y, ext.extmax.x, ext.extmax.y))
    for e in list(pen.msp)[start:]:
        if e.dxftype() == "DIMENSION":
            for v in e.virtual_entities():
                add(v)
        else:
            add(e)
    return out


def place_label(pen: Pen, txt: str, h: float, candidates: list, taken: list, gap: float = 1.0) -> tuple:
    """First candidate (model x, y) whose text box (paper, about 0.62 h per character) is clear of every box in `taken`;
    the chosen box joins `taken`. Falls back to the clearest candidate."""
    w = 0.62 * h * len(txt) + 2 * gap

    def box_at(c):
        q = pen.P(*c)
        return sbox(q[0] - w / 2, q[1] - h / 2 - gap, q[0] + w / 2, q[1] + h / 2 + gap)
    scored = [(sum(b.intersection(t).area for t in taken), i, c) for i, c in enumerate(candidates) for b in [box_at(c)]]
    best = next((c for a, i, c in scored if a == 0.0), min(scored)[2])
    taken.append(box_at(best))
    pen.text(best, txt, h)
    return best


def _plan(g, x: float, gz: float, s: int):
    """(z, r) of a rotor to the plan (x across, y along the axes): x = x_axis + s r, y = z - z_gear."""
    return affinity.affine_transform(g, [0, s, 1, 0, x, -gz])


def gearbox(m, first: bool) -> Layout:
    """Gearbox arrangement: front view along the pinion axes (pitch and tip circles, centre distances from the gear model) and
    the plan section on the horizontal split (bull gear, its bearings and every pinion rotor in its stator, all from the parts)."""
    gb, pins, res = m.g["gearbox"], m.g["pinions"], m.res
    meshes = {g["pinion"]: g for g in (res.get("gear") or {}).get("meshes", [])}
    gd = gear_data(m)
    mod = gd["module"]
    W, H, Dp = gb["width_mm"] / 2, gb["height_mm"] / 2, gb["depth_mm"] / 2
    parts = m.g.get("parts", [])
    lay = gb.get("layout") or {}
    env = volute_envelopes(parts, pins)
    env_r = {p["pinion"]: max([e["r"] for e in env if e["pinion"] == p["pinion"]] or [0.0]) for p in pins}
    clash = volute_interference(parts, pins)
    fx = max(W, max(abs(p["x_mm"]) + env_r[p["pinion"]] for p in pins))
    fy = max(H, max(abs(p["y_mm"]) + env_r[p["pinion"]] for p in pins))

    def front(pen: Pen):
        start = len(pen.msp)                                  # texts and dimensions from here on are obstacles for the labels
        pen.rect(-W, -H, W, H)
        pen.rect(-W + GB_WALL, -H + GB_WALL, W - GB_WALL, H - GB_WALL, "THIN")
        pen.line((-W - 60, 0), (W + 60, 0), "CENTRE")
        pen.line((0, -H - 40), (0, H + 40), "CENTRE")
        pen.text((-W - 20 * pen.s / 5, 3 * pen.s), "Split line", 1.8)
        R = gd["D"] / 2
        pen.circle((0, 0), R, "CENTRE")
        pen.circle((0, 0), R + mod, "VISIBLE")
        pen.circle((0, 0), R - 1.25 * mod, "THIN")
        pen.circle((0, 0), gd["hub_d"] / 2, "VISIBLE")
        pen.circle((0, 0), gd["shaft_d"] / 2, "VISIBLE")
        pen.text((0, -H + GB_WALL + 4 * pen.s), f"Bull gear {_f(gb['bull_gear_rpm'])} rpm (counter-clockwise from the drive end)", 2.2)
        # volute end-view envelopes (largest volute of each pinion) in phantom; collisions (same side of the gearbox) hatched
        for p in pins:
            pen.circle((p["x_mm"], p["y_mm"]), env_r[p["pinion"]], "PHANTOM")
        for v in clash:
            a, b = v["a"], v["b"]
            lens = SPoint(a["x"], a["y"]).buffer(a["r"], 64).intersection(SPoint(b["x"], b["y"]).buffer(b["r"], 64))
            D.draw_geom(pen, lens, 1, "THIN", {"angle": 0, "spacing": 2.0})
        labels = []
        for k, p in enumerate(pins):
            x, y, rp = p["x_mm"], p["y_mm"], p["pitch_diameter_mm"] / 2
            pen.circle((x, y), rp, "CENTRE")
            pen.circle((x, y), rp + mod, "VISIBLE")
            pen.circle((x, y), rp - 1.25 * mod, "THIN")
            hb = next((q.features["housing"]["r"] for q in parts if q.pinion == p["pinion"] and q.features.get("housing")), rp + 40)
            pen.circle((x, y), hb, "HIDDEN")
            L = rp + 60
            pen.line((x - L, y), (x + L, y), "CENTRE")
            pen.line((x, y - L), (x, y + L), "CENTRE")
            if abs(y) < 1.0:                                 # on the split line: horizontal dimension
                pen.dim((min(0, x), 0), (max(0, x), 0), (10 + 8 * k) * (1 if x > 0 else -1), prefix="a = ")
            else:                                            # above the split: aligned with the centre line
                pa, pb = (pen.P(0, 0), pen.P(x, y)) if x >= 0 else (pen.P(x, y), pen.P(0, 0))
                d = pen.msp.add_aligned_dim(p1=pa, p2=pb, distance=10 + 8 * k, dimstyle="CF", override={"dimlfac": pen.s, "dimpost": "a = <>"},
                                            dxfattribs={"layer": "DIM"})
                d.render()
            labels.append((p, L))
        pen.dim((-W, -H), (W, -H), -10)
        pen.dim((W, -H), (W, H), 10, vertical=True)
        # pinion labels (speed, d and angle are in the gear mesh table) placed clear of the dimensions and other texts
        taken = _ink(pen, start)
        for p, L in labels:
            x, y, d = p["x_mm"], p["y_mm"], L + 4 * pen.s
            out = 1 if x >= 0 else -1
            first = [270, 90] if abs(y) < 1.0 else [90, 270]
            ring = first + [90 - out * 90, 90 - out * 45, 270 + out * 45, 90 + out * 45, 270 - out * 45, 90 + out * 90]
            cand = [(x + rr * math.cos(math.radians(t)) * (1.6 if t % 180 == 0 else 1.0), y + rr * math.sin(math.radians(t)))
                    for rr in (d, d + 6 * pen.s, d + 12 * pen.s) for t in ring]
            place_label(pen, f"Pinion {p['pinion']}", 2.5, cand, taken)
        if clash:
            place_label(pen, "Volutes collide (hatched)", 2.2, [(0, H - GB_WALL - 4 * pen.s), (0, -H + GB_WALL + 9 * pen.s), (0, H + 6 * pen.s)], taken)

    zmin = min(-(Dp + 300), min(min(q.poly.bounds[0] for q in parts if q.pinion == p["pinion"]) - p["gear_z_mm"] for p in pins) - 40)
    zmax = max(Dp + 60, max(max(q.poly.bounds[2] for q in parts if q.pinion == p["pinion"]) - p["gear_z_mm"] for p in pins) + 40)
    bull = _bull_profile(gd, -(Dp + 260), Dp + 40)
    on_split = [p for p in pins if abs(p["y_mm"]) < 1.0]
    # where volutes of two pinions on the split collide, each pinion is drawn up to the mid-plane between their axes (break line)
    cut = {}
    for v in clash:
        a, b = v["a"], v["b"]
        if a["pinion"] in {q["pinion"] for q in on_split} and b["pinion"] in {q["pinion"] for q in on_split}:
            xm = (a["x"] + b["x"]) / 2
            for e in (a, b):
                cut.setdefault(e["pinion"], set()).add((xm, 1 if e["x"] > xm else -1))
    BIG = 1e5

    def keep(pin: int):
        c = None
        for xm, side in cut.get(pin, ()):
            hp = sbox(xm, -BIG, BIG, BIG) if side > 0 else sbox(-BIG, -BIG, xm, BIG)
            c = hp if c is None else c.intersection(hp)
        return c

    def plan(pen: Pen):
        pen.line((0, zmin), (0, zmax), "CENTRE")
        # pinion rotors and their stators from the parts, turned so that the axis runs up the sheet
        occupied = []
        rank = {p["pinion"]: i for i, p in enumerate(sorted(pins, key=lambda p: p["x_mm"]))}     # one label row per pinion, left to right
        for p in pins:
            x, gz = p["x_mm"], p["gear_z_mm"]
            pp = [q for q in parts if q.pinion == p["pinion"] and "section" in q.views]
            pen.line((x, zmin), (x, zmax), "CENTRE")
            for s in (1, -1):
                for q in pp:
                    if q.features.get("nozzle") and not q.features["nozzle"].get("axial"):
                        continue                                  # discharge branches point up, out of the split plane
                    if p not in on_split:
                        continue                                  # above the split: its axis and label only
                    g, kp = _plan(q.poly, x, gz, s), keep(p["pinion"])
                    if kp is not None:
                        g = g.intersection(kp)
                        if g.is_empty:
                            continue
                    if q.features.get("passage") is None:
                        D.draw_part(pen, q, geom=g, hatch=True)
                    else:
                        pas = _plan(q.features["passage"], x, gz, s)
                        pas = pas.intersection(kp) if kp is not None else pas
                        D.draw_geom(pen, g.difference(pas), 1, "VISIBLE", q.hatch)
                        D.draw_geom(pen, pas, 1, "THIN")
                    occupied.append(g)
            sh = next((q for q in pp if q.id.endswith("shaft")), None)
            gf = sh.features.get("gear") if sh else None
            if gf:
                for s in (1, -1):
                    pen.line((x + s * gf["pitch_d"] / 2, gf["z0"] - gz - 6), (x + s * gf["pitch_d"] / 2, gf["z1"] - gz + 6), "CENTRE")
            pen.text((x, zmax + (4 + 5 * rank[p["pinion"]]) * pen.s), f"Pinion {p['pinion']}" + ("" if p in on_split else " (above the split)"), 2.5)
        for xm in sorted({xm for c in cut.values() for xm, _ in c}):
            hit = [g for g in occupied if g.distance(LineString([(xm, -BIG), (xm, BIG)])) < 1.0]
            if hit:
                y0, y1 = min(g.bounds[1] for g in hit), max(g.bounds[3] for g in hit)
                n = max(int((y1 - y0) / (6 * pen.s)), 2)
                pen.poly([(xm + (1.2 * pen.s if i % 2 else -1.2 * pen.s) * (0 < i < n), y0 + (y1 - y0) * i / n) for i in range(n + 1)], "THIN")
                pen.text((xm, y1 + 3 * pen.s), "volutes collide: drawn to the mid-plane", 2.0)
        occ = unary_union(occupied).buffer(1.0) if occupied else None
        # gearbox walls cut on the split plane
        walls = sbox(-W, -Dp, W, Dp).difference(sbox(-W + GB_WALL, -Dp + GB_WALL, W - GB_WALL, Dp - GB_WALL))
        bores = unary_union([affinity.affine_transform(g, [0, s, 1, 0, 0, 0]) for s in (1, -1) for g in (bull["bearings"], bull["boss"])])
        walls = unary_union([walls, bores]).difference(sbox(-gd["shaft_d"] / 2, -Dp - 40, gd["shaft_d"] / 2, Dp + 40)).difference(
            unary_union([affinity.affine_transform(bull["bearings"], [0, s, 1, 0, 0, 0]) for s in (1, -1)]))
        if occ is not None:
            walls = walls.difference(occ)
        D.draw_geom(pen, walls, 1, "VISIBLE", {"angle": 45, "spacing": 2.4})
        # bull gear: body hatched, tooth zone in outline with the pitch line, shaft not hatched, bearings
        for s in (1, -1):
            T = lambda g: affinity.affine_transform(g, [0, s, 1, 0, 0, 0])       # noqa: E731  (z, r) -> (x = s r, y = z)
            D.draw_geom(pen, T(bull["body"]), 1, "VISIBLE", {"angle": 135, "spacing": 1.6})
            D.draw_geom(pen, T(bull["teeth"]), 1, "VISIBLE")
            pen.line((s * bull["R"], -gd["b"] / 2 - 6), (s * bull["R"], gd["b"] / 2 + 6), "CENTRE")
            D.draw_geom(pen, T(bull["bearings"]), 1, "VISIBLE", {"angle": 45, "spacing": 1.0})
        whole = unary_union([bull["shaft"], affinity.scale(bull["shaft"], yfact=-1, origin=(0, 0))])
        D.draw_geom(pen, affinity.affine_transform(whole, [0, 1, 1, 0, 0, 0]).difference(
            affinity.affine_transform(unary_union([bull["body"], affinity.scale(bull["body"], yfact=-1, origin=(0, 0))]), [0, 1, 1, 0, 0, 0])), 1)
        pen.text((0, -(Dp + 260) - 5 * pen.s), "To driver", 2.2)
        # centre distances and face width from the gear model
        for k, p in enumerate(on_split):
            pen.dim((0, zmin + 20), (p["x_mm"], zmin + 20), -10 - 7 * k, prefix="a = ")
        pen.dim((bull["R"], -gd["b"] / 2), (bull["R"], gd["b"] / 2), -0.35 * bull["R"] / pen.s, vertical=True, prefix="b = ")
        pen.dim((-W, Dp), (W, Dp), (zmax - Dp) / pen.s + 8 + 5 * len(pins))
        pen.dim((W, -Dp), (W, Dp), 10, vertical=True)

    xl = min(-W, min(p["x_mm"] - 0.6 * max(e["volute_outer_mm"] for e in m.g["stages"]) for p in pins))
    xr = max(W, max(p["x_mm"] + 0.6 * max(e["volute_outer_mm"] for e in m.g["stages"]) for p in pins))
    v_f = View("Front view along the pinion axes (gear circles, volute envelopes in phantom)", -fx - 80, -fy - 40, fx + 80, fy + 40, front, (16, 22, 22, 12))
    v_p = View("Section on the horizontal split (plan)", xl - 40, zmin, xr + 40, zmax, plan, (16, 24, 14 + 7 * len(on_split), 26))
    rows = [[v_f], [v_p]] if first else [[v_p], [v_f]]
    mt = Table("Gear meshes (gear model)", [("Pinion", 13), ("Speed rpm", 19), ("Ratio u", 15), ("d mm", 16), ("a mm", 16), ("Angle °", 15),
                                             ("Ft kN", 14), ("K N/mm²", 17), ("Status", 18)],
               [[p["pinion"], _f(p["speed_rpm"]), f"{p['ratio']:.3f}", f"{p['pitch_diameter_mm']:.1f}", f"{p['centre_distance_mm']:.1f}", f"{p['angle_deg']:g}",
                 f"{meshes.get(p['pinion'], {}).get('tangential_kn', float('nan')):.1f}", f"{meshes.get(p['pinion'], {}).get('k_factor_n_mm2', float('nan')):.2f}",
                 meshes.get(p["pinion"], {}).get("status", "-")] for p in pins], ROW_H)
    gr = res.get("gear") or {}
    bt = Table("Bull gear", [("Item", 46), ("Value", 50)], [
        ["Pitch diameter / face width", f"%%c{gd['D']:.0f} / {gd['b']:.0f} mm"], ["Speed", f"{_f(gb['bull_gear_rpm'])} rpm"],
        ["Pitch-line velocity", f"{gb['pitch_velocity_m_s']:.1f} m/s"],
        ["Helix / pressure angle", f"{gr.get('helix_angle_deg', m.p.train.gear_helix_angle_deg):g}° / {gr.get('pressure_angle_deg', m.p.train.gear_pressure_angle_deg):g}°"],
        ["Transmitted power", f"{_f(gd['power_kw'])} kW"], ["Shaft / hub (drawing)", f"%%c{gd['shaft_d']:.0f} / %%c{gd['hub_d']:.0f} mm"],
        ["Tooth zone module (drawing)", f"{mod:.1f} mm"]], ROW_H)
    notes = Table("Notes", [("", 160)], [
        ["Centre distance a = (D_bull + d_pinion) / 2, d_pinion = D_bull / u (gear model)."],
        ["Pinion angles measured from the split line; pinions 3 and 4 placed for the smallest bull gear."],
        [f"Bull gear Ø set by the {lay.get('governing', 'gear model')}: volutes >= {lay.get('volute_gap_min_mm', 0):g} mm apart"],
        ["and clear of the bull gear bearing housings (gear layout)."],
        ["Teeth not sectioned (ISO 2203): tooth zone in outline, pitch line chain-dotted."],
        [f"Tooth zone module = smallest pinion pitch diameter / {PINION_TEETH} (drawing only;"],
        ["tooth data by the gear vendor, API 613)."],
        ["Bull gear shaft: total power at 40 MPa torsion x 1.5, as the pinion shafts;"],
        [f"journal bearings L/D {BULL_LD:g} in the side walls (drawing proportions)."],
        ["Pinion rotors and stators from the parts; discharge branches point up."],
        ["Volute envelopes (largest volute of each pinion) in phantom in the front view."]]
        + ([[f"VOLUTES COLLIDE at the gear-model centre distances: {len(clash)} pair(s), worst overlap {max(v['overlap_mm'] for v in clash):.0f} mm"],
            ["(check 'Volute spacing'); hatched in the front view, plan drawn to the mid-plane."]] if clash else []), ROW_H)
    return Layout(rows, [mt, bt, notes], target=10)
