"""Drawings made from the machine parts (0.7.1): cross-section with detail views, rotor assembly and shaft manufacturing
drawing, stator (diaphragm stack, view A-A of the return vanes), rotor-stator assembly and one sheet per distinct impeller.

Drafting rules: ISO 128-50 hatching (one angle and spacing per part, kept in every view; touching parts differ; shafts,
nuts and rings not hatched; thin parts get a closer hatch), ISO 129 dimensions, ISO 1101 tolerance frames, ISO 1302 surface
texture symbols, ISO 286 tolerance grades. Item balloons sit in two rows (above and below the view); their leaders run up
or down from the part, then straight to the balloon, in the order of z, so they never cross.
"""

from __future__ import annotations

import math

from shapely.affinity import scale, translate
from shapely.geometry import LineString, Polygon, box as sbox
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from compsuite.drawings.sheet import Layout, Pen, Table, View
from compsuite.geometry.parts import FLOAT_MM, blade_camber, return_vanes

ROW_H = 4.6
BALLOON_R = 3.5
BALLOON_GAP = 8.0         # mm, least distance between balloon centres
IT = [(30, 13, 21, 52), (50, 16, 25, 62), (80, 19, 30, 74), (120, 22, 35, 87), (180, 25, 40, 100), (250, 29, 46, 115), (315, 32, 52, 130),
      (400, 36, 57, 140), (500, 40, 63, 155)]      # ISO 286-1: diameter up to (mm), IT6, IT7, IT9 in µm


def _f(x, n=0):
    return f"{x:,.{n}f}".replace(",", " ")


def _polys(g) -> list:
    return [p for p in (g.geoms if hasattr(g, "geoms") else [g]) if isinstance(p, Polygon) and not p.is_empty]


def parts_of(m, view: str | None = None) -> list:
    pin = (getattr(m, "pin", None) or {}).get("pinion")
    return [p for p in m.g.get("parts", []) if (view is None or view in p.views) and (pin is None or p.pinion == pin)]


def draw_geom(pen: Pen, g, sgn: int = 1, layer: str = "VISIBLE", hatch: dict | None = None) -> None:
    """Outline (and hatch) of a polygon or multipolygon in (z, r), upper half (sgn = 1) or mirrored (sgn = -1)."""
    for poly in _polys(g):
        poly = orient(scale(poly, yfact=sgn, origin=(0, 0)) if sgn < 0 else poly, 1.0)     # outer ring CCW, holes CW (hatch islands)
        ext = list(poly.exterior.coords)
        holes = [list(h.coords) for h in poly.interiors]
        pen.poly(ext, layer, True)
        for h in holes:
            pen.poly(h, layer, True)
        if hatch and not hatch.get("none"):
            b = poly.bounds
            small = min(b[2] - b[0], b[3] - b[1]) / pen.s           # paper mm
            sp = max(min(hatch.get("spacing", 1.0), small / 2.2 / 3.175), 0.12)
            pen.hatch(ext, hatch.get("angle", 45), sp, holes=holes)


def draw_part(pen: Pen, p, sgn: int = 1, hatch: bool = True, layer: str = "VISIBLE", geom=None, clip=None) -> None:
    g = geom if geom is not None else p.poly
    if clip is not None:
        g = g.intersection(clip)
    pas = p.features.get("passage")
    if pas is not None and hatch:                     # impeller: hub and cover hatched, blade passage outlined thin
        if clip is not None:
            pas = pas.intersection(clip)
        draw_geom(pen, g.difference(pas), sgn, layer, p.hatch)
        draw_geom(pen, pas, sgn, "THIN")
        return
    draw_geom(pen, g, sgn, layer, p.hatch if hatch else None)


def _anchor(g, avoid: list, pen: Pen) -> tuple[float, float] | None:
    """A point inside the part (z, r) whose paper x differs from the anchors already taken."""
    polys = [q for q in _polys(g) if not q.is_empty]
    if not polys:
        return None
    poly = max(polys, key=lambda q: q.area)
    pt = poly.representative_point()
    z, r = pt.x, pt.y
    xs = [a for a in avoid]
    if all(abs(pen.P(z, 0)[0] - x) > 0.8 for x in xs):
        return z, r
    b = poly.bounds
    for k in range(1, 40):
        for sg in (1, -1):
            zz = z + sg * k * 0.9 * pen.s
            if not b[0] < zz < b[2]:
                continue
            cut = poly.intersection(LineString([(zz, b[1] - 1), (zz, b[3] + 1)]))
            if not cut.is_empty and all(abs(pen.P(zz, 0)[0] - x) > 0.8 for x in xs):
                c = cut.centroid if cut.geom_type != "Point" else cut
                return zz, c.y
    return z, r


def _spread(xs: list, x0: float, x1: float, d: float = BALLOON_GAP) -> list:
    """Balloon positions near the anchors, at least d apart, kept between x0 and x1 where possible (order kept)."""
    out = list(xs)
    for i in range(1, len(out)):
        out[i] = max(out[i], out[i - 1] + d)
    if out and out[-1] > x1:
        out[-1] = x1
        for i in range(len(out) - 2, -1, -1):
            out[i] = min(out[i], out[i + 1] - d)
    if out and out[0] < x0:
        out[0] = x0
        for i in range(1, len(out)):
            out[i] = max(out[i], out[i - 1] + d)
    return out


def balloons(pen: Pen, items: list, y_top: float, y_bot: float, x0: float, x1: float) -> None:
    """Item balloons: items = [(item, (z, r) model point, row +1 above / -1 below)]. Leader: from the point straight up
    (down) to the knee line just outside the view, then straight to its balloon; anchors and balloons both ordered by z."""
    for row in (1, -1):
        its = sorted([(pen.P(*p)[0], pen.P(*p)[1], k) for k, p, r in items if r == row])
        if not its:
            continue
        yk = (y_top + 3) if row > 0 else (y_bot - 3)
        yb = yk + row * 9
        bx = _spread([a for a, _, _ in its], x0, x1)
        for (ax, ay, k), xb in zip(its, bx):
            pen.msp.add_lwpolyline([(ax, ay), (ax, yk), (xb, yb - row * BALLOON_R)], dxfattribs={"layer": "LEADER"})
            pen.msp.add_circle((ax, ay), 0.5, dxfattribs={"layer": "VISIBLE"})
            pen.msp.add_circle((xb, yb), BALLOON_R, dxfattribs={"layer": "VISIBLE"})
            pen.text((xb, yb), str(k), 2.8, paper=True)


