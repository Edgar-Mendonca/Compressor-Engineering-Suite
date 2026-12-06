"""3D model of the machine (0.6.7): parts from the machine geometry, a STEP AP214 writer and a triangle mesh for the viewer.

No CAD kernel is needed. Two kinds of part make up the model:

- Solids of revolution: a closed (z, r) profile turned a full turn about an axis. They are written as exact B-rep solids
  (planes, cylinders and cones bounded by circles), so a CAD program reads them as true solids that can be measured and edited.
- Faceted solids: closed polyhedra with planar faces (volutes, gearbox), written as B-rep solids with planar faces.

Every part is one body in a STEP assembly, named and coloured, in millimetres. Axes: z along the shaft (from the coupling
end), y up, x horizontal; an integrally geared machine has z along the bull gear axis and the pinions at their (x, y).
"""

from __future__ import annotations

import math
import time

import numpy as np

EPS = 1e-6
COLOURS = {"SHAFT": (0.55, 0.57, 0.60), "IMPELLER": (0.80, 0.55, 0.20), "BEARING": (0.85, 0.75, 0.25), "CASING": (0.62, 0.70, 0.78),
           "NOZZLE": (0.45, 0.55, 0.68), "VOLUTE": (0.55, 0.66, 0.76), "GEAR": (0.75, 0.42, 0.25), "GEARBOX": (0.70, 0.74, 0.70)}
Z_AXIS = ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))


# ------------------------------------------------------------------------------------------------------------ parts
def _rev(name, layer, profile, frame=Z_AXIS):
    return {"name": name, "layer": layer, "kind": "rev", "profile": [(float(z), float(r)) for z, r in profile], "frame": frame}


def _clean(pts: list) -> list:
    """Closed polygon (z, r): drop repeats and collinear points, make it anticlockwise in (z, r), keep r >= 0.
    If a sloped edge meets the axis, the axis points move off it by 0.5 mm (a tiny bore) so that no cone ends in an apex."""
    p = [(round(float(z), 2), round(max(float(r), 0.0), 2)) for z, r in pts]
    out = []
    for q in p:
        if not out or abs(q[0] - out[-1][0]) > 1e-4 or abs(q[1] - out[-1][1]) > 1e-4:
            out.append(q)
    if len(out) > 1 and abs(out[0][0] - out[-1][0]) < 1e-4 and abs(out[0][1] - out[-1][1]) < 1e-4:
        out.pop()
    changed = True
    while changed and len(out) > 3:
        changed = False
        for i in range(len(out)):
            a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
            if abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) < 1e-6 * (1 + abs(c[0] - a[0]) + abs(c[1] - a[1])) ** 2:
                out.pop(i)
                changed = True
                break
    area = sum(out[i - 1][0] * out[i][1] - out[i][0] * out[i - 1][1] for i in range(len(out))) / 2
    if area < 0:
        out.reverse()
    n = len(out)
    if any((out[i][1] < EPS) != (out[(i + 1) % n][1] < EPS) and abs(out[i][0] - out[(i + 1) % n][0]) > 1e-6 for i in range(n)):
        out = [(z, max(r, 0.5)) for z, r in out]
    return out if len(out) >= 3 and abs(area) > 1e-3 else []


def _frame(origin, axis):
    a = np.asarray(axis, float)
    a /= np.linalg.norm(a)
    ref = np.array([1.0, 0, 0]) if abs(a[0]) < 0.9 else np.array([0, 1.0, 0])
    x = ref - a * (ref @ a)
    return tuple(map(float, origin)), tuple(map(float, a)), tuple(map(float, x / np.linalg.norm(x)))


def _shaft(shapes: list) -> list:
    rect = []
    for s in shapes:
        if s["layer"] in ("SHAFT", "SEAL") and s["closed"]:
            zs, rs = [p[0] for p in s["pts"]], [p[1] for p in s["pts"]]
            if min(rs) < EPS:
                rect.append((min(zs), max(zs), max(rs)))
    rect.sort()
    if not rect:
        return []
    prof = [(rect[0][0], 0.0)]
    for z0, z1, r in rect:
        prof += [(z0, r), (z1, r)]
    return prof + [(rect[-1][1], 0.0)]


