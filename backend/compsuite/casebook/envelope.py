"""Every case of a bundle on the bundle machine, stage by stage: the conditions the mechanical modules need where one design case
is not enough (labyrinth leakage, material screening). Built from the bundle run (runall.run_bundle with keep_stages): each
case's stack at its own speed and machine flow (recycle included), each section with that case's own gas."""

from __future__ import annotations

from compsuite.core.units import k_to_c


def case_stage_sets(full: dict, sections: list[dict]) -> list[dict]:
    """One entry per case that ran in every section: the bundle machine's stages with that case's pressures, temperatures,
    densities, power and mass flow, and that case's gas per section."""
    n = full["n_sections"]
    by_case: dict[str, dict[int, dict]] = {}
    for si, sec in enumerate(sections[:n]):
        for r in sec["cases"]:
            if r.get("_stages") and r.get("_gas") is not None and r.get("feasible") is not None:
                by_case.setdefault(r["case"], {})[si] = r
    out = []
    for name, per in by_case.items():
        if len(per) != n:
            continue
        stages, k = [], 0
        ok = True
        for si in range(n):
            r = per[si]
            mine = [x for x in full["stages"] if x["section"] == si]
            pts = r["_stages"]
            if len(pts) != len(mine):
                ok = False
                break
            g = r["_gas"]
            m = (r.get("mass_flow_kg_h") or 0) / 3600
            for st, p in zip(mine, pts):
                head = p["psi"] * (full["tip_speed_m_s"] * (r.get("speed_pct") or 100) / 100) ** 2
                stages.append(dict(st, P_in_bara=p["P_in"] / 1e5, P_out_bara=p["P_out"] / 1e5, T_in_c=k_to_c(p["T_in"]), T_out_c=k_to_c(p["T_out"]),
                                   rho_in=g.density(p["T_in"], p["P_in"]), rho_out=g.density(p["T_out"], p["P_out"]), mass_flow_kg_s=m,
                                   power_kw=m * head / p["eta"] / 1e3, head=head, eta=p["eta"]))
                k += 1
        if ok:
            out.append({"case": name, "stages": stages, "gases": [per[si]["_gas"] for si in range(n)],
                        "mass_flow_kg_s": (per[0].get("mass_flow_kg_h") or 0) / 3600, "speed_rpm": per[0].get("speed_rpm")})
    return out


def envelope(full: dict, sets: list[dict]) -> dict | None:
    """The bundle machine with, at every stage, the highest inlet and outlet pressure and temperature of any case, and per
    section the gas of the case with the most H2S (then CO2, then water) - the sour / wet screening's worst case. None when no
    case ran in every section."""
    if not sets:
        return None
    stages = []
    for i, st in enumerate(full["stages"]):
        rows = [s["stages"][i] for s in sets] + [st]
        stages.append(dict(st, P_in_bara=max(r["P_in_bara"] for r in rows), P_out_bara=max(r["P_out_bara"] for r in rows),
                           T_in_c=max(r["T_in_c"] for r in rows), T_out_c=max(r["T_out_c"] for r in rows)))
    gases = []
    for si in range(full["n_sections"]):
        cand = [s["gases"][si] for s in sets] + ([full["_section_gas"][si]] if full.get("_section_gas") else [])
        gases.append(max(cand, key=lambda g: (g.composition.get("H2S", 0.0), g.composition.get("CO2", 0.0), g.composition.get("H2O", 0.0))))
    worst_t = max(sets, key=lambda s: max(x["T_out_c"] for x in s["stages"]))
    return dict(full, stages=stages, _section_gas=gases, _envelope={"cases": len(sets), "hottest_case": worst_t["case"]})