def _bounds(parts) -> tuple:
    bs = [p.poly.bounds for p in parts if not p.poly.is_empty]
    return min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)


def parts_table(parts: list, title: str = "Parts list") -> Table:
    return Table(title, [("Item", 11), ("Description", 62), ("Qty", 9), ("Material", 50)],
                 [[p.item, p.name, p.qty, p.material] for p in sorted(parts, key=lambda q: q.item)], ROW_H)


def _nozzle_cuts(m, parts) -> dict:
    """Drawing-only openings in the casing and stator under each nozzle (the half-section passes through the nozzles)."""
    gas = m.g.get("_gas_path")
    cuts = {1: [], -1: []}
    for p in parts:
        nz = p.features.get("nozzle")
        if not nz or nz.get("axial"):
            continue
        zn, bi = nz["z"], nz["bore_mm"] / 2
        r0 = 0.0
        if gas is not None and not gas.is_empty:
            strip = gas.intersection(sbox(zn - bi, 0, zn + bi, nz["r_top"]))
            r0 = strip.bounds[3] - 2 if not strip.is_empty else 0.0
        cuts[nz["side"]].append(sbox(zn - bi, max(r0, 1.0), zn + bi, nz["r_top"] + 1))
    return {k: unary_union(v) if v else None for k, v in cuts.items()}


def _side(p) -> int:
    nz = p.features.get("nozzle")
    return nz["side"] if nz and not nz.get("axial") else 0


# ------------------------------------------------------------------------------------------------------- detail views
def _windows(m, bearing: bool | None = None) -> list:
    """Detail windows (name, title, model box): eye seal, balance piston, gas seal (or the end labyrinth), thrust bearing and,
    for overhung and geared rotors, a journal bearing."""
    ps = parts_of(m)
    if bearing is None:
        bearing = m.g.get("machine_type", "between_bearing") != "between_bearing"
    out = []
    imp = next((p for p in ps if "imp-" in p.id and p.features.get("lip")), None)
    if imp:
        f = imp.features
        a, b = sorted(f["lip"])
        lab = next((q for q in ps if q.features.get("labyrinth", {}).get("land") == imp.id and abs(q.features["labyrinth"]["r_land"] - f["eye_seal_d"] / 2) < 1), None)
        top = (lab.poly.bounds[3] if lab else f["eye_seal_d"] / 2) + 6
        out.append(("Eye seal", sbox(a - 6, f["D1"] / 2 - 8, b + 8, top)))
    bp = next((q for q in ps if q.features.get("labyrinth", {}).get("location") in ("bp", "dw")), None)
    if bp:
        L = bp.features["labyrinth"]
        zm = 0.5 * (L["z0"] + L["z1"])
        w = min(L["z1"] - L["z0"], 50)
        out.append(("Balance piston" if L["location"] == "bp" else "Division wall seal", sbox(zm - w / 2, L["r_land"] - 10, zm + w / 2, bp.poly.bounds[3] + 6)))
    dg = next((q for q in ps if q.features.get("dgs") and q.kind == "seal"), None)
    if dg:
        d = dg.features["dgs"]
        out.append(("Gas seal", sbox(d["z0"] - 4, d["sleeve_od"] / 2 - 12, d["z1"] + 4, d["outer_r"] + 6)))     # whole cartridge
    elif bearing:
        el = next((q for q in ps if "-end-" in str(q.features.get("labyrinth", {}).get("location", "")) or
                   str(q.features.get("labyrinth", {}).get("location", "")).startswith("end-")), None)
        if el:
            L = el.features["labyrinth"]
            out.append(("End seal", sbox(L["z0"] - 4, L["r_land"] - 10, L["z1"] + 4, el.poly.bounds[3] + 6)))
    tb = next((q for q in ps if q.features.get("thrust")), None)
    if tb:
        t = tb.features["thrust"]
        out.append(("Thrust bearing", sbox(t["z0"] - 4, t["r_in"] - 14, t["z1"] + 4, t["outer_r"] + 6)))
    jb = next((q for q in ps if q.features.get("bearing")), None) if bearing else None
    if jb:
        b = jb.features["bearing"]
        out.append(("Journal bearing", sbox(b["z0"] - 4, b["d"] / 2 - 10, b["z1"] + 4, b["outer_r"] + 6)))
    return out


def detail_view(m, letter: str, title: str, win, parts: list) -> View:
    b = win.bounds
    w, h = b[2] - b[0], b[3] - b[1]
    e = next((k for k in (5, 2, 1) if w * k <= 120 and h * k <= 75), 0.5)
    ps = [p for p in parts if p.poly.intersects(win)]

    def draw(pen: Pen):
        for p in ps:
            draw_part(pen, p, clip=win)
        pen.rect(b[0], b[1], b[2], b[3], "THIN")
        for p in ps:
            L = p.features.get("labyrinth")
            if L and L["z1"] > b[0] and L["z0"] < b[2]:
                zt = min(max(0.5 * (L["z0"] + L["z1"]), b[0] + 4 * pen.s), b[2] - 4 * pen.s)
                pen.text((zt, b[3] + 2.5 * pen.s), f"{L['teeth']} teeth x {L['pitch_mm']:.1f}, c = {L['clearance_mm']:.2f} mm", 2.0)
            d = p.features.get("dgs")
            if d and p.kind == "seal":
                for k, port in enumerate(d["ports"]):
                    if b[0] < port["z"] < b[2]:
                        y = d["outer_r"]
                        lv = 2 + 3.4 * (k % 3)
                        pen.line((port["z"], y - 2), (port["z"], b[3] + lv * pen.s), "THIN")
                        pen.text((port["z"], b[3] + (lv + 1.6) * pen.s), port["name"], 1.8)
            t = p.features.get("thrust")
            if t:
                pen.text((t["z"], b[1] + 3 * pen.s), f"Float {t['float_mm']:g} mm; active pads {t['active']}", 2.0)
            jb = p.features.get("bearing")
            if jb and title == "Journal bearing":
                pen.text((jb["z"], b[3] + 2.5 * pen.s), f"%%c{jb['d']:.0f} x {jb['L']:.0f}, {jb['pads']} tilting pads, c = {jb['clearance_mm']:.3f} mm", 2.0)
    return View(f"Detail {letter}: {title}", b[0], b[1], b[2], b[3], draw, (6, 6, 6, 22 if title == "Gas seal" else 14), scale=1 / e)


