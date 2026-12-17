"""Machine parts (0.7.1): the machine as closed half-section profiles in (z, r) mm instead of loose outlines.

Every part is a closed polygon (Shapely 2; a MultiPolygon where a part is held together by vanes out of the section plane)
with its item number, name, quantity, material, kind (rotating, stationary, casing, bearing, seal, fastener), hatch, features
(labyrinth teeth, blades, vanes, bolts, fits) and the drawings it belongs to. The drawings, the 3D model and the checks read
the parts; the old `outline` is made from them.

Rotor parts come from the rotor model (shaft sections, impellers, sleeves, balance piston, thrust collar, coupling hub).
The stator is a solid annulus minus the gas path, minus the rotor with its side gap, minus the seals and bearings, cut into
diaphragms at the split planes (the diffuser mid-planes). Labyrinths are separate stationary parts whose teeth stand at the
seal module's radial clearance from their rotating land.

Proportions (each a named constant below): Lüdtke, Process Centrifugal Compressors (2004); API 617 8th ed.; API 671; API 692;
ISO 128 / 129 / 1101 / 1302 for drafting.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from shapely import affinity
from shapely.geometry import MultiPolygon, Polygon, box as _sbox
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

# --- impellers ---------------------------------------------------------------------------------------------------------
DISC_T = 0.020        # hub disc thickness at the tip / D2, at least 6 mm (Lüdtke 2004, §4.3 proportions)
COVER_T = 0.015       # cover thickness / D2, at least 5 mm (Lüdtke 2004, §4.3)
EYE_SEAL_D = 1.05     # eye seal diameter / eye diameter (seal module, seals.py)
FIT_INTERF = 1.2e-3   # shrink-fit interference / bore (Lüdtke 2004, §4.6: 1.0–1.5 ‰)
FIT_ASSY = 0.5e-3     # extra bore expansion for assembly / bore (shop practice: slide-on clearance)
ALPHA = 12e-6         # 1/K, thermal expansion of steel near room temperature
BLADE_T = 0.010       # blade thickness / D2, at least 2.5 mm (Lüdtke 2004, §4.3)
# --- stator ------------------------------------------------------------------------------------------------------------
SIDE_GAP = 0.010      # side gap rotor - diaphragm / largest D2, at least 2.5 mm (Lüdtke 2004, §3.5)
WALL_MIN = 6.0        # mm, least wall of a diaphragm (casting / machining practice)
DIA_FIT = 0.5         # mm, radial gap diaphragm - casing bore (drawn)
RV_COUNT = 16         # return vanes per diaphragm (Lüdtke 2004, §3.6: 12–24)
RV_T = 0.6            # return vane thickness / channel width, at least 4 mm (Lüdtke 2004, §3.6)
# --- seals -------------------------------------------------------------------------------------------------------------
LAB_TIP = 0.20        # mm, tooth tip width (knife edge; API 617 practice)
LAB_BASE = 0.45       # tooth base width / pitch
LAB_CARRIER = 1.5     # carrier ring thickness / tooth height
LAB_END = 2.0         # mm, land length beyond the first and last tooth
PROC_TEETH = 5        # process-side labyrinth of a dry gas seal (API 692 practice)
SEP_C = 0.10          # mm, separation (barrier) seal radial clearance, segmented carbon ring (API 692)
DGS_L = 0.90          # tandem dry gas seal cartridge length / seal diameter (API 692 cartridge proportions)
DGS_H = 0.30          # cartridge radial height / seal diameter
DGS_GAP = 1.0         # mm, drawn gap between rotating seats and the cartridge (the running face gap is microns)
SLEEVE_T = 0.06       # spacer and seal sleeve wall / shaft diameter, at least 6 mm
BP_WALL = 0.05        # balance piston drum: least radial wall / shaft diameter, at least 6 mm
# --- bearings and rotor ends ---------------------------------------------------------------------------------------------
FLOAT_MM = 0.40       # total rotor axial float in the thrust bearing (API 617 practice 0.25–0.50 mm)
AX_GAP_MIN = 1.5      # mm, least impeller - diaphragm axial gap at either float end (Lüdtke 2004, §3.5)
COLLAR_T = 0.20       # thrust collar thickness / collar diameter (Lüdtke 2004, §5.3)
PAD_T = 0.10          # thrust pad thickness / collar diameter
JB_PAD = 0.12         # tilting pad thickness / journal diameter
JB_SHELL = 0.10       # bearing shell thickness / journal diameter
JB_SEAL_C = 0.20      # mm, radial clearance of the bearing oil seal rings
HOUSING_D = 2.6       # bearing housing outside diameter / journal diameter
TAPER = 1 / 30        # coupling-end taper on the diameter, hydraulic fit (API 671)
CPL_HUB = 1.8         # coupling hub outside diameter / shaft end diameter (API 671 practice)
NUT_D, NUT_L = 1.45, 0.45   # lock nut outside diameter and length / thread diameter
CHAMFER = 2.0         # mm, 45° chamfer at the shaft ends
SHEAR_RING = 0.22     # barrel head shear ring section / head thickness

ROTATING = ("rotating",)
GROUPS = {"rotating": "rotor", "stationary": "stator", "casing": "casing", "bearing": "bearings_seals", "seal": "bearings_seals",
          "fastener": "casing"}


@dataclass
class Part:
    """One part: closed half-section profile in (z, r) mm, upper half."""
    id: str
    name: str
    kind: str                       # rotating | stationary | casing | bearing | seal | fastener
    poly: BaseGeometry              # Polygon (MultiPolygon where vanes join the pieces out of the section plane)
    material: str = "-"
    qty: int = 1
    item: int = 0
    hatch: dict = field(default_factory=dict)      # {"angle": deg, "spacing": mm} or {"none": True}
    features: dict = field(default_factory=dict)
    views: tuple = ("section", "assembly")
    pinion: int | None = None

    @property
    def group(self) -> str:
        return GROUPS.get(self.kind, "stator")

    @property
    def rotating(self) -> bool:
        return self.kind in ROTATING

    def polys(self) -> list:
        return list(self.poly.geoms) if isinstance(self.poly, MultiPolygon) else [self.poly] if not self.poly.is_empty else []

    def model_dump(self) -> dict:
        """JSON form (the API): polygons as rings of [z, r]."""
        return {"id": self.id, "item": self.item, "name": self.name, "qty": self.qty, "material": self.material, "kind": self.kind,
                "group": self.group, "hatch": self.hatch, "views": list(self.views), "pinion": self.pinion,
                "profile": rings(self.poly), "features": _js(self.features)}


def rings(g) -> list:
    """[[exterior, hole, ...], ...] for a Polygon or MultiPolygon."""
    ps = list(g.geoms) if hasattr(g, "geoms") else [g]
    return [[[[round(x, 3), round(y, 3)] for x, y in p.exterior.coords]] + [[[round(x, 3), round(y, 3)] for x, y in h.coords] for h in p.interiors]
            for p in ps if isinstance(p, Polygon) and not p.is_empty]


def _js(v):
    if isinstance(v, BaseGeometry):
        return rings(v)
    if isinstance(v, dict):
        return {k: _js(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_js(x) for x in v]
    return v


# ------------------------------------------------------------------------------------------------------------ helpers
def box(z0, r0, z1, r1) -> Polygon:
    return _sbox(min(z0, z1), min(r0, r1), max(z0, z1), max(r0, r1))


def _poly(pts) -> Polygon:
    p = Polygon(pts)
    return p if p.is_valid else p.buffer(0)


def _area_ok(g) -> BaseGeometry:
    """Drop slivers (< 0.5 mm²) and lines left by the booleans."""
    ps = [p for p in (g.geoms if hasattr(g, "geoms") else [g]) if isinstance(p, Polygon) and p.area > 0.5]
    if not ps:
        return Polygon()
    return ps[0] if len(ps) == 1 else MultiPolygon(ps)


def _ellipse(u0, u1, r0, r1, n=12):
    """Quarter ellipse from (u0, r0) leaving axially to (u1, r1) arriving radially."""
    a, b = u1 - u0, r1 - r0
    return [(u0 + a * math.sin(t), r1 - b * math.cos(t)) for t in (k * math.pi / 2 / n for k in range(n + 1))]


class Flow:
    """Flow coordinates of one stage: u along the flow from the impeller centre, z = zc + d u."""

    def __init__(self, zc: float, d: int):
        self.zc, self.d = float(zc), int(d)

    def z(self, u: float) -> float:
        return self.zc + self.d * u

    def u(self, z: float) -> float:
        return self.d * (z - self.zc)

    def g(self, geom):
        """Local (u, r) geometry to global (z, r)."""
        return affinity.translate(affinity.scale(geom, xfact=self.d, yfact=1, origin=(0, 0)), xoff=self.zc)


def lab_clearance(d_mm: float) -> float:
    from compsuite.seals.seals import labyrinth_clearance
    return labyrinth_clearance(d_mm / 1e3) * 1e3


def labyrinth(name: str, z0: float, z1: float, r_land: float, c: float, teeth: int, pitch: float, h: float, where: str, material: str,
              d_land: int = 1) -> "Part":
    """Stationary labyrinth: carrier ring plus `teeth` knife-edge teeth whose tips stand c above the rotating land at r_land
    (d_land = -1: the land is outside, teeth point outward). The pitch shrinks if the land is too short."""
    span = max(z1 - z0 - 2 * LAB_END, 1.0)
    pitch = min(pitch, span / teeth)
    zs = z0 + (z1 - z0 - pitch * (teeth - 1)) / 2
    tc = max(LAB_CARRIER * h, 4.0)
    r_tip, r_base = r_land + d_land * c, r_land + d_land * (c + h)
    car = box(z0, r_base, z1, r_base + d_land * tc)
    bw = max(LAB_BASE * pitch, LAB_TIP + 0.2)
    teeth_p = [_poly([(z - bw / 2, r_base + d_land * 0.01), (z - LAB_TIP / 2, r_tip), (z + LAB_TIP / 2, r_tip), (z + bw / 2, r_base + d_land * 0.01)])
               for z in (zs + i * pitch for i in range(teeth))]
    return Part(f"lab-{where}", name, "seal", unary_union([car] + teeth_p), material,
                features={"labyrinth": {"location": where, "diameter_mm": 2 * r_land, "clearance_mm": c, "teeth": teeth, "pitch_mm": pitch,
                                        "tooth_height_mm": h, "z0": z0, "z1": z1, "r_land": r_land, "tip_r": r_tip, "outward": d_land < 0}},
                views=("section", "stator", "assembly"))


def fit(bore_mm: float, t_c: float = 20.0) -> dict:
    """Shrink fit: interference, and the assembly temperature that opens the bore by the interference plus a slide-on clearance."""
    dl = FIT_INTERF * bore_mm
    return {"bore_mm": bore_mm, "interference_mm": dl, "assembly_temp_c": t_c + (dl + FIT_ASSY * bore_mm) / (ALPHA * bore_mm)}


# ----------------------------------------------------------------------------------------------------------- impeller
def impeller(imp: dict, zc: float, d: int, name: str, lip_l: float, land_l: float, r_es: float | None, material: str,
             pid: str = "") -> Part:
    """Closed impeller: hub disc with bore and (optionally) a hub land for the interstage seal behind it, cover with a stepped
    eye-seal land in front, the blade passage between them (meridional outline of the blades, not hatched)."""
    fl = Flow(zc, d)
    r2, r1, rh, rb, b2 = imp["D2_mm"] / 2, imp["D1_eye_mm"] / 2, imp["hub_mm"] / 2, imp["bore_mm"] / 2, float(imp["b2_mm"])
    tb, ts = max(DISC_T * 2 * r2, 6.0), max(COVER_T * 2 * r2, 5.0)
    L = max(float(imp["axial_length_mm"]), tb + b2 + ts + 0.35 * (r2 - r1))
    ue, ub = -L / 2, L / 2
    ux = ub - tb - b2 / 2                         # exit mid-width
    rh = max(rh, rb + 4.0)
    r_es = max(r_es or EYE_SEAL_D * r1, r1 + 2.0)
    r_co = max(r1 + ts, r_es)
    hub_c = _ellipse(ue, ux + b2 / 2, rh, r2)
    cov_in = _ellipse(ue, ux - b2 / 2, r1, r2)
    cov_out = _ellipse(ue, ux - b2 / 2 - ts, r_co, r2)
    hub = _poly([(ue, rb)] + hub_c + [(ub, r2), (ub, rh)] + ([(ub + land_l, rh), (ub + land_l, rb)] if land_l > 0 else [(ub, rb)]))
    cover = _poly(cov_in + cov_out[::-1] + ([(ue, r_es), (ue - lip_l, r_es), (ue - lip_l, r1)] if lip_l > 0 else []))
    passage = _poly(hub_c + cov_in[::-1])
    whole = unary_union([hub, cover, passage]).buffer(0.01).buffer(-0.01)
    tri = imp.get("triangles") or {}
    beta_in = {k: v.get("beta_blade_deg") for k, v in (tri.get("inlet") or {}).items() if isinstance(v, dict)}
    beta_out = (tri.get("outlet") or {}).get("beta_blade_deg") or 90 - float(imp.get("backsweep_deg") or 40)
    feats = {"stage": int(imp.get("index", 0)) + 1, "direction": d, "z_center": zc, "z_exit": fl.z(ux), "z_eye": fl.z(ue), "z_back": fl.z(ub),
             "D2": 2 * r2, "b2": b2, "D1": 2 * r1, "hub_d": 2 * rh, "bore": 2 * rb, "disc_t": tb, "cover_t": ts, "length": L,
             "eye_seal_d": 2 * r_es, "lip": [fl.z(ue - lip_l), fl.z(ue)] if lip_l > 0 else None,
             "land": [fl.z(ub), fl.z(ub + land_l)] if land_l > 0 else None, "blades": int(imp.get("blades") or 0),
             "splitters": int(imp.get("splitters") or 0), "backsweep_deg": float(imp.get("backsweep_deg") or 0), "beta_inlet": beta_in,
             "beta_outlet": beta_out, "blade_t": max(BLADE_T * 2 * r2, 2.5), "fit": fit(2 * rb), "mass_kg": imp.get("mass_kg"),
             "passage": fl.g(passage), "hub": [[fl.z(u), r] for u, r in hub_c], "shroud": [[fl.z(u), r] for u, r in cov_in],
             "inlet_r_mean": (tri.get("inlet") or {}).get("mean", {}).get("r_mm")}
    return Part(f"{pid}imp-{feats['stage']}", name, "rotating", fl.g(whole), material, features=feats,
                views=("section", "rotor", "assembly", "impeller"))


def blade_camber(f: dict, n: int = 16) -> list:
    """Camber line of a backswept blade in the front view: (r, θ) from the leading edge (mean eye) to the tip. The blade
    angle from the tangent goes linearly with r from the inlet to the outlet blade angle: dθ = dr / (r tan β)."""
    r_le = f.get("inlet_r_mean") or 0.5 * (f["hub_d"] + f["D1"]) / 2
    r2 = f["D2"] / 2
    b1 = math.radians(f["beta_inlet"].get("mean") or 30.0)
    b2 = math.radians(f["beta_outlet"])
    out, th = [], 0.0
    rs = [r_le + (r2 - r_le) * k / n for k in range(n + 1)]
    for i, r in enumerate(rs):
        if i:
            rm = 0.5 * (r + rs[i - 1])
            bm = b1 + (b2 - b1) * (rm - r_le) / max(r2 - r_le, 1e-9)
            th += (r - rs[i - 1]) / (rm * math.tan(bm))
        out.append((r, th))
    return out


# ------------------------------------------------------------------------------------------------------------- shaft
def shaft(secs: list, name: str, material: str, fillet_rd: float, taper: bool, pid: str = "") -> Part:
    """Stepped shaft from the rotor sections: shoulders with fillets, chamfered ends, coupling-end taper (1:30 on the
    diameter, hydraulic fit) or a cylindrical end with a key."""
    runs = []
    for s in secs:
        if runs and abs(runs[-1][2] - s["od"]) < 0.5:
            runs[-1][1] = s["z1"]
        else:
            runs.append([s["z0"], s["z1"], s["od"], s["label"]])
    parts = [box(a, 0, b, d / 2) for a, b, d, _ in runs]
    if taper and runs:
        a, b, d, _ = runs[0]
        parts[0] = _poly([(a, 0), (a, d / 2 - (b - a) * TAPER / 2), (b, d / 2), (b, 0)])
    g = unary_union(parts)
    fillets = []
    for (a0, b0, d0, _), (a1, b1, d1, _) in zip(runs, runs[1:]):
        rf = fillet_rd * min(d0, d1)
        if rf <= 0.2:
            continue
        rlo = min(d0, d1) / 2
        zc = b0 - rf if d1 > d0 else b0 + rf
        fillets.append(box(b0, rlo, zc, rlo + rf).difference(_circle(zc, rlo + rf, rf)))
    g = unary_union([g] + fillets)
    z0, z1 = runs[0][0], runs[-1][1]
    r0, r1 = (runs[0][2] / 2 - (runs[0][1] - runs[0][0]) * TAPER / 2 if taper else runs[0][2] / 2), runs[-1][2] / 2
    cut = [_poly([(z0, r0 - CHAMFER), (z0, r0 + 1), (z0 + CHAMFER + 1, r0 + 1)]), _poly([(z1, r1 - CHAMFER), (z1, r1 + 1), (z1 - CHAMFER - 1, r1 + 1)])]
    g = g.difference(unary_union(cut))
    feats = {"runs": [{"z0": a, "z1": b, "d": d, "label": lab} for a, b, d, lab in runs], "fillet_rd": fillet_rd,
             "coupling_end": "taper 1:30" if taper else "cylindrical with key", "chamfer": CHAMFER}
    return Part(f"{pid}shaft", name, "rotating", _area_ok(g), material, hatch={"none": True}, features=feats,
                views=("section", "rotor", "assembly", "shaft"))


def _circle(zc, rc, r, n=48):
    return _poly([(zc + r * math.cos(2 * math.pi * k / n), rc + r * math.sin(2 * math.pi * k / n)) for k in range(n)])


def journal_bearing(name: str, zb: float, dj: float, Lj: float, c_um: float, pads: int, pid: str = "") -> Part:
    """Tilting-pad journal bearing: pads and shell with oil seal rings either side (one section)."""
    rj, c = dj / 2, c_um / 1e3
    t_pad, t_sh = JB_PAD * dj, JB_SHELL * dj
    ro = rj + c + t_pad + t_sh
    te = max(0.15 * Lj, 6.0)
    g = unary_union([box(zb - Lj / 2, rj + c, zb + Lj / 2, ro), box(zb - Lj / 2 - te, rj + JB_SEAL_C, zb - Lj / 2, ro),
                     box(zb + Lj / 2, rj + JB_SEAL_C, zb + Lj / 2 + te, ro)])
    return Part(f"{pid}jb-{name}", name, "bearing", g, "Steel, babbitt-lined pads",
                features={"bearing": {"z": zb, "d": dj, "L": Lj, "clearance_mm": c, "pads": pads, "pad_r": rj + c + t_pad, "outer_r": ro,
                                      "z0": zb - Lj / 2 - te, "z1": zb + Lj / 2 + te}})


def thrust_bearing(name: str, zc: float, tc: float, Dc: float, r_in: float, active_pos: bool, pid: str = "") -> Part:
    """Double-acting thrust bearing: active and inactive pads either side of the collar, the axial float split between them."""
    tp, f = PAD_T * Dc, FLOAT_MM / 2
    ro = Dc / 2 + 0.06 * Dc
    zl0, zl1 = zc - tc / 2 - f - tp, zc - tc / 2 - f
    zr0, zr1 = zc + tc / 2 + f, zc + tc / 2 + f + tp
    base = 0.5 * tp
    g = unary_union([box(zl0, r_in, zl1, Dc / 2), box(zr0, r_in, zr1, Dc / 2), box(zl0 - base, r_in, zl0, ro), box(zr1, r_in, zr1 + base, ro),
                     box(zl0 - base, Dc / 2 + 3, zr1 + base, ro)])
    return Part(f"{pid}tb", name, "bearing", g, "Steel, babbitt-lined pads",
                features={"thrust": {"z": zc, "collar_d": Dc, "collar_t": tc, "float_mm": FLOAT_MM, "pads_t": tp, "r_in": r_in,
                                     "active": "outboard" if active_pos else "inboard", "z0": zl0 - base, "z1": zr1 + base, "outer_r": ro}})


def dgs(name: str, side: str, z0: float, z1: float, r_sh: float, d_seal: float, tandem: bool, pid: str = "") -> tuple[Part, Part, dict]:
    """Dry gas seal cartridge (stationary) and its sleeve with the rotating seats (rotating) between z0 (inboard) and z1;
    ports are marked along it. Returns (sleeve, cartridge, info)."""
    out = 1 if z1 > z0 else -1                    # direction toward the bearing
    za, zb = min(z0, z1), max(z0, z1)
    t_sl = max(SLEEVE_T * 2 * r_sh, 6.0)
    r_so = r_sh + t_sl
    H = DGS_H * d_seal
    n_st = 2 if tandem else 1
    L = zb - za
    seats, ports = [], []
    for k in range(n_st):
        zs = z0 + out * L * (0.30 + 0.40 * k)
        t = max(0.06 * d_seal, 6.0)
        seats.append(box(zs - t / 2, r_so - 0.01, zs + t / 2, r_so + 0.62 * H))
        ports.append({"name": ("Seal gas" if k == 0 else "Secondary seal gas"), "z": zs - out * 0.12 * L})
        ports.append({"name": ("Primary vent" if k == 0 else "Secondary vent"), "z": zs + out * 0.10 * L})
    ports.append({"name": "Separation gas", "z": z1 - out * 0.04 * L})
    sleeve = unary_union([box(za, r_sh, zb, r_so)] + seats)
    cart = box(za + 0.06 * L, r_so + DGS_GAP, zb - 0.02 * L, r_so + H).difference(sleeve.buffer(DGS_GAP, join_style=2))
    info = {"z0": za, "z1": zb, "sleeve_od": 2 * r_so, "seal_d": d_seal, "stages": n_st, "ports": ports, "outer_r": r_so + H}
    return (Part(f"{pid}dgs-sleeve-{side}", f"Gas seal sleeve {side}", "rotating", sleeve, "AISI 410", features={"dgs": info},
                 views=("section", "rotor", "assembly")),
            Part(f"{pid}dgs-{side}", f"Dry gas seal {side} ({'tandem' if tandem else 'single'})", "seal", _area_ok(cart),
                 "Stainless steel, SiC / carbon faces", features={"dgs": info}), info)


# ----------------------------------------------------------------------------------------------------- gas path pieces
def _turn(u_c: float, b: float, r_top: float, rh: float, r1: float, u_eye: float) -> Polygon:
    """Radial channel at u_c (width b) from r_top inward, turning through 90° (outer radius b) into the eye duct
    rh..r1 that ends at the eye u_eye."""
    rt = rh + b
    arc = [(u_c - b / 2 + b + b * math.cos(t), rt + b * math.sin(t)) for t in (math.pi + k * math.pi / 2 / 8 for k in range(9))]
    return _poly([(u_c - b / 2, r_top), (u_c - b / 2, rt)] + arc[1:] + [(u_eye, rh), (u_eye, r1), (u_c + b / 2, min(r1, r_top)), (u_c + b / 2, r_top)])


def _bend(u_a: float, u_b: float, r3: float, b: float) -> BaseGeometry:
    """180° crossover bend over r3 from the diffuser at u_a to the return channel at u_b (channel width b)."""
    um, Rb = (u_a + u_b) / 2, (u_b - u_a) / 2
    n = 18
    outer = [(um - (Rb + b / 2) * math.cos(math.pi * k / n), r3 + (Rb + b / 2) * math.sin(math.pi * k / n)) for k in range(n + 1)]
    ri = max(Rb - b / 2, 0.5)
    inner = [(um - ri * math.cos(math.pi * k / n), r3 + ri * math.sin(math.pi * k / n)) for k in range(n + 1)]
    return _poly(outer + inner[::-1])


def return_vanes(r_out: float, r_in: float, alpha_in: float, n: int = RV_COUNT) -> list:
    """Camber of an arc return vane (front view): inlet angle alpha_in (deg, from the tangent) at r_out, radial (90°) at the
    exit r_in; angle linear in r. Returns (r, θ) points."""
    out, th, m = [], 0.0, 12
    rs = [r_out - (r_out - r_in) * k / m for k in range(m + 1)]
    for i, r in enumerate(rs):
        if i:
            rm = 0.5 * (r + rs[i - 1])
            a = math.radians(alpha_in + (90 - alpha_in) * (r_out - rm) / max(r_out - r_in, 1e-9))
            th += (rs[i - 1] - r) / (rm * math.tan(a))
        out.append((r, th))
    return out


# ------------------------------------------------------------------------------------------------------ common pieces
def _mat(x) -> str:
    if isinstance(x, dict):
        return str(x.get("key") or x.get("name") or "-")
    return str(getattr(x, "key", None) or getattr(x, "name", None) or x or "-")


def _secs(rm: dict) -> list:
    return [{"z0": s["z0_m"] * 1e3, "z1": s["z1_m"] * 1e3, "od": s["od_m"] * 1e3, "label": s["label"]} for s in rm["sections"]]


def _sec(secs, label, start=False):
    return next((s for s in secs if (s["label"].startswith(label) if start else s["label"] == label)), None)


def _r_shaft(secs, z0, z1) -> float:
    return max([s["od"] / 2 for s in secs if s["z1"] > z0 + 1e-6 and s["z0"] < z1 - 1e-6] or [0.0])


def flange(nps: float, cls: int, bore: float) -> dict:
    """Weld-neck flange, approximate ASME B16.5 proportions: outside diameter, thickness, bolt circle, bolts."""
    from compsuite.geometry.model import nozzle_bore_mm
    od_pipe = {2: 60.3, 3: 88.9, 4: 114.3, 6: 168.3, 8: 219.1, 10: 273.0, 12: 323.8}.get(nps, nps * 25.4)
    k = math.log2(max(cls, 150) / 150)
    OD = od_pipe * (1.55 + 0.07 * k) + 50
    t = max(0.075 * OD * (1 + 0.25 * k), 18.0)
    bc = 0.5 * (OD + od_pipe) + 0.12 * (OD - od_pipe)
    nb = max(4, int(4 * round(math.pi * bc / (4 * max(0.11 * OD, 60)))))
    return {"od_mm": OD, "t_mm": t, "bolt_circle_mm": bc, "bolts": nb, "neck_od_mm": od_pipe, "bore_mm": bore or nozzle_bore_mm(nps)}


def nozzle_part(n: dict, i: int, r_base: float, r_top: float, side: int) -> Part:
    """Flanged nozzle branch cut through its axis: neck walls from the casing (r_base) to the flange face (r_top), weld-neck
    flange. Drawn in the section on its side of the casing; turned about its own radial axis in 3D."""
    fl = flange(n["nps_in"], n["class"], n["bore_mm"])
    zn, bi, bo = n["z_mm"], n["bore_mm"] / 2, max(fl["neck_od_mm"] / 2, n["bore_mm"] / 2 + 6)
    g = unary_union([box(zn - bo, r_base, zn - bi, r_top), box(zn + bi, r_base, zn + bo, r_top),
                     box(zn - fl["od_mm"] / 2, r_top - fl["t_mm"], zn - bi, r_top), box(zn + bi, r_top - fl["t_mm"], zn + fl["od_mm"] / 2, r_top),
                     _poly([(zn - bo, r_top - fl["t_mm"] - 0.6 * (bo - bi) - 8), (zn - bo, r_top - fl["t_mm"]), (zn - bo - 0.6 * (bo - bi) - 8, r_top - fl["t_mm"])]),
                     _poly([(zn + bo, r_top - fl["t_mm"] - 0.6 * (bo - bi) - 8), (zn + bo, r_top - fl["t_mm"]), (zn + bo + 0.6 * (bo - bi) - 8, r_top - fl["t_mm"])])])
    return Part(f"noz-{i}", f"Nozzle N{i + 1}: {n['service']}", "casing", g, "Forged steel (B16.5)",
                features={"nozzle": {**fl, "z": zn, "r_base": r_base, "r_top": r_top, "side": side, "mark": f"N{i + 1}", "nps": n["nps_in"],
                                     "class": n["class"], "service": n["service"]}}, views=("section", "gad"))


def _dgs_stack(project, s0: float, s1: float, inboard: int, z_limit: float | None, r_sh: float, d_seal: float, side: str,
               pitch: float, h: float, pid: str = "", c_module: float | None = None) -> tuple[list, list, list, list]:
    """End seal between the shaft section ends s0..s1: process-side labyrinth (toward the impellers, `inboard` = +1 / -1 in z),
    dry gas seal cartridge, separation seal. Returns (rotating, stationary, envelopes, checks)."""
    sd = project.seals
    typ = sd.shaft_end_seal
    out_z = s0 if inboard > 0 else s1                     # bearing-side end
    in_z = s1 if inboard > 0 else s0
    if z_limit is not None:
        in_z = min(in_z, z_limit) if inboard > 0 else max(in_z, z_limit)
    avail = abs(in_z - out_z) - 6
    L_pl = PROC_TEETH * pitch + 2 * LAB_END
    L_sep = max(0.15 * d_seal, 12.0)
    L_c = DGS_L * d_seal
    checks = []
    if typ == "labyrinth":
        L_c, L_sep = 0.0, 0.0
        L_pl = min(avail, 2 * sd.labyrinth_teeth * pitch + 2 * LAB_END)
    elif L_pl + L_sep + L_c > avail:
        L_c = max(avail - L_pl - L_sep, 0.35 * L_c)
        checks.append({"item": "End seal space", "status": "attention",
                       "text": f"Shaft seal {side}: {avail:.0f} mm of shaft between the bearing side and the inlet; the seal cartridge is drawn {L_c:.0f} mm long"})
    z_a = out_z + 3 * inboard
    z_sep1 = z_a + inboard * L_sep
    z_c1 = z_sep1 + inboard * L_c
    z_pl1 = z_c1 + inboard * L_pl
    rot, sta, env = [], [], []
    t_sl = max(SLEEVE_T * 2 * r_sh, 6.0)
    r_so = r_sh + t_sl
    if L_c > 0:
        sl, cart, info = dgs("", side, z_c1, z_sep1, r_sh, d_seal, typ != "oil_film", pid)
        sl.name, cart.name = f"Gas seal sleeve {side}", ("Oil film seal " if typ == "oil_film" else "Dry gas seal ") + side + \
            (" (tandem)" if typ == "dry_gas_tandem" else " (double)" if typ == "dry_gas_double" else "")
        sl.poly = unary_union([sl.poly, box(z_a, r_sh, z_pl1, r_so)])
        rot.append(sl)
        sta.append(cart)
        env.append(box(min(z_sep1, z_c1), r_sh, max(z_sep1, z_c1), info["outer_r"]))
        sep = Part(f"{pid}sep-{side}", f"Separation seal {side}", "seal", box(min(z_a, z_sep1), r_so + SEP_C, max(z_a, z_sep1), r_so + SEP_C + max(0.08 * d_seal, 6.0)),
                   "Segmented carbon rings", features={"ring": {"clearance_mm": SEP_C, "r_land": r_so, "land": sl.id}})
        sta.append(sep)
        env.append(box(min(z_a, z_sep1), r_sh, max(z_a, z_sep1), r_so + SEP_C + max(0.08 * d_seal, 6.0)))
    else:
        sl = Part(f"{pid}dgs-sleeve-{side}", f"Seal sleeve {side}", "rotating", box(z_a, r_sh, z_pl1, r_so), "AISI 410",
                  views=("section", "rotor", "assembly"))
        rot.append(sl)
    c_pl = c_module or lab_clearance(2 * r_so)           # the seal module's value when the seals are already computed
    teeth = PROC_TEETH if L_c > 0 else max(int((L_pl - 2 * LAB_END) / pitch), 2)
    lab = labyrinth(("Process-side labyrinth " if L_c > 0 else "Shaft end labyrinth ") + side, min(z_c1, z_pl1), max(z_c1, z_pl1), r_so, c_pl,
                    teeth, pitch, h, f"{pid}end-{side}", "Aluminium alloy")
    lab.features["labyrinth"]["land"] = sl.id
    lab.features["labyrinth"]["design_mm"] = c_pl
    lab.features["labyrinth"]["design_source"] = "seal module, process-side labyrinth" if c_module else "seal module rule (0.0025 D + 0.1 mm) / 2"
    sta.append(lab)
    env.append(_lab_env(lab))
    return rot, sta, env, checks


def _lab_env(lab: Part) -> Polygon:
    f = lab.features["labyrinth"]
    b = lab.poly.bounds
    return box(f["z0"], f["r_land"], f["z1"], b[3] if not f["outward"] else b[1])


def _place_lab(name, where, z0, z1, r_land, c, teeth, pitch, h, land: Part, design_src: str, pid="") -> Part:
    lab = labyrinth(name, z0, z1, r_land, c, teeth, pitch, h, f"{pid}{where}", "Aluminium alloy")
    lab.features["labyrinth"].update({"land": land.id, "design_mm": c, "design_source": design_src})
    return lab


def _spacers(rot_items: list, shaft_p: Part, secs: list, z_lo: float, z_hi: float, pid="") -> list:
    """Spacer sleeves between neighbouring mounted parts (impellers, piston, sleeves) from z_lo to z_hi."""
    items = sorted(rot_items, key=lambda t: t[0])
    out = []
    for (a0, a1, ra), (b0, b1, rb) in zip(items, items[1:]):
        za, zb = a1, b0
        if zb - za < 0.5 or za < z_lo - 1 or zb > z_hi + 1 or any(s["label"].startswith(("Journal", "Gear", "Thrust")) and s["z1"] > za + 1
                                                                    and s["z0"] < zb - 1 for s in secs):
            continue
        rs = _r_shaft(secs, za, zb)
        r = max(min(ra, rb), rs + max(SLEEVE_T * 2 * rs, 6.0))
        g = box(za, 0, zb, r).difference(shaft_p.poly)
        out.append(Part(f"{pid}spacer-{len(out) + 1}", f"Spacer sleeve {len(out) + 1}", "rotating", _area_ok(g), "AISI 410",
                        features={"fit": fit(2 * rs)}, views=("section", "rotor", "assembly")))
    return out


def _bearing_c(cas: dict | None, i: int, dj: float) -> tuple[float, int, str]:
    """Radial clearance (µm), pad count and source of journal bearing i: the bearing module's sized bearing (its coefficient
    tables carry the geometry) when the rotor has been analysed, else the default clearance ratio (API 617 practice)."""
    cas = cas or {}
    geo = ((((cas.get("bearings") or {}).get("bearings") or {}).get(f"Bearing {i + 1}") or {}).get("geometry")
           or ((cas.get("bearing_rated") or {}).get(f"Bearing {i + 1}") or {}).get("geometry") or {})
    if geo.get("radial_clearance_um"):
        return float(geo["radial_clearance_um"]), int(geo.get("pads") or 5), "bearing module"
    return JB_CLEAR * dj / 2 * 1e3, 5, "clearance ratio 1.8 ‰ (bearings not yet sized)"


JB_CLEAR = 1.8e-3     # journal bearing radial clearance / radius where the bearing module gives none (API 617 practice 1.5–2 ‰)


# --------------------------------------------------------------------------------------------------- between bearing
def between_bearing(project, res: dict, geo: dict) -> dict:
    """Parts, gas path, clearances and checks of a between-bearing machine (in-line or back-to-back)."""
    g, sd = project.geometry, project.seals
    cas = res["casings"][0]
    ro = cas["rotor"]
    imps = cas["impellers"]["impellers"]
    labs = (cas.get("seals") or {}).get("labyrinths") or []
    bp_s = (cas.get("seals") or {}).get("balance_piston") or {}
    gst = geo["stages"]
    secs = _secs(ro)
    shaft_mat, imp_mat = _mat(cas.get("_shaft_material") or project.shaft.material), _mat(cas.get("_imp_mat") or project.shaft.impeller_material)
    c = geo["casing"]
    ID, OD = c["inner_diameter_mm"], c["outer_diameter_mm"]
    z0, z1 = c["z0_mm"], c["z1_mm"]
    t_head = c["end_cover_mm"]
    z0_in, z1_in = z0 + t_head, z1 - t_head
    R_out = ID / 2 - DIA_FIT
    d2max = max(s["D2_mm"] for s in gst)
    gap = max(SIDE_GAP * d2max, 2.5)
    teeth, pitch, h = sd.labyrinth_teeth, sd.labyrinth_pitch_mm, sd.labyrinth_tooth_height_mm
    L_lab = teeth * pitch + 2 * LAB_END
    checks: list = []
    rot: list[Part] = []
    sta: list[Part] = []
    env: list = []
    items: list = []                     # (z start, z end, face radius) of mounted rotor parts
    # --- shaft -----------------------------------------------------------------------------------------------------------
    sh = shaft(secs, "Shaft", shaft_mat, project.shaft.fillet_radius_ratio, g.coupling_fit == "taper")
    rot.append(sh)
    # --- impellers ---------------------------------------------------------------------------------------------------------
    nst = len(gst)
    last = [k == nst - 1 or gst[k + 1]["section"] != gst[k]["section"] for k in range(nst)]
    S = []
    for k, (s, imp) in enumerate(zip(gst, imps)):
        lb = labs[k] if k < len(labs) else {}
        r_es = (lb.get("eye_diameter_mm") or EYE_SEAL_D * imp["D1_eye_mm"]) / 2
        c_eye = lb.get("eye_clearance_mm") or sd.labyrinth_clearance_mm or lab_clearance(2 * r_es)
        d_is = lb.get("interstage_diameter_mm") or imp["hub_mm"]
        c_is = lb.get("interstage_clearance_mm") or sd.labyrinth_clearance_mm or lab_clearance(d_is)
        land = 0.0 if last[k] else L_lab + gap
        p = impeller(imp, s["z_center_mm"], s.get("direction", 1), f"Impeller {s['stage']}", L_lab, land, r_es, imp_mat)
        f = p.features
        rot.append(p)
        items.append((min(f["z_eye"], f["land"][1] if f["land"] else f["z_back"]), max(f["z_eye"], f["land"][1] if f["land"] else f["z_back"]),
                      f["hub_d"] / 2))
        fl = Flow(s["z_center_mm"], s.get("direction", 1))
        lab = _place_lab(f"Eye labyrinth {s['stage']}", f"eye-{s['stage']}", *sorted(f["lip"]), r_es, c_eye, teeth, pitch, h, p,
                         "seal module, eye seal" if lb else "seal module rule")
        sta.append(lab)
        env.append(_lab_env(lab))
        if land:
            za, zb = sorted(f["land"])
            za, zb = (za + gap, zb) if fl.d > 0 else (za, zb - gap)
            lab = _place_lab(f"Interstage labyrinth {s['stage']}", f"int-{s['stage']}", za, zb, f["hub_d"] / 2, c_is, teeth, pitch, h, p,
                             "seal module, interstage seal" if lb.get("interstage_clearance_mm") else "seal module rule")
            sta.append(lab)
            env.append(_lab_env(lab))
        L = f["length"]
        S.append({"fl": fl, "ue": -L / 2, "ub": L / 2, "ux": L / 2 - f["disc_t"] - f["b2"] / 2, "u_lip": -L / 2 - L_lab,
                  "u_be": L / 2 + land, "r1": f["D1"] / 2, "rh": f["hub_d"] / 2, "r2": f["D2"] / 2, "r3": s["D3_mm"] / 2, "b3": s["b3_mm"],
                  "b2": f["b2"], "imp": imp, "stage": s["stage"], "section": s["section"], "part": p})
    # --- balance piston, division wall ------------------------------------------------------------------------------------
    bp = _sec(secs, "Balance piston")
    if bp:
        rs = bp["od"] / 2
        R = max((bp_s.get("diameter_mm") or ro.get("balance_piston_diameter_m", 0) * 1e3) / 2, rs + max(BP_WALL * bp["od"], 6.0))
        # a drum larger than the next eye seal (e.g. a stated vendor diameter) starts behind that seal's lip, not inside it
        z_bp0 = max([bp["z0"]] + [q.poly.bounds[2] + 1.0 for q in sta if q.poly.bounds[0] < bp["z0"] < q.poly.bounds[2] and q.poly.bounds[1] < R])
        bp = {**bp, "z0": min(z_bp0, bp["z1"] - 10.0)}
        drum = Part("bp-drum", "Balance piston", "rotating", box(bp["z0"], rs, bp["z1"], R), shaft_mat, features={"fit": fit(bp["od"]), "d": 2 * R},
                    views=("section", "rotor", "assembly"))
        rot.append(drum)
        items.append((bp["z0"], bp["z1"], R))
        c_bp = bp_s.get("clearance_mm") or sd.labyrinth_clearance_mm or lab_clearance(2 * R)
        if abs(2 * R - (bp_s.get("diameter_mm") or 2 * R)) > 0.5:
            checks.append({"item": "Balance piston", "status": "attention",
                           "text": f"Balance piston diameter {bp_s.get('diameter_mm', 0):.0f} mm leaves no drum wall on the {bp['od']:.0f} mm shaft: drawn {2 * R:.0f} mm"})
        lab = _place_lab("Balance piston labyrinth", "bp", bp["z0"] + 2, bp["z1"] - 2, R, c_bp, sd.balance_piston_teeth, pitch, h, drum,
                         "seal module, balance piston" if bp_s else "seal module rule")
        sta.append(lab)
        env.append(_lab_env(lab))
    dw = _sec(secs, "Division wall")
    if dw:
        rs = dw["od"] / 2
        k4 = next((k for k in range(nst) if last[k]), 0)
        R = max(S[k4]["rh"], rs + max(SLEEVE_T * dw["od"], 6.0))
        # 0.7.11: a centre drum that balances the thrust (back-to-back, balance piston read as the drum) is drawn with the seal
        # module's land and clearance (a stated piston diameter / clearance is the drum's)
        dw_s = next((x for x in (cas.get("seals") or {}).get("section_seals") or [] if x["kind"] == "division_wall"), None) if ro.get("centre_drum") else None
        if dw_s:
            R = max(dw_s["diameter_mm"] / 2, rs + max(SLEEVE_T * dw["od"], 6.0))
            if dw_s["diameter_mm"] / 2 < rs + max(SLEEVE_T * dw["od"], 6.0) - 0.25:
                checks.append({"item": "Centre drum", "status": "attention",
                               "text": f"Centre drum diameter {dw_s['diameter_mm']:.0f} mm leaves no sleeve wall on the {dw['od']:.0f} mm shaft: drawn {2 * R:.0f} mm"})
        slv = Part("dw-sleeve", "Centre drum (division wall sleeve)" if dw_s else "Division wall sleeve", "rotating", box(dw["z0"], rs, dw["z1"], R),
                   "AISI 410", features={"fit": fit(dw["od"]), "d": 2 * R}, views=("section", "rotor", "assembly"))
        rot.append(slv)
        items.append((dw["z0"], dw["z1"], R))
        c_dw = (dw_s["clearance_mm"] if dw_s else None) or sd.labyrinth_clearance_mm or lab_clearance(2 * R)
        lab = _place_lab("Division wall labyrinth", "dw", dw["z0"] + 2, dw["z1"] - 2, R, c_dw, sd.balance_piston_teeth, pitch, h, slv,
                         "seal module, centre drum" if dw_s else "seal module rule")
        sta.append(lab)
        env.append(_lab_env(lab))
    # --- section limits along z (inlet at one end, collector at the other) ------------------------------------------------
    sec_ids = sorted({s["section"] for s in S}, key=lambda q: min(x["fl"].zc for x in S if x["section"] == q))
    ext = {q: (min(min(x["part"].poly.bounds[0] for x in S if x["section"] == q), 1e9), max(x["part"].poly.bounds[2] for x in S if x["section"] == q))
           for q in sec_ids}
    lim = {q: [z0_in, z1_in] for q in sec_ids}
    for qa, qb in zip(sec_ids, sec_ids[1:]):
        if dw and ext[qa][1] <= dw["z1"] and ext[qb][0] >= dw["z0"]:
            lim[qa][1], lim[qb][0] = dw["z0"], dw["z1"]
        else:
            zm = 0.5 * (ext[qa][1] + ext[qb][0])
            lim[qa][1], lim[qb][0] = zm, zm

    def up_down(x):
        lo, hi = lim[x["section"]]
        fl = x["fl"]
        return (fl.u(lo), fl.u(hi)) if fl.d > 0 else (fl.u(hi), fl.u(lo))
    # --- end seals (need the inlet channel position) -------------------------------------------------------------------------
    nozzles = geo["nozzles"]
    first = {q: next(x for x in S if x["section"] == q) for q in sec_ids}
    inlet_b = {q: max(first[q]["b3"], (first[q]["r1"] ** 2 - first[q]["rh"] ** 2) / (2 * first[q]["r1"])) for q in sec_ids}
    inlet_u = {q: first[q]["u_lip"] - WALL_MIN - inlet_b[q] / 2 for q in sec_ids}
    seal_limit = {}
    for q in sec_ids:
        x = first[q]
        z_wall = x["fl"].z(inlet_u[q] - inlet_b[q] / 2) - x["fl"].d * WALL_MIN
        seal_limit["DE" if x["fl"].d > 0 else "NDE"] = z_wall
    ends = []
    for side, lab_s, inb in (("DE", "Seal sleeve DE", 1), ("NDE", "Seal sleeve NDE", -1)):
        ss = _sec(secs, lab_s)
        if not ss:
            continue
        lim_z = seal_limit.get(side)
        if lim_z is None:            # no inlet on this side (in-line NDE): keep clear of the balance piston / last impeller
            lim_z = max([it[1] for it in items if it[1] <= ss["z0"] + 1] or [ss["z0"]]) + WALL_MIN if inb < 0 else None
        r_sh = ss["od"] / 2
        rr, ssx, ee, ck = _dgs_stack(project, ss["z0"], ss["z1"], inb, lim_z if inb > 0 else max(lim_z or ss["z0"], ss["z0"]), r_sh,
                                     ro.get("seal_diameter_m", ss["od"] / 1e3) * 1e3, side, pitch, h,
                                     c_module=((cas.get("seals") or {}).get("end_seals") or {}).get("process_labyrinth_clearance_mm"))
        rot += rr
        sta += ssx
        env += ee
        checks += ck
        b = rr[0].poly.bounds
        items.append((b[0], b[2], r_sh + max(SLEEVE_T * 2 * r_sh, 6.0)))
        ends.append((side, b[0], b[2]))
    # --- spacers --------------------------------------------------------------------------------------------------------------
    rot += _spacers(items, sh, secs, z0_in, z1_in)
    # --- thrust collar, lock nut, coupling hub -------------------------------------------------------------------------------
    tcs = _sec(secs, "Thrust collar")
    thrust = None
    if tcs:
        Dc = (ro.get("thrust") or {}).get("collar_diameter_m", 0) * 1e3 or 1.9 * tcs["od"]
        tc = COLLAR_T * Dc
        outb = tcs["z1"] if tcs["z1"] >= secs[-1]["z1"] - 1e-6 or tcs["z0"] > 0.5 * secs[-1]["z1"] else tcs["z0"]
        zc = outb - tc / 2 if outb == tcs["z1"] else outb + tc / 2
        rot.append(Part("collar", "Thrust collar", "rotating", box(zc - tc / 2, tcs["od"] / 2, zc + tc / 2, Dc / 2), shaft_mat,
                        features={"fit": fit(tcs["od"]), "d": Dc, "t": tc}, views=("section", "rotor", "assembly")))
        end = _sec(secs, "Shaft end", start=True) if outb == tcs["z1"] else None
        r_in = tcs["od"] / 2 + 3
        if end:
            dt = end["od"]
            nut = _area_ok(box(end["z0"], dt / 2, end["z0"] + NUT_L * dt, NUT_D * dt / 2).difference(sh.poly))     # clear of the fillet
            rot.append(Part("nut-collar", f"Lock nut M{dt:.0f}", "fastener", nut, "Alloy steel", hatch={"none": True},
                            features={"thread": f"M{dt:.0f}x3", "z0": end["z0"], "z1": end["z1"]}, views=("section", "rotor")))
            r_in = max(r_in, NUT_D * dt / 2 + 3)
        thrust = thrust_bearing("Thrust bearing", zc, tc, Dc, r_in, outb != tcs["z1"])
        sta.append(thrust)
    stub = secs[0]
    hub_d = CPL_HUB * stub["od"]
    hub = box(stub["z0"], 0, stub["z1"], hub_d / 2).difference(sh.poly)
    pull = FIT_INTERF * stub["od"] / TAPER if g.coupling_fit == "taper" else 0.0
    rot.append(Part("cpl-hub", "Coupling hub", "rotating", _area_ok(hub), "Alloy steel (AISI 4140)",
                    features={"fit": {**fit(stub["od"]), "pull_up_mm": pull, "type": "taper 1:30, hydraulic" if pull else "cylindrical with key"}},
                    views=("section", "rotor", "gad")))
    # --- bearings and housings ------------------------------------------------------------------------------------------------
    dj, Lj = ro["journal_diameter_m"] * 1e3, ro["journal_length_m"] * 1e3
    jbs = []
    for i, zb in enumerate(ro["bearing_z_m"]):
        cu, npad, src = _bearing_c(cas, i, dj)
        jb = journal_bearing(f"Journal bearing {'DE' if i == 0 else 'NDE'}", zb * 1e3, dj, Lj, cu, npad)
        jb.features["bearing"].update({"land": sh.id, "source": src})
        jbs.append(jb)
    sta += jbs
    Rh = max(HOUSING_D * dj / 2, max(j.features["bearing"]["outer_r"] for j in jbs) + 12, (thrust.features["thrust"]["outer_r"] + 12) if thrust else 0)
    rotor_u = unary_union([p.poly for p in rot])
    rbuf = rotor_u.buffer(gap, join_style=2)
    cas_parts = []
    for side, jb in (("DE", jbs[0]), ("NDE", jbs[-1])):
        bf = jb.features["bearing"]
        if side == "DE":
            hz0, hz1 = min(z0, bf["z0"] - 25), z0_in
        else:
            hz0, hz1 = z1_in, max(z1, bf["z1"] + 25, (thrust.features["thrust"]["z1"] + 25) if thrust else 0)
        body = box(hz0, 0, hz1, Rh).difference(rbuf).difference(unary_union([jb.poly] + ([thrust.poly] if thrust and side == "NDE" else [])))
        cas_parts.append(Part(f"bh-{side}", f"Bearing housing {side}", "casing", _area_ok(body), "Cast steel",
                              features={"housing": {"z0": hz0, "z1": hz1, "r": Rh}}, views=("section",)))
    # --- casing -----------------------------------------------------------------------------------------------------------------
    if c["type"] == "barrel":
        tsr = SHEAR_RING * t_head
        rings_ = [box(z0 + 0.6 * tsr, ID / 2 - tsr / 2, z0 + 1.6 * tsr, ID / 2 + tsr / 2), box(z1 - 1.6 * tsr, ID / 2 - tsr / 2, z1 - 0.6 * tsr, ID / 2 + tsr / 2)]
        shell = box(z0, ID / 2, z1, OD / 2).difference(unary_union(rings_))
        cas_parts.append(Part("shell", "Casing (barrel)", "casing", shell, c["material"],
                              features={"split": "radial", "shoulder_z": z1_in}, views=("section", "gad")))
        for side, zz0, zz1 in (("DE", z0, z0_in), ("NDE", z1_in, z1)):
            head = box(zz0, Rh, zz1, ID / 2).difference(unary_union(rings_))
            cas_parts.append(Part(f"head-{side}", f"Head {side}", "casing", head, c["material"],
                                  features={"orings": [[zz1 - 0.15 * t_head if side == "DE" else zz0 + 0.15 * t_head, ID / 2]]}, views=("section", "gad")))
        for k, rg in enumerate(rings_):
            cas_parts.append(Part(f"shear-{k}", f"Shear ring {'DE' if k == 0 else 'NDE'}", "fastener", rg, "Alloy steel", hatch={"none": True}))
    else:
        body = box(z0, Rh, z1, OD / 2).difference(box(z0_in, 0, z1_in, ID / 2))
        nb = max(4, int((z1 - z0) / max(0.12 * OD, 120)))
        cas_parts.append(Part("casing", "Casing (upper and lower halves)", "casing", body, c["material"],
                              features={"split": "horizontal", "split_bolts": {"n_per_side": nb, "d_mm": max(0.035 * OD, 20.0),
                                                                                "z": [z0 + (z1 - z0) * (k + 0.5) / nb for k in range(nb)],
                                                                                "y": OD / 2 + max(0.06 * OD, 40)}}, views=("section", "gad")))
    # --- gas path ---------------------------------------------------------------------------------------------------------------
    gas = []
    vanes = []
    r_need = 0.0
    for q in sec_ids:
        xs = [x for x in S if x["section"] == q]
        up, down = up_down(xs[0])
        x0 = xs[0]
        fl = x0["fl"]
        # inlet: radial channel and turn into the first eye, widened to the suction nozzle at the casing bore
        b = inlet_b[q]
        u_ic = inlet_u[q]
        noz = next((n for n in nozzles if n["service"].startswith("Suction") and n["service"].endswith(f"section {q}")), None)
        u_hi = x0["ux"] - x0["b3"] / 2 - WALL_MIN
        if noz:
            un = fl.u(noz["z_mm"])
            lo, hi = max(un - noz["bore_mm"] / 2, up + WALL_MIN), min(un + noz["bore_mm"] / 2, u_hi)
        else:
            lo, hi = u_ic - b / 2, u_ic + b / 2
        if hi - lo < b:
            lo, hi = u_ic - b / 2, u_ic + b / 2
        top = box(lo, R_out - 1, hi, R_out + 1)
        wedge = unary_union([box(u_ic - b / 2, x0["r2"] - 1, u_ic + b / 2, x0["r2"]), top]).convex_hull
        gas.append(fl.g(unary_union([_turn(u_ic, b, x0["r2"], x0["rh"], x0["r1"], x0["ue"]), wedge])))
        x0["inlet"] = {"u": u_ic, "b": b}
        for j, x in enumerate(xs):
            fl = x["fl"]
            diff = box(x["ux"] - x["b3"] / 2, x["r2"] - 0.5, x["ux"] + x["b3"] / 2, x["r3"])
            if j + 1 < len(xs):
                n_ = xs[j + 1]
                f2 = n_["part"].features
                u_e2 = fl.u(f2["z_eye"])
                u_l2 = fl.u(f2["lip"][0]) if fl.d > 0 else fl.u(f2["lip"][1])
                u_l2 = min(fl.u(f2["lip"][0]), fl.u(f2["lip"][1]))
                b = x["b3"]
                u_rc = 0.5 * (x["u_be"] + u_l2)
                if u_l2 - x["u_be"] < b + 2 * WALL_MIN or u_rc - x["ux"] < b + WALL_MIN:
                    checks.append({"item": "Diaphragm space", "status": "attention",
                                   "text": f"Stage {x['stage']}: {u_l2 - x['u_be']:.0f} mm between the interstage seal and the next eye seal for a "
                                           f"{b:.0f} mm return channel and its walls"})
                gas.append(fl.g(unary_union([diff, _bend(x["ux"], u_rc, x["r3"], b), _turn(u_rc, b, x["r3"] + 0.01, n_["rh"], n_["r1"], u_e2)])))
                x["bend_top"] = x["r3"] + (u_rc - x["ux"]) / 2 + b / 2
                r_need = max(r_need, x["bend_top"] + WALL_MIN)
                out2 = (x["imp"].get("triangles") or {}).get("outlet") or {}
                cu3 = (out2.get("cu") or 1.0) * x["r2"] / x["r3"]
                cm3 = (out2.get("cm") or 0.3) * x["r2"] * x["b2"] / (x["r3"] * b)
                vanes.append({"stage": x["stage"], "z_mid": fl.z(u_rc), "width": b, "r_out": x["r3"] - 0.04 * (x["r3"] - n_["r1"]),
                              "r_in": max(n_["r1"] + 0.6 * b, n_["rh"] + b + 2), "alpha_in": math.degrees(math.atan2(cm3, cu3)), "alpha_out": 90.0,
                              "count": RV_COUNT, "t": max(RV_T * b, 4.0), "direction": fl.d})
                x["rc"] = {"u": u_rc, "b": b}
            else:
                st_s = next((y for y in res["sizing"]["stages"] if y["index"] == x["imp"].get("index", x["stage"] - 1)), None)
                q_out = st_s["Q_in_m3_s"] * st_s["rho_in"] / st_s["rho_out"] if st_s else 0.5
                side = math.sqrt(q_out / g.volute_velocity_m_s) * 1e3
                upl = (x0["inlet"]["u"] + x0["inlet"]["b"] / 2 + WALL_MIN) if j == 0 else (xs[j - 1]["rc"]["u"] + xs[j - 1]["rc"]["b"] / 2 + WALL_MIN)
                u_hi = max(up_down(x)[1] - WALL_MIN, x["ux"] + x["b3"] / 2 + 2)
                uc0 = min(max(x["ux"] - side / 2, upl), x["ux"] - x["b3"] / 2)
                rc0, duct = x["r3"] - 0.5, None
                if u_hi - uc0 < 0.7 * side and j > 0:       # no room beside the last diffuser: the collector rides over the bends upstream
                    rc0 = max(y.get("bend_top", x["r3"]) for y in xs[:j]) + WALL_MIN
                    uc0 = max(u_hi - 1.4 * side, x0["inlet"]["u"] + x0["inlet"]["b"] / 2 + WALL_MIN)
                    duct = box(x["ux"] - x["b3"] / 2, x["r3"] - 0.5, x["ux"] + x["b3"] / 2, rc0 + 1)
                w = max(u_hi - uc0, x["b3"] + 2) if duct is not None else max(min(side, u_hi - uc0), x["b3"] + 2)
                hc = side * side / w
                if rc0 + hc + WALL_MIN > R_out:
                    hc = max(R_out - WALL_MIN - rc0, 10.0)
                    checks.append({"item": "Discharge collector", "status": "attention",
                                   "text": f"Section {q}: collector of {side:.0f} mm square section does not fit inside the casing bore; drawn {w:.0f} x {hc:.0f} mm"})
                gas.append(fl.g(unary_union([diff, box(uc0, rc0, uc0 + w, rc0 + hc)] + ([duct] if duct is not None else []))))
                r_need = max(r_need, rc0 + hc + WALL_MIN)
                x["collector"] = {"z0": fl.z(uc0), "z1": fl.z(uc0 + w), "r0": rc0, "r1": rc0 + hc}
    if r_need > R_out + 0.5:
        checks.append({"item": "Diaphragm rim", "status": "fail", "text": f"The stator needs Ø{2 * r_need:.0f} mm; the casing bore is Ø{ID:.0f} mm"})
    env_u = unary_union(env + [p.poly for p in sta if p.kind == "bearing"])
    gas_u = unary_union(gas).difference(rbuf).difference(env_u.buffer(WALL_MIN / 2, join_style=2))
    # --- stator: annulus − gas path − rotor and side gap − seals, cut at the diffuser mid-planes -------------------------------
    stator = box(z0_in, 0, z1_in, R_out).difference(gas_u).difference(rbuf).difference(env_u)
    planes = [(z0_in, ("end", None))]
    for side, a, b in ends:
        planes.append(((b + 1.0, ("sealDE", None)) if side == "DE" else (a - 1.0, ("sealNDE", None))))
    for x in S:
        planes.append((x["part"].features["z_exit"], ("exit", x)))
    if dw:
        planes += [(dw["z0"], ("dw0", None)), (dw["z1"], ("dw1", None))]
    planes.append((z1_in, ("end", None)))
    planes.sort(key=lambda t: t[0])
    dias = []
    for (za, ta), (zb, tb) in zip(planes, planes[1:]):
        if zb - za < 1.0:
            continue
        piece = _area_ok(stator.intersection(box(za, 0, zb, R_out + 1)))
        if piece.is_empty:
            continue
        name, mat = _slab_name(ta, tb, len(sec_ids) > 1), "Cast steel"
        vv = [v for v in vanes if za < v["z_mid"] < zb]
        dias.append(Part(f"dia-{len(dias) + 1}", name, "stationary", piece, mat, features={"vanes": vv[0] if vv else None, "z0": za, "z1": zb},
                         views=("section", "stator", "assembly")))
    sta = dias + sta
    # --- nozzles ----------------------------------------------------------------------------------------------------------------
    noz_parts = []
    for i, n in enumerate(nozzles):
        sd_ = -1 if (n.get("orientation") or "Top").lower().startswith(("bot", "down")) else 1
        noz_parts.append(nozzle_part(n, i, OD / 2 * math.cos(math.asin(min(n["bore_mm"] / OD, 0.99))) - 2, OD / 2 + 1.4 * n["bore_mm"], sd_))
    parts = rot + sta + cas_parts + noz_parts
    clr, ck2 = clearances(parts, gap)
    checks += ck2
    gas_d = {"gas_path": gas_u, "vanes": vanes, "side_gap_mm": gap, "float_mm": FLOAT_MM,
             "probes": _probes(ro, dj, Lj), "balance_planes": [min(x["fl"].zc for x in S), max(x["fl"].zc for x in S)]}
    return finish(parts, clr, checks, gas_d)


def _slab_name(ta, tb, multi: bool) -> str:
    ka, kb = ta[0], tb[0]
    xa, xb = ta[1], tb[1]
    sec = (lambda x: f", section {x['section']}" if multi else "")
    if ka == "end" and kb in ("sealDE", "exit") and kb != "exit":
        return "Seal housing DE"
    if ka == "sealNDE" or (ka in ("end",) and kb == "end"):
        return "Seal housing NDE"
    if ka == "end" and kb == "exit":
        return "Inlet wall DE"
    if kb == "end":
        return "Seal housing NDE"
    if ka == "dw0":
        return "Division wall"
    if ka == "exit" and kb == "exit":
        if xa["section"] == xb["section"]:
            up = xa if xa["fl"].u(xb["fl"].zc) > 0 else xb
            return f"Diaphragm {up['stage']}"
        return f"Intermediate diaphragm (sections {xa['section']}-{xb['section']})"
    if ka == "sealDE" and kb == "exit":
        return "Inlet diaphragm" + sec(xb)
    if ka == "exit" and kb == "sealNDE":
        return ("Inlet diaphragm" if xa["fl"].d < 0 else "Discharge diaphragm") + sec(xa)
    if ka == "exit" and kb == "dw0":
        return "Discharge diaphragm" + sec(xa)
    if ka == "dw1" and kb == "exit":
        return "Discharge diaphragm" + sec(xb)
    return "Diaphragm"


def _probes(ro: dict, dj: float, Lj: float) -> list:
    """Radial vibration probe areas outboard of each journal and the keyphasor notch near the DE probes (API 670)."""
    out = []
    for i, zb in enumerate(ro["bearing_z_m"]):
        z = zb * 1e3 + (-1 if i == 0 else 1) * (Lj / 2 + 40)
        out.append({"z": z, "d": dj, "label": f"Probe area {'DE' if i == 0 else 'NDE'}", "keyphasor": i == 0})
    return out


# ------------------------------------------------------------------------------------------------ rotor - stator fit
def _shift_free(p: BaseGeometry, others: BaseGeometry, sign: int, s_max: float = 40.0) -> float:
    """How far p can move along z (sign +1 / -1) before it overlaps `others` (bisection on the overlap area)."""
    def hit(s):
        return p.intersection(affinity.translate(others, xoff=-sign * s)).area > 1e-4 if s > 0 else False
    if not hit(s_max):
        return s_max
    lo, hi = 0.0, s_max
    for _ in range(24):
        m = 0.5 * (lo + hi)
        lo, hi = (m, hi) if not hit(m) else (lo, m)
    return lo


def clearances(parts: list, gap: float) -> tuple[list, list]:
    """Clearance table (section 4 of the 0.7.1 note): radial clearance of every labyrinth, seal ring and journal bearing,
    measured as the Shapely distance between the stationary part and its rotating land, against the design value; axial gaps
    of each impeller to the stator, cold and at both ends of the rotor float; and the overlap area rotating / stationary."""
    by_id = {p.id: p for p in parts}
    rot = [p for p in parts if p.rotating]
    sta = [p for p in parts if not p.rotating and p.kind != "fastener"]
    rows, checks = [], []
    for p in parts:
        f = p.features.get("labyrinth") or p.features.get("ring")
        if f and f.get("land") in by_id:
            m = p.poly.distance(by_id[f["land"]].poly)
            des = f.get("design_mm", f.get("clearance_mm"))
            rmin = lab_clearance(2 * f["r_land"]) * 0.5 if p.features.get("labyrinth") else 0.5 * des
            ok = abs(m - des) <= 0.01 and m >= rmin - 1e-9
            rows.append({"location": p.name, "type": "radial", "diameter_mm": 2 * f["r_land"], "cold_mm": m, "float_min_mm": m, "float_max_mm": m,
                         "design_mm": des, "minimum_mm": rmin, "source": f.get("design_source", "design"), "status": "pass" if ok else "fail",
                         "pinion": p.pinion, "part": p.id})
        b = p.features.get("bearing")
        if b and b.get("land") in by_id:
            m = p.poly.distance(by_id[b["land"]].poly)
            ok = abs(m - b["clearance_mm"]) <= 0.01
            rows.append({"location": p.name, "type": "radial", "diameter_mm": b["d"], "cold_mm": m, "float_min_mm": m, "float_max_mm": m,
                         "design_mm": b["clearance_mm"], "minimum_mm": 0.5 * b["clearance_mm"], "source": b.get("source", "bearing module"),
                         "status": "pass" if ok else "fail", "pinion": p.pinion, "part": p.id})
        t = p.features.get("thrust")
        if t:
            f2 = t["float_mm"] / 2
            rows.append({"location": f"{p.name} (each side)", "type": "axial", "diameter_mm": t["collar_d"], "cold_mm": f2, "float_min_mm": 0.0,
                         "float_max_mm": 2 * f2, "design_mm": f2, "minimum_mm": 0.0, "source": f"rotor float {t['float_mm']:g} mm", "status": "pass",
                         "pinion": p.pinion, "part": p.id})
    fl = FLOAT_MM / 2
    for p in rot:
        if "imp-" not in p.id:
            continue
        b = p.poly.bounds
        near = unary_union([q.poly for q in sta if q.poly.bounds[0] < b[2] + 60 and q.poly.bounds[2] > b[0] - 60 and q.pinion == p.pinion])
        if near.is_empty:
            continue
        d = p.features["direction"]
        s_gap = p.features.get("side_gap", gap)          # each rotor's own side gap (one per pinion on a geared machine)
        for sgn, lab in ((-d, "eye side"), (d, "back side")):
            a = _shift_free(p.poly, near, sgn)
            ok = a - fl >= AX_GAP_MIN
            rows.append({"location": f"{p.name}, {lab}", "type": "axial", "diameter_mm": p.features["D2"], "cold_mm": a, "float_min_mm": a - fl,
                         "float_max_mm": a + fl, "design_mm": s_gap, "minimum_mm": AX_GAP_MIN, "source": "side gap", "status": "pass" if ok else "fail",
                         "pinion": p.pinion, "part": p.id})
    for pin in sorted({p.pinion for p in parts}, key=lambda x: x or 0):
        ov = unary_union([p.poly for p in rot if p.pinion == pin]).intersection(unary_union([p.poly for p in sta if p.pinion == pin])).area
        rows.append({"location": "Rotor / stator overlap" + (f", pinion {pin}" if pin else ""), "type": "overlap", "diameter_mm": None, "cold_mm": ov,
                     "float_min_mm": ov, "float_max_mm": ov, "design_mm": 0.0, "minimum_mm": None, "source": "area mm²",
                     "status": "pass" if ov < 1e-3 else "fail", "pinion": pin})
    bad = [r for r in rows if r["status"] == "fail"]
    checks.append({"item": "Rotor-stator fit", "status": "fail" if bad else "pass",
                   "text": (f"{len(bad)} of {len(rows)} clearances outside the design values: " + "; ".join(r["location"] for r in bad[:4])) if bad else
                   f"{len(rows)} clearances (labyrinths, seals, bearings, impeller axial gaps at both float ends of ±{fl:g} mm): all as designed, no overlap"})
    return rows, checks


# ------------------------------------------------------------------------------------------------ numbering, hatching
ORDER = {"casing": 0, "stationary": 1, "rotating": 2, "bearing": 3, "seal": 4, "fastener": 5}
HATCH_SET = [(45, 1.6), (135, 1.6), (45, 1.0), (135, 1.0), (45, 2.4), (135, 2.4), (60, 1.3), (120, 1.3)]


def finish(parts: list, clr: list, checks: list, extra: dict) -> dict:
    """Item numbers (casing, stator, rotor, bearings, seals, fasteners; along z within each), ISO 128-50 hatching (touching
    parts get a different angle or spacing; shafts, nuts and rings are not hatched), the outline made from the parts."""
    parts.sort(key=lambda p: (p.pinion or 0, ORDER.get(p.kind, 9), p.poly.bounds[0] if not p.poly.is_empty else 0))   # one run per pinion
    for i, p in enumerate(parts):
        p.item = i + 1
    hp = [p for p in parts if not p.hatch.get("none")]
    for p in sorted(hp, key=lambda q: -q.poly.area):
        if p.hatch:
            continue
        b = p.poly.bounds
        used = {(q.hatch.get("angle"), q.hatch.get("spacing")) for q in hp if q.hatch and q.pinion == p.pinion
                and q.poly.bounds[0] < b[2] + 2 and q.poly.bounds[2] > b[0] - 2 and q.poly.bounds[1] < b[3] + 2 and q.poly.bounds[3] > b[1] - 2
                and q.poly.distance(p.poly) < 1.0}
        base = 0 if p.kind in ("casing", "stationary") else 2 if p.kind == "rotating" else 4
        cand = HATCH_SET[base:] + HATCH_SET[:base]
        a, s = next((c for c in cand if c not in used), cand[0])
        p.hatch = {"angle": a, "spacing": s}
    return {"parts": parts, "clearances": clr, "checks": checks, **extra, "outline": outline(parts, extra.get("gas_path"))}


LAYER = {"stationary": "DIAPHRAGM", "casing": "CASING", "bearing": "BEARING", "seal": "SEAL", "fastener": "FASTENER"}


def outline(parts: list, gas=None, pinion=None) -> list:
    """The pre-0.7.1 outline (layered closed polylines, upper half), now made from the parts."""
    out = []
    zs = [p.poly.bounds for p in parts if not p.poly.is_empty and p.pinion == pinion]
    if zs:
        out.append({"layer": "CENTRE", "closed": False, "label": "", "pts": [[min(b[0] for b in zs) - 50, 0], [max(b[2] for b in zs) + 50, 0]]})
    for p in parts:
        if p.pinion != pinion:
            continue
        lay = ("IMPELLER" if "imp-" in p.id else "SHAFT" if p.id.endswith("shaft") else "SLEEVE") if p.rotating else \
            "NOZZLE" if p.id.startswith("noz") else LAYER.get(p.kind, "THIN")
        for k, rg in enumerate(rings(p.poly)):
            for j, ring in enumerate(rg):
                out.append({"layer": lay, "closed": True, "label": p.name if k == 0 and j == 0 else "", "pts": ring, "part": p.item})
    if gas is not None and not gas.is_empty:
        for rg in rings(gas):
            out.append({"layer": "PASSAGE", "closed": True, "label": "", "pts": rg[0]})
    return out


# ------------------------------------------------------------------------------------------- overhung / integrally geared
def _rotor_casing(res: dict, pinion: int | None) -> dict | None:
    """The analysed casing of this rotor (the overhung rotor, or the pinion's own), or None while only the layout exists
    (the geometry is built before the overhung and pinion rotors are analysed; `refit` rebuilds the parts afterwards)."""
    for c in res.get("casings") or []:
        if c.get("seals") and (pinion is None or c.get("pinion") == pinion):
            return c
    return None


def overhung_rotor(project, res: dict, geo: dict, rm: dict, ends: list, pinion: int | None = None) -> dict:
    """Parts of one overhung rotor (the overhung machine, or one pinion of an integrally geared machine): shaft, impellers with
    eye seals, end seals, journal bearings, thrust collar and bearing when the rotor has one; per impeller a suction cover with
    the eye labyrinth, a diffuser back wall and the volute casing (simpler than the diaphragms of a between-bearing machine).
    Seal diameters and clearances come from this rotor's seal analysis and the bearing clearances from its bearing module once the
    rotor has been analysed; before that, from the same rules the modules use."""
    g, sd = project.geometry, project.seals
    acas = _rotor_casing(res, pinion)
    cas = acas or res["casings"][0]
    seals = (acas or {}).get("seals") or {}
    lab_mod = {int(x["stage"]): x for x in seals.get("labyrinths") or [] if x.get("stage") is not None}
    c_end = (seals.get("end_seals") or {}).get("process_labyrinth_clearance_mm")
    pid = f"p{pinion}-" if pinion else ""
    secs = _secs(rm)
    shaft_mat, imp_mat = _mat(cas.get("_shaft_material") or project.shaft.material), _mat(cas.get("_imp_mat") or project.shaft.impeller_material)
    teeth, pitch, h = sd.labyrinth_teeth, sd.labyrinth_pitch_mm, sd.labyrinth_tooth_height_mm
    L_lab = teeth * pitch + 2 * LAB_END
    gap = max(SIDE_GAP * max(e["D2_mm"] for e, _ in ends), 2.5)
    rot, sta, env, items, checks, cas_parts = [], [], [], [], [], []
    sh = shaft(secs, f"Pinion {pinion} shaft" if pinion else "Shaft", shaft_mat, project.shaft.fillet_radius_ratio,
               bool(_sec(secs, "Coupling stub")) and g.coupling_fit == "taper", pid)
    gear = _sec(secs, "Gear")
    if gear:
        sh.features["gear"] = {"z0": gear["z0"], "z1": gear["z1"], "pitch_d": gear["od"] - 5}
    rot.append(sh)
    imps = []
    for e, imp in ends:
        lb = lab_mod.get(int(e["stage"])) or {}
        r_es = (lb.get("eye_diameter_mm") or EYE_SEAL_D * imp["D1_eye_mm"]) / 2
        c_eye = lb.get("eye_clearance_mm") or sd.labyrinth_clearance_mm or lab_clearance(2 * r_es)
        p = impeller(imp, e["z_center_mm"], e["direction"], f"Impeller {e['stage']}", L_lab, 0.0, r_es, imp_mat, pid)
        p.pinion = pinion
        p.features["stage"] = e["stage"]
        p.features["side_gap"] = gap
        p.id = f"{pid}imp-{e['stage']}"
        rot.append(p)
        f = p.features
        items.append((min(f["z_eye"], f["z_back"]), max(f["z_eye"], f["z_back"]), f["hub_d"] / 2))
        lab = _place_lab(f"Eye labyrinth {e['stage']}", f"eye-{e['stage']}", *sorted(f["lip"]), r_es, c_eye, teeth, pitch, h, p,
                         "seal module, eye seal" if lb.get("eye_clearance_mm") else "seal module rule (0.0025 D + 0.1 mm) / 2", pid)
        sta.append(lab)
        env.append(_lab_env(lab))
        imps.append((e, p))
    for s in secs:
        if s["label"] == "Nut":
            rot.append(Part(f"{pid}nut-{s['z0']:.0f}", f"Impeller nut M{s['od']:.0f}", "fastener",
                            _area_ok(box(s["z0"], s["od"] / 2, s["z1"], NUT_D * s["od"] / 2 * 0.9).difference(
                                unary_union([sh.poly] + [q.poly for _, q in imps]))),
                            "Alloy steel", hatch={"none": True}, features={"thread": f"M{s['od']:.0f}x3"}, views=("section", "rotor")))
    thrust = None
    tcs = _sec(secs, "Thrust collar")
    if tcs:
        Dc = ((acas or {}).get("rotor") or {}).get("thrust", {}).get("collar_diameter_m", 0) * 1e3 or 1.9 * tcs["od"]
        Dc = max(Dc, tcs["od"] + 20)
        tc = COLLAR_T * Dc
        zc = 0.5 * (tcs["z0"] + tcs["z1"])
        rot.append(Part(f"{pid}collar", "Thrust collar", "rotating", box(zc - tc / 2, tcs["od"] / 2, zc + tc / 2, Dc / 2), shaft_mat,
                        features={"fit": fit(tcs["od"]), "d": Dc, "t": tc}, views=("section", "rotor", "assembly")))
        thrust = thrust_bearing("Thrust bearing", zc, tc, Dc, _r_shaft(secs, zc - tc - Dc * PAD_T * 1.6, zc + tc + Dc * PAD_T * 1.6) + 3, False, pid)
        sta.append(thrust)
    k_side = 0
    n_sl = sum(s["label"] == "Seal sleeve" for s in secs)  # one end seal → "DE"; two (a single impeller may still have both) → left / right
    for i, s in enumerate(secs):
        if s["label"] != "Seal sleeve":
            continue
        nb = [x for x in (secs[i - 1] if i else None, secs[i + 1] if i + 1 < len(secs) else None) if x and x["label"] == "Impeller hub"]
        inb = (1 if nb[0]["z0"] >= s["z1"] - 1e-6 else -1) if nb else 1
        e_p = min(imps, key=lambda t: abs(t[0]["z_center_mm"] - s["z1" if inb > 0 else "z0"]))[1]
        z_lim = e_p.features["z_back"] - inb * (gap + 2)
        side = "DE" if n_sl == 1 else ("left", "right", "end 3", "end 4")[min(k_side, 3)]
        k_side += 1
        s0, s1 = s["z0"], s["z1"]
        if thrust:
            tf = thrust.features["thrust"]
            s0 = max(s0, tf["z1"] + 2) if tf["z"] < s["z0"] + 0.5 * (s1 - s0) else s0
            s1 = min(s1, tf["z0"] - 2) if tf["z"] > s["z0"] + 0.5 * (s["z1"] - s["z0"]) else s1
        rr, ssx, ee, ck = _dgs_stack(project, s0, s1, inb, z_lim, s["od"] / 2, s["od"], side, pitch, h, pid, c_module=c_end)
        for q in rr + ssx:
            q.pinion = pinion
        rot += rr
        sta += ssx
        env += ee
        checks += ck
        b = rr[0].poly.bounds
        items.append((b[0], b[2], s["od"] / 2 + max(SLEEVE_T * s["od"], 6.0)))
    rot += _spacers(items, sh, secs, -1e9, 1e9, pid)
    dj, Lj = rm["journal_diameter_m"] * 1e3, rm["journal_length_m"] * 1e3
    jbs = []
    for i, zb in enumerate(rm["bearing_z_m"]):
        cu, npad, src = _bearing_c(acas, i, dj)
        jb = journal_bearing(f"Journal bearing {i + 1}", zb * 1e3, dj, Lj, cu, npad, pid)
        jb.features["bearing"].update({"land": sh.id, "source": src})
        jbs.append(jb)
    sta += jbs
    stub = _sec(secs, "Coupling stub")
    if stub:
        pull = FIT_INTERF * stub["od"] / TAPER if g.coupling_fit == "taper" else 0.0
        rot.append(Part(f"{pid}cpl-hub", "Coupling hub", "rotating", _area_ok(box(stub["z0"], 0, stub["z1"], CPL_HUB * stub["od"] / 2).difference(sh.poly)),
                        "Alloy steel (AISI 4140)", features={"fit": {**fit(stub["od"]), "pull_up_mm": pull}}, views=("section", "rotor", "gad")))
    for p in rot + sta:
        p.pinion = pinion
    rbuf = unary_union([p.poly for p in rot]).buffer(gap, join_style=2)
    env_u = unary_union(env + [p.poly for p in sta if p.kind == "bearing"])
    gas_all, walls = [], []
    noz_parts = []
    for e, p in imps:
        f = p.features
        fl = Flow(e["z_center_mm"], e["direction"])
        L = f["length"]
        ue, ux = -L / 2, L / 2 - f["disc_t"] - f["b2"] / 2
        r1, r2, r3, b3 = f["D1"] / 2, f["D2"] / 2, e["D3_mm"] / 2, e["b3_mm"]
        rc, wall = e["volute_section_mm"] / 2, e["diaphragm_wall_mm"]
        u_s, u_bp = fl.u(e["z_suction_mm"]), fl.u(e["back_mm"])
        ns = next((n for n in geo["nozzles"] if n["service"] == f"Suction – stage {e['stage']}"), None)
        nd = next((n for n in geo["nozzles"] if n["service"] == f"Discharge – stage {e['stage']}"), None)
        ri = max(r1, (ns["bore_mm"] / 2) if ns else r1)
        ul = ue - L_lab
        gas = unary_union([_poly([(u_s - 1, 0), (u_s - 1, ri), (ul - 2 * WALL_MIN - (ri - r1), ri), (ul - WALL_MIN, r1), (ue, r1), (ue, 0)]),
                           box(ux - b3 / 2, r2 - 0.5, ux + b3 / 2, r3), _circle(ux, r3 + rc, rc, 64)])
        gas = fl.g(gas).difference(rbuf).difference(env_u.buffer(WALL_MIN / 2, join_style=2))
        block = fl.g(unary_union([box(ux - b3 / 2 - wall, 0, u_bp, r3), box(u_s, 0, ue, ri + wall)]).convex_hull.union(_circle(ux, r3 + rc, rc + wall, 64)))
        st = block.difference(gas).difference(rbuf).difference(env_u)
        zx, zs, zb = fl.z(ux), fl.z(u_s), fl.z(u_bp)
        cov = _area_ok(st.intersection(box(zs, 0, zx, r3)))
        back = _area_ok(st.intersection(box(zx, 0, zb, r3)))
        vol = _area_ok(st.difference(box(min(zs, zb) - 10, 0, max(zs, zb) + 10, r3)))
        sx = e["stage"]
        sta += [Part(f"{pid}cover-{sx}", f"Suction cover {sx}", "stationary", cov, project.casing_material, views=("section", "stator", "assembly")),
                Part(f"{pid}back-{sx}", f"Diffuser back wall {sx}", "stationary", back, project.casing_material, views=("section", "stator", "assembly")),
                Part(f"{pid}volute-{sx}", f"Volute casing {sx}", "casing", vol, project.casing_material,
                     features={"volute": {"stage": sx, "z_exit": zx}}, views=("section", "stator", "gad"))]
        walls.append(zb)
        gas_all.append(gas)
        if ns:
            fd = flange(ns["nps_in"], ns["class"], ns["bore_mm"])
            ring = fl.g(box(u_s - fd["t_mm"], ri, u_s, fd["od_mm"] / 2))
            noz_parts.append(Part(f"{pid}noz-s{sx}", f"Suction flange {sx} (N{geo['nozzles'].index(ns) + 1})", "casing", ring, "Forged steel (B16.5)",
                                  features={"nozzle": {**fd, "axial": True, "service": ns["service"]}}, views=("section", "gad")))
        if nd:
            top = e["volute_outer_mm"] / 2
            noz_parts.append(nozzle_part(nd, geo["nozzles"].index(nd), top - rc, top + 1.4 * nd["bore_mm"], 1))   # mark as in the nozzle schedule
            noz_parts[-1].id = f"{pid}noz-d{sx}"
    for p in sta + noz_parts:
        p.pinion = pinion
    hb = max(HOUSING_D * dj / 2, max(j.features["bearing"]["outer_r"] for j in jbs) + 12, (thrust.features["thrust"]["outer_r"] + 12) if thrust else 0,
             max((d.features["dgs"]["outer_r"] + 12 for d in sta if d.features.get("dgs")), default=0))
    zs_b = [j.features["bearing"]["z0"] for j in jbs] + [j.features["bearing"]["z1"] for j in jbs] + \
        ([thrust.features["thrust"]["z0"], thrust.features["thrust"]["z1"]] if thrust else [])
    if pinion:
        za, zb = min(walls), max(walls)
        name = f"Gearbox (pinion {pinion} bore)"
    else:
        za, zb = min(zs_b) - 25, walls[0]
        name = "Bearing housing"
    body = _area_ok(box(za, 0, zb, hb).difference(rbuf).difference(env_u))
    cas_parts.append(Part(f"{pid}housing", name, "casing", body, "Cast steel" if not pinion else "Cast iron / fabricated steel",
                          features={"housing": {"z0": za, "z1": zb, "r": hb}}, views=("section",), pinion=pinion))
    parts = rot + sta + cas_parts + noz_parts
    for p in parts:
        p.pinion = pinion
    return {"parts": parts, "gas": unary_union(gas_all), "gap": gap, "checks": checks,
            "probes": _probes(rm, dj, Lj), "balance_planes": [e["z_center_mm"] for e, _ in ends]}


def overhung(project, res: dict, geo: dict) -> dict:
    cas = res["casings"][0]
    e = geo["stages"][0]
    imp = cas["impellers"]["impellers"][0]
    r = overhung_rotor(project, res, geo, geo["rotor_model"], [(e, imp)])
    clr, ck = clearances(r["parts"], r["gap"])
    return finish(r["parts"], clr, r["checks"] + ck, {"gas_path": r["gas"], "vanes": [], "side_gap_mm": r["gap"], "float_mm": FLOAT_MM,
                                                      "probes": r["probes"], "balance_planes": r["balance_planes"]})


def volute_envelopes(parts: list, pins: list) -> list:
    """End-view envelope of every volute casing: a circle of its outer radius on the pinion axis, with its axial extent
    measured from the gear plane (mm). The sign of z0/z1 says which side of the gearbox the stage sits on."""
    out = []
    for p in pins:
        for q in parts:
            if q.pinion == p["pinion"] and q.features.get("volute"):
                z0, _, z1, r = q.poly.bounds
                out.append({"pinion": p["pinion"], "stage": q.features["volute"]["stage"], "x": p["x_mm"], "y": p["y_mm"], "r": r,
                            "z0": z0 - p["gear_z_mm"], "z1": z1 - p["gear_z_mm"]})
    return out


def volute_gaps(parts: list, pins: list) -> list:
    """Every pair of volute casings on different pinions that overlap axially (same side of the gearbox), with the clear gap
    between their end-view envelopes at the gear-model centre distances: gap = |c_i - c_j| - r_i - r_j (mm, < 0: they collide)."""
    env, out = volute_envelopes(parts, pins), []
    for i, a in enumerate(env):
        for b in env[i + 1:]:
            if a["pinion"] == b["pinion"] or min(a["z1"], b["z1"]) <= max(a["z0"], b["z0"]):
                continue
            d = math.hypot(a["x"] - b["x"], a["y"] - b["y"])
            out.append({"a": a, "b": b, "distance_mm": d, "gap_mm": d - a["r"] - b["r"], "overlap_mm": a["r"] + b["r"] - d})
    return out


def volute_interference(parts: list, pins: list) -> list:
    """The pairs of volute_gaps that collide (overlap_mm > 0)."""
    return [v for v in volute_gaps(parts, pins) if v["overlap_mm"] > 0]


def integrally_geared(project, res: dict, geo: dict) -> dict:
    parts, checks, gas, probes = [], [], [], {}
    gap = 0.0
    for p in geo["pinions"]:
        ends = [(e, imp) for e in geo["stages"] if e.get("pinion") == p["pinion"] for (i, imp) in p["_imps"] if i + 1 == e["stage"]]
        r = overhung_rotor(project, res, geo, p["rotor_model"], ends, p["pinion"])
        parts += r["parts"]
        checks += r["checks"]
        gas.append((p, r["gas"]))
        gap = max(gap, r["gap"])
        probes[p["pinion"]] = r["probes"]
    # safety net on the gear layout (geometry/geared.gear_layout): measured on the volute parts at the gear-model centre distances
    vg = volute_gaps(parts, geo["pinions"])
    if vg:
        w = min(vg, key=lambda v: v["gap_mm"])
        a, b = w["a"], w["b"]
        need = (geo.get("gearbox") or {}).get("layout", {}).get("volute_gap_min_mm", 0.0)
        vi = [v for v in vg if v["gap_mm"] < 0]
        pair = (f"stage {a['stage']} (pinion {a['pinion']}, Ø{2 * a['r']:.0f}) and stage {b['stage']} (pinion {b['pinion']}, Ø{2 * b['r']:.0f}) "
                f"on axes {w['distance_mm']:.0f} mm apart")
        if vi:
            checks.append({"item": "Volute spacing", "status": "fail",
                           "text": f"{len(vi)} pair(s) of volute casings on different pinions collide; worst: {pair} overlap by {-w['gap_mm']:.0f} mm. "
                                   f"A larger bull gear (longer centre distances), fewer pinions per side or staggered stage planes are needed"})
        else:
            checks.append({"item": "Volute spacing", "status": "pass" if w["gap_mm"] >= need - 1.0 else "attention",
                           "text": f"Closest volute casings of different pinions: {pair}, {w['gap_mm']:.0f} mm clear (layout minimum {need:g} mm)"})
    clr, ck = clearances(parts, gap)
    out = finish(parts, clr, checks + ck, {"gas_path": gas[0][1], "vanes": [], "side_gap_mm": gap, "float_mm": FLOAT_MM,
                                            "probes": probes.get(1, []), "balance_planes": []})
    for p, gg in gas:
        p["outline"] = outline(parts, gg, p["pinion"])
        p["_gas_path"] = gg
        p["probes"] = probes[p["pinion"]]
    out["outline"] = geo["pinions"][0]["outline"]
    return out


def attach(project, res: dict, geo: dict, trace: bool = True) -> dict:
    """Adds parts, clearances, gas path and the parts-made outline to a machine geometry; the clearance check joins the checks."""
    mt = geo.get("machine_type", "between_bearing")
    out = between_bearing(project, res, geo) if mt == "between_bearing" else overhung(project, res, geo) if mt == "overhung" else \
        integrally_geared(project, res, geo)
    geo["parts"] = out["parts"]
    geo["clearances"] = out["clearances"]
    geo["outline"] = out["outline"]
    geo["fit_info"] = {k: out[k] for k in ("vanes", "side_gap_mm", "float_mm", "probes", "balance_planes")}
    geo["_gas_path"] = out["gas_path"]
    geo["checks"] += out["checks"]
    geo["_parts_checks"] = out["checks"]
    rec = geo.get("trace")
    if trace and hasattr(rec, "step"):
        _trace(rec, out, res)
    return geo


def refit(project, res: dict) -> dict:
    """Overhung and integrally geared machines: the geometry (and so the parts) is laid out before their rotors are analysed.
    Once res['casings'] holds the analysed rotors, the parts are made again so that the eye and end seal diameters and
    clearances come from each rotor's seal analysis and the journal bearing clearances from its bearing module; the measured
    (Shapely) clearances are then checked against those design values instead of the layout rules."""
    geo = res["geometry"]
    old = geo.pop("_parts_checks", None) or []
    geo["checks"] = [c for c in geo["checks"] if not any(c is o for o in old)]
    rec = geo.get("trace")
    if hasattr(rec, "assumptions"):
        rec.assumptions.append("Parts made again after the rotor analysis: eye and process-side labyrinth diameters and clearances from each "
                               "rotor's seal analysis, journal bearing clearances from its bearing module; the clearance table compares the "
                               "measured (Shapely) gaps with these values")
    return attach(project, res, geo, trace=False)


def _trace(rec, out: dict, res: dict) -> None:
    """The main formulas of the parts and the fit, in the geometry record."""
    imp = next((p for p in out["parts"] if "imp-" in p.id), None)
    rec.sym(**{"\\delta": ("Shrink-fit interference on the diameter", "mm"), "d_b": ("Bore diameter", "mm"), "k_i": ("Interference ratio", "-"),
               "T_a": ("Assembly temperature", "°C"), "T_0": ("Shop temperature", "°C"), "k_a": ("Slide-on clearance ratio", "-"),
               "\\alpha": ("Thermal expansion", "1/K"), "s": ("Rotor-diaphragm side gap", "mm"), "D_{2,max}": ("Largest impeller tip diameter", "mm"),
               "c_s": ("Labyrinth radial clearance", "mm"), "D_s": ("Seal diameter", "mm")})
    if imp:
        f = imp.features["fit"]
        rec.step("Impeller shrink fit", r"\delta = k_i\,d_b", {"k_i": FIT_INTERF, "d_b": (f["bore_mm"], "mm")}, f["interference_mm"], "mm", "\\delta",
                 note="Lüdtke 2004: 1.0–1.5 ‰ of the bore")
        rec.step("Assembly temperature", r"T_a = T_0 + \frac{\delta + k_a d_b}{\alpha\,d_b}", {"T_0": (20.0, "°C"), "\\delta": (f["interference_mm"], "mm"),
                 "k_a": FIT_ASSY, "\\alpha": (ALPHA, "1/K"), "d_b": (f["bore_mm"], "mm")}, f["assembly_temp_c"], "°C", "T_a")
        rec.step("Rotor-diaphragm side gap", r"s = \max(0.010\,D_{2,max},\ 2.5\ \mathrm{mm})", {"D_{2,max}": (imp.features["D2"], "mm")},
                 out["side_gap_mm"], "mm", "s", note=f"Axial float of the rotor {FLOAT_MM:g} mm in the thrust bearing")
    lab = next((p for p in out["parts"] if str(p.features.get("labyrinth", {}).get("location", "")).startswith("eye")), None)
    if lab:
        L = lab.features["labyrinth"]
        rec.step("Eye labyrinth clearance", r"c_s = \frac{0.0025\,D_s + 0.1\ \mathrm{mm}}{2}", {"D_s": (L["diameter_mm"], "mm")},
                 L["clearance_mm"], "mm", "c_s", note="Radial clearance drawn; checked against the rotor with Shapely distances")
    N = (res.get("sizing") or {}).get("speed_rpm")
    if N:
        A = min(25.4 * math.sqrt(12000 / N), 25.4)
        rec.sym(**{"A": ("Allowed vibration, peak to peak", "µm"), "N": ("Maximum continuous speed", "rpm"), "e_r": ("Allowed probe-area runout", "µm")})
        rec.step("Probe-area runout (API 617)", r"e_r = \max(0.25\,A,\ 6\ \mu m),\quad A = 25.4\sqrt{12000/N}", {"N": (N, "rpm")}, max(0.25 * A, 6.0),
                 "µm", "e_r", note="Combined electrical and mechanical runout; on the shaft drawing")

