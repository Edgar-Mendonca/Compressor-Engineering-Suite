"""Machine geometry: one parametric description of the compressor (rotor, impellers, stator, casing, nozzles), built from the
design results. The drawings (DXF / DWG), the 3D model and the FEA meshes all read this description.

Coordinates: z along the shaft from the coupling end (mm), r radial (mm). The cross-section outline is a list of layered
polylines in (z, r) for the upper half; the lower half is its mirror.

Methods (preliminary design practice; Lüdtke 2004, Aungier 2000):
- vaneless diffuser to D3 = k D2, width b3 = 0.95 b2; 180° crossover bend of radius b3; return channel to the next eye;
- discharge volute / collector of square section sized for a mean velocity; inlet plenum sized for the suction velocity;
- casing shell thickness for the design pressure (ASME VIII Div. 1 UG-27, circumferential stress) plus corrosion allowance,
  flat end covers (UG-34, C = 0.30); allowable stress min(UTS / 3.5, Sy / 1.5) at the design temperature;
- nozzles: smallest NPS with the velocity at or below the target; flange class from ASME B16.5 (group 1.1) at the design temperature.
"""

from __future__ import annotations

import math

from compsuite.core.trace import record
from compsuite.materials.database import at_temperature

NPS = [2, 3, 4, 6, 8, 10, 12, 14, 16, 18, 20, 24, 28, 30, 36, 42, 48]   # inch
B16_5 = [(150, 19.6), (300, 51.1), (600, 102.1), (900, 153.2), (1500, 255.3), (2500, 425.5)]   # class, barg at 38 °C (group 1.1)
H2_RADIAL_SPLIT_BAR = 13.8   # API 617: radially split casing when the hydrogen partial pressure exceeds 1380 kPa (200 psi)


def _up(x: float, step: float) -> float:
    return math.ceil(x / step - 1e-9) * step


def nozzle_bore_mm(nps: float) -> float:
    """Approximate bore of a nozzle neck (Sch 80 up to 12", then OD minus two 25 mm walls)."""
    od = {2: 60.3, 3: 88.9, 4: 114.3, 6: 168.3, 8: 219.1, 10: 273.0, 12: 323.8}.get(nps, nps * 25.4)
    wall = {2: 5.5, 3: 7.6, 4: 8.6, 6: 11.0, 8: 12.7, 10: 15.1, 12: 17.5}.get(nps, 25.0)
    return od - 2 * wall


def flange_class(p_bara: float, t_c: float) -> int:
    """Lowest ASME B16.5 class whose rating at the design temperature covers the design pressure (group 1.1, linear derating
    to 86 % at 200 °C and 70 % at 400 °C)."""
    f = 1.0 if t_c <= 38 else (1 - 0.14 * min((t_c - 38) / 162, 1.0)) if t_c <= 200 else max(0.70, 0.86 - 0.16 * (t_c - 200) / 200)
    pg = p_bara - 1.01325
    return next((c for c, r in B16_5 if r * f >= pg), 2500)


def _ellipse(z0: float, z1: float, r0: float, r1: float, n: int = 10) -> list[list[float]]:
    """Quarter ellipse from (z0, r0) leaving axially to (z1, r1) arriving radially (the meridional bend of an impeller)."""
    a, b = z1 - z0, r1 - r0
    return [[z0 + a * math.sin(t), r1 - b * math.cos(t)] for t in (k * math.pi / 2 / n for k in range(n + 1))]


def _mirror(pts: list, zc: float, d: int) -> list:
    return pts if d > 0 else [[2 * zc - z, r] for z, r in pts]


def machine_geometry(project, res: dict) -> dict:
    """Geometry of the selected machine type (between-bearing, overhung or integrally geared)."""
    from compsuite.geometry import parts
    base = _between_bearing(project, res)
    mt = project.geometry.machine_type
    if mt == "between_bearing":
        return parts.attach(project, res, {**base, "machine_type": mt})
    from compsuite.geometry import geared
    out = geared.overhung(project, res, base) if mt == "overhung" else geared.integrally_geared(project, res, base)
    out["checks"] = list(out["checks"])
    out["checks"].insert(0, {"item": "Analysis", "status": "attention", "text": out["analysis_note"]})
    return parts.attach(project, res, out)