# ------------------------------------------------------------------------------------------------------- cross-section
def section_view(m, name: str, details: bool = True) -> tuple[list, list]:
    """Full longitudinal section from the parts: both halves, nozzles on their side, detail marks, balloons, main dimensions."""
    ps = [p for p in parts_of(m, "section")]
    z0, _, z1, rtop = _bounds([p for p in ps if _side(p) >= 0])
    rbot = max([p.poly.bounds[3] for p in ps if _side(p) < 0] + [max(p.poly.bounds[3] for p in ps if _side(p) == 0)])
    cuts = _nozzle_cuts(m, ps)
    wins = _windows(m) if details else []
    letters = "ABCDEFG"
    c = m.c

    def draw(pen: Pen):
        pen.line((z0 - 40, 0), (z1 + 40, 0), "CENTRE")
        for sgn in (1, -1):
            for p in ps:
                sd = _side(p)
                if sd and sd != sgn:
                    continue
                g = p.poly
                if cuts.get(sgn) is not None and p.kind in ("casing", "stationary") and not sd:
                    g = g.difference(cuts[sgn])
                draw_part(pen, p, sgn, geom=g)
            for v in m.g.get("fit_info", {}).get("vanes", []):
                pen.rect(v["z_mid"] - v["width"] / 2 + 0.6, sgn * v["r_in"], v["z_mid"] + v["width"] / 2 - 0.6, sgn * v["r_out"], "THIN")
        for k, (t, w) in enumerate(wins):
            b = w.bounds
            pen.circle(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), 0.5 * math.hypot(b[2] - b[0], b[3] - b[1]) + 2 * pen.s, "THIN")
            pen.text((b[2] + 2 * pen.s, b[3] + 3 * pen.s), letters[k], 3.5)
        items, taken = [], []
        for p in ps:
            sd = _side(p)
            row = -1 if (p.kind in ("rotating", "bearing", "seal", "fastener") or sd < 0) else 1
            at = _anchor(p.poly, taken, pen)
            if at is None:                                # nothing of this part in the view
                continue
            z, r = at
            taken.append(pen.P(z, 0)[0])
            items.append((p.item, (z, row * r), row))
        x0p, x1p = pen.P(z0 - 30, 0)[0], pen.P(z1 + 30, 0)[0]
        balloons(pen, items, pen.P(0, rtop)[1], pen.P(0, -rbot)[1], x0p, x1p)
        if c.get("z0_mm") is not None and m.g.get("machine_type", "between_bearing") == "between_bearing":
            yb = -rbot / pen.s - 22
            pen.dim((m.z0, -m.OD / 2), (m.z1, -m.OD / 2), yb + m.OD / 2 / pen.s)
            pen.dim((m.bz[0], -m.OD / 2), (m.bz[1], -m.OD / 2), yb + m.OD / 2 / pen.s - 8)
            pen.dim((m.z1, -m.OD / 2), (m.z1, m.OD / 2), (z1 - m.z1) / pen.s + 10, vertical=True, prefix="%%c")
            st0 = m.g["stages"][0]
            pen.dim((st0["z_center_mm"], 0), (st0["z_center_mm"], st0["D2_mm"] / 2), -6, vertical=True, prefix="%%c", factor=2)
        else:                                             # overhung / pinion: overall, bearing span, impeller centres, D2, volute OD
            below = -(rbot - m.dj / 2) / pen.s              # from the journal surface down to the bottom of the view
            pen.dim((z0, -rbot), (z1, -rbot), -22)
            if len(m.bz) > 1:
                pen.dim((m.bz[0], -m.dj / 2), (m.bz[1], -m.dj / 2), below - 30)
            for k, st in enumerate(sorted(m.g["stages"], key=lambda e: e["z_center_mm"])):
                pen.dim((m.bz[0], -m.dj / 2), (st["z_center_mm"], -m.dj / 2), below - 38 - 8 * k)
                pen.dim((st["z_center_mm"], 0), (st["z_center_mm"], st["D2_mm"] / 2), -6, vertical=True, prefix="%%c", factor=2)
                if st.get("volute_outer_mm"):
                    pen.dim((st["z_exit_mm"], 0), (st["z_exit_mm"], -st["volute_outer_mm"] / 2), 8, vertical=True, prefix="%%c", factor=2)

    nst = len(m.g["stages"]) if m.g.get("machine_type", "between_bearing") != "between_bearing" else 0
    views = [View(name, z0 - 40, -rbot, z1 + 40, rtop, draw, (14, 26, 36 + 8 * (nst + 1), 30))]
    views += [detail_view(m, letters[k], t, w, ps) for k, (t, w) in enumerate(wins)]
    return views, ps


def section(m, first: bool) -> Layout:
    views, ps = section_view(m, f"Pinion {m.pin['pinion']}: longitudinal section" if m.pin else "Longitudinal section")
    notes = Table("Notes", [("", 132)], [["Hatching ISO 128-50: shafts, nuts and rings not hatched; blades and vanes shown in outline."],
                                         [f"Clearances in the details are radial, cold; rotor axial float {FLOAT_MM:g} mm."],
                                         ["Nozzles cut through their axes; see the nozzle schedule."]])
    return Layout([views[:1], views[1:]] if len(views) > 1 else [views], [parts_table(ps), notes], target=5)


# ---------------------------------------------------------------------------------------------------------------- rotor
def _it(d: float, grade: int) -> float:
    row = next((r for r in IT if d <= r[0]), IT[-1])
    return {6: row[1], 7: row[2], 9: row[3]}[grade] / 1000