def _pipe(name, layer, base, top, axis_pt, axis, r_in, r_out):
    """Nozzle pipe with a weld-neck flange, from `base` to `top` along the axis through axis_pt."""
    tf, rf = max(0.12 * 2 * r_out, 15.0), 1.55 * r_out
    prof = [(base, r_in), (top, r_in), (top, rf), (top - tf, rf), (top - tf, r_out), (base, r_out)]
    return _rev(name, layer, prof, _frame(axis_pt, axis))


def volute_tube(name, st: dict, centre, axis_z: float, n_th: int = 36, n_ph: int = 16) -> dict:
    """Volute body: a tube whose circular section grows with the angle from the tongue, round the shaft axis at z = axis_z.
    The largest section (360°) is at the top, where the discharge leaves; the tongue is next to it."""
    r3, rc, wall = st["D3_mm"] / 2, st["volute_section_mm"] / 2, st.get("diaphragm_wall_mm") or 12.0
    cx, cy = centre
    rings = []
    for i in range(n_th + 1):
        th = 360.0 * i / n_th
        rho = max(rc * math.sqrt(th / 360), 0.12 * rc)
        R, phi = r3 + rho, math.radians(90 + 360 - th)
        u = np.array([math.cos(phi), math.sin(phi), 0.0])
        c = np.array([cx, cy, axis_z]) + R * u
        ring = [c + (rho + wall) * (math.cos(2 * math.pi * j / n_ph) * u + math.sin(2 * math.pi * j / n_ph) * np.array([0, 0, 1.0]))
                for j in range(n_ph)]
        rings.append(ring)
    verts = [p for ring in rings for p in ring]
    faces = []
    for i in range(n_th):
        for j in range(n_ph):
            a, b = i * n_ph + j, i * n_ph + (j + 1) % n_ph
            c, d = a + n_ph, b + n_ph
            faces += [[a, d, c], [a, b, d]]
    faces.append(list(range(n_ph))[::-1])
    faces.append([n_th * n_ph + j for j in range(n_ph)])
    return _orient({"name": name, "layer": "VOLUTE", "kind": "poly", "verts": [tuple(map(float, v)) for v in verts], "faces": faces})


def box(name, layer, lo, hi) -> dict:
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    f = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [2, 3, 7, 6], [1, 2, 6, 5], [0, 4, 7, 3]]
    return _orient({"name": name, "layer": layer, "kind": "poly", "verts": v, "faces": f})


def _orient(part: dict) -> dict:
    """Faces anticlockwise seen from outside (positive enclosed volume)."""
    v = np.asarray(part["verts"])
    vol = sum(np.dot(v[f[0]], np.cross(v[f[k]], v[f[k + 1]])) for f in part["faces"] for k in range(1, len(f) - 1)) / 6
    if vol < 0:
        part["faces"] = [f[::-1] for f in part["faces"]]
    return part


def _outline_parts(shapes: list, frame, tag: str = "", axial_suction: bool = True) -> list:
    parts, last = [], ""
    for s in shapes:
        lab = s["label"]
        if not s["closed"] or s["layer"] in ("PASSAGE", "CENTRE", "SHAFT", "SEAL"):
            continue
        if s["layer"] == "CASING" and lab.startswith("Volute"):
            continue
        if s["layer"] == "NOZZLE" and not (axial_suction and lab.startswith("Suction")):
            continue
        if s["layer"] == "IMPELLER":
            lab = f"{lab} hub" if lab else f"{last} shroud"
            last = s["label"] or last
        parts.append(_rev(f"{tag}{lab or s['layer'].title()}", s["layer"], s["pts"], frame))
    return parts