def worst_seals(seal_analysis, gas, sub: dict, impellers: list[dict], project, rotor: dict, sets: list[dict]) -> dict | None:
    """Labyrinth and balance-piston leakage of every case on the bundle machine; returns the worst (highest eye + interstage
    leakage share of a stage, highest balance-piston share and highest centre drum share) with the case each comes from."""
    worst = None
    impellers = [{k: v for k, v in i.items() if k != "static"} for i in impellers]   # static pressures are per case: recomputed
    for s in sets:
        if len(s["stages"]) != len(sub["stages"]):
            continue
        try:
            r = seal_analysis(gas, dict(sub, stages=s["stages"], _section_gas=s["gases"], mass_flow_kg_s=s["mass_flow_kg_s"],
                                        speed_rpm=s["speed_rpm"] or sub["speed_rpm"]), impellers, project.model_copy(
                update={"seals": project.seals.model_copy(update={"shaft_end_seal": "labyrinth"})}), rotor)
        except Exception:  # noqa: BLE001 - a case the seal model cannot evaluate is left out of the envelope
            continue
        lk, bp = r["leakage"], r["balance_piston"].get("leakage_pct") or 0.0
        cd = max((x["leakage_pct"] for x in r.get("section_seals") or [] if x["kind"] == "division_wall"), default=None)
        if worst is None:
            worst = {"eye_interstage_pct": lk["eye_interstage_pct"], "eye_case": s["case"], "worst_stage": lk["worst_stage"],
                     "balance_piston_pct": bp, "bp_case": s["case"], "centre_drum_pct": cd, "drum_case": s["case"], "cases": 0}
        if lk["eye_interstage_pct"] > worst["eye_interstage_pct"]:
            worst.update(eye_interstage_pct=lk["eye_interstage_pct"], eye_case=s["case"], worst_stage=lk["worst_stage"])
        if bp > worst["balance_piston_pct"]:
            worst.update(balance_piston_pct=bp, bp_case=s["case"])
        if cd is not None and (worst["centre_drum_pct"] is None or cd > worst["centre_drum_pct"]):
            worst.update(centre_drum_pct=cd, drum_case=s["case"])      # 0.7.11: the centre drum (division wall) share of its section flow
        worst["cases"] += 1
    return worst


def destabilising(stages: list[dict], impellers: list[dict], seals: dict, rotor: dict, project, n_rated: float) -> dict:
    """The destabilising cross-coupling a case puts on the rotor, for choosing the case the lateral analysis uses:
    Q_A = sum of the API 617 anticipated cross-coupling of every impeller (power, tip diameter, the narrower of impeller and
    diffuser width, density ratio across it) plus the cross-coupled stiffness k of every labyrinth (eye seals and balance piston,
    bulk-flow estimate at MCS, nominal clearance). Both act the same way on the log decrement of the first forward mode, so their
    sum ranks the cases (N/m)."""
    import math

    from compsuite.rotordynamics.stability import anticipated_qa_kn_mm, seal_coefficient_table, seal_inventory
    qa = 0.0
    for st, imp in zip(stages, impellers):
        hc = min(imp["b2_mm"], imp.get("diffuser_width_mm") or imp["b2_mm"])
        qa += anticipated_qa_kn_mm(st["power_kw"], imp["D2_mm"], hc, n_rated, st["rho_out"], st["rho_in"]) * 1e6
    w = n_rated * project.design_basis.max_continuous_speed_pct / 100 * math.pi / 30
    try:
        rows = seal_coefficient_table(seal_inventory(stages, impellers, seals, rotor, project.seals), w, 0.0, project.seals)
    except (KeyError, ValueError, ZeroDivisionError):
        rows = []
    ks = sum(r["k"] for r in rows)
    return {"qa_n_m": qa, "seal_k_n_m": ks, "total_n_m": qa + ks}


def worst_lateral(seal_analysis, gas, sub: dict, impellers: list[dict], project, rotor: dict, sets: list[dict], base: dict) -> dict | None:
    """Open item (b) of 0.7.4: the case of the bundle with the highest destabilising cross-coupling (destabilising()) with its
    stage conditions and seals; None when no case is worse than the design case (base = its seal analysis)."""
    n = sub["speed_rpm"]
    d0 = destabilising(sub["stages"], impellers, base, rotor, project, n)
    best = None
    for s in sets:
        if len(s["stages"]) != len(sub["stages"]):
            continue
        sc = dict(sub, stages=s["stages"], _section_gas=s["gases"], mass_flow_kg_s=s["mass_flow_kg_s"], speed_rpm=s["speed_rpm"] or n)
        try:
            se = seal_analysis(gas, sc, impellers, project, rotor)
        except Exception:  # noqa: BLE001 - a case the seal model cannot evaluate is left out
            continue
        d = destabilising(s["stages"], impellers, se, rotor, project, n)
        if best is None or d["total_n_m"] > best["measure"]["total_n_m"]:
            best = {"case": s["case"], "stages": s["stages"], "seals": se, "measure": d}
    if best is None or best["measure"]["total_n_m"] <= d0["total_n_m"] * 1.001:
        return {"case": None, "design": d0, "worst": best and {"case": best["case"], **best["measure"]}} if best else None
    best["design"] = d0
    return best