def _fits_table(rp: list) -> Table:
    rows = []
    for p in sorted(rp, key=lambda q: q.poly.bounds[0]):
        ft = p.features.get("fit")
        if not ft:
            continue
        rows.append([p.name, f"%%c{ft['bore_mm']:.0f}", f"{ft['interference_mm']:.3f}", f"{ft['assembly_temp_c']:.0f}",
                     ft.get("type") or ("pull-up " + f"{ft['pull_up_mm']:.1f} mm" if ft.get("pull_up_mm") else "shrink")])
    return Table("Fits (interference on the diameter)", [("Part", 40), ("Bore", 16), ("Interf. mm", 18), ("Assy. °C", 16), ("Fit", 38)], rows, ROW_H)


def shaft_mass(sh, rho: float = 7850.0) -> float:
    """Mass of a turned part from its half-section (Pappus): m = rho 2 pi A r_c."""
    g = sh.poly
    return rho * 2 * math.pi * g.area * g.centroid.y * 1e-9 if not g.is_empty else 0.0


def item_balloons(pen: Pen, ps: list, y_top: float, y_bot: float, x0: float, x1: float, row_of=None) -> None:
    """Balloons for parts ps drawn in both halves: anchors inside each part (row +1: upper half, -1: lower half)."""
    items, taken = [], []
    for k, p in enumerate(sorted(ps, key=lambda q: q.poly.bounds[0])):
        at = _anchor(p.poly, taken, pen)
        if at is None:
            continue
        z, r = at
        taken.append(pen.P(z, 0)[0])
        row = row_of(p, k) if row_of else (1 if k % 2 == 0 else -1)
        items.append((p.item, (z, row * r), row))
    balloons(pen, items, y_top, y_bot, x0, x1)


def gear_mark(pen: Pen, m, sh) -> None:
    """Pinion gear: pitch lines (chain) across the tooth zone, root and tip lines; teeth not sectioned (ISO 2203)."""
    gf = sh.features.get("gear")
    if not gf:
        return
    za, zb, rp = gf["z0"], gf["z1"], gf["pitch_d"] / 2
    for sg in (1, -1):
        pen.line((za - 4, sg * rp), (zb + 4, sg * rp), "CENTRE")
    gb = m.g.get("gearbox") or {}
    beta = getattr(m.p.train, "gear_helix_angle_deg", None)
    pen.text(((za + zb) / 2, -rp - 4 * pen.s), f"Gear: d = {2 * rp:.1f}, b = {zb - za:.0f}" + (f", helix {beta:g}°" if beta else ""), 2.0)
    if gb:
        pen.text(((za + zb) / 2, -rp - 7.5 * pen.s), f"mates bull gear %%c{gb['bull_gear_mm']:.0f}", 1.8)


def rotor_casing(m) -> dict | None:
    """The analysed casing of an overhung rotor or of this pinion (None for a between-bearing machine)."""
    if m.g.get("machine_type", "between_bearing") == "between_bearing":
        return None
    pin = (m.pin or {}).get("pinion")
    return next((c for c in m.res.get("casings") or [] if c.get("mass_properties") and (pin is None or c.get("pinion") == pin)), None)


def rotor_assembly(m, first: bool) -> Layout:
    rp = [p for p in parts_of(m, "rotor")]
    z0, _, z1, rt = _bounds(rp)
    fi = m.g.get("fit_info", {})
    geared = m.g.get("machine_type", "between_bearing") != "between_bearing"
    sh = next((p for p in rp if p.id.endswith("shaft")), None)
    probes = fi.get("probes", []) if m.g.get("machine_type") != "integrally_geared" else m.pin.get("probes", []) if m.pin else []
    bps = fi.get("balance_planes") or []
    if m.pin:
        bps = [p.features["z_center"] for p in rp if "imp-" in p.id]

    def draw(pen: Pen):
        pen.line((z0 - 40, 0), (z1 + 40, 0), "CENTRE")
        for p in rp:
            draw_part(pen, p, 1)
            draw_part(pen, p, -1, hatch=False, layer="VISIBLE", geom=p.poly.buffer(0))
        for k, zc in enumerate(sorted(bps)[:1] + sorted(bps)[-1:] if len(bps) > 1 else bps):
            pen.poly([(zc, rt + 2 * pen.s), (zc, rt + 7 * pen.s)], "MARK")
            pen.text((zc, rt + 9 * pen.s), f"BP{k + 1}", 2.2)
        for pr in probes:
            r = pr["d"] / 2
            pen.poly([(pr["z"] - 12, -r - 1 * pen.s), (pr["z"] + 12, -r - 1 * pen.s)], "MARK")
            pen.text((pr["z"], -r - 4 * pen.s), pr["label"] + (" + keyphasor" if pr["keyphasor"] else ""), 2.0)
        pen.dim((z0, -rt), (z1, -rt), -14)
        if len(m.bz) > 1:
            pen.dim((m.bz[0], rt), (m.bz[1], rt), 14)
        imps = sorted([p for p in rp if "imp-" in p.id], key=lambda q: q.features["z_center"])
        for k, p in enumerate(imps):
            pen.dim((z0, rt), (p.features["z_center"], rt), 22 + 6 * k)
        if geared:
            if sh:
                gear_mark(pen, m, sh)
            item_balloons(pen, rp, pen.P(0, rt)[1] + 22 + 6 * nimp, pen.P(0, -rt)[1] - 26, pen.P(z0 - 40, 0)[0], pen.P(z1 + 40, 0)[0])
    nimp = sum("imp-" in p.id for p in rp)
    extra = 16 if geared else 0
    v = View(f"Pinion {m.pin['pinion']} rotor assembly (upper half in section, {_f(m.speed)} rpm)" if m.pin else "Rotor assembly (upper half in section)",
             z0 - 50, -rt, z1 + 50, rt, draw, (14, 14, 30 + extra + (12 if geared else 0), 30 + 6 * nimp + extra))
    ac = rotor_casing(m) if geared else None
    if ac:                                                 # the analysed rotor (overhung or this pinion): its own mass properties
        ms, mp = ac["rotor"]["masses"], ac["mass_properties"]
        shaft_kg, tot, cog = mp["shaft_mass_kg"], mp["mass_kg"], mp["cg_m"] * 1e3
    else:
        ms = m.ro["masses"]
        shaft_kg = (shaft_mass(sh) if sh else 0.0) if m.pin else m.g["masses"]["rotor_kg"] - sum(x["mass_kg"] for x in ms)
        tot = sum(x["mass_kg"] for x in ms) + shaft_kg
        cog = (sum(x["mass_kg"] * x["z_m"] * 1e3 for x in ms) + shaft_kg * m.z_end / 2) / max(tot, 1e-9)
    rows = [[x["label"], _f(x["mass_kg"], 1), _f(x["z_m"] * 1e3), _f(x.get("ip_kgm2") or 0, 3)] for x in ms]
    rows += [["Shaft and other parts" if ac else "Shaft", _f(shaft_kg, 1), "-" if ac else _f(m.z_end / 2), "-"],
             ["Total rotor (CG)", _f(tot, 1), _f(cog), _f(ac["mass_properties"]["ip_kgm2"], 3) if ac else "-"]]
    t1 = Table("Masses and inertia", [("Item", 40), ("Mass kg", 18), ("z mm", 16), ("Ip kgm²", 18)], rows, ROW_H)
    t2 = Table("Data", [("Item", 44), ("Value", 64 if geared else 46)], [
        ["Shaft material", str(m.shaft_mat)], ["Impeller material", str(m.imp_mat)], ["Journals", f"%%c{_f(m.dj)} x {_f(m.Lj)} mm"],
        ["Rated speed", f"{_f(m.speed)} rpm"], ["Balance planes", "BP1, BP2 (API 617 low-speed balance)"],
        ["Probe areas", "Marked; see the shaft drawing for runout"]], ROW_H)
    if geared:
        return Layout([[v]], [parts_table(rp, "Rotor parts"), _fits_table(rp), t1, t2], target=5)
    return Layout([[v]], [_fits_table(rp), t1, t2], target=5)