def machine_parts(geo: dict) -> list[dict]:
    """The parts of the machine, from res['geometry']."""
    mt = geo.get("machine_type", "between_bearing")
    parts = []
    if mt == "integrally_geared":
        gb = geo["gearbox"]
        R, b, dep = gb["bull_gear_mm"] / 2, gb["face_width_mm"], float(gb["depth_mm"])
        rs = max(0.12 * R, 60.0)
        parts.append(_rev("Bull gear", "GEAR", [(-dep / 2 - 450, 0), (-dep / 2 - 450, rs), (-b / 2, rs), (-b / 2, R), (b / 2, R), (b / 2, rs),
                                                (dep / 2 + 40, rs), (dep / 2 + 40, 0)]))
        w, h = gb["width_mm"], gb["height_mm"]
        parts.append(box("Gearbox", "GEARBOX", (-w / 2, -h / 2, -dep / 2), (w / 2, h / 2, dep / 2)))
        for p in geo["pinions"]:
            k = p["pinion"]
            fr = ((p["x_mm"], p["y_mm"], -p["gear_z_mm"]), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
            parts.append(_rev(f"Pinion {k} shaft", "SHAFT", _shaft(p["outline"]), fr))
            parts += _outline_parts(p["outline"], fr, f"P{k} ")
            for st in (s for s in geo["stages"] if s.get("pinion") == k):
                parts += _volute_and_discharge(st, geo, (p["x_mm"], p["y_mm"]), st["z_exit_mm"] - p["gear_z_mm"])
    else:
        parts.append(_rev("Shaft", "SHAFT", _shaft(geo["outline"])))
        parts += _outline_parts(geo["outline"], Z_AXIS, axial_suction=mt == "overhung")
        if mt == "overhung":
            for st in geo["stages"]:
                parts += _volute_and_discharge(st, geo, (0.0, 0.0), st["z_exit_mm"])
        else:
            for s in geo["outline"]:
                if s["layer"] == "NOZZLE" and s["closed"]:
                    zs, rs = [q[0] for q in s["pts"]], [q[1] for q in s["pts"]]
                    ro = (max(zs) - min(zs)) / 2
                    n = _match(geo, s["label"])
                    ri = min(n["bore_mm"] / 2, 0.9 * ro) if n else 0.8 * ro
                    parts.append(_pipe(s["label"], "NOZZLE", min(rs), max(rs), (0, 0, (max(zs) + min(zs)) / 2), (0, 1, 0), ri, ro))
    # unique names, clean profiles
    seen, out = {}, []
    for p in parts:
        if p["kind"] == "rev":
            p["profile"] = _clean(p["profile"])
            if not p["profile"]:
                continue
        seen[p["name"]] = seen.get(p["name"], 0) + 1
        if seen[p["name"]] > 1:
            p["name"] = f"{p['name']} ({seen[p['name']]})"
        p["colour"] = COLOURS.get(p["layer"], (0.6, 0.6, 0.6))
        out.append(p)
    return out


def _match(geo, label):
    nps = label.split()[-1].rstrip('"') if label else ""
    kind = label.split()[0] if label else ""
    return next((n for n in geo["nozzles"] if n["service"].startswith(kind) and str(n["nps_in"]) == nps), None)


def _volute_and_discharge(st, geo, centre, z_exit):
    out = [volute_tube(f"Volute stage {st['stage']}", st, centre, z_exit)]
    n = next((n for n in geo["nozzles"] if n["service"].startswith("Discharge") and n["service"].endswith(f"stage {st['stage']}")), None)
    if n:
        top = st["volute_outer_mm"] / 2
        ro = n["bore_mm"] / 2 + max(8.0, 0.06 * n["bore_mm"])
        out.append(_pipe(f"Discharge {n['nps_in']}\" stage {st['stage']}", "NOZZLE", top - (st["volute_section_mm"] / 2), top + 1.4 * n["bore_mm"],
                         (centre[0], centre[1], z_exit), (0, 1, 0), n["bore_mm"] / 2, ro))
    return out


# ------------------------------------------------------------------------------------------------------------- mesh
def _frame_np(frame):
    o, a, x = (np.asarray(v, float) for v in frame)
    return o, a, x, np.cross(a, x)


def mesh(parts: list[dict], n: int = 48) -> list[dict]:
    """Triangles of every part for the viewer: flat position list (mm) and index list."""
    out = []
    for p in parts:
        if p["kind"] == "rev":
            o, a, x, y = _frame_np(p["frame"])
            prof = p["profile"]
            pos, idx = [], []
            c, s = np.cos(np.linspace(0, 2 * np.pi, n, endpoint=False)), np.sin(np.linspace(0, 2 * np.pi, n, endpoint=False))
            for i in range(len(prof)):
                (z0, r0), (z1, r1) = prof[i], prof[(i + 1) % len(prof)]
                if r0 < EPS and r1 < EPS:
                    continue
                base = len(pos)
                for (z, r) in ((z0, r0), (z1, r1)):
                    for k in range(n):
                        pos.append(o + z * a + r * (c[k] * x + s[k] * y))
                for k in range(n):
                    k2 = (k + 1) % n
                    i0, i1, j0, j1 = base + k, base + k2, base + n + k, base + n + k2
                    idx += [i0, j0, j1, i0, j1, i1]
            pos = np.asarray(pos)
        else:
            pos = np.asarray(p["verts"], float)
            idx = [t for f in p["faces"] for k in range(1, len(f) - 1) for t in (f[0], f[k], f[k + 1])]
        out.append({"name": p["name"], "layer": p["layer"], "colour": p["colour"],
                    "positions": np.round(pos.ravel(), 1).tolist(), "indices": [int(i) for i in idx]})
    return out


def to_stl(parts: list[dict], name: str = "model") -> bytes:
    """Binary STL of all parts (mm)."""
    import struct
    tris = []
    for m in mesh(parts):
        v = np.asarray(m["positions"]).reshape(-1, 3)
        i = np.asarray(m["indices"]).reshape(-1, 3)
        tris.append(v[i])
    t = np.concatenate(tris) if tris else np.zeros((0, 3, 3))
    nrm = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
    rec = np.zeros(len(t), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = nrm, t
    return struct.pack("<80sI", name.encode("ascii", "replace")[:80], len(t)) + rec.tobytes()


def volume(part: dict) -> float:
    """Enclosed volume (mm³): Pappus for a solid of revolution, divergence theorem for a polyhedron."""
    if part["kind"] == "rev":
        p = part["profile"]
        A = Rc = 0.0
        for i in range(len(p)):
            (z0, r0), (z1, r1) = p[i - 1], p[i]
            cr = z0 * r1 - z1 * r0
            A += cr
            Rc += (r0 + r1) * cr
        A /= 2
        return abs(2 * math.pi * Rc / 6)
    v = np.asarray(part["verts"])
    return float(sum(np.dot(v[f[0]], np.cross(v[f[k]], v[f[k + 1]])) for f in part["faces"] for k in range(1, len(f) - 1)) / 6)


# ------------------------------------------------------------------------------------------------------------- STEP
class _W:
    def __init__(self):
        self.lines, self.n = [], 0
        self._pts, self._dirs = {}, {}

    def add(self, s: str) -> str:
        self.n += 1
        self.lines.append(f"#{self.n}={s};")
        return f"#{self.n}"

    @staticmethod
    def f(x: float) -> str:
        x = float(x)
        if abs(x) < 1e-12:
            x = 0.0
        s = repr(round(x, 9))
        return s if ("." in s or "e" in s) else s + "."

    def pt(self, p) -> str:
        key = tuple(round(float(c), 6) for c in p)
        if key not in self._pts:
            self._pts[key] = self.add(f"CARTESIAN_POINT('',({','.join(self.f(c) for c in key)}))")
        return self._pts[key]

    def dir(self, d) -> str:
        d = np.asarray(d, float)
        d = d / np.linalg.norm(d)
        key = tuple(round(float(c), 12) for c in d)
        if key not in self._dirs:
            self._dirs[key] = self.add(f"DIRECTION('',({','.join(self.f(c) for c in key)}))")
        return self._dirs[key]

    def loop(self, edges: list) -> str:
        """EDGE_LOOP of (edge, same direction) pairs."""
        oe = [self.add(f"ORIENTED_EDGE('',*,*,{e},{'.T.' if fw else '.F.'})") for e, fw in edges]
        return self.add(f"EDGE_LOOP('',({','.join(oe)}))")

    def bound(self, loop: str, fw: bool, outer: bool = True) -> str:
        return self.add(f"{'FACE_OUTER_BOUND' if outer else 'FACE_BOUND'}('',{loop},{'.T.' if fw else '.F.'})")

    def ax2(self, o, a, x) -> str:
        return self.add(f"AXIS2_PLACEMENT_3D('',{self.pt(o)},{self.dir(a)},{self.dir(x)})")


def _line(w: _W, p0, p1) -> str:
    d = np.asarray(p1, float) - np.asarray(p0, float)
    L = float(np.linalg.norm(d))
    vec = w.add(f"VECTOR('',{w.dir(d)},{w.f(L)})")
    return w.add(f"LINE('',{w.pt(p0)},{vec})")


def _rev_solid(w: _W, part: dict) -> str:
    o, a, x, y = _frame_np(part["frame"])
    prof = part["profile"]
    n = len(prof)
    P = lambda z, r: o + z * a + r * x                          # noqa: E731  (seam at angle 0)
    vtx, circ = {}, {}
    for i, (z, r) in enumerate(prof):
        if r > EPS:
            vtx[i] = w.add(f"VERTEX_POINT('',{w.pt(P(z, r))})")
            c = w.add(f"CIRCLE('',{w.ax2(o + z * a, a, x)},{w.f(r)})")
            circ[i] = w.add(f"EDGE_CURVE('',{vtx[i]},{vtx[i]},{c},.T.)")
        else:
            vtx[i] = w.add(f"VERTEX_POINT('',{w.pt(o + z * a)})")
    faces = []
    for i in range(n):
        j = (i + 1) % n
        (z0, r0), (z1, r1) = prof[i], prof[j]
        if r0 < EPS and r1 < EPS:
            continue
        dz, dr = z1 - z0, r1 - r0
        # outward normal of an anticlockwise (z, r) polygon: (dr, -dz)
        if abs(dz) < 1e-9:                                      # plane: annulus or disc
            surf = w.add(f"PLANE('',{w.ax2(o + z0 * a, a, x)})")
            sense = dr > 0                                      # outward along +a
            bounds = []
            # each circle traversed counter-clockwise about +a; the outer bound must run anticlockwise seen from outside
            rout, rin = (i, j) if r0 > r1 else (j, i)
            nrm_pos = sense
            bounds.append(w.bound(w.loop([(circ[rout], True)]), nrm_pos))
            if rin in circ:
                bounds.append(w.bound(w.loop([(circ[rin], True)]), not nrm_pos, outer=False))
            faces.append(w.add(f"ADVANCED_FACE('',({','.join(bounds)}),{surf},{'.T.' if sense else '.F.'})"))
            continue
        if abs(dr) < 1e-9:
            surf = w.add(f"CYLINDRICAL_SURFACE('',{w.ax2(o + z0 * a, a, x)},{w.f(r0)})")
        else:
            ax_dir = a if dr / dz > 0 else -a
            semi = math.atan(abs(dr) / abs(dz))
            surf = w.add(f"CONICAL_SURFACE('',{w.ax2(o + z0 * a, ax_dir, x)},{w.f(r0)},{w.f(semi)})")
        sense = dz < 0                                          # outward away from the axis
        seam = w.add(f"EDGE_CURVE('',{vtx[i]},{vtx[j]},{_line(w, P(z0, r0), P(z1, r1))},.T.)")
        # loop on the (angle, z) parameter rectangle: circle at z0, seam up, circle at z1 back, seam down
        if dz > 0:
            es = [(circ[i], ".T."), (seam, ".T."), (circ[j], ".F."), (seam, ".F.")]
        else:
            es = [(circ[i], ".F."), (seam, ".T."), (circ[j], ".T."), (seam, ".F.")]
        bound = w.bound(w.loop([(e, fw == ".T.") for e, fw in es if e is not None]), True)
        faces.append(w.add(f"ADVANCED_FACE('',({bound}),{surf},{'.T.' if sense else '.F.'})"))
    shell = w.add(f"CLOSED_SHELL('',({','.join(faces)}))")
    return w.add(f"MANIFOLD_SOLID_BREP('{_esc(part['name'])}',{shell})")


def _poly_solid(w: _W, part: dict) -> str:
    v = np.asarray(part["verts"], float)
    vp = [w.add(f"VERTEX_POINT('',{w.pt(p)})") for p in v]
    edges, faces = {}, []
    for f in part["faces"]:
        oe = []
        for k in range(len(f)):
            a_, b_ = f[k], f[(k + 1) % len(f)]
            key = (min(a_, b_), max(a_, b_))
            if key not in edges:
                edges[key] = w.add(f"EDGE_CURVE('',{vp[key[0]]},{vp[key[1]]},{_line(w, v[key[0]], v[key[1]])},.T.)")
            oe.append((edges[key], a_ == key[0]))
        pts = v[f]
        nrm = sum(np.cross(pts[k], pts[(k + 1) % len(f)]) for k in range(len(f)))
        e0 = pts[1] - pts[0]
        surf = w.add(f"PLANE('',{w.ax2(pts[0], nrm, e0 - nrm * (e0 @ nrm) / (nrm @ nrm))})")
        faces.append(w.add(f"ADVANCED_FACE('',({w.bound(w.loop(oe), True)}),{surf},.T.)"))
    shell = w.add(f"CLOSED_SHELL('',({','.join(faces)}))")
    return w.add(f"MANIFOLD_SOLID_BREP('{_esc(part['name'])}',{shell})")


def _esc(s: str) -> str:
    return "".join(c if 32 <= ord(c) < 127 and c != "'" else ("''" if c == "'" else "_") for c in s.replace("–", "-").replace("Ø", "D"))


def to_step(parts: list[dict], name: str = "CentriForge model", author: str = "", org: str = "") -> bytes:
    """STEP AP214 (AUTOMOTIVE_DESIGN) assembly: one part per body, named and coloured, in millimetres."""
    w = _W()
    ctx_app = w.add("APPLICATION_CONTEXT('automotive design')")
    w.add(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,{ctx_app})")
    pctx = w.add(f"PRODUCT_CONTEXT('',{ctx_app},'mechanical')")
    pdctx = w.add(f"PRODUCT_DEFINITION_CONTEXT('part definition',{ctx_app},'design')")
    mm = w.add("(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.))")
    rad = w.add("(NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.))")
    sr = w.add("(NAMED_UNIT(*) SI_UNIT($,.STERADIAN.) SOLID_ANGLE_UNIT())")
    unc = w.add(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-04),{mm},'distance_accuracy_value','confusion accuracy')")
    ctx = w.add(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT(({unc})) "
                f"GLOBAL_UNIT_ASSIGNED_CONTEXT(({mm},{rad},{sr})) REPRESENTATION_CONTEXT('Context','3D Context with UNIT and UNCERTAINTY'))")

    def product(nm):
        pr = w.add(f"PRODUCT('{_esc(nm)}','{_esc(nm)}','',({pctx}))")
        w.add(f"PRODUCT_RELATED_PRODUCT_CATEGORY('part',$,({pr}))")
        pdf = w.add(f"PRODUCT_DEFINITION_FORMATION('','',{pr})")
        pd = w.add(f"PRODUCT_DEFINITION('design','',{pdf},{pdctx})")
        return pd, w.add(f"PRODUCT_DEFINITION_SHAPE('','',{pd})")

    o = (0.0, 0.0, 0.0)
    asm_pd, asm_pds = product(name)
    asm_ax = w.ax2(o, (0, 0, 1), (1, 0, 0))
    item_axes, styled, per = [], [], []
    for k, p in enumerate(parts):
        pd, pds = product(p["name"])
        solid = _rev_solid(w, p) if p["kind"] == "rev" else _poly_solid(w, p)
        ax = w.ax2(o, (0, 0, 1), (1, 0, 0))
        rep = w.add(f"ADVANCED_BREP_SHAPE_REPRESENTATION('{_esc(p['name'])}',({ax},{solid}),{ctx})")
        w.add(f"SHAPE_DEFINITION_REPRESENTATION({pds},{rep})")
        r, g, b = p["colour"]
        col = w.add(f"COLOUR_RGB('',{w.f(r)},{w.f(g)},{w.f(b)})")
        fac = w.add(f"FILL_AREA_STYLE_COLOUR('',{col})")
        fill = w.add(f"FILL_AREA_STYLE('',({fac}))")
        ssfa = w.add(f"SURFACE_STYLE_FILL_AREA({fill})")
        sss = w.add(f"SURFACE_SIDE_STYLE('',({ssfa}))")
        ssu = w.add(f"SURFACE_STYLE_USAGE(.BOTH.,{sss})")
        psa = w.add(f"PRESENTATION_STYLE_ASSIGNMENT(({ssu}))")
        styled.append(w.add(f"STYLED_ITEM('color',({psa}),{solid})"))
        a_ax = w.ax2(o, (0, 0, 1), (1, 0, 0))
        item_axes.append(a_ax)
        per.append((pd, rep, ax, a_ax, k, p["name"]))
    asm_rep = w.add(f"SHAPE_REPRESENTATION('{_esc(name)}',({','.join([asm_ax] + item_axes)}),{ctx})")
    w.add(f"SHAPE_DEFINITION_REPRESENTATION({asm_pds},{asm_rep})")
    for pd, rep, ax, a_ax, k, nm in per:
        nauo = w.add(f"NEXT_ASSEMBLY_USAGE_OCCURRENCE('{k + 1}','{_esc(nm)}','',{asm_pd},{pd},$)")
        pds_n = w.add(f"PRODUCT_DEFINITION_SHAPE('','',{nauo})")
        idt = w.add(f"ITEM_DEFINED_TRANSFORMATION('','',{ax},{a_ax})")
        rr = w.add(f"(REPRESENTATION_RELATIONSHIP('','',{rep},{asm_rep}) REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION({idt}) SHAPE_REPRESENTATION_RELATIONSHIP())")
        w.add(f"CONTEXT_DEPENDENT_SHAPE_REPRESENTATION({rr},{pds_n})")
    w.add(f"MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',({','.join(styled)}),{ctx})")
    ts = time.strftime("%Y-%m-%dT%H:%M:%S")
    from compsuite import __version__
    head = ["ISO-10303-21;", "HEADER;", f"FILE_DESCRIPTION(('{_esc(name)}'),'2;1');",
            f"FILE_NAME('{_esc(name)}.step','{ts}',('{_esc(author)}'),('{_esc(org)}'),'CentriForge {__version__}','CentriForge','');",
            "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));", "ENDSEC;", "DATA;"]
    return ("\n".join(head + w.lines + ["ENDSEC;", "END-ISO-10303-21;", ""])).encode("ascii")


def model(project, res: dict) -> dict:
    """Parts, mesh and summary of the 3D model of a project's results."""
    parts = machine_parts(res["geometry"])
    return {"parts": [{"name": p["name"], "layer": p["layer"], "kind": p["kind"], "volume_cm3": volume(p) / 1e3} for p in parts],
            "mesh": mesh(parts), "machine_type": res["geometry"].get("machine_type", "between_bearing")}
