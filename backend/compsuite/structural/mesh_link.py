"""Impeller and disc stress solved by Datum Mesh (0.7.9), with CentriForge's own cyclic-sector solver as the cross-check.

The model Datum Mesh solves (stated assumptions):
- Mesh: the full 360° wheel in 10-node tetrahedra (Datum Mesh's own verification shows its quadratic tetrahedra
  converge where 4-node ones lock). Our structured hexahedral sector (impeller3d.build_mesh: hub disc, one blade,
  shroud) is copied round the wheel Z times, the cyclic faces joined node to node, and each hexahedron is cut into six
  tetrahedra about its main diagonal (the same cut on every cell, so neighbouring cells share their face diagonals and
  the mesh is conforming). Mid-side nodes sit on the hexahedron's trilinear map (edge, face-centre or cell-centre
  average), so the solid is the same body as ours. The mesh density is the finest whose full wheel stays within Datum
  Mesh's limit of 66 000 nodes (200 000 unknowns).
- Datum Mesh has no cyclic symmetry, so the whole wheel is solved; it also checks our cyclic reduction.
- Restraints as ours: the bore edge at the back face held axially. Ours holds the bore-edge nodes (a line); Datum Mesh
  holds faces only, so the impeller mesh gets a thin first layer (1 mm) at the back face and its bore face is held
  axially: a band 1 mm wide, near enough a line that it does not clamp the hub's rotation (a wider band, one element of
  the hub, raised the local stress and stiffened the bore). The plain disc of the hand check is held on the back face of
  its bore ring (a flat disc's back face stays plane). The rigid turn and the two in-plane shifts taken out by holding the tangential
  movement on three small meridional patches at the bore (sector cut planes at 0°, 120° and 240°, one element each),
  where the true tangential movement of the cyclic-symmetric answer is a rigid turn only.
- Material: E, ν and ρ at the operating temperature, exactly as our solver uses them (the derated database values or the
  vendor's), linear elastic.
- Centrifugal load: Datum Mesh 0.10.x has no spin load and no nodal forces on meshed solids; it has gravity (a uniform
  acceleration times each element's density) and each element may have its own material. The centrifugal body force
  b = ρω²(x, y, 0) is therefore built by superposition of three linear solves of the same stiffness:
    A: density ρ(x̄ₑ + R)/(2R) per element, gravity 2Rω² along x  -> ρω²(x̄ₑ + R) x̂
    B: density ρ(ȳₑ + R)/(2R) per element, gravity 2Rω² along y  -> ρω²(ȳₑ + R) ŷ
    C: density ρ,                       gravity −Rω²(1, 1, 0)   -> −ρω²R (x̂ + ŷ)
  with x̄ₑ, ȳₑ the element's centroid and R a little over the tip radius (densities stay positive). The sum is
  ρω²(x̄ₑ, ȳₑ, 0) in every element: element-wise constant, so each element's resultant (and the wheel's, m ω² r_cg) is
  exact, and its distribution to the nodes is Datum Mesh's own consistent one (∫Nᵢ ρₑ g dV, 4-point rule); against the
  fully consistent ∫Nᵢ ρω² r dV the nodal loads differ within each element only (the moment check below says by how
  much). Each part is balanced on its own by an equal and opposite remote load on the bore (a linear traction with the
  same resultant and moment), so the supports carry nothing; the three bore tractions cancel exactly in the sum. The
  three solves share one stiffness and Datum Mesh solves directly (sparse Cholesky), so the superposition is exact to
  rounding. When the installed Datum Mesh has a native centrifugal load, it is used instead (one solve).
- Shrink fit: a uniform pressure on the bore (unit 1 MPa case), scaled by each solver's own fit pressure
  p = (δ − (g_i − g_s)ω²) / (c_i + c_s) for the same radial interference δ: Datum Mesh's bore compliance c_i and free bore
  growth g_i come from its own unit solves; the shaft (solid Lamé cylinder) terms g_s, c_s are ours.
- Gas pressure: the same distributions as ours (passage, cavities, tip, blade loading), as a uniform pressure per radial
  ring of each surface (its value at the ring's face centres); ours varies it inside each face.
- Not in the Datum Mesh model: the temperature field (Datum Mesh's meshed solids take no thermal load yet), the
  elastic-plastic overspeed, modes, SAFE and fatigue (ours only). The comparison therefore uses the mechanical cases.
"""

from __future__ import annotations

import itertools
import math
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np

from compsuite.datum import mesh as DM
from compsuite.structural import impeller3d as I