def _ra(pen: Pen, z: float, r: float, ra: str) -> None:
    """ISO 1302 surface texture symbol (material removal required) standing on the surface at (z, r)."""
    x, y = pen.P(z, r)
    pen.msp.add_lwpolyline([(x - 1.6, y + 2.2), (x, y), (x + 3.2, y + 4.8), (x + 7.0, y + 4.8)], dxfattribs={"layer": "THIN"})
    pen.msp.add_line((x - 1.6, y + 2.2), (x + 1.5, y + 2.2), dxfattribs={"layer": "THIN"})
    pen.text((x + 3.6, y + 6.2), ra, 1.8, paper=True)


def _frame(pen: Pen, x: float, y: float, sym: str, val: str, datum: str = "") -> None:
    """ISO 1101 tolerance frame at paper (x, y) (lower left): symbol cell, value, datum."""
    cells = [7.0, 4 + 1.4 * len(val)] + ([4 + 1.6 * len(datum)] if datum else [])
    hh = 5.0
    xx = x
    for k, w in enumerate(cells):
        pen.msp.add_lwpolyline([(xx, y), (xx + w, y), (xx + w, y + hh), (xx, y + hh)], close=True, dxfattribs={"layer": "THIN"})
        if k == 0:
            cx, cy = xx + 3.5, y + 2.5
            if sym == "runout":
                pen.msp.add_line((cx - 1.6, cy - 1.6), (cx + 1.6, cy + 1.6), dxfattribs={"layer": "THIN"})
                pen.msp.add_lwpolyline([(cx + 0.4, cy + 1.6), (cx + 1.6, cy + 1.6), (cx + 1.6, cy + 0.4)], dxfattribs={"layer": "THIN"})
            else:
                pen.msp.add_circle((cx, cy), 1.3, dxfattribs={"layer": "THIN"})
                pen.msp.add_line((cx - 2.2, cy - 1.8), (cx - 0.2, cy + 1.8), dxfattribs={"layer": "THIN"})
                pen.msp.add_line((cx + 0.2, cy - 1.8), (cx + 2.2, cy + 1.8), dxfattribs={"layer": "THIN"})
        else:
            pen.text((xx + w / 2, y + 2.5), val if k == 1 else datum, 2.2, paper=True)
        xx += w


def _datum(pen: Pen, z: float, r: float, letter: str) -> None:
    x, y = pen.P(z, r)
    pen.msp.add_solid([(x - 1.5, y), (x + 1.5, y), (x, y + 2.5)], dxfattribs={"layer": "VISIBLE"})
    pen.msp.add_line((x, y + 2.5), (x, y + 7), dxfattribs={"layer": "THIN"})
    pen.msp.add_lwpolyline([(x - 2.5, y + 7), (x + 2.5, y + 7), (x + 2.5, y + 12), (x - 2.5, y + 12)], close=True, dxfattribs={"layer": "THIN"})
    pen.text((x, y + 9.5), letter, 2.5, paper=True)


def runout_limit(speed_rpm: float) -> tuple[float, float]:
    """API 617: allowed peak-to-peak vibration A = 25.4 sqrt(12000/N) µm (at most 25.4 µm); combined electrical and mechanical
    runout at the probe areas at most 25 % of A or 6 µm, whichever is greater."""
    A = min(25.4 * math.sqrt(12000 / max(speed_rpm, 1)), 25.4)
    return A, max(0.25 * A, 6.0)