def _between_bearing(project, res: dict) -> dict:
    g = project.geometry
    sz, cas = res["sizing"], res["casings"][0]
    rotor, imps = cas["rotor"], cas["impellers"]["impellers"]
    stages = [sz["stages"][i] for i in cas["stages"]]
    rec = record("geometry", "Machine geometry: stator, casing and nozzles from the design", [g, [s["index"] for s in stages]],
                 assumptions=[f"Vaneless diffusers to D3 = {g.diffuser_ratio:g} D2, crossover bend radius = diffuser width, return channel to the next eye",
                              "Discharge collectors of square section; inlet plenums sized for the suction nozzle velocity",
                              "Casing shell: ASME VIII Div. 1 UG-27; flat covers UG-34 (C = 0.30); allowable min(UTS/3.5, Sy/1.5)",
                              "Nozzle flange class from ASME B16.5 group 1.1 with approximate temperature derating"],
                 references=["Lüdtke, Process Centrifugal Compressors (2004)", "ASME BPVC VIII-1 UG-27 / UG-34", "ASME B16.5", "API 617 8th ed."])
    book = project.case_book
    bundle = book.bundles[res["bundle"]["index"]] if res.get("bundle") else None
    con = bundle.construction if bundle else None
    # --- design conditions -------------------------------------------------------------------------------------------
    p_max = max([c.discharge_pressure_bara for c in project.cases] + [s["P_out_bara"] for s in stages])
    if bundle:
        from compsuite.casebook.convert import to_bara
        p_max = max([p_max] + [to_bara(s.discharge_pressure, s.discharge_pressure_unit, book.barometer_bara) or 0
                               for c in bundle.cases if c.use for s in c.sections])
    settle = con.settle_out_pressure_bara if con else None
    vendor = bool(bundle and bundle.mode == "vendor")
    p_est = _up(1.1 * max(p_max, settle or 0), 0.5)
    t_est = _up(max(s["T_out_c"] for s in stages) + 15, 5)
    p_from = t_from = "estimate"
    if g.design_pressure_bara:
        p_des, p_from = g.design_pressure_bara, "entered"
    elif vendor and con.mawp_barg:
        p_des, p_from = con.mawp_barg + book.barometer_bara, "vendor MAWP"
    else:
        p_des = p_est
    if g.design_temperature_c is not None:
        t_des, t_from = g.design_temperature_c, "entered"
    elif vendor and con.max_design_temperature_c is not None:
        t_des, t_from = con.max_design_temperature_c, "vendor maximum design temperature"
    else:
        t_des = t_est
    if p_from == "vendor MAWP":
        rec.sym(**{"p_{MAWP}": ("Casing MAWP from the vendor datasheet", "barg"), "p_b": ("Site barometer", "bara")})
        rec.step("Casing design pressure", r"p_{des} = p_{MAWP} + p_b", {"p_{MAWP}": (con.mawp_barg, "barg"), "p_b": (book.barometer_bara, "bara")},
                 p_des, "bara", "p_{des}", note=f"From the vendor datasheet (CentriForge estimate 1.1 x the highest pressure: {p_est:.1f} bara)")
        if p_des < p_est / 1.1 - 1e-6:
            rec.warn(f"Vendor MAWP {p_des:.1f} bara is below the highest case / settle-out pressure {p_est / 1.1:.1f} bara")
    if t_from.startswith("vendor"):
        rec.assumptions.append(f"Casing design temperature {t_des:g} °C from the vendor datasheet (estimate: highest discharge + 15 °C = {t_est:g} °C)")
    mat = at_temperature(project.casing_material, t_des)
    S = min(mat["uts_mpa"] / 3.5, mat["yield_mpa"] / 1.5)
    P = max(p_des - 1.01325, 0.1) / 10            # MPa gauge
    # --- per stage ---------------------------------------------------------------------------------------------------
    z_imp = [z * 1e3 for z in rotor["impeller_z_m"]]
    d_shaft = rotor["shaft_diameter_impellers_m"] * 1e3
    out_st, shapes = [], []
    r_env = 0.0
    secs = sorted({s["section"] for s in stages})
    for k, (st, imp, zc) in enumerate(zip(stages, imps, z_imp)):
        d = st.get("direction", 1)
        r2, r1, rh, rb = imp["D2_mm"] / 2, imp["D1_eye_mm"] / 2, imp["hub_mm"] / 2, imp["bore_mm"] / 2
        b2 = float(imp["b2_mm"])
        tb, ts = max(0.02 * 2 * r2, 6.0), max(0.015 * 2 * r2, 5.0)
        L = max(float(imp["axial_length_mm"]), tb + b2 + ts + 0.35 * (r2 - r1))
        z_e, z_b = zc - L / 2, zc + L / 2            # eye and back face, flow toward +z (mirrored for d = -1)
        z_exit = z_b - tb - b2 / 2                   # mid-width of the impeller exit
        hub = [[z_e, rb], [z_e, rh]] + _ellipse(z_e, z_b - tb, rh, r2)[1:] + [[z_b, r2], [z_b, rb]]
        sh_in = _ellipse(z_e, z_b - tb - b2, r1, r2)
        sh_out = _ellipse(z_e - ts * 0.3, z_b - tb - b2 - ts, r1 + ts, r2)
        shroud = sh_in + [[z_b - tb - b2 - ts, r2]] + sh_out[::-1]
        r3 = g.diffuser_ratio * r2
        b3 = 0.95 * b2
        last = k == len(stages) - 1 or stages[k + 1]["section"] != st["section"]
        w = max(0.025 * 2 * r2, 10.0)                # diaphragm wall
        if last:
            q_out = st["Q_in_m3_s"] * st["rho_in"] / st["rho_out"]
            side = math.sqrt(q_out / g.volute_velocity_m_s) * 1e3
            r_out = r3 + side + w
            kind = "discharge collector"
            col = [[z_exit - side / 2, r3], [z_exit - side / 2, r3 + side], [z_exit + side / 2, r3 + side], [z_exit + side / 2, r3]]
            passage = [[[z_exit - b3 / 2, r2], [z_exit - b3 / 2, r3]], [[z_exit + b3 / 2, r2], [z_exit + b3 / 2, r3]], col]
            r_rc = None
        else:
            rbend = b3
            r_out = r3 + 2 * rbend + w
            r_rc = imps[k + 1]["D1_eye_mm"] / 2 if k + 1 < len(imps) else r1
            z_next = z_imp[k + 1] - (imps[k + 1]["axial_length_mm"] / 2) * stages[k + 1].get("direction", 1)
            z_rc = max(0.5 * (z_b + (z_next if d > 0 else 2 * zc - z_next)), z_b + rbend)
            arc = [[z_exit + (z_rc - z_exit) * (1 - math.cos(t)) / 2, r3 + rbend * math.sin(t)] for t in (j * math.pi / 8 for j in range(9))]
            kind = "return channel"
            passage = [[[z_exit, r2], [z_exit, r3]] + arc + [[z_rc, r_rc + rbend], [z_rc, r_rc]]]
        r_env = max(r_env, r_out)
        out_st.append({"stage": st["index"] + 1, "section": st["section"] + 1, "direction": d, "z_center_mm": zc, "D2_mm": 2 * r2,
                       "b2_mm": b2, "D3_mm": 2 * r3, "b3_mm": b3, "eye_mm": 2 * r1, "hub_mm": 2 * rh, "axial_length_mm": L, "exit": kind,
                       "return_inner_mm": 2 * r_rc if r_rc else None, "stator_outer_mm": 2 * r_out, "diaphragm_wall_mm": w})
        shapes += [{"layer": "IMPELLER", "closed": True, "label": f"Impeller {st['index'] + 1}", "pts": _mirror(hub, zc, d)},
                   {"layer": "IMPELLER", "closed": True, "label": "", "pts": _mirror(shroud, zc, d)}]
        shapes += [{"layer": "PASSAGE", "closed": False, "label": kind if j == 0 else "", "pts": _mirror(pp, zc, d)} for j, pp in enumerate(passage)]
    # --- casing ------------------------------------------------------------------------------------------------------
    gap = 10.0
    id_req = _up(2 * r_env + 2 * gap, 10)
    ID = g.casing_id_mm or id_req
    R = ID / 2
    t_shell = _up(P * R / (S * g.weld_efficiency - 0.6 * P) + g.corrosion_allowance_mm, 5)
    t_shell = max(t_shell, 15.0)
    t_head = _up(ID * math.sqrt(0.30 * P / (S * g.weld_efficiency)) + g.corrosion_allowance_mm, 5)
    OD = ID + 2 * t_shell
    secs_rot = rotor["sections"]
    seal_de = next((s for s in secs_rot if s["label"] == "Seal sleeve DE"), secs_rot[0])
    seal_nde = next((s for s in secs_rot if s["label"] == "Seal sleeve NDE"), secs_rot[-1])
    z0_in, z1_in = seal_de["z0_m"] * 1e3, seal_nde["z1_m"] * 1e3
    if g.casing_length_mm:
        mid = 0.5 * (z0_in + z1_in)
        z0_in, z1_in = mid - g.casing_length_mm / 2 + t_head, mid + g.casing_length_mm / 2 - t_head
    z0, z1 = z0_in - t_head, z1_in + t_head
    # the highest hydrogen fraction of any case's gas (each case may carry its own) at the casing design pressure
    y_h2 = max(g.components.get("H2", 0.0) / max(sum(g.components.values()), 1e-9) for g in [project.gas] + [c.gas for c in project.cases if c.gas])
    pH2 = y_h2 * p_des
    ctype = g.casing_type
    if ctype == "auto":
        split = (con.casing_split or "").lower() if con else ""
        radial = "radial" in split or "vertical" in split
        horizontal = vendor and ("horizontal" in split or "axial" in split)
        ctype = "barrel" if (radial or p_des > 70 or pH2 > H2_RADIAL_SPLIT_BAR) and not horizontal else "horizontal_split"
        if split and (radial or horizontal):
            rec.assumptions.append(f"Casing {('radially split (barrel)' if ctype == 'barrel' else 'horizontally split')} as the vendor datasheet states "
                                   f"('{con.casing_split}')")
        if horizontal and (p_des > 70 or pH2 > H2_RADIAL_SPLIT_BAR):
            rec.warn(f"The vendor states a horizontally split casing at {p_des:.0f} bara design pressure"
                     + (f" and {pH2:.1f} bar hydrogen partial pressure (API 617 asks for a radial split above {H2_RADIAL_SPLIT_BAR} bar)" if pH2 > H2_RADIAL_SPLIT_BAR else "")
                     + ": check")
    sigma = P * (R + 0.6 * (t_shell - g.corrosion_allowance_mm)) / (g.weld_efficiency * (t_shell - g.corrosion_allowance_mm))
    rs = d_shaft / 2 + 15
    shapes.append({"layer": "CASING", "closed": True, "label": "Casing",
                   "pts": [[z0, rs], [z0, OD / 2], [z1, OD / 2], [z1, rs], [z1_in, rs], [z1_in, R], [z0_in, R], [z0_in, rs]]})
    # --- nozzles -----------------------------------------------------------------------------------------------------
    cls = flange_class(p_des, t_des)
    nozzles = []
    for si in secs:
        ss = [s for s in stages if s["section"] == si]
        ks = [stages.index(s) for s in ss]
        for svc, s_, v_t in (("Suction", ss[0], g.suction_nozzle_velocity_m_s), ("Discharge", ss[-1], g.discharge_nozzle_velocity_m_s)):
            q = s_["Q_in_m3_s"] if svc == "Suction" else s_["Q_in_m3_s"] * s_["rho_in"] / s_["rho_out"]
            d_req = math.sqrt(4 * q / (math.pi * v_t)) * 1e3
            nps = next((n for n in NPS if nozzle_bore_mm(n) >= d_req), NPS[-1])
            bore = nozzle_bore_mm(nps)
            v = q / (math.pi / 4 * (bore / 1e3) ** 2)
            k0 = ks[0] if svc == "Suction" else ks[-1]
            dd = stages[k0].get("direction", 1)
            off = out_st[k0]["axial_length_mm"] * 0.5
            zn = out_st[k0]["z_center_mm"] - dd * (off + 0.6 * bore) if svc == "Suction" else out_st[k0]["z_center_mm"] + dd * 0.15 * bore
            zn = min(max(zn, z0_in + bore / 2 + 15), z1_in - bore / 2 - 15)
            ordinal = {1: "1st", 2: "2nd", 3: "3rd"}.get(si + 1, f"{si + 1}th")
            vend = None
            if con:
                vend = next((n for n in con.nozzles if svc.lower() in n.service.lower() and (len(secs) == 1 or ordinal in n.service.lower())), None)
            nozzles.append({"service": f"{svc} – section {si + 1}", "z_mm": zn, "nps_in": nps, "bore_mm": bore, "flow_m3_h": q * 3600,
                            "velocity_m_s": v, "target_m_s": v_t, "class": cls, "orientation": (vend.orientation if vend and vend.orientation else "Top"),
                            "vendor": vend.model_dump() if vend else None})
            h = 1.4 * bore
            shapes.append({"layer": "NOZZLE", "closed": True, "label": f"{svc} {si + 1}: {nps}\" cl. {cls}",
                           "pts": [[zn - bore / 2 - 12, OD / 2], [zn - bore / 2 - 12, OD / 2 + h], [zn + bore / 2 + 12, OD / 2 + h], [zn + bore / 2 + 12, OD / 2]]})
    # --- shaft, bearings, seals, centre line --------------------------------------------------------------------------
    for s in secs_rot:
        layer = "SEAL" if "Seal" in s["label"] else "SHAFT"
        shapes.append({"layer": layer, "closed": True, "label": s["label"] if layer == "SEAL" else "",
                       "pts": [[s["z0_m"] * 1e3, 0], [s["z0_m"] * 1e3, s["od_m"] * 500], [s["z1_m"] * 1e3, s["od_m"] * 500], [s["z1_m"] * 1e3, 0]]})
    dj, Lj = rotor["journal_diameter_m"] * 1e3, rotor["journal_length_m"] * 1e3
    for i, zb in enumerate(rotor["bearing_z_m"]):
        zb *= 1e3
        shapes.append({"layer": "BEARING", "closed": True, "label": ("DE" if i == 0 else "NDE") + " journal bearing",
                       "pts": [[zb - Lj / 2, dj / 2], [zb - Lj / 2, dj / 2 + 0.35 * dj], [zb + Lj / 2, dj / 2 + 0.35 * dj], [zb + Lj / 2, dj / 2]]})
    z_end = max(s["z1_m"] for s in secs_rot) * 1e3
    shapes.insert(0, {"layer": "CENTRE", "closed": False, "label": "", "pts": [[-50, 0], [z_end + 50, 0]]})
    # --- masses and overall dimensions --------------------------------------------------------------------------------
    rho = mat["density_kg_m3"]
    m_casing = rho * (math.pi / 4 * ((OD / 1e3) ** 2 - (ID / 1e3) ** 2) * (z1_in - z0_in) / 1e3 + 2 * math.pi / 4 * (OD / 1e3) ** 2 * t_head / 1e3) * 1.08
    m_stator = sum(7850 * math.pi / 4 * ((s["stator_outer_mm"] / 1e3) ** 2 - ((d_shaft + 40) / 1e3) ** 2) * 1.6 * s["axial_length_mm"] / 1e3 * 0.35
                   for s in out_st)
    m_shaft = sum(7850 * math.pi / 4 * (s["od_m"] ** 2 - s["id_m"] ** 2) * (s["z1_m"] - s["z0_m"]) for s in secs_rot)
    m_rotor = m_shaft + sum(m["mass_kg"] for m in rotor["masses"])
    m_total = m_casing + m_stator + m_rotor + 0.10 * m_casing
    height = OD + 1.4 * max(n["bore_mm"] for n in nozzles)
    dims = {"length_mm": z_end + 400, "casing_length_mm": z1 - z0, "width_mm": OD + 300, "height_above_centre_mm": OD / 2 + 1.4 * max(n["bore_mm"] for n in nozzles),
            "overall_height_mm": height, "bearing_span_mm": rotor["bearing_span_m"] * 1e3}
    masses = {"rotor_kg": m_rotor, "stator_kg": m_stator, "casing_kg": m_casing, "bundle_kg": m_rotor + m_stator, "total_kg": m_total,
              "casing_cog_z_mm": 0.5 * (z0 + z1)}
    # --- checks --------------------------------------------------------------------------------------------------------
    checks = [{"item": "Casing shell stress", "status": "pass" if sigma <= S * 1.0001 else "fail",
               "text": f"Hoop stress {sigma:.0f} MPa at {p_des:g} bara with the corroded wall; allowable {S:.0f} MPa ({project.casing_material} at {t_des:g} °C)"}]
    if g.casing_id_mm and g.casing_id_mm < id_req:
        checks.append({"item": "Casing bore", "status": "fail", "text": f"Casing bore {g.casing_id_mm:g} mm is less than the stator needs ({id_req:g} mm)"})
    if settle and p_des < settle:
        checks.append({"item": "Design pressure", "status": "fail", "text": f"Design pressure {p_des:g} bara below the settle-out pressure {settle:.1f} bara"})
    if not 1.4 <= g.diffuser_ratio <= 1.8:
        checks.append({"item": "Diffuser", "status": "attention", "text": f"Diffuser ratio D3/D2 = {g.diffuser_ratio:g}; 1.4-1.8 is usual for vaneless diffusers"})
    if ctype == "horizontal_split" and pH2 > H2_RADIAL_SPLIT_BAR:
        checks.append({"item": "Casing type", "status": "fail", "text": f"Hydrogen partial pressure {pH2:.1f} bar > {H2_RADIAL_SPLIT_BAR} bar: API 617 requires a radially split (barrel) casing"})
    for n in nozzles:
        ok = n["velocity_m_s"] <= 1.15 * n["target_m_s"]
        checks.append({"item": "Nozzle velocity", "status": "pass" if ok else "attention",
                       "text": f"{n['service']}: {n['nps_in']}\" at {n['velocity_m_s']:.1f} m/s (target ≤ {n['target_m_s']:g} m/s)"})
        if n["vendor"]:
            try:
                vn = float(str(n["vendor"]["size"]).split()[0])
            except ValueError:
                vn = None
            if vn:
                q = n["flow_m3_h"] / 3600
                vv = q / (math.pi / 4 * (nozzle_bore_mm(vn) / 1e3) ** 2)
                checks.append({"item": "Vendor nozzle", "status": "pass" if vv <= 1.25 * n["target_m_s"] else "attention",
                               "text": f"{n['service']}: datasheet {vn:g}\" gives {vv:.1f} m/s; CentriForge sizes {n['nps_in']}\""})
    # --- trace ---------------------------------------------------------------------------------------------------------
    rec.sym(**{"P_d": ("Design pressure", "bara"), "P": ("Design pressure, gauge", "MPa"), "R": ("Casing inner radius", "mm"), "S": ("Allowable stress", "MPa"),
               "E": ("Weld joint efficiency", "-"), "c": ("Corrosion allowance", "mm"), "t": ("Shell thickness", "mm"), "d": ("Cover diameter", "mm"),
               "t_h": ("End cover thickness", "mm"), "D_3": ("Diffuser outlet diameter", "mm"), "D_2": ("Impeller tip diameter", "mm"), "k": ("Diffuser ratio", "-"),
               "S_u": ("Tensile strength", "MPa"), "S_y": ("Yield strength", "MPa"), "Q": ("Volume flow", "m³/s"), "v": ("Nozzle velocity", "m/s"),
               "d_n": ("Required nozzle bore", "mm")})
    rec.step("Design pressure", r"P_d = 1.1\,\max(P_{d,cases},\ P_{settle})", {}, p_des, "bara", "P_d", note="Or as entered", ui="Design pressure bara")
    rec.step("Allowable stress", r"S = \min(S_u/3.5,\ S_y/1.5)", {"S_u": (mat["uts_mpa"], "MPa"), "S_y": (mat["yield_mpa"], "MPa")}, S, "MPa", "S", ui="Allowable stress MPa")
    rec.step("Casing shell thickness", r"t = \frac{P R}{S E - 0.6 P} + c", {"P": (P, "MPa"), "R": (R, "mm"), "S": (S, "MPa"), "E": g.weld_efficiency,
             "c": (g.corrosion_allowance_mm, "mm")}, t_shell, "mm", "t", note="Rounded up to 5 mm, at least 15 mm", ui=["Shell thickness mm", "Casing wall mm"])
    rec.step("End cover thickness", r"t_h = d\,\sqrt{0.30\,P/(S E)} + c", {"d": (ID, "mm"), "P": (P, "MPa"), "S": (S, "MPa"), "E": g.weld_efficiency,
             "c": (g.corrosion_allowance_mm, "mm")}, t_head, "mm", "t_h", ui="End cover mm")
    rec.step("Diffuser outlet", r"D_3 = k\,D_2", {"k": g.diffuser_ratio, "D_2": (out_st[0]["D2_mm"], "mm")}, out_st[0]["D3_mm"], "mm", "D_3", 0)
    for i, n in enumerate(nozzles):
        rec.step(f"Nozzle bore, {n['service']}", r"d_n = \sqrt{4 Q/(\pi v)}", {"Q": (n["flow_m3_h"] / 3600, "m³/s"), "v": (n["target_m_s"], "m/s")},
                 math.sqrt(4 * n["flow_m3_h"] / 3600 / (math.pi * n["target_m_s"])) * 1e3, "mm", "d_n", i, note=f"Next size: {n['nps_in']}\" (bore {n['bore_mm']:.0f} mm)")
    for c in checks:
        if c["status"] == "fail":
            rec.warn(c["text"])
    return {"units": "mm", "casing": {"type": ctype, "inner_diameter_mm": ID, "outer_diameter_mm": OD, "shell_mm": t_shell, "end_cover_mm": t_head,
                                       "z0_mm": z0, "z1_mm": z1, "length_mm": z1 - z0, "material": project.casing_material,
                                       "design_pressure_bara": p_des, "design_temperature_c": t_des, "design_pressure_from": p_from, "design_temperature_from": t_from,
                                       "design_pressure_estimate_bara": p_est, "design_temperature_estimate_c": t_est, "allowable_mpa": S, "hoop_stress_mpa": sigma,
                                       "required_bore_mm": id_req, "flange_class": cls},
            "stages": out_st, "nozzles": nozzles, "rotor": {"length_mm": z_end, "shaft_mm": d_shaft, "journal_mm": dj, "bearing_z_mm": [z * 1e3 for z in rotor["bearing_z_m"]],
                                                            "bearing_span_mm": rotor["bearing_span_m"] * 1e3},
            "arrangement": (res.get("bundle") or {}).get("arrangement", "in_line"), "dimensions": dims, "masses": masses, "checks": checks,
            "outline": shapes, "trace": rec}