# ----------------------------------------------------------------------------------------------- tetrahedra
_BITS = ((I.CORNERS + 1) // 2).astype(int)                     # hex-local corner -> (i, j, k) bits
_IDX = {tuple(b): n for n, b in enumerate(_BITS)}
TET_EDGES = [(0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3)]   # Datum Mesh's mid-node order
TET_FACES = [[1, 2, 3], [0, 3, 2], [0, 1, 3], [0, 2, 1]]       # facet k is opposite corner k
HEX_FACES = {k: set(v) for k, v in I.FACES.items()}
NODE_LIMIT = 60_000                                             # keep a margin under Datum Mesh's 66 000
BACK_LAYER = 0.001                                              # m: a thin first layer of elements at the back face; the axial
                                                                # restraint sits on its bore face (ours holds the bore edge line)


def _kuhn() -> np.ndarray:
    out = []
    for p in itertools.permutations(range(3)):
        v = [0, 0, 0]
        c = [_IDX[(0, 0, 0)]]
        for a in p:
            v[a] = 1
            c.append(_IDX[tuple(v)])
        out.append(c)
    return np.array(out)


KUHN = _kuhn()                                                  # (6, 4) hex-local corners of the six tetrahedra


def _midw(a: int, b: int) -> np.ndarray:
    """Weights on the 8 hex corners of the trilinear map at the midpoint of the hex-local segment a-b."""
    same = _BITS[a] == _BITS[b]
    sel = np.all(_BITS[:, same] == _BITS[a][same], axis=1).astype(float)
    return sel / sel.sum()


MIDW = np.array([[_midw(a, b) for b in range(8)] for a in range(8)])   # (8, 8, 8)


def _rot(a: float) -> np.ndarray:
    return np.array([[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]])


def wheel(m: dict) -> dict:
    """Full-wheel 10-node tetrahedral mesh from a hexahedral cyclic sector (nodes, elements, alpha, Z, pairs).
    Returns nodes (N, 3), tets (T, 10) in Datum Mesh's node order, each tet's sector and parent hexahedron, its hex-local
    corners, and per sector node the global node id."""
    X, els, Z, alpha = m["nodes"], np.asarray(m["elements"]), int(m["Z"]), float(m["alpha"])
    n, ne = len(X), len(els)
    loc = np.tile(KUHN, (ne, 1, 1))                                     # (ne, 6, 4)
    corner = np.take_along_axis(els[:, None, :].repeat(6, 1), loc, 2)   # sector-local node ids
    P = X[corner]
    v6 = np.einsum("...i,...i", np.cross(P[..., 1, :] - P[..., 0, :], P[..., 2, :] - P[..., 0, :]), P[..., 3, :] - P[..., 0, :])
    neg = v6 < 0
    loc[neg] = loc[neg][:, [0, 2, 1, 3]]
    corner[neg] = corner[neg][:, [0, 2, 1, 3]]
    loc, corner = loc.reshape(-1, 4), corner.reshape(-1, 4)
    hexid = np.repeat(np.arange(ne), 6)
    t0 = len(loc)
    # global corner ids: a slave node of sector s is the master node of sector s + 1
    pairs = np.asarray(m["pairs"], int).reshape(-1, 2)
    master = -np.ones(n, int)
    master[pairs[:, 1]] = pairs[:, 0]
    keep = np.flatnonzero(master < 0)
    kidx = -np.ones(n, int)
    kidx[keep] = np.arange(len(keep))
    nk = len(keep)
    gc = np.zeros((Z, n), int)
    for s in range(Z):
        gc[s] = np.where(master < 0, s * nk + kidx, ((s + 1) % Z) * nk + kidx[np.maximum(master, 0)])
    cpos = np.vstack([X[keep] @ _rot(s * alpha).T for s in range(Z)])
    # mid-side nodes on the trilinear map, keyed by their two (global) corners
    keys, mpos = [], []
    tets_c = np.vstack([gc[s][corner] for s in range(Z)])               # (Z t0, 4)
    Xe = X[els[hexid]]                                                   # (t0, 8, 3)
    for a, b in TET_EDGES:
        w = MIDW[loc[:, a], loc[:, b]]                                   # (t0, 8)
        p = np.einsum("tc,tcj->tj", w, Xe)
        ga, gb = tets_c[:, a], tets_c[:, b]
        keys.append(np.minimum(ga, gb) * (Z * nk) + np.maximum(ga, gb))
        mpos.append(np.vstack([p @ _rot(s * alpha).T for s in range(Z)]))
    keys_a = np.stack(keys, 1)                                           # (T, 6)
    uk, first, inv = np.unique(keys_a.ravel(), return_index=True, return_inverse=True)
    mids = len(cpos) + inv.reshape(keys_a.shape)
    mpos_a = np.stack(mpos, 1).reshape(-1, 3)[first]
    nodes = np.vstack([cpos, mpos_a])
    tets = np.hstack([tets_c, mids])
    return {"nodes": nodes, "tets": tets, "sector": np.repeat(np.arange(Z), t0), "hex": np.tile(hexid, Z), "loc": np.tile(loc, (Z, 1)),
            "t0": t0, "gc": gc, "corners": len(cpos), "Z": Z, "alpha": alpha}


def outer_facets(w: dict) -> np.ndarray:
    """(tet, k) of the facets only one element has (the outer surface)."""
    T = w["tets"][:, :4]
    key = np.sort(np.stack([T[:, f] for f in TET_FACES], 1), axis=2).reshape(-1, 3)
    _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    once = np.flatnonzero(cnt[inv.ravel()] == 1)
    return np.stack([once // 4, once % 4], 1)


def hex_face_of(w: dict, t: np.ndarray, k: np.ndarray) -> list[str | None]:
    """The hexahedron face (xmin, …, zmax) a tet facet lies on, None for a facet inside its hexahedron."""
    out = []
    for tt, kk in zip(t, k):
        c = {int(w["loc"][tt][q]) for q in TET_FACES[kk]}
        out.append(next((nm for nm, f in HEX_FACES.items() if c <= f), None))
    return out


def patch(w: dict, hexe: int, sector: int, name: str = "ymin") -> list[list[int]]:
    """Facets (tet, k) on face `name` of hexahedron `hexe` in `sector` (internal facets allowed: a meridional patch)."""
    t = np.flatnonzero((w["hex"] == hexe) & (w["sector"] == sector))
    out = []
    for tt in t:
        for kk in range(4):
            if {int(w["loc"][tt][q]) for q in TET_FACES[kk]} <= HEX_FACES[name]:
                out.append([int(tt), kk])
    return out


# ----------------------------------------------------------------------------------------------- tet10 integration
def tet10_shape(x) -> tuple[np.ndarray, np.ndarray]:
    """Shape functions (10,) and derivatives (10, 3) in Datum Mesh's node order at natural point x = (ξ, η, ζ)."""
    L = np.array([1 - x[0] - x[1] - x[2], x[0], x[1], x[2]])
    dL = np.array([[-1.0, -1, -1], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
    N = [L[i] * (2 * L[i] - 1) for i in range(4)] + [4 * L[a] * L[b] for a, b in TET_EDGES]
    dN = [dL[i] * (4 * L[i] - 1) for i in range(4)] + [4 * (dL[a] * L[b] + L[a] * dL[b]) for a, b in TET_EDGES]
    return np.array(N), np.array(dN)


_A, _B = 0.5854101966249685, 0.1381966011250105
RULE4 = [((_B, _B, _B), 1 / 24), ((_A, _B, _B), 1 / 24), ((_B, _A, _B), 1 / 24), ((_B, _B, _A), 1 / 24)]   # Datum Mesh's rule


def _rule14():
    """Degree-5 rule with 14 points and positive weights (Walkington, 2000), for the consistent loads."""
    out = []
    for a, wt in ((0.0927352503108912, 0.07349304311636196), (0.3108859192633006, 0.11268792571801585)):
        b = 1 - 3 * a
        out += [((a, a, a), wt / 6), ((b, a, a), wt / 6), ((a, b, a), wt / 6), ((a, a, b), wt / 6)]
    b, c = 0.0455037041256497, 0.5 - 0.0455037041256497
    out += [(p, 0.04254602077708147 / 6) for p in ((b, b, c), (b, c, b), (c, b, b), (c, c, b), (c, b, c), (b, c, c))]
    return out


RULE14 = _rule14()


def gauss(nodes: np.ndarray, tets: np.ndarray, rule=RULE4):
    """Integration points of every tet: positions (T, G, 3), weight × det J (T, G), shape functions (G, 10)."""
    Xe = nodes[tets]
    xs, ws, Ns = [], [], []
    for p, wt in rule:
        N, dN = tet10_shape(p)
        J = np.einsum("tai,aj->tij", Xe, dN)
        ws.append(wt * np.linalg.det(J))
        xs.append(np.einsum("a,tai->ti", N, Xe))
        Ns.append(N)
    return np.stack(xs, 1), np.stack(ws, 1), np.array(Ns)


def consistent_centrifugal(nodes, tets, rho, w_rad, rule=RULE14) -> np.ndarray:
    """Consistent nodal centrifugal loads F_i = ∫ N_i ρ ω² (x, y, 0) dV (N), each node (N, 3)."""
    xg, wd, Ng = gauss(nodes, tets, rule)
    b = rho * w_rad**2 * xg.copy()
    b[..., 2] = 0
    fe = np.einsum("ga,tg,tgj->taj", Ng, wd, b)
    F = np.zeros((len(nodes), 3))
    np.add.at(F, tets.ravel(), fe.reshape(-1, 3))
    return F


def resultant(nodes, F) -> np.ndarray:
    """Force (3) and moment about the origin (3) of nodal forces."""
    return np.concatenate([F.sum(0), np.cross(nodes, F).sum(0)])


def element_loads(nodes, tets, dens, g) -> np.ndarray:
    """The nodal loads Datum Mesh applies for gravity g on per-element densities (its own rule): ∫ N_i ρ_e g dV."""
    _, wd, Ng = gauss(nodes, tets, RULE4)
    fe = np.einsum("ga,tg,t->ta", Ng, wd, dens)[..., None] * np.asarray(g, float)
    F = np.zeros((len(nodes), 3))
    np.add.at(F, tets.ravel(), fe.reshape(-1, 3))
    return F


# ----------------------------------------------------------------------------------------------- the models
def _faces(w: dict, tag_of: dict, ijk: np.ndarray, gas_tags: set[str], extra: dict[str, list[list[int]]]):
    """Named faces of the wheel: the outer facets grouped by our surface tag (gas-loaded tags per radial ring, the back face
    of the bore ring on its own), then the internal patches. Returns (faces list, name -> index, name -> our tag)."""
    of = outer_facets(w)
    hf = hex_face_of(w, of[:, 0], of[:, 1])
    groups: dict[str, list[list[int]]] = {}
    tag_by_name: dict[str, str] = {}
    for (t, k), h in zip(of, hf):
        e = int(w["hex"][t])
        tag = tag_of.get((e, h), "other") if h else "other"
        i = int(ijk[e][0])
        if tag == "back" and i == 0:
            nm = "Back face, bore ring"
        elif tag in gas_tags and tag != "tip":
            nm = f"{tag} ring {i:02d}"
        else:
            nm = tag
        groups.setdefault(nm, []).append([int(t), int(k)])
        tag_by_name[nm] = tag
    names = sorted(groups, key=lambda q: (q != "bore", q))
    faces = [{"name": nm, "facets": groups[nm]} for nm in names] + [{"name": nm, "facets": f} for nm, f in extra.items()]
    return faces, {f["name"]: i for i, f in enumerate(faces)}, tag_by_name


def facet_centres(w: dict, facets: list[list[int]]) -> np.ndarray:
    T = w["tets"]
    return np.array([w["nodes"][T[t, TET_FACES[k]]].mean(0) for t, k in facets])


def build(m: dict, tag_of: dict, mat: dict, w_rad: float, gas: list[tuple[str, Callable]] | None, name: str, native: bool = False,
          axial: str = "bore") -> dict:
    """The Datum Mesh models of a hexahedral cyclic-sector model `m` (impeller3d mesh or the plain disc): the wheel, its
    faces, the three centrifugal parts (or one native load), the unit fit-pressure case and the gas case."""
    w = wheel(m)
    nodes, tets = w["nodes"], w["tets"]
    Z = w["Z"]
    ijk = np.asarray(m["ijk"])
    gas = gas or []
    # internal meridional patches for the tangential holds: the bore element's cut face in sectors 0, Z/3, 2Z/3
    e0 = int(next(e for e in range(len(ijk)) if tuple(ijk[e]) == (0, 0, 0)))
    holds = {f"Tangential hold {k + 1}": patch(w, e0, (k * Z) // 3, "ymin") for k in range(3)}
    if axial == "bore":
        holds["Bore, back layer"] = [f for e in range(len(ijk)) if ijk[e][0] == 0 and ijk[e][2] == 0 for s in range(Z) for f in patch(w, e, s, "xmin")]
    faces, fid, tag_by_name = _faces(w, tag_of, ijk, {t for t, _ in gas}, holds)
    E, nu, rho = mat["E"], mat["nu"], mat["rho"]
    # element centroids by Datum Mesh's own rule, so each element's resultant is the one it applies
    xg, wd, _ = gauss(nodes, tets, RULE4)
    vol = wd.sum(1)
    cen = np.einsum("tg,tgj->tj", wd, xg) / vol[:, None]
    R = 1.05 * float(np.hypot(nodes[:, 0], nodes[:, 1]).max())
    vol_doc = {"nodes": nodes.round(12).tolist(), "tets": tets.tolist(), "order": 2, "faces": faces, "material": 1,
               "source": f"CentriForge {name}: hexahedral sector, {Z} sectors, 6 tetrahedra per hexahedron"}
    base = DM.material(1, mat.get("name") or "Impeller material", E, nu, rho, mat.get("fy", 0.0), mat.get("alpha", 0.0), 0.0,
                       "CentriForge (at the operating temperature)")
    nid = len(tets) + 10                                  # ids above the element materials
    def nxt():
        nonlocal nid
        nid += 1
        return nid
    supports = [{"id": nxt(), "at": DM.face(fid["Bore, back layer" if axial == "bore" else "Back face, bore ring"]),
                 "kind": {"kind": "hold", "x": False, "y": False, "z": True}}]
    supports += [{"id": nxt(), "at": DM.face(fid[h]), "kind": {"kind": "symmetry"}} for h in holds if h.startswith("Tangential")]
    bore = fid["bore"]

    def balance(dens, g):
        F = element_loads(nodes, tets, dens, g)
        r6 = resultant(nodes, F)
        return {"id": nxt(), "case": 0, "at": DM.face(bore), "kind": {"kind": "remote", "at": [0.0, 0.0, 0.0], "f": (-r6[:3]).tolist(), "m": (-r6[3:]).tolist()}}, r6

    models: dict[str, dict] = {}
    parts: dict[str, Any] = {}
    w2 = w_rad**2
    if not native:
        for axis, c in (("x", 0), ("y", 1)):
            dens = rho * (cen[:, c] + R) / (2 * R)
            g = [0.0, 0.0, 0.0]
            g[c] = 2 * R * w2
            mats = [base] + [DM.material(e + 2, f"Part {axis}, element {e + 1}", E, nu, float(d)) for e, d in enumerate(dens)]
            bal, r6 = balance(dens, g)
            loads = [{"id": nxt(), "case": 0, "at": {"on": "body"}, "kind": {"kind": "gravity", "gx": g[0], "gy": g[1], "gz": g[2]}}, bal]
            vd = {**vol_doc, "mats": list(range(2, len(tets) + 2))}
            models[axis] = DM.solid_model(f"{name}, centrifugal part {axis.upper()}", _notes(name, axis, w_rad, R), vd, mats, supports, loads)
            parts[axis] = r6
    cases = [{"id": nxt(), "name": "Centrifugal" + ("" if native else ", uniform part"), "psi0": 1.0, "psi2": 1.0},
             {"id": nxt(), "name": "Shrink fit, 1 MPa on the bore", "psi0": 1.0, "psi2": 1.0}]
    if gas:
        cases.append({"id": nxt(), "name": "Gas pressure", "psi0": 1.0, "psi2": 1.0})
    cid = [c["id"] for c in cases]
    loads = []
    if native:
        loads.append(DM.native_centrifugal_op(w_rad, load_id=nxt(), case=cid[0])["Add"]["item"]["Load"])
    else:
        g = [-R * w2, -R * w2, 0.0]
        bal, r6 = balance(np.full(len(tets), rho), g)
        bal["case"] = cid[0]
        loads += [{"id": nxt(), "case": cid[0], "at": {"on": "body"}, "kind": {"kind": "gravity", "gx": g[0], "gy": g[1], "gz": g[2]}}, bal]
        parts["c"] = r6
    loads.append({"id": nxt(), "case": cid[1], "at": DM.face(bore), "kind": {"kind": "pressure", "p": 1e6}})
    pressures = []
    for f in faces:
        fun = dict(gas).get(tag_by_name.get(f["name"], ""))
        if fun is None:
            continue
        p = float(np.mean(fun(facet_centres(w, f["facets"]))))
        pressures.append({"face": f["name"], "p_bar": p / 1e5})
        loads.append({"id": nxt(), "case": cid[2], "at": DM.face(fid[f["name"]]), "kind": {"kind": "pressure", "p": p}})
    models["c"] = DM.solid_model(f"{name}" + (", centrifugal part C, fit and gas" if not native else ""), _notes(name, "c", w_rad, R, native),
                                 vol_doc, [base], supports, loads, cases)
    # the centrifugal load Datum Mesh applies in all, against the consistent one
    if not native:
        applied = parts["x"] + parts["y"] + parts["c"]
    else:
        applied = None
    cons = consistent_centrifugal(nodes, tets, rho, w_rad)
    r_cons = resultant(nodes, cons)
    mass = rho * float(vol.sum())
    r_cg = np.einsum("t,tj->j", vol, cen) / vol.sum()
    r_cg[2] = 0.0                                       # the spin load is radial: its resultant is m ω² times the CG's offset from the axis
    return {"models": models, "wheel": w, "faces": faces, "fid": fid, "cases": cid, "R": R, "native": native, "pressures": pressures,
            "loads_check": {"mass_kg": mass, "m_w2_rcg_N": (mass * w2 * r_cg).tolist(), "consistent": r_cons.tolist(),
                            "applied": None if applied is None else applied.tolist(),
                            "parts": {k: v.tolist() for k, v in parts.items()}, "radial_sum_N": float(np.abs(np.hypot(cons[:, 0], cons[:, 1])).sum())}}


def _notes(name: str, part: str, w_rad: float, R: float, native: bool = False) -> str:
    rpm = w_rad * 30 / math.pi
    if native:
        return f"{name}: written by CentriForge. Centrifugal load at {rpm:.0f} rpm (case 1), shrink-fit pressure 1 MPa (case 2), gas pressure (case 3)."
    s = (f"{name}: written by CentriForge. The centrifugal load at {rpm:.0f} rpm is the sum of three solves of the same mesh: part X "
         f"(element densities ρ(x+R)/2R, gravity 2Rω² along x), part Y (the same along y) and part C case 1 (density ρ, gravity "
         f"−Rω² along x and y), R = {R * 1e3:.1f} mm; each part is balanced by a remote load on the bore. Add the three results for the "
         f"centrifugal stresses. Part C case 2 is a 1 MPa shrink-fit pressure on the bore, case 3 the gas pressure.")
    return s if part == "c" else s.split(" Part C case 2")[0]


# ----------------------------------------------------------------------------------------------- solving
def _script(b: dict, workdir: Path) -> tuple[list[dict], list[tuple[str, int | None]]]:
    workdir.mkdir(parents=True, exist_ok=True)
    steps, what = [], []
    for k in ("x", "y", "c"):
        if k not in b["models"]:
            continue
        p = workdir / f"part_{k}.dmesh"
        p.write_text(DM.dumps(b["models"][k]), encoding="utf-8")
        steps.append({"command": "open", "params": {"path": str(p)}})
        what.append(("open", None))
        for c in ([None] if k != "c" else b["cases"]):
            steps.append({"command": "solve", "params": {"full": True, **({"case": c} if c else {})}})
            what.append((k, c))
    return steps, what


def _field(r: dict) -> dict:
    v = r["volume"]
    return {"u": np.asarray(v["disp"], float), "s": np.asarray(v["v"], float)[4:10].T, "reactions": r.get("reactions", []),
            "applied": r.get("applied"), "imbalance": r.get("imbalance"), "warnings": r.get("warnings", []), "stats": r.get("stats", {}),
            "elements": r.get("elements"), "nodes": r.get("nodes")}


def run(b: dict, cli: str, workdir: Path, timeout: float = 900.0, progress=None) -> dict:
    """Solve the models with datum-mesh-cli; returns the unit fields: centrifugal at the model speed, fit per MPa, gas."""
    steps, what = _script(b, workdir)
    t0 = time.time()
    res = DM.run_script(cli, steps, workdir, timeout, progress)
    out: dict[str, Any] = {"seconds": time.time() - t0, "steps": len(steps)}
    raw = {wk: _field(r) for wk, r in zip(what, res) if wk[0] != "open"}
    c = b["cases"]
    keys = [k for k in (("x", None), ("y", None), ("c", c[0])) if k in raw]
    out["cent"] = {"u": sum(raw[k]["u"] for k in keys), "s": sum(raw[k]["s"] for k in keys)}
    out["fit1"] = raw[("c", c[1])]
    out["gas"] = raw[("c", c[2])] if len(c) > 2 else None
    out["parts"] = {f"{k[0]}{'' if k[1] is None else ':' + str(k[1])}": {"imbalance": v["imbalance"], "applied": v["applied"], "warnings": v["warnings"],
                                                                         "reactions": v["reactions"], "stats": v["stats"]} for k, v in raw.items()}
    out["reactions_cent"] = np.sum([[q["f"] for q in raw[k]["reactions"]] for k in keys], axis=0).tolist() if raw[keys[0]]["reactions"] else []
    return out


# ----------------------------------------------------------------------------------------------- results
def stress_measures(X: np.ndarray, S: np.ndarray) -> dict:
    """von Mises and cylindrical stresses (Pa) at points X from Cartesian components (sx, sy, sz, txy, tyz, tzx)."""
    sx, sy, sz, txy, tyz, tzx = S.T
    vm = np.sqrt(0.5 * ((sx - sy) ** 2 + (sy - sz) ** 2 + (sz - sx) ** 2) + 3 * (txy**2 + tyz**2 + tzx**2))
    th = np.arctan2(X[:, 1], X[:, 0])
    c, s = np.cos(th), np.sin(th)
    hoop = sx * s**2 + sy * c**2 - 2 * txy * c * s
    return {"vm": vm, "hoop": hoop}


def radial(X: np.ndarray, U: np.ndarray) -> np.ndarray:
    th = np.arctan2(X[:, 1], X[:, 0])
    return U[:, 0] * np.cos(th) + U[:, 1] * np.sin(th)


def _along(z: np.ndarray, f: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Circumferential means of f at each axial level z (the bore's or the rim's node rings)."""
    zs = np.unique(z.round(9))
    return zs, np.array([f[np.abs(z - q) < 1e-9].mean() for q in zs])


def _zmean(z: np.ndarray, f: np.ndarray) -> float:
    """Mean over the length: the ring means integrated along z (trapezoidal) over the length, so the answer does not
    depend on how the nodes are spaced along the bore (10-node tetrahedra have mid-side rings, bricks do not)."""
    zs, fm = _along(z, f)
    return float(np.trapezoid(fm, zs) / (zs[-1] - zs[0])) if len(zs) > 1 else float(fm.mean())


def metrics(X: np.ndarray, U: np.ndarray, S: np.ndarray, r_bore: float, r_tip: float, vm_nodes: np.ndarray | None = None,
            hoop_nodes: np.ndarray | None = None) -> dict:
    """The compared quantities: peak von Mises (and where), bore hoop stress and bore radial displacement (means along the
    bore), peak hoop, the largest ring-mean bore radial displacement (at the back face under spin, at the hub's front end under
    the fit pressure), the disc rim radial displacement (tip radius, back
    face) and the largest displacement."""
    rN = np.hypot(X[:, 0], X[:, 1])
    sm = stress_measures(X, S) if S is not None else {}
    vm = vm_nodes if vm_nodes is not None else sm["vm"]
    hoop = hoop_nodes if hoop_nodes is not None else sm["hoop"]
    tol = 1e-6 * r_tip
    bore = np.abs(rN - r_bore) < tol
    rim = (rN > r_tip - tol) & (np.abs(X[:, 2]) < tol)
    ur = radial(X, U)
    k = int(np.argmax(vm))
    zb = X[bore, 2]
    return {"vm_max_mpa": float(vm[k] / 1e6), "vm_at_mm": (X[k] * 1e3).round(1).tolist(), "vm_at_r_mm": float(rN[k] * 1e3),
            "hoop_bore_mpa": _zmean(zb, hoop[bore]) / 1e6, "hoop_max_mpa": float(hoop.max() / 1e6),
            "ur_bore_um": _zmean(zb, ur[bore]) * 1e6, "ur_bore_max_um": float(_along(zb, ur[bore])[1].max() * 1e6),
            "ur_tip_um": float(ur[rim].mean() * 1e6), "u_max_um": float(np.linalg.norm(U, axis=1).max() * 1e6)}


# what is compared, with the agreement asked for (stated before any result was seen): integral quantities (bore averages,
# displacements) within 5 %, peak stresses within 10 % (they sit at a node of a different element type and mesh: our
# 8-node bricks with Gauss-point stresses extrapolated to the nodes, Datum Mesh's 10-node tetrahedra averaged at nodes)
TOLERANCE = {"vm_max_mpa": 10.0, "hoop_bore_mpa": 5.0, "hoop_max_mpa": 10.0, "ur_bore_um": 5.0, "ur_bore_max_um": 5.0, "ur_tip_um": 5.0,
             "u_max_um": 10.0}
LABELS = {"vm_max_mpa": ("Max von Mises", "MPa"), "hoop_bore_mpa": ("Bore hoop stress (mean along the bore)", "MPa"), "hoop_max_mpa": ("Max hoop stress", "MPa"),
          "ur_bore_um": ("Bore radial displacement (mean along the bore)", "µm"), "ur_bore_max_um": ("Bore radial displacement (largest ring mean)", "µm"),
          "ur_tip_um": ("Disc rim radial displacement (tip, back face)", "µm"), "u_max_um": ("Largest displacement", "µm")}


def compare_rows(case: str, ours: dict, mesh: dict) -> list[dict]:
    rows = []
    for k, tol in TOLERANCE.items():
        a, b = ours[k], mesh[k]
        ref = max(abs(a), abs(b), 1e-9)
        d = (b - a) / ref * 100 if abs(a) > 1e-9 * ref else 0.0
        # a value near zero (e.g. a bore displacement that changes sign) is judged on the scale of the case's largest one
        scale = max(abs(ours["u_max_um"]), 1e-9) if k.endswith("_um") else max(abs(ours["vm_max_mpa"]), 1e-9)
        dd = abs(b - a) / scale * 100 if abs(a) < 0.1 * scale else abs(d)
        rows.append({"case": case, "quantity": LABELS[k][0], "key": k, "unit": LABELS[k][1], "centriforge": a, "datum_mesh": b, "diff_pct": d,
                     "tolerance_pct": tol, "agree": bool(dd <= tol)})
    return rows


def ours_metrics(res: dict) -> dict:
    """Our solver's answers for the compared cases, from the unit solutions of impeller3d.analyse."""
    sec, u = res["_sector"], res["_units"]
    X = sec.nodes
    rb, rt = res["mesh"]["r_bore_mm"] / 1e3, res["mesh"]["r_tip_mm"] / 1e3
    w = u["w"]
    cases = {"Centrifugal MCS": u["u_c1"] * w**2, "Standstill (fit only)": u["u_fit1"] * u["p_fit_0"] / 1e6,
             "MCS mechanical (centrifugal, fit, gas)": u["u_c1"] * w**2 + u["u_fit1"] * u["p_fit_mcs"] / 1e6 + u["u_p"]}
    out = {}
    for c, uu in cases.items():
        S = sec.stresses(uu)
        fl = I._fields(sec, uu, S)
        out[c] = metrics(X, uu.reshape(-1, 3), None, rb, rt, fl["von_mises_mpa"] * 1e6, fl["hoop_mpa"] * 1e6)
    return out


def mesh_metrics(res: dict, b: dict, sol: dict) -> tuple[dict, dict]:
    """Datum Mesh's answers for the same cases, with its own fit pressure (its bore compliance and growth, our shaft)."""
    u = res["_units"]
    X = b["wheel"]["nodes"]
    rb, rt = res["mesh"]["r_bore_mm"] / 1e3, res["mesh"]["r_tip_mm"] / 1e3
    w = u["w"]
    bore = np.abs(np.hypot(X[:, 0], X[:, 1]) - rb) < 1e-6 * rt
    # the bore growth and compliance as ours defines them: the radial movement averaged along the bore (ring means
    # integrated over z), on Datum Mesh's own node rings

    def ur_bore(U):
        return _zmean(X[bore, 2], radial(X[bore], U[bore]))
    g_i = ur_bore(sol["cent"]["u"]) / w**2
    c_i = ur_bore(sol["fit1"]["u"]) / 1e6
    delta, g_s, c_s = u["delta"], u["g_shaft"], u["c_shaft"]
    pf = lambda om: max(0.0, (delta - (g_i - g_s) * om**2) / (c_i + c_s))  # noqa: E731
    w_lift = math.sqrt(delta / max(g_i - g_s, 1e-30))
    gas_u = sol["gas"]["u"] if sol["gas"] else 0.0
    gas_s = sol["gas"]["s"] if sol["gas"] else 0.0
    cases = {"Centrifugal MCS": (sol["cent"]["u"], sol["cent"]["s"]),
             "Standstill (fit only)": (sol["fit1"]["u"] * pf(0) / 1e6, sol["fit1"]["s"] * pf(0) / 1e6),
             "MCS mechanical (centrifugal, fit, gas)": (sol["cent"]["u"] + sol["fit1"]["u"] * pf(w) / 1e6 + gas_u,
                                                        sol["cent"]["s"] + sol["fit1"]["s"] * pf(w) / 1e6 + gas_s)}
    out = {c: metrics(X, U, S, rb, rt) for c, (U, S) in cases.items()}
    fit = {"g_imp": g_i, "c_imp": c_i, "p_fit_0_mpa": pf(0) / 1e6, "p_fit_mcs_mpa": pf(w) / 1e6, "lift_off_rpm": w_lift * 30 / math.pi,
           "lift_off_ratio": w_lift / w}
    # bore radial growth along the bore at MCS (free impeller) and the contact length, as ours
    Uc = sol["cent"]["u"]
    z = X[bore, 2]
    ur = radial(X[bore], Uc[bore])
    zs = np.unique(z.round(9))
    urz = np.array([ur[np.abs(z - q) < 1e-9].mean() for q in zs])
    fit["bore_z_mm"] = (zs * 1e3).round(3).tolist()
    fit["bore_ur_mm"] = (urz * 1e3).round(6).tolist()
    fit["max_bore_ur_mm"] = float(urz.max() * 1e3)
    fit["contact_length_pct"] = I.contact_length(zs, urz - u["ur_sh"], u["d_ref"])
    return out, fit


def ours_fit(res: dict) -> dict:
    s = res["summary"]
    return {"g_imp": res["_units"]["g_imp"], "c_imp": res["_units"]["c_imp"], "p_fit_0_mpa": s["fit_pressure_standstill_mpa"],
            "p_fit_mcs_mpa": s["fit_pressure_mcs_mpa"], "lift_off_rpm": s["lift_off_rpm"], "lift_off_ratio": s["lift_off_ratio"],
            "max_bore_ur_mm": s["max_bore_ur_mm"], "contact_length_pct": s["contact_length_pct"]}


def choose_density(imp: dict, bore_d, blade_t, thick) -> tuple[float, dict]:
    """The finest sector density whose full wheel in 10-node tetrahedra stays within Datum Mesh's node limit."""
    for d in (1.0, 0.9, 0.8, 0.7, 0.6, 0.5):
        m = I.build_mesh(imp, bore_d, 2, blade_t, thick, density=d, back_layer=BACK_LAYER)
        n_est = _node_count(m)
        if n_est <= NODE_LIMIT:
            return d, m
    return d, m


def _node_count(m: dict) -> int:
    """Nodes of the full-wheel tet10 mesh (corners + distinct edges), counted without building it."""
    n = len(m["nodes"]) - len(m["pairs"])
    els = np.asarray(m["elements"])
    e = set()
    for t in KUHN:
        for a, b_ in TET_EDGES:
            ga, gb = els[:, t[a]], els[:, t[b_]]
            e.update(zip(np.minimum(ga, gb).tolist(), np.maximum(ga, gb).tolist()))
    cyc = set(np.asarray(m["pairs"])[:, 1].tolist())
    own = sum(1 for a, b_ in e if not (a in cyc and b_ in cyc))     # edges on the slave cut face belong to the next sector
    return (n + own) * int(m["Z"])


def impeller(res: dict, cli: str | None, workdir: Path, timeout: float = 900.0, progress=None, native: bool = False, axial: str = "bore") -> dict:
    """Build the Datum Mesh models of a solved impeller (impeller3d.analyse result), solve them when `cli` is given and
    compare with ours. Without `cli` only the models and the load checks are returned (for 'Open in Datum Mesh')."""
    u = res["_units"]
    dens, m = choose_density(u["imp"], u["bore_d"], u["blade_t"], u["thick"])
    tags = I.classify(m, I.surface_faces(m))
    tag_of = {(e, nm): t for t, lst in tags.items() for e, nm in lst}
    mat = {"E": u["E"], "nu": u["nu"], "rho": u["rho"], "fy": u["Sy"], "alpha": u["a_th"], "name": res["material"]["name"]}
    name = f"Impeller {res['impeller']}"
    b = build(m, tag_of, mat, u["w"], list(u["gas"]), name, native, axial)
    out: dict[str, Any] = {"model": {"density": dens, "sector_hexahedra": len(m["elements"]), "elements": len(b["wheel"]["tets"]),
                                     "nodes": len(b["wheel"]["nodes"]), "dof": 3 * len(b["wheel"]["nodes"]), "element": "10-node tetrahedron",
                                     "faces": len(b["faces"]), "native_centrifugal": native, "superposition": not native,
                                     "R_mm": b["R"] * 1e3, "gas_rings": len(b["pressures"])},
                           "loads_check": b["loads_check"], "_build": b}
    if not cli:
        return out
    sol = run(b, cli, workdir, timeout, progress)
    mm, mfit = mesh_metrics(res, b, sol)
    om = ours_metrics(res)
    rows = [r for c in om for r in compare_rows(c, om[c], mm[c])]
    of = ours_fit(res)
    for k, lab, unit, tol in (("p_fit_0_mpa", "Fit pressure at standstill", "MPa", 5.0), ("lift_off_ratio", "Lift-off speed / MCS", "-", 5.0),
                              ("contact_length_pct", "Bore contact length at MCS", "%", 10.0)):
        a, bb = of[k], mfit[k]
        d = (bb - a) / max(abs(a), 1e-9) * 100
        rows.append({"case": "Shrink fit", "quantity": lab, "key": k, "unit": unit, "centriforge": a, "datum_mesh": bb, "diff_pct": d,
                     "tolerance_pct": tol, "agree": bool(abs(d) <= tol)})
    out.update({"cases": {"centriforge": om, "datum_mesh": mm}, "fit": {"centriforge": of, "datum_mesh": mfit}, "rows": rows,
                "agree": all(r["agree"] for r in rows), "seconds": sol["seconds"], "parts": sol["parts"],
                "reactions_centrifugal_N": sol["reactions_cent"], "_sol": sol})
    return out


# ----------------------------------------------------------------------------------------------- hand check: plain rotating disc
def disc_exact(E, nu, rho, ri, ro, w, r) -> dict:
    """Thin annular disc of uniform thickness spinning freely (plane stress; Timoshenko & Goodier §32):
    σ_r = (3+ν)/8 ρω² (a² + b² − a²b²/r² − r²), σ_θ = (3+ν)/8 ρω² (a² + b² + a²b²/r² − (1+3ν)/(3+ν) r²), u = r(σ_θ − ν σ_r)/E."""
    k = (3 + nu) / 8 * rho * w**2
    sr = k * (ri**2 + ro**2 - ri**2 * ro**2 / r**2 - r**2)
    st = k * (ri**2 + ro**2 + ri**2 * ro**2 / r**2 - (1 + 3 * nu) / (3 + nu) * r**2)
    return {"sr": sr, "st": st, "ur": r * (st - nu * sr) / E}


def disc_check(E: float, nu: float, rho: float, ri: float, ro: float, w: float, cli: str | None, workdir: Path, t: float | None = None,
               timeout: float = 600.0) -> dict:
    """A plain rotating disc (uniform thickness, free) in both solvers against the closed form: bore hoop stress, bore and
    rim radial growth. Ours: its cyclic sector of 8-node bricks; Datum Mesh: the same disc, full 360°, 10-node tetrahedra."""
    t = t or 0.04 * ro
    m = I.disk_mesh(ri, ro, t, Z=24, nr=12, nt=3, nz=2)
    ex_b, ex_o = disc_exact(E, nu, rho, ri, ro, w, ri), disc_exact(E, nu, rho, ri, ro, w, ro)
    sec = I.Sector(m, E, nu, rho, 0.0)
    uu = sec.solve(sec.f_centrifugal(w))
    X = sec.nodes
    hoop = I._gauss_to_nodes(m, I.cylindrical(sec.stresses(uu), sec.Xg)[1])
    ours = {"hoop_bore_mpa": float(hoop[np.abs(np.hypot(X[:, 0], X[:, 1]) - ri) < 1e-9].mean() / 1e6),
            "ur_bore_um": float(radial(X, uu.reshape(-1, 3))[np.abs(np.hypot(X[:, 0], X[:, 1]) - ri) < 1e-9].mean() * 1e6),
            "ur_rim_um": float(radial(X, uu.reshape(-1, 3))[np.abs(np.hypot(X[:, 0], X[:, 1]) - ro) < 1e-9].mean() * 1e6)}
    exact = {"hoop_bore_mpa": ex_b["st"] / 1e6, "ur_bore_um": ex_b["ur"] * 1e6, "ur_rim_um": ex_o["ur"] * 1e6}
    out: dict[str, Any] = {"geometry": {"ri_mm": ri * 1e3, "ro_mm": ro * 1e3, "t_mm": t * 1e3, "rpm": w * 30 / math.pi}, "exact": exact, "centriforge": ours}
    if cli:
        nr, nz = 12, 2
        tag_of = {}
        for e, (i, j, k) in enumerate(m["ijk"]):
            if i == 0:
                tag_of[(e, "xmin")] = "bore"
            if i == nr - 1:
                tag_of[(e, "xmax")] = "tip"
            if k == 0:
                tag_of[(e, "zmin")] = "back"
            if k == nz - 1:
                tag_of[(e, "zmax")] = "front"
        b = build(m, tag_of, {"E": E, "nu": nu, "rho": rho}, w, None, "Rotating disc check", axial="back")
        sol = run(b, cli, workdir, timeout)
        Xm = b["wheel"]["nodes"]
        rN = np.hypot(Xm[:, 0], Xm[:, 1])
        sm = stress_measures(Xm, sol["cent"]["s"])
        ur = radial(Xm, sol["cent"]["u"])
        bo, ri_ = np.abs(rN - ri) < 1e-9, np.abs(rN - ro) < 1e-9
        out["datum_mesh"] = {"hoop_bore_mpa": float(sm["hoop"][bo].mean() / 1e6), "ur_bore_um": float(ur[bo].mean() * 1e6), "ur_rim_um": float(ur[ri_].mean() * 1e6),
                             "elements": len(b["wheel"]["tets"]), "nodes": len(Xm), "seconds": sol["seconds"], "loads_check": b["loads_check"]}
    out["error_pct"] = {s: {k: (v[k] - exact[k]) / exact[k] * 100 for k in exact} for s, v in out.items() if s in ("centriforge", "datum_mesh")}
    return out


# ----------------------------------------------------------------------------------------------- acceptance with either solver
MESH_NOTE = "Datum Mesh: centrifugal, fit and gas pressure (no thermal stress in its model)"


def acceptance(res: dict, mo: dict | None) -> list[dict]:
    """Our acceptance criteria with Datum Mesh's value beside ours where its model gives one (peak stress at MCS and the
    scaled overspeed, from the mechanical MCS case; the bore contact length and the fit lift-off, from its own bore growth
    and compliance); the other criteria (elastic-plastic overspeed, permanent growth, SAFE, fatigue) are ours only."""
    out = []
    mm = (mo or {}).get("cases", {}).get("datum_mesh", {}).get("MCS mechanical (centrifugal, fit, gas)")
    fit = (mo or {}).get("fit", {}).get("datum_mesh")
    os2 = res["summary"]["overspeed_ratio_sq"]
    for k, a in enumerate(res["acceptance"]):
        v, note = None, ""
        if mm and k == 0:
            v, note = mm["vm_max_mpa"], MESH_NOTE
        elif mm and k == 1:
            v, note = mm["vm_max_mpa"] * os2, MESH_NOTE
        elif fit and k == 3:
            v = fit["contact_length_pct"]
        elif fit and k == 4:
            v = fit["lift_off_ratio"]
        ok = None
        if v is not None:
            ok = v < a["limit"] if k in (0, 1) else v >= a["limit"]
        out.append({**a, "centriforge": a["value"], "datum_mesh": v, "status_centriforge": a["status"],
                    "status_datum_mesh": None if ok is None else ("pass" if ok else "fail"), "note": note})
    return out


def with_solver(rows: list[dict], solver: str) -> list[dict]:
    """The acceptance rows judged by the chosen solver: ours, Datum Mesh's where it has a value (ours elsewhere), or both
    (a row passes only when every solver that gives it a value passes it)."""
    out = []
    for r in rows:
        sm = r.get("status_datum_mesh")
        if solver == "datum_mesh" and sm:
            st, by = sm, "Datum Mesh"
        elif solver == "both" and sm:
            st, by = ("pass" if sm == "pass" and r["status_centriforge"] == "pass" else "fail"), "both"
        else:
            st, by = r["status_centriforge"], "CentriForge"
        out.append({**r, "status": st, "judged_by": by})
    return out


ASSUMPTIONS = [
    "Full 360° wheel in 10-node tetrahedra from our hexahedral sector (each brick cut into six tetrahedra; mid-side nodes on the brick's map); "
    "a thin 1 mm first layer at the back face carries the axial restraint of the bore edge",
    "No cyclic symmetry in Datum Mesh: the whole wheel is solved (it also checks our cyclic reduction)",
    "Centrifugal load by superposition of three gravity solves with element densities (element-wise constant ρω²r̄, exact resultant), "
    "each balanced by a remote load on the bore; a native centrifugal load is used when the installed Datum Mesh has one",
    "Restraints: bore edge held axially; the rigid turn and in-plane shifts taken out by tangential holds on three small meridional patches at the bore",
    "Shrink fit: uniform bore pressure from the same interference, with Datum Mesh's own bore compliance and growth (shaft as ours)",
    "Gas pressure: our distributions as a uniform pressure per radial ring of each surface",
    "Not in the Datum Mesh model: temperature (no thermal load on its meshed solids yet), plasticity, modes and fatigue (ours only)",
]


def page_result(res: dict, out: dict, disc: dict | None, info: dict) -> dict:
    """What the Impeller FEA page and AI Link read: the comparison, the acceptance with both solvers, the hand check."""
    rows = out.get("rows", [])
    return {"available": True, "solver": {k: info.get(k) for k in ("path", "version", "native_centrifugal", "found_in")},
            "model": out["model"], "loads_check": out["loads_check"], "rows": rows, "agree": out.get("agree"),
            "n_agree": sum(r["agree"] for r in rows), "n_rows": len(rows), "seconds": out.get("seconds"),
            "cases": out.get("cases"), "fit": out.get("fit"), "reactions_centrifugal_N": out.get("reactions_centrifugal_N"),
            "parts": {k: {"imbalance": v["imbalance"], "warnings": v["warnings"], "equations": v["stats"].get("equations"),
                          "residual": v["stats"].get("residual"), "solve_ms": v["stats"].get("ms")} for k, v in (out.get("parts") or {}).items()},
            "disc": disc, "acceptance": acceptance(res, out), "assumptions": ASSUMPTIONS,
            "tolerance": {LABELS[k][0]: v for k, v in TOLERANCE.items()}}