def shaft_drawing(m, first: bool) -> Layout:
    sh = next(p for p in parts_of(m, "shaft"))
    runs = sh.features["runs"]
    z0, z1 = runs[0]["z0"], runs[-1]["z1"]
    rmax = max(r["d"] for r in runs) / 2
    jz = [(zb, m.dj) for zb in m.bz]
    probes = (m.pin or {}).get("probes") or m.g.get("fit_info", {}).get("probes", [])
    A, ro_lim = runout_limit(m.speed)
    imps = [p for p in parts_of(m) if "imp-" in p.id]

    def grade(r):
        lab = r["label"]
        if lab.startswith("Journal") or lab.startswith("Thrust"):
            return "h6", 6, "Ra 0.4"
        if lab.startswith(("Seal", "Impeller", "Balance", "Division", "Shaft")) or "hub" in lab.lower():
            return "h6", 6, "Ra 0.8"
        return "h7", 7, "Ra 1.6"

    def draw(pen: Pen):
        pen.line((z0 - 40, 0), (z1 + 40, 0), "CENTRE")
        draw_geom(pen, sh.poly, 1)
        draw_geom(pen, sh.poly, -1)
        for r in runs:                                     # shoulder lines across the shaft (visible edges)
            pen.line((r["z1"], -r["d"] / 2), (r["z1"], r["d"] / 2), "VISIBLE") if r is not runs[-1] else None
        for p in parts_of(m):
            th = p.features.get("thread")
            if th and p.features.get("z0") is not None:
                d = float(th[1:].split("x")[0])
                pen.line((p.features["z0"], 0.46 * d), (p.features["z1"], 0.46 * d), "THIN")
                pen.line((p.features["z0"], -0.46 * d), (p.features["z1"], -0.46 * d), "THIN")
        # diameters with ISO 286 grade and deviations
        for i, r in enumerate(runs):
            if (r["z1"] - r["z0"]) / pen.s < 5:
                continue
            g, gn, ra = grade(r)
            dev = _it(r["d"], gn)
            zc = (r["z0"] + r["z1"]) / 2
            pen.dim((zc, -r["d"] / 2), (zc, r["d"] / 2), 0, vertical=True, prefix="%%c")
            pen.text((zc + 1.5 * pen.s, -r["d"] / 2 - 3 * pen.s), f"{g} (0/-{dev:.3f})", 1.8)
            _ra(pen, zc - 3 * pen.s, r["d"] / 2, ra)
        # lengths from datum face (coupling end), stacked below
        steps = [r["z1"] for r in runs]
        for k, zz in enumerate(steps):
            pen.dim((z0, -runs[0]["d"] / 2), (zz, -next(r["d"] for r in runs if abs(r["z1"] - zz) < 1e-6) / 2),
                    -(rmax - runs[0]["d"] / 2) / pen.s - 10 - 6 * k)
        # datums at the journals, runout and cylindricity frames, probe areas
        for k, (zb, dj) in enumerate(jz[:2]):
            _datum(pen, zb - 0.25 * m.Lj, dj / 2, "AB"[k])
            x, y = pen.P(zb, rmax)
            _frame(pen, x - 10, y + 16, "runout", f"{ro_lim / 1000:.3f}", "A-B")
            _frame(pen, x - 10, y + 22, "cyl", f"{0.5 * _it(dj, 6):.3f}")
            pen.msp.add_line((x, y + 16), (x, pen.P(zb, dj / 2)[1]), dxfattribs={"layer": "THIN"})
        for pr in probes:
            r = pr["d"] / 2
            pen.poly([(pr["z"] - 12, r + 1 * pen.s), (pr["z"] + 12, r + 1 * pen.s)], "MARK")
            x, y = pen.P(pr["z"], rmax)
            _frame(pen, x - 8, y + 30, "runout", f"{ro_lim / 1000:.3f}", "A-B")
            pen.text((pr["z"], rmax + 40 * pen.s), pr["label"] + (" (keyphasor notch)" if pr["keyphasor"] else ""), 2.0)

    v = View("Shaft", z0 - 50, -rmax, z1 + 50, rmax, draw, (14, 14, 22 + 6 * len(runs), 48))
    rows = [[r["label"], f"%%c{r['d']:.0f} {grade(r)[0]}", _f(r["z0"]), _f(r["z1"] - r["z0"]), grade(r)[2]] for r in runs]
    t1 = Table("Shaft steps (from the coupling-end face)", [("Step", 34), ("Diameter", 24), ("From mm", 16), ("Length mm", 18), ("Finish", 16)],
               rows, ROW_H)
    imp_note = ", ".join(sorted({f"%%c{p.features['bore']:.0f}" for p in imps}))
    notes = Table("Notes", [("", 196)], [
        [f"Material {m.shaft_mat}; forging to API 617, ultrasonic tested. General tolerances ISO 2768-mK. Edges 0.5 x 45°."],
        [f"Shoulder fillets R = {sh.features['fillet_rd']:g} x smaller diameter; shaft ends chamfer {sh.features['chamfer']:g} x 45°."],
        [f"Coupling end: {sh.features['coupling_end']}. Impeller seats {imp_note or '-'} for shrink fits (see the fits table)."],
        [f"API 617 runout: allowed vibration A = 25.4 sqrt(12000/N) = {A:.1f} µm at {_f(m.speed)} rpm; combined electrical and"],
        [f"mechanical runout at the probe areas at most max(0.25 A, 6 µm) = {ro_lim:.1f} µm; probe areas burnished, demagnetised (≤ 2 G)."],
        ["Datums A and B: journal axes. Surface texture ISO 1302 (Ra in µm)."]], ROW_H)
    return Layout([[v]], [t1, notes], target=5)


# ---------------------------------------------------------------------------------------------------------------- stator
def stator_bb(m, first: bool) -> Layout:
    sp = [p for p in parts_of(m, "stator")]
    ip = [p for p in parts_of(m) if "imp-" in p.id]
    z0, _, z1, rt = _bounds(sp)
    vanes = m.g.get("fit_info", {}).get("vanes", [])
    dia = next((p for p in sp if p.features.get("vanes")), None)

    def draw(pen: Pen):
        pen.line((z0 - 30, 0), (z1 + 30, 0), "CENTRE")
        pen.text((z0 - 12 * pen.s, 2.5 * pen.s), "Split line", 1.8)
        for p in sp:
            draw_part(pen, p)
        for p in ip:
            draw_geom(pen, p.poly, 1, "PHANTOM")
        for v in vanes:
            pen.rect(v["z_mid"] - v["width"] / 2 + 0.6, v["r_in"], v["z_mid"] + v["width"] / 2 - 0.6, v["r_out"], "THIN")
        if dia:
            v0 = dia.features["vanes"]
            pen.line((v0["z_mid"], rt + 4 * pen.s), (v0["z_mid"], rt + 9 * pen.s), "VISIBLE")
            pen.text((v0["z_mid"] + 2.5 * pen.s, rt + 9 * pen.s), "A", 3.5)
        items, taken = [], []
        for p in sp:
            at = _anchor(p.poly, taken, pen)
            if at is None:                                # nothing of this part in the view
                continue
            z, r = at
            taken.append(pen.P(z, 0)[0])
            items.append((p.item, (z, r), 1 if p.kind == "stationary" else -1))
        balloons(pen, [(k, (z, r if row > 0 else r), row) for k, (z, r), row in items if row > 0], pen.P(0, rt)[1] + 10, 0,
                 pen.P(z0 - 20, 0)[0], pen.P(z1 + 20, 0)[0])
        s0 = m.g["stages"][0]
        pen.dim((z0, 0), (z0, rt), -10, vertical=True, prefix="%%c", factor=2)
        pen.dim((s0["z_center_mm"], 0), (s0["z_center_mm"], s0["D3_mm"] / 2), -6, vertical=True, prefix="%%c", factor=2)
        pen.dim((z0, -4), (z1, -4), -8)

    views = [View("Diaphragm stack (upper half, impellers phantom)", z0 - 40, -10, z1 + 40, rt, draw, (24, 14, 22, 44))]
    if dia:
        v0 = dia.features["vanes"]
        R = v0["r_out"] + 20

        def aa(pen: Pen):
            pen.line((-R - 20, 0), (R + 20, 0), "CENTRE")
            pen.line((0, -R - 20), (0, R + 20), "CENTRE")
            for rr, lay in ((v0["r_out"], "VISIBLE"), (v0["r_in"], "VISIBLE"), (R, "THIN")):
                pen.circle((0, 0), rr, lay)
            cam = return_vanes(v0["r_out"], v0["r_in"], v0["alpha_in"], v0["count"])
            for k in range(v0["count"]):
                ph = 2 * math.pi * k / v0["count"]
                for side in (-1, 1):
                    pen.poly([(r * math.cos(ph + th + side * v0["t"] / 2 / r), r * math.sin(ph + th + side * v0["t"] / 2 / r)) for r, th in cam])
                a, b = cam[0], cam[-1]
                for r, th in (a, b):
                    pen.line((r * math.cos(ph + th - v0["t"] / 2 / r), r * math.sin(ph + th - v0["t"] / 2 / r)),
                             (r * math.cos(ph + th + v0["t"] / 2 / r), r * math.sin(ph + th + v0["t"] / 2 / r)))
            pen.dim((0, 0), (0, v0["r_out"]), R / pen.s + 6, vertical=True, prefix="%%c", factor=2)
        views.append(View("View A-A (return vanes)", -R - 30, -R - 30, R + 30, R + 30, aa, (10, 30, 10, 10)))
    labs = [p for p in parts_of(m) if p.features.get("labyrinth")]
    t = Table("Labyrinths", [("Item", 10), ("Location", 46), ("Ø mm", 14), ("Teeth", 12), ("Pitch", 12), ("c mm", 13), ("Material", 30)],
              [[p.item, p.name, _f(p.features["labyrinth"]["diameter_mm"], 1), p.features["labyrinth"]["teeth"], f"{p.features['labyrinth']['pitch_mm']:.1f}",
                f"{p.features['labyrinth']['clearance_mm']:.2f}", p.material] for p in sorted(labs, key=lambda q: q.item)], ROW_H)
    vt = []
    if vanes:
        vt = [Table("Return vanes", [("Diaphragm after stage", 34), ("Vanes", 13), ("Inlet °", 14), ("Outlet °", 14), ("Width mm", 16), ("t mm", 12)],
                    [[v["stage"], v["count"], f"{v['alpha_in']:.0f}", f"{v['alpha_out']:.0f}", _f(v["width"], 1), _f(v["t"], 1)] for v in vanes], ROW_H)]
    return Layout([views], [parts_table(sp, "Stator parts"), t] + vt, target=5)


# ------------------------------------------------------------------------------------------------------------ assembly
def clearance_table(m) -> Table:
    rows = [[r["location"], r["type"], "-" if r["design_mm"] is None else f"{r['design_mm']:.3f}", f"{r['cold_mm']:.3f}",
             f"{r['float_min_mm']:.3f} / {r['float_max_mm']:.3f}", r["status"]] for r in m.g.get("clearances", []) if (r.get("location") or "")
            and (not m.pin or r.get("pinion") == m.pin["pinion"])]
    return Table("Clearances (cold; at both float ends)", [("Location", 52), ("Type", 14), ("Design", 15), ("Cold", 15), ("Float ends", 26), ("Status", 14)], rows, ROW_H)


def assembly(m, first: bool) -> Layout:
    ps = [p for p in parts_of(m, "assembly") if p.kind != "fastener" or "nut" in p.name.lower()]
    z0, _, z1, rt = _bounds(ps)
    col = next((p for p in ps if p.id.endswith("collar")), None)
    imps = sorted([p for p in ps if "imp-" in p.id], key=lambda q: q.features["z_center"])

    def draw(pen: Pen):
        pen.line((z0 - 30, 0), (z1 + 30, 0), "CENTRE")
        for p in ps:
            draw_part(pen, p)
        if col:
            zc = col.poly.bounds[0]
            for k, p in enumerate(imps):
                pen.dim((p.features["z_exit"], p.features["D2"] / 2), (zc, col.poly.bounds[3]), (rt - p.features["D2"] / 2) / pen.s + 8 + 6 * k)
        else:
            for k, p in enumerate(imps):
                pen.dim((z0, rt), (p.features["z_exit"], rt), 8 + 6 * k)
        pen.dim((z0, -2), (z1, -2), -8)
    v = View("Rotor in the diaphragm stack (bundle, upper half)", z0 - 40, -10, z1 + 40, rt, draw, (14, 14, 18, 14 + 6 * max(len(imps), 1)))
    notes = Table("Notes", [("", 148)], [[f"Axial positions from the thrust collar face (rotor at the middle of its {FLOAT_MM:g} mm float)."],
                                         ["Radial clearances: Shapely distance between rotating and stationary profiles."],
                                         ["Axial gaps: free travel of each impeller toward the stator, cold and at both float ends."]], ROW_H)
    return Layout([[v]], [clearance_table(m), notes], target=5)


# ------------------------------------------------------------------------------------------------------------ impeller
def impeller_groups(m) -> list:
    """Distinct impellers (same D2, b2, eye, hub, bore and blades), each with the stages that use it."""
    groups = {}
    for p in sorted([q for q in parts_of(m) if "imp-" in q.id], key=lambda q: q.features["stage"]):
        f = p.features
        key = (round(f["D2"], 1), round(f["b2"], 1), round(f["D1"], 1), round(f["hub_d"], 1), round(f["bore"], 1), f["blades"])
        groups.setdefault(key, []).append(p)
    return list(groups.values())


def impeller_sheet(m, first: bool, page: int = 0) -> Layout:
    grp = impeller_groups(m)[page]
    p = grp[0]
    f = p.features
    zc, d = f["z_center"], f["direction"]
    loc = lambda g: translate(scale(g, xfact=d, origin=(zc, 0)), xoff=-zc)        # noqa: E731  (eye on the left, centre at 0)
    poly, pas = loc(p.poly), loc(f["passage"])
    b = poly.bounds
    r2, r1, rh, rb = f["D2"] / 2, f["D1"] / 2, f["hub_d"] / 2, f["bore"] / 2
    ue = -f["length"] / 2

    def merid(pen: Pen):
        pen.line((b[0] - 20, 0), (b[2] + 20, 0), "CENTRE")
        for sg in (1, -1):                                                         # full section, both halves cut
            draw_geom(pen, poly.difference(pas), sg, "VISIBLE", p.hatch)
            draw_geom(pen, pas, sg, "THIN")
        for k, (rr, lab) in enumerate(((r2, "D2"), (f["eye_seal_d"] / 2, "seal"), (r1, "eye"), (rh, "hub"), (rb, "bore"))):
            pen.dim((b[2], -rr), (b[2], rr), 8 + 9 * k, vertical=True, prefix="%%c")
        zx = f["length"] / 2 - f["disc_t"] - f["b2"] / 2
        pen.dim((zx - f["b2"] / 2, r2), (zx + f["b2"] / 2, r2), 8, prefix="b2 = ")
        pen.dim((zx + f["b2"] / 2, r2), (f["length"] / 2, r2), 16, prefix="")
        pen.dim((zx - f["b2"] / 2 - f["cover_t"], r2), (zx - f["b2"] / 2, r2), 24)
        pen.dim((b[0], -rb), (b[2], -rb), -(r2 - rb) / pen.s - 10)
        pen.dim((ue, -r1), (b[0], -r1), -(r2 - r1) / pen.s - 18) if b[0] < ue - 1 else None
        _ra(pen, 0, rb, "Ra 0.8")
    v1 = View("Meridional section", b[0] - 20, -r2, b[2] + 60, r2, merid, (14, 50, 26, 34))
    cam = blade_camber(f)
    nb = f["blades"] or 1
    t = f["blade_t"]

    def front(pen: Pen):
        R = r2 + 10
        pen.line((-R - 10, 0), (R + 10, 0), "CENTRE")
        pen.line((0, -R - 10), (0, R + 10), "CENTRE")
        pen.circle((0, 0), r2)
        pen.circle((0, 0), f["eye_seal_d"] / 2, "THIN")
        pen.circle((0, 0), r1, "HIDDEN")
        pen.circle((0, 0), rh, "THIN")
        pen.circle((0, 0), rb)
        for k in range(nb):
            ph = 2 * math.pi * k / nb
            for side in (-1, 1):
                pen.poly([(r * math.cos(ph - th + side * t / 2 / r), r * math.sin(ph - th + side * t / 2 / r)) for r, th in cam], "VISIBLE")
            for r, th in (cam[0], cam[-1]):
                pen.line((r * math.cos(ph - th - t / 2 / r), r * math.sin(ph - th - t / 2 / r)), (r * math.cos(ph - th + t / 2 / r), r * math.sin(ph - th + t / 2 / r)))
        pen.text((0, -R - 6 * pen.s), "Rotation: anticlockwise seen from the eye", 2.0)
    v2 = View("Front view (cover removed, blades)", -r2 - 20, -r2 - 20, r2 + 20, r2 + 20, front, (10, 10, 18, 10))
    bi = f["beta_inlet"]
    rows = [[k, f"{bi.get(k):.1f}" if bi.get(k) else "-"] for k in ("hub", "mean", "tip")] + [["outlet", f"{f['beta_outlet']:.1f}"]]
    ta = Table("Blade angles (from the tangent, °)", [("Station", 24), ("Blade angle", 26)], rows, ROW_H)
    ft = f["fit"]
    td = Table("Impeller data", [("Item", 46), ("Value", 52)], [
        ["Used at stage(s)", ", ".join(str(q.features["stage"]) for q in grp)], ["D2 / b2", f"%%c{f['D2']:.1f} / {f['b2']:.2f} mm"],
        ["Eye / hub / bore", f"%%c{f['D1']:.1f} / %%c{f['hub_d']:.1f} / %%c{f['bore']:.1f} mm"], ["Blades", f"{nb} (splitters {f['splitters']}), t = {t:.1f} mm"],
        ["Backsweep", f"{f['backsweep_deg']:.0f}° from radial"], ["Disc / cover at tip", f"{f['disc_t']:.1f} / {f['cover_t']:.1f} mm"],
        ["Material", p.material], ["Mass (one)", f"{f['mass_kg']:.1f} kg" if f.get("mass_kg") else "-"],
        ["Shrink fit", f"{ft['interference_mm']:.3f} mm on %%c{ft['bore_mm']:.0f}, assemble at {ft['assembly_temp_c']:.0f} °C"]], ROW_H)
    notes = Table("Notes", [("", 110)], [["Balance: API 617 G2.5 or 4W/N per plane, after the bore is finished."],
                                         ["Overspeed test at 115 % of MCS before final balancing (API 617)."],
                                         ["Blade angles linear in radius from the inlet to the outlet blade angle."]], ROW_H)
    return Layout([[v1, v2]], [td, ta, notes], target=2)
