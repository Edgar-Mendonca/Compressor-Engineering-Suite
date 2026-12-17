"""Parametric rotor assembly.

Builds a stepped shaft with impellers, balance piston, shaft-end seal
sleeves, journals, thrust collar and coupling hub from the aerodynamic
design, or takes a user-defined geometry (``ShaftDesign.sections_override``
etc.). Layout rules are typical industrial proportions and are reported in
the trace so they can be reviewed.

z = 0 is the coupling-end shaft tip; the impeller eyes face the coupling end
(suction at the drive end). Positive thrust acts toward the coupling end.
"""

from __future__ import annotations

import math

from compsuite.core.trace import record
from compsuite.rotordynamics.fe import PointMass, RotorModel, Section, Support

STEP = 0.005  # round diameters up to 5 mm
SLENDERNESS = 8.5  # max bearing span / shaft diameter at impellers


IMPELLER_MASS_RULE = "equivalent disc m = 0.62 rho pi (r_o^2 - r_i^2)(0.035 D2 + b2)"


def mass_source(label: str, kind: str, impellers: list[dict], table: bool = False) -> dict:
    """Where an attached mass and its inertias come from: stated (impeller data, the user's mass table) or estimated (and how)."""
    if table:
        return {"source": "stated (rotor mass table)", "inertia_source": "stated (rotor mass table)", "it_source": "stated (rotor mass table)"}
    if kind == "impeller":
        idx = int(label.split()[-1]) - 1 if label.split()[-1].isdigit() else -1
        imp = next((i for i in impellers if i.get("index") == idx), None) or {}
        v = imp.get("vendor") or {}
        m = "stated (impeller data)" if v.get("mass_kg") is not None else f"estimated: {IMPELLER_MASS_RULE}"
        ip = "stated (impeller data)" if v.get("ip_kgm2") is not None else "estimated: Ip = m (0.55 r_o^2 + r_i^2)/2"
        it = "stated (impeller data)" if v.get("it_kgm2") is not None else "estimated: It = Ip/2 + m L^2/12"
        return {"source": m, "inertia_source": ip, "it_source": it}
    rule = {"coupling": "estimated from the torque: m = 8 (1.5 T/1000)^0.7", "balance_piston": "estimated: drum 0.7 rho pi/4 (d_bp^2 - d^2) L_bp",
            "thrust_collar": "estimated: collar disc rho pi/4 (D_c^2 - d_j^2) x 40 mm", "sleeve": "estimated: DGS sleeve ring"}.get(kind, "estimated")
    return {"source": rule, "inertia_source": "estimated: ring / disc formulas", "it_source": "estimated: ring / disc formulas"}


def _round_up(d: float) -> float:
    return math.ceil(d / STEP - 1e-9) * STEP


def coupling_estimate(torque: float) -> dict:
    """Flexible disc coupling half (incl. half spacer) - typical proportions."""
    m = 8.0 * (torque / 1000.0) ** 0.7
    D = 0.14 * (torque / 1000.0) ** (1 / 3)
    ip = 1.2 * m * D**2 / 8
    return {"mass_kg": m, "outer_diameter_m": D, "ip_kgm2": ip, "it_kgm2": ip / 2 + m * 0.15**2 / 12}


MIN_END_ZONE = 0.20      # m: shaft-end seal cartridge and its sleeve
MIN_GAP = 0.30           # x D2: division wall / intercooler nozzle zone


def _fit_span(span: float, L_j: float, L_bp: float, end_zone: float, pitches: list[float], gap: float, n_gaps: float, D2: float) -> dict:
    """Axial layout fitted to a stated bearing span (e.g. the vendor's): the estimated seal zones shrink first (to 0.20 m), then
    the gap between sections (to 0.3 D2), then the stage pitches in proportion; a longer span stretches every zone in
    proportion. Returns the fitted zones and the factors used."""
    fixed = L_j + 0.10 + L_bp
    natural = fixed + 2 * end_zone + sum(pitches) + n_gaps * gap
    need = natural - span
    e, g, k = end_zone, gap, 1.0
    if need > 0:
        cut = min(need, 2 * max(end_zone - MIN_END_ZONE, 0.0))
        e = end_zone - cut / 2
        need -= cut
        cut = min(need, n_gaps * max(gap - MIN_GAP * D2, 0.0))
        g = gap - (cut / n_gaps if n_gaps else 0.0)
        need -= cut
        k = max((sum(pitches) - need) / sum(pitches), 0.3) if need > 0 else 1.0
    elif need < 0:
        f = (span - fixed) / (natural - fixed)
        e, g, k = end_zone * f, gap * f, f
    return {"end_zone": e, "gap": g, "pitches": [p * k for p in pitches], "pitch_factor": k, "natural_span": natural,
            "end_zone_est": end_zone, "gap_est": gap}


def zone_diameters(stated: list[float], stages: list[dict]) -> dict | None:
    """Stated shaft diameters at the impellers (coupling end first, as a datasheet lists its locations) spread over the rotor.

    The impeller zone of a between-bearing rotor is a row of section blocks (stages of one section, consecutive in the stage
    list) with a zone between neighbouring blocks (division wall or intermediate diaphragm). A list with one value per impeller is
    read impeller by impeller (stage order); one value per section, section by section; 2 x sections - 1 values, as sections and
    the zones between them alternately (coupling end first). A zone between sections that has no value of its own takes the larger
    of its neighbours (the shaft does not neck down under a division wall). Any other count cannot be placed: None.
    Returns {"stage_m": per stage (stage order), "gap_m": per zone between blocks, "reading": text}."""
    if len(stated) < 2 or not stages:
        return None
    blocks = []
    for k, st in enumerate(stages):
        if not blocks or st["section"] != stages[blocks[-1][-1]]["section"]:
            blocks.append([])
        blocks[-1].append(k)
    n_imp, n_sec = len(stages), len(blocks)
    v = [x / 1e3 for x in stated]
    if len(v) == n_imp:
        per, reading = v, "one diameter per impeller"
        gaps = [max(max(per[k] for k in a), max(per[k] for k in b)) for a, b in zip(blocks, blocks[1:])]
    elif len(v) == n_sec:
        per = [v[bi] for bi, blk in enumerate(blocks) for _ in blk]
        gaps = [max(a, b) for a, b in zip(v, v[1:])]
        reading = "one diameter per section"
    elif n_sec >= 2 and len(v) == 2 * n_sec - 1:
        per = [v[2 * bi] for bi, blk in enumerate(blocks) for _ in blk]
        gaps = v[1::2]
        reading = "sections and the zones between them, alternately"
    else:
        return None
    return {"stage_m": per, "gap_m": gaps, "reading": reading}


def division_wall_pair(stages: list[dict]) -> tuple[int, int] | None:
    """The last impeller of the section on each side of a division wall (two neighbouring sections whose flows run toward each
    other: back-to-back), in stage order; None for an in-line rotor (the same reading as seals.seal_layout)."""
    secs = []
    for k, st in enumerate(stages):
        if not secs or st["section"] != stages[secs[-1][-1]]["section"]:
            secs.append([])
        secs[-1].append(k)
    for qa, qb in zip(secs, secs[1:]):
        if stages[qa[0]].get("direction", 1) != stages[qb[0]].get("direction", 1):
            return qa[-1], qb[-1]
    return None


def drum_land_diameter(imp: dict, d_gap: float) -> float:
    """Land diameter of the division-wall (centre drum) seal: the sleeve over the shaft between the sections, not smaller than
    the hub land of the impeller next to it (the geometry model keeps at least 4 mm of hub wall over the bore)."""
    from compsuite.geometry.parts import SLEEVE_T
    return max(max(imp["hub_mm"], imp["bore_mm"] + 8.0) / 1e3, d_gap + 2 * max(SLEEVE_T * d_gap, 6e-3))


def _cavity_model() -> tuple[float, float]:
    """Degree of reaction and cavity core rotation the impeller thrust model uses (impeller.geometry.axial_thrust)."""
    import inspect
    from compsuite.impeller.geometry import axial_thrust
    p = inspect.signature(axial_thrust).parameters
    return p["reaction"].default, p["core_rotation"].default


def centre_drum(sd, stages: list[dict], impellers: list[dict], pair: tuple[int, int], d_gap: float, omega: float) -> dict:
    """Thrust of the centre drum of a back-to-back rotor (0.7.11), the seal between the two section discharges.

    The impeller thrust model (impeller.geometry.axial_thrust) lets the back-cavity pressure act on the back face of every
    impeller down to its hub. Behind the last impeller of each section the back face ends at the drum: between the hub and the
    drum land the face is covered by the drum, so the drum takes that annulus off both back faces. With the area-mean back-cavity
    pressure over the annulus (the same forced vortex as the impeller thrust: p = p_tip - rho_2 (K omega)^2 (R_2^2 - r^2) / 2,
    p_tip = P_in + 0.6 (P_out - P_in), K = 0.5) the drum force is F_cd = -(s_a p_a + s_b p_b) A_cd, s = +1 for a section whose eyes
    face the coupling: the high-pressure side pushes the rotor toward the low-pressure section (Lüdtke 2004, thrust balancing of
    back-to-back rotors; the division-wall seal works as a balance drum between the two sections' pressures).
    A_cd = pi/4 (d_cd^2 - d_h^2), d_h the mean hub diameter of the two impellers; d_cd the stated balance-piston diameter, else the
    stated area (taken as that annulus), else the division-wall land (drum_land_diameter)."""
    a, b = pair
    rule = drum_land_diameter(impellers[a], d_gap)
    d_h = 0.5 * (impellers[a]["hub_mm"] + impellers[b]["hub_mm"]) / 1e3
    if sd.balance_piston_diameter_mm:
        d = sd.balance_piston_diameter_mm / 1e3
        area, src = math.pi / 4 * (d**2 - d_h**2), "stated balance-piston diameter (the centre drum)"
    elif sd.balance_piston_area_m2:
        area = sd.balance_piston_area_m2
        d, src = math.sqrt(4 * area / math.pi + d_h**2), "stated balance-piston area (the centre drum annulus over the hubs)"
    else:
        d = rule
        area, src = math.pi / 4 * (d**2 - d_h**2), "division-wall land (sleeve over the shaft, at least the hub land)"
    reaction, k_core = _cavity_model()
    sides = []
    for k in (a, b):
        st, imp = stages[k], impellers[k]
        P1, P2 = st["P_in_bara"] * 1e5, st["P_out_bara"] * 1e5
        p_tip = P1 + reaction * (P2 - P1)
        R2 = imp["D2_mm"] / 2e3
        w2 = (k_core * omega) ** 2
        p_mean = p_tip - st["rho_out"] * w2 * (R2**2 / 2 - (d_h**2 + d**2) / 16)
        sides.append({"stage": k, "impeller": st["index"] + 1, "section": st["section"] + 1, "direction": st.get("direction", 1),
                      "p_in_pa": P1, "p_out_pa": P2, "p_tip_pa": p_tip, "rho_out": st["rho_out"], "r2_m": R2, "p_mean_pa": p_mean})
    force = -sum(x["direction"] * x["p_mean_pa"] for x in sides) * area
    hi = max(sides, key=lambda x: x["p_mean_pa"])
    lo = min(sides, key=lambda x: x["p_mean_pa"])
    return {"diameter_m": d, "rule_diameter_m": rule, "hub_diameter_m": d_h, "area_m2": area, "source": src, "sides": sides,
            "force_n": force, "dp_pa": hi["p_mean_pa"] - lo["p_mean_pa"], "high_section": hi["section"], "low_section": lo["section"],
            "reaction": reaction, "core_rotation": k_core, "stages": [a, b]}


def build_rotor(project, sizing: dict, stages: list[dict], impellers: list[dict], casing_power_w: float,
                shaft_mat: dict, impeller_mat: dict) -> dict:
    sd = project.shaft
    rec = record("mechanical.rotor", "Parametric rotor layout from stage design", [sd, [s["index"] for s in stages]],
                 assumptions=[f"Shaft diameter at impellers >= torsion (0.15 Sy allowable incl. {sd.torque_transient_factor}x transient) "
                              f"and >= bearing span / {SLENDERNESS:.0f}",
                              "Journal diameter 0.75 x impeller-shaft diameter; seal sleeves 0.95 x",
                              "End zone (seals) length 0.20 m + 0.25 D2; stage pitch 0.22 D2 + 3 b2 + 20 mm",
                              "Balance piston sized for the target residual thrust toward the coupling end",
                              "Coupling half and DGS sleeve masses from typical proportions"])
    omega = sizing["speed_rpm"] * math.pi / 30
    torque = casing_power_w / omega
    D2 = sizing["impeller_diameter_m"]
    tau_allow = 0.15 * shaft_mat["yield_mpa"] * 1e6
    d_torsion = (16 * torque * sd.torque_transient_factor / (math.pi * tau_allow)) ** (1 / 3)

    pitches = [0.22 * D2 + 3 * imp["b2_mm"] / 1e3 + 0.02 for imp in impellers]
    end_zone = 0.20 + 0.25 * D2
    # 0.7.11: a back-to-back rotor whose balance piston is the centre drum (seals.balance_piston_role, auto on back-to-back) has no
    # separate piston at the rotor end: the division-wall drum between the two section discharges balances the thrust.
    from compsuite.seals.seals import piston_role
    pair = division_wall_pair(stages)
    role = piston_role(project.seals, {"boundaries": [{"kind": "division_wall"}] if pair else []})
    drum_only = role == "centre_drum"
    n_bp_len = 0.0 if drum_only else project.seals.balance_piston_teeth * project.seals.labyrinth_pitch_mm / 1e3 + 0.03
    section_gap = sum(0.5 * D2 for i in range(1, len(stages)) if stages[i]["section"] != stages[i - 1]["section"])

    d_imp = sd.shaft_diameter_at_impellers_mm / 1e3 if sd.shaft_diameter_at_impellers_mm else None
    for _ in range(5):
        d_guess = d_imp or max(d_torsion, 0.08)
        d_j = sd.journal_diameter_mm / 1e3 if sd.journal_diameter_mm else _round_up(0.75 * d_guess)
        L_j = project.bearings.length_to_diameter * d_j
        span = L_j + 0.10 + 2 * end_zone + sum(pitches) + section_gap + n_bp_len
        if sd.bearing_span_mm:
            span = sd.bearing_span_mm / 1e3
        if sd.shaft_diameter_at_impellers_mm:
            break
        # Slenderness sets the shaft, but never beyond a hub that still leaves an impeller
        # (hub <= 0.5 D2); a longer rotor is then flagged by the span/D check instead.
        d_new = _round_up(max(d_torsion, min(span / SLENDERNESS, 0.4 * D2)))
        if d_imp and abs(d_new - d_imp) < 1e-9:
            break
        d_imp = d_new
    d_j = sd.journal_diameter_mm / 1e3 if sd.journal_diameter_mm else _round_up(0.75 * d_imp)
    # Stepped shaft (stated diameters per location, e.g. the vendor's): each impeller and the zone between sections on its own
    # diameter; without it, one diameter under every impeller (the design rule: span/slenderness and torsion of the whole casing).
    zones = zone_diameters(sd.shaft_diameters_at_impellers_mm, stages) if sd.shaft_diameters_at_impellers_mm else None
    if sd.shaft_diameters_at_impellers_mm and zones is None:
        rec.warn(f"Shaft diameters at the impellers {'/'.join(f'{x:g}' for x in sd.shaft_diameters_at_impellers_mm)} mm: "
                 f"{len(sd.shaft_diameters_at_impellers_mm)} values cannot be placed on {len(stages)} impellers in "
                 f"{len({st['section'] for st in stages})} section(s); one diameter {d_imp * 1e3:.0f} mm is used under every impeller")
    d_st = zones["stage_m"] if zones else [d_imp] * len(stages)
    d_gaps = zones["gap_m"] if zones else []
    d_small = min(d_st)
    # Seal-sleeve zone (shaft under the shaft-end seal, between the journal and the first impeller): 0.95 d by the design rule,
    # which with d_j = 0.75 d is 80 % of the way from the journal to the impeller seat. A stated journal diameter keeps that
    # proportion between the two diameters actually there (a 0.95 d zone next to a much smaller stated journal would be one
    # oversized step and overstate the end stiffness and mass).
    seal_rule = "step" if sd.journal_diameter_mm else "0.95d"
    d_seal = _round_up(d_j + 0.8 * (d_small - d_j)) if seal_rule == "step" else _round_up(0.95 * d_small)
    d_cpl = sd.coupling_diameter_mm / 1e3 if sd.coupling_diameter_mm else _round_up(max(d_torsion * 0.9, 0.6 * d_j))
    L_j = project.bearings.length_to_diameter * d_j
    gap_len = 0.5 * D2                      # division wall / intercooler nozzle zone between sections
    fit = None
    if sd.bearing_span_mm and not sd.sections_override:
        fit = _fit_span(sd.bearing_span_mm / 1e3, L_j, n_bp_len, end_zone, pitches, gap_len, section_gap / (0.5 * D2) if D2 else 0, D2)
        end_zone, pitches, gap_len = fit["end_zone"], fit["pitches"], fit["gap"]

    # --- thrust balance --------------------------------------------------------
    P_s = stages[0]["P_in_bara"] * 1e5
    gross = sum(imp["thrust_n"] * st.get("direction", 1) for imp, st in zip(impellers, stages))   # back-to-back sections push the other way
    target = project.bearings.thrust_target_residual_kn * 1e3
    drum = None
    if drum_only:
        # Centre drum: no piston, no balance line at the rotor end; the drum between the sections' back cavities takes its
        # annulus off the two back faces (centre_drum). Its diameter is stated (vendor) or the division-wall land: not sized
        # for a target residual, so the residual follows and the thrust bearing is sized for it.
        drum = centre_drum(sd, stages, impellers, pair, d_gaps[0] if d_gaps else d_imp, omega)
        P_bp, bp_face, d_nde, dP = None, None, None, 0.0
        d_bp = d_bp_sized = bp_area = None
        F_bp = 0.0
        residual = gross + drum["force_n"]
    else:
        P_d = stages[-1]["P_out_bara"] * 1e5
        # Piston upstream pressure as the seal module has it (0.7.4): the piston sits at the NDE end next to the last section; in-line
        # the last impeller's back faces it (discharge), back-to-back the last section runs toward the centre and its first impeller's
        # eye faces the piston (that section's inlet pressure).
        k_bp = min(k for k in range(len(stages)) if stages[k]["section"] == stages[-1]["section"])
        bp_face = "eye" if stages[k_bp].get("direction", 1) < 0 else "back"
        P_bp = stages[k_bp]["P_in_bara"] * 1e5 if bp_face == "eye" else P_d
        d_nde = d_st[k_bp if bp_face == "eye" else len(stages) - 1]        # shaft at the impeller next to the piston
        dP = P_bp - P_s
        if gross > target and dP > 0:
            d_bp = math.sqrt(4 * (gross - target) / (math.pi * dP) + d_seal**2)
        else:
            d_bp = d_nde * 1.05
        btb = any(st.get("direction", 1) < 0 for st in stages)
        no_piston = btb and gross <= target          # back-to-back: no piston needed when the sections balance
        d_bp = d_nde if no_piston else max(d_bp, d_nde * 1.05)
        d_bp_sized = d_bp
        bp_area = None
        if sd.balance_piston_diameter_mm:            # stated (vendor datasheet / user): the residual thrust follows from it
            d_bp = sd.balance_piston_diameter_mm / 1e3
        elif sd.balance_piston_area_m2:
            # Stated area (vendor datasheet): the pressurised annulus of the piston, the area the piston force acts on in this model,
            # between the piston land and the shaft-end seal sleeve (balance-line side): A = pi/4 (d_bp^2 - d_s^2).
            bp_area = sd.balance_piston_area_m2
            d_bp = math.sqrt(4 * bp_area / math.pi + d_seal**2)
        # The drum (or, without an enlarged piston, the shaft land at d_imp) carries dP on its annulus over the seal sleeve either way:
        # the same pressure difference that drives its leakage in the seal module.
        F_bp = max(dP, 0.0) * math.pi / 4 * (d_bp**2 - d_seal**2)
        residual = gross - F_bp
    swing = 0.3 * abs(gross)
    thrust_design = max(abs(residual) + swing, 5e3)
    pad_area = thrust_design / (project.bearings.thrust_allowable_unit_load_mpa * 1e6)
    d_in = d_j * 1.1
    d_area = math.sqrt(pad_area / 0.8 * 4 / math.pi + d_in**2)
    # 0.7.10: the pad-area rule alone gave narrow pad rings that cannot carry the load in the film model (bearings.thrust_film):
    # the collar is the smallest pad ring (ro/ri 1.3 ... square pads) whose film capacity carries the design load within the
    # API 617 load fraction at the rated speed, and not smaller than the pad-area rule. A stated thrust bearing outer diameter
    # is the collar.
    from compsuite.bearings.thrust_film import size_outer
    bd = project.bearings
    beta_t = (getattr(bd, "thrust_pad_coverage", 0.8) or 0.8) * 2 * math.pi / max(int(getattr(bd, "thrust_pads", 8) or 8), 3)
    d_od = getattr(bd, "thrust_outer_diameter_mm", None)
    if d_od:
        d_collar, collar_src = d_od / 1e3, "stated"
    else:
        ro_f, collar_src = size_outer(bd, project.criteria, omega, d_in / 2, thrust_design)
        d_collar = max(d_area, 2 * ro_f)
        if d_area > 2 * ro_f:
            collar_src = "pad-area rule (design load at the allowable unit load)"

    # --- axial layout ----------------------------------------------------------
    if sd.sections_override:
        sections, z = [], 0.0
        for s in sd.sections_override:
            sections.append(Section(z, z + s.length_mm / 1e3, s.od_mm / 1e3, s.id_mm / 1e3, s.label))
            z += s.length_mm / 1e3
        z_b1, z_b2 = (sd.bearing_positions_mm_override or [sections[0].z1 * 1e3, sections[-1].z0 * 1e3])[:2]
        z_b1, z_b2 = z_b1 / 1e3, z_b2 / 1e3
        sp = z_b2 - z_b1
        n = len(impellers)
        imp_z = [z_b1 + sp * (0.3 + 0.4 * (i + 0.5) / n) for i in range(n)]
        z_bp_c = z_b1 + 0.78 * sp
        z_tc_c = sections[-1].z1 - 0.05
        z_sleeves = [z_b1 + 0.12 * sp, z_b2 - 0.12 * sp]
        rec.assumptions.append("User-defined shaft geometry; attached masses placed by span fractions unless overridden")
    else:
        sections = []
        def add(length, od, label):
            z0 = sections[-1].z1 if sections else 0.0
            sections.append(Section(z0, z0 + length, od, 0.0, label))
            return z0
        add(0.12, d_cpl, "Coupling stub")
        z_b1 = sd.coupling_overhang_mm / 1e3
        add(z_b1 - 0.12 + L_j / 2 + 0.05, d_j, "Journal 1")
        add(end_zone, d_seal, "Seal sleeve DE")
        # Placement along the shaft: a back-to-back section (direction -1) flows from the NDE end toward the division wall, so its
        # first impeller sits at the NDE end.
        order, i = [], 0
        while i < len(stages):
            j = i
            while j < len(stages) and stages[j]["section"] == stages[i]["section"]:
                j += 1
            blk = list(range(i, j))
            order += blk[::-1] if stages[i].get("direction", 1) < 0 else blk
            i = j
        imp_z = [0.0] * len(stages)
        n_gap = 0
        for n_, i in enumerate(order):
            st, prev = stages[i], stages[order[n_ - 1]] if n_ else None
            if prev is not None and st["section"] != prev["section"]:
                add(gap_len, d_gaps[n_gap] if n_gap < len(d_gaps) else d_imp,
                    "Division wall" if st.get("direction", 1) != prev.get("direction", 1) else "Intercooler nozzle zone")
                n_gap += 1
            z0 = add(pitches[i], d_st[i], f"Impeller {st['index'] + 1}")
            imp_z[i] = z0 + pitches[i] / 2
        z_bp0 = add(n_bp_len, d_nde, "Balance piston") if not drum_only else None
        add(end_zone, d_seal, "Seal sleeve NDE")
        z_j2 = add(L_j + 0.10, d_j, "Journal 2")
        z_b2 = z_j2 + 0.05 + L_j / 2
        z_tc = add(0.10, d_j, "Thrust collar")
        add(0.06, _round_up(0.8 * d_j), "Shaft end NDE")
        z_bp_c = z_bp0 + n_bp_len / 2 if z_bp0 is not None else None
        z_tc_c = z_tc + 0.05
        nde = next(s for s in sections if s.label == "Seal sleeve NDE")
        z_sleeves = [sections[2].z0 + 0.06, nde.z1 - 0.06]

    # --- attached masses -------------------------------------------------------
    masses = []
    if sd.masses_override:
        for m in sd.masses_override:
            masses.append(PointMass(m.label, m.position_mm / 1e3, m.mass_kg, m.ip_kgm2, m.it_kgm2, m.kind))
    else:
        cpl = coupling_estimate(torque * 1.5)
        masses.append(PointMass("Coupling half", 0.03, cpl["mass_kg"], cpl["ip_kgm2"], cpl["it_kgm2"], "coupling"))
        for imp, z in zip(impellers, imp_z):
            masses.append(PointMass(f"Impeller {imp['index'] + 1}", z, imp["mass_kg"], imp["ip_kgm2"], imp["it_kgm2"], "impeller"))
        rho = impeller_mat["density_kg_m3"]
        if not drum_only:          # the centre drum is the division-wall sleeve, part of the shaft sections (no attached mass)
            m_bp = rho * math.pi / 4 * max(d_bp**2 - d_nde**2, 0.0) * n_bp_len * 0.7
            masses.append(PointMass("Balance piston", z_bp_c, m_bp, m_bp * (d_bp**2 + d_nde**2) / 8,
                                    m_bp * (3 * (d_bp**2 + d_nde**2) / 16 + n_bp_len**2) / 12, "balance_piston"))
        m_tc = shaft_mat["density_kg_m3"] * math.pi / 4 * (d_collar**2 - d_j**2) * 0.04
        masses.append(PointMass("Thrust collar", z_tc_c, m_tc, m_tc * (d_collar**2 + d_j**2) / 8,
                                m_tc * (3 * (d_collar**2 + d_j**2) / 16 + 0.04**2) / 12, "thrust_collar"))
        for label, zs in zip(("DGS sleeve DE", "DGS sleeve NDE"), z_sleeves):
            m_s = shaft_mat["density_kg_m3"] * math.pi / 4 * ((1.6 * d_seal) ** 2 - d_seal**2) * 0.10 * 0.5
            masses.append(PointMass(label, zs, m_s, m_s * ((1.6 * d_seal) ** 2 + d_seal**2) / 8,
                                    m_s * (3 * ((1.6 * d_seal) ** 2 + d_seal**2) / 16 + 0.01) / 12, "sleeve"))

    m_shaft = shaft_mat["density_kg_m3"] * sum(math.pi / 4 * (x.od**2 - x.id**2) * (x.z1 - x.z0) for x in sections)
    m_cpl = sum(m.mass for m in masses if m.kind == "coupling")
    m_rotor = m_shaft + sum(m.mass for m in masses) - m_cpl          # as a rotor weight is stated: without the coupling half
    w_stated = project.bearings.rotor_weight_drawing_kg
    span = z_b2 - z_b1
    if w_stated:
        rec.sym(**{"m_{sh}": ("Shaft mass from the sections", "kg"), r"\Sigma m_a": ("Attached masses without the coupling half", "kg"),
                   "m_r": ("Rotor mass without the coupling half", "kg"), "m_{stated}": ("Stated rotor weight", "kg")})
        dev = (m_rotor / w_stated - 1) * 100
        rec.step("Rotor mass against the stated weight", r"m_r = m_{sh} + \Sigma m_a",
                 {"m_{sh}": (m_shaft, "kg"), r"\Sigma m_a": (m_rotor - m_shaft, "kg"), "m_{stated}": (w_stated, "kg")}, m_rotor, "kg", "m_r",
                 note=f"{dev:+.1f} % against the stated {w_stated:.0f} kg (vendor datasheet or drawing); the coupling half is not part of a stated rotor weight",
                 ui="Rotor mass")
        if abs(dev) > 10:
            rec.warn(f"Rotor mass {m_rotor:.0f} kg (without the coupling half) differs by {dev:+.0f} % from the stated {w_stated:.0f} kg: "
                     "check the shaft diameters, bearing span and impeller masses")
    if span / d_imp > SLENDERNESS * 1.05:
        rec.warn(f"Bearing span / shaft diameter = {span / d_imp:.1f} exceeds {SLENDERNESS:.0f}: flexible rotor, check stability")
    if abs(residual) + swing > thrust_design + 1:
        rec.warn("Thrust swing exceeds thrust bearing capacity")
    if drum:
        rec.assumptions.append(
            f"Back-to-back rotor, balance piston read as the centre drum (seals.balance_piston_role = {project.seals.balance_piston_role}): "
            "no separate piston at the rotor end; the division-wall drum between the two section discharges balances the thrust "
            f"(drum {drum['diameter_m'] * 1e3:.1f} mm from the {drum['source']}; area {drum['area_m2']:.4g} m² over the {drum['hub_diameter_m'] * 1e3:.0f} mm hubs)")
        rec.assumptions.append("Centre drum force from the area-mean back-cavity pressures of the two impellers next to it, on the impeller "
                               "thrust model's forced vortex (degree of reaction 0.6, core rotation 0.5): the same cavity pressures the "
                               "impeller thrusts were computed with")
        if drum["area_m2"] <= 0:
            rec.warn(f"Centre drum {drum['diameter_m'] * 1e3:.0f} mm is not larger than the impeller hubs {drum['hub_diameter_m'] * 1e3:.0f} mm: "
                     "it carries no thrust; check the stated diameter / area")
    elif sd.balance_piston_diameter_mm:
        rec.assumptions.append(f"Balance-piston diameter {sd.balance_piston_diameter_mm:g} mm as entered (from the vendor datasheet when the case book "
                               f"rates the vendor's machine) instead of {d_bp_sized * 1e3:.0f} mm sized for the target residual thrust")
        if d_bp <= d_seal:
            rec.warn(f"Balance-piston diameter {d_bp * 1e3:.0f} mm is not larger than the seal sleeve {d_seal * 1e3:.0f} mm: the piston carries no thrust")
    _steps(rec, sd, sizing, shaft_mat, impeller_mat, casing_power_w, omega, torque, tau_allow, d_torsion, d_imp, d_j, d_seal, D2,
           span, z_b1, z_b2, P_s, P_bp, gross, target, d_bp, F_bp, residual, swing, thrust_design, pad_area, d_in, d_collar,
           project.bearings.thrust_allowable_unit_load_mpa, n_bp_len, masses,
           extra={"zones": zones, "d_st": d_st, "d_gaps": d_gaps, "seal_rule": seal_rule, "d_small": d_small, "bp_area": bp_area,
                  "d_nde": d_nde, "c_bp": project.seals.balance_piston_clearance_mm, "stages": stages,
                  "beta_t": beta_t, "collar_src": collar_src, "drum": drum})
    if zones:
        rec.assumptions.append(f"Stepped shaft: stated diameters {'/'.join(f'{x:g}' for x in sd.shaft_diameters_at_impellers_mm)} mm read as "
                               f"{zones['reading']} (coupling end first); each impeller seat and the zone between sections on its own diameter")
    if seal_rule == "step":
        rec.assumptions.append("Seal-sleeve zone 80 % of the way from the stated journal to the smallest impeller seat (the 0.95 d design "
                               "rule with the journal at 0.75 d)")
    if bp_area:
        rec.assumptions.append(f"Balance-piston area {bp_area:g} m² as stated, taken as the pressurised annulus between the piston land and the "
                               f"shaft-end seal sleeve ({d_seal * 1e3:.0f} mm): piston diameter {d_bp * 1e3:.1f} mm")
        if d_bp <= d_nde:
            rec.warn(f"The piston diameter {d_bp * 1e3:.0f} mm derived from the stated area is not larger than the shaft at the last impeller "
                     f"{d_nde * 1e3:.0f} mm: check the area and its definition")
    if fit:
        rec.sym(**{"L_{s,est}": ("Bearing span from the estimated zones", "m"), "L_{e,est}": ("Estimated seal zone length", "m"),
                   "L_e": ("Seal zone length", "m"), "k_p": ("Stage pitch factor", "-")})
        rec.assumptions.append(f"Bearing span {sd.bearing_span_mm:g} mm as entered (from the vendor datasheet when the case book rates the vendor's "
                               f"machine) instead of {fit['natural_span'] * 1e3:.0f} mm from the estimated zones: seal zones "
                               f"{fit['end_zone_est'] * 1e3:.0f} -> {fit['end_zone'] * 1e3:.0f} mm, stage pitches x {fit['pitch_factor']:.2f}")
        rec.step("Bearing span", "L_s = L_{s,stated}", {}, span * 1e3, "mm", "L_s", ui="Bearing span",
                 note=f"As entered: from the vendor datasheet when the case book rates the vendor's machine (estimate {fit['natural_span'] * 1e3:.0f} mm)")
        rec.step("Seal zone length", r"L_e = \max(0.20\ \mathrm{m},\ L_{e,est} - \tfrac{1}{2}(L_{s,est} - L_s))",
                 {"L_{e,est}": (fit["end_zone_est"], "m"), "L_{s,est}": (fit["natural_span"], "m"), "L_s": (span, "m")}, fit["end_zone"] * 1e3, "mm", "L_e",
                 note="The layout is fitted to the stated span: seal zones first, then the gap between sections, then the stage pitches")
        rec.step("Stage pitch factor", "k_p = L_{pitch,fitted} / L_{pitch,est}", {}, fit["pitch_factor"], "-", "k_p",
                 note="1 = the estimated stage pitches fit inside the stated span")
        if fit["pitch_factor"] < 0.85:
            rec.warn(f"The stated bearing span {sd.bearing_span_mm:g} mm leaves {fit['pitch_factor'] * 100:.0f} % of the estimated stage pitch: "
                     "check the impeller axial widths")
    if sd.coupling_diameter_mm:
        rec.assumptions.append(f"Shaft diameter at the coupling {sd.coupling_diameter_mm:g} mm as entered (from the vendor datasheet when the case "
                               "book rates the vendor's machine)")
    seal_locs = [(s.label, 0.5 * (s.z0 + s.z1), s.od) for s in sections if "Seal" in s.label or "Impeller" in s.label
                 or "Balance" in s.label]
    if drum:      # the centre drum is a close-clearance location at its seal land
        seal_locs += [(s.label, 0.5 * (s.z0 + s.z1), drum["diameter_m"]) for s in sections if s.label == "Division wall"]
    return {
        "sections": [{"z0_m": s.z0, "z1_m": s.z1, "od_m": s.od, "id_m": s.id, "label": s.label} for s in sections],
        "masses": [{"label": m.label, "kind": m.kind, "z_m": m.z, "mass_kg": m.mass, "ip_kgm2": m.ip, "it_kgm2": m.it,
                    **mass_source(m.label, m.kind, impellers, bool(sd.masses_override))} for m in masses],
        "mass_without_coupling_kg": m_rotor, "shaft_mass_kg": m_shaft, "rotor_weight_stated_kg": w_stated,
        "bearing_z_m": [z_b1, z_b2], "bearing_span_m": span, "span_to_diameter": span / d_imp,
        "shaft_diameter_impellers_m": d_imp, "shaft_diameters_impellers_m": list(d_st), "journal_diameter_m": d_j, "journal_length_m": L_j,
        "seal_diameter_m": d_seal, "coupling_diameter_m": d_cpl, "coupling_hub_z_m": 0.06,
        "torsion_min_diameter_m": d_torsion, "casing_torque_nm": torque,
        "balance_piston_diameter_m": d_bp, "balance_piston_area_m2": bp_area,
        "balance_element": "centre_drum" if drum else "balance_piston", "piston_role": role,
        "centre_drum": ({k: v for k, v in drum.items()} if drum else None),
        "thrust": {"gross_impeller_n": gross, "balance_piston_n": F_bp, "centre_drum_n": drum["force_n"] if drum else 0.0,
                                                      "balance_element": "centre_drum" if drum else "balance_piston",
                                                      "piston_p_up_pa": P_bp, "piston_p_down_pa": P_s, "piston_face": bp_face,
                                                      "residual_n": residual, "design_swing_n": swing,
                                                      "thrust_bearing_load_n": thrust_design,
                                                      "pad_area_m2": pad_area, "collar_diameter_m": d_collar, "collar_source": collar_src},
        "close_clearance_locations": [{"label": a, "z_m": b, "diameter_m": c} for a, b, c in seal_locs],
        "impeller_z_m": imp_z, "trace": rec,
    }


def _drum_steps(rec, dr: dict, F_g: float, F_r: float) -> None:
    """Calculation record of the centre-drum thrust (back-to-back rotor without a separate piston)."""
    rec.sym(**{"d_{cd}": ("Centre drum (division-wall seal land) diameter", "m"), "d_h": ("Mean hub diameter of the two impellers at the drum", "m"),
               "A_{cd}": ("Centre drum annulus", "m²"), "p_{tip}": ("Impeller exit (cavity rim) pressure", "Pa"), "R_2": ("Impeller tip radius", "m"),
               r"\rho_2": ("Impeller exit density", "kg/m³"), "K": ("Cavity core rotation (impeller thrust model)", "-"),
               r"\bar p": ("Area-mean back-cavity pressure over the drum annulus", "Pa"), "s": ("Impeller facing: +1 eye toward the coupling, -1 away", "-"),
               "F_{cd}": ("Centre drum force (positive toward the coupling)", "N"), "A_{stated}": ("Stated balance-piston area", "m²"),
               "d_{gap}": ("Shaft diameter between the sections", "m"), "d_{land}": ("Hub land of the impeller at the drum", "m"),
               "R_h": ("Mean hub radius", "m"), "R_{cd}": ("Centre drum radius", "m"), "P_{in}": ("Stage inlet pressure", "Pa"),
               "P_{out}": ("Stage outlet pressure", "Pa"), "s_a": ("Facing of the first impeller at the drum", "-"),
               "s_b": ("Facing of the second impeller at the drum", "-"), r"\bar p_a": ("Back-cavity mean pressure, first impeller", "Pa"),
               r"\bar p_b": ("Back-cavity mean pressure, second impeller", "Pa")})
    if dr["source"].startswith("stated balance-piston diameter"):
        rec.step("Centre drum diameter", r"d_{cd} = d_{bp,stated}", {}, dr["diameter_m"] * 1e3, "mm", "d_{cd}", ui="Centre drum",
                 note="Back-to-back: the stated balance piston is the centre drum (seals.balance_piston_role); no separate piston at the rotor end")
    elif dr["source"].startswith("stated balance-piston area"):
        rec.step("Centre drum diameter", r"d_{cd} = \sqrt{\frac{4\,A_{stated}}{\pi} + d_h^2}", {"A_{stated}": (dr["area_m2"], "m²"), "d_h": (dr["hub_diameter_m"], "m")},
                 dr["diameter_m"] * 1e3, "mm", "d_{cd}", ui="Centre drum",
                 note="The stated area taken as the drum annulus over the impeller hubs, the area the two sections' pressure difference acts on")
    else:
        rec.step("Centre drum diameter", r"d_{cd} = \max(d_{land},\ d_{gap} + 2\max(0.06\,d_{gap},\ 6\ \mathrm{mm}))", {}, dr["diameter_m"] * 1e3, "mm", "d_{cd}",
                 ui="Centre drum", note="Division-wall land as the seal module and the geometry model have it; not sized for a target residual "
                                        "(stated by the vendor when the case book rates the vendor's machine)")
    rec.step("Centre drum annulus", r"A_{cd} = \frac{\pi}{4}\,(d_{cd}^2 - d_h^2)", {"d_{cd}": (dr["diameter_m"], "m"), "d_h": (dr["hub_diameter_m"], "m")},
             dr["area_m2"], "m²", "A_{cd}", note="Off the back faces of the two impellers next to the drum (the impeller thrust model counts each back "
                                                  "face down to its hub)")
    for i, x in enumerate(dr["sides"]):
        rec.step("Back-cavity pressure at the drum", r"\bar p = p_{tip} - \rho_2\,(K\omega)^2\left(\frac{R_2^2}{2} - \frac{R_h^2 + R_{cd}^2}{4}\right),"
                 r"\quad p_{tip} = P_{in} + 0.6\,(P_{out} - P_{in})",
                 {"P_{in}": (x["p_in_pa"], "Pa"), "P_{out}": (x["p_out_pa"], "Pa"), r"\rho_2": (x["rho_out"], "kg/m³"), "K": dr["core_rotation"],
                  "R_2": (x["r2_m"], "m"), "R_h": (dr["hub_diameter_m"] / 2, "m"), "R_{cd}": (dr["diameter_m"] / 2, "m")},
                 x["p_mean_pa"] / 1e5, "bar", r"\bar p", row=i,
                 note=f"Impeller {x['impeller']} (last of section {x['section']}, s = {x['direction']:+d}); forced vortex of the impeller thrust model")
    a, b = dr["sides"]
    rec.step("Centre drum force", r"F_{cd} = -(s_a\,\bar p_a + s_b\,\bar p_b)\,A_{cd}",
             {"s_a": a["direction"], r"\bar p_a": (a["p_mean_pa"], "Pa"), "s_b": b["direction"], r"\bar p_b": (b["p_mean_pa"], "Pa"), "A_{cd}": (dr["area_m2"], "m²")},
             dr["force_n"] / 1e3, "kN", "F_{cd}", row=0, ui="Drum kN",
             note=f"Section {dr['high_section']} side {dr['dp_pa'] / 1e5:.2f} bar above section {dr['low_section']}: the drum pushes the rotor toward "
                  f"the low-pressure section ({'coupling end' if dr['force_n'] > 0 else 'non-drive end'})")
    rec.step("Residual thrust", r"F_r = F_g + F_{cd}", {"F_g": (F_g, "N"), "F_{cd}": (dr["force_n"], "N")}, F_r / 1e3, "kN", "F_r")
    rec.step("Residual thrust", r"F_r = F_g + F_{cd}", {"F_g": (F_g, "N"), "F_{cd}": (dr["force_n"], "N")}, F_r / 1e3, "kN", "F_r", row=0, ui="Residual kN")


def _steps(rec, sd, sizing, shaft_mat, imp_mat, P, omega, T, tau_a, d_t, d, d_j, d_s, D2, span, z_b1, z_b2, P_s, P_d, F_g, F_t,
           d_bp, F_bp, F_r, F_sw, F_d, A_p, d_in, D_c, p_a, L_bp, masses, extra=None) -> None:
    ex = extra or {}
    rec.sym(**{"P": ("Casing shaft power", "W"), r"\omega": ("Shaft angular speed", "rad/s"), "T": ("Casing torque", "N·m"), r"\tau_a": ("Allowable shear stress", "Pa"), "S_y": ("Shaft yield strength", "Pa"),
               "k_t": ("Transient torque factor", "-"), "d_t": ("Minimum shaft diameter for torsion", "m"),
               "d": ("Shaft diameter at the impellers", "m"), "d_j": ("Journal diameter", "m"), "d_s": ("Seal sleeve diameter", "m"),
               "D_2": ("Impeller tip diameter", "m"), "L_s": ("Bearing span", "m"), "z_{b1}": ("Drive-end bearing position", "m"),
               "z_{b2}": ("Non-drive-end bearing position", "m"), r"\Delta p": ("Discharge minus suction pressure", "Pa"),
               "F_i": ("Thrust of one impeller", "N"), "F_g": ("Gross impeller thrust", "N"), "F_t": ("Target residual thrust", "N"),
               "d_{bp}": ("Balance piston diameter", "m"), "F_{bp}": ("Balance piston force", "N"), "F_r": ("Residual thrust", "N"),
               "F_{sw}": ("Thrust swing allowance", "N"), "F_d": ("Thrust bearing design load", "N"), "p_a": ("Allowable pad unit load", "Pa"),
               "A_p": ("Thrust pad area", "m²"), "d_{in}": ("Collar inner pad diameter", "m"), "D_c": ("Thrust collar diameter", "m"), r"\beta_t": ("Thrust pad arc", "rad"), "f_{max}": ("Allowed thrust load / film capacity", "-"),
               "W_{cap}": ("Thrust face film capacity", "N"), "r_o": ("Thrust pad outer radius", "m"), "r_i": ("Thrust pad inner radius", "m"),
               r"\rho": ("Material density", "kg/m³"), "L_{bp}": ("Balance piston length", "m"), "m": ("Mass", "kg"),
               "m_{imp}": ("Impeller mass from the impeller design", "kg"), "d_{user}": ("Diameter set by the user", "m")})
    rec.step("Casing torque", r"T = P / \omega", {"P": (P, "W"), r"\omega": (omega, "rad/s")}, T, "N·m", "T", ui="Torque")
    rec.step("Minimum diameter for torsion", r"d_t = \left(\frac{16\,T\,k_t}{\pi\,\tau_a}\right)^{1/3},\quad \tau_a = 0.15\,S_y",
             {"T": (T, "N·m"), "k_t": sd.torque_transient_factor, "S_y": (shaft_mat["yield_mpa"] * 1e6, "Pa"), r"\tau_a": (tau_a, "Pa")},
             d_t * 1e3, "mm", "d_t")
    if sd.shaft_diameter_at_impellers_mm:
        rec.step("Shaft diameter at impellers", "d = d_{user}", {}, d * 1e3, "mm", "d", note="Set by the user (largest of the stated diameters "
                 "for a stepped shaft)" if ex.get("zones") else "Set by the user", ui="Shaft at impellers")
    else:
        rec.step("Shaft diameter at impellers", r"d = \max\left(d_t,\ \min\left(\frac{L_s}{8.5},\ 0.4\,D_2\right)\right)",
                 {"d_t": (d_t, "m"), "L_s": (span, "m"), "D_2": (D2, "m")}, d * 1e3, "mm", "d",
                 note="Span and diameter depend on each other, so they are found by repeating the layout until d stops changing; rounded up to 5 mm", ui="Shaft at impellers")
    rec.step("Journal diameter", "d_j = 0.75\\,d" if not sd.journal_diameter_mm else "d_j = d_{user}", {"d": (d, "m")}, d_j * 1e3, "mm", "d_j",
             note="User value" if sd.journal_diameter_mm else "Rounded up to 5 mm", ui="Journal")
    rec.sym(**{"d_k": ("Shaft diameter at impeller k", "m"), "d_{min}": ("Smallest shaft diameter at the impellers", "m"),
               "d_{stated}": ("Diameter stated for the location", "m")})
    if ex.get("zones"):
        for k, (st, dk) in enumerate(zip(ex["stages"], ex["d_st"])):
            rec.step("Shaft diameter at impeller", "d_k = d_{stated}", {}, dk * 1e3, "mm", "d_k", row=k, ui="Shaft at impeller mm",
                     note=f"Impeller {st['index'] + 1} (section {st['section'] + 1}): {ex['zones']['reading']}")
        for k, dg in enumerate(ex["d_gaps"]):
            rec.step("Shaft diameter between sections", "d = d_{stated}", {}, dg * 1e3, "mm", "d", row=k,
                     note="Stated for this zone" if ex["zones"]["reading"].startswith("sections and") else "Larger of the neighbouring seats")
    if ex.get("seal_rule") == "step":
        rec.step("Seal sleeve diameter", r"d_s = d_j + 0.8\,(d_{min} - d_j)", {"d_j": (d_j, "m"), "d_{min}": (ex["d_small"], "m")}, d_s * 1e3, "mm", "d_s",
                 note="80 % of the way from the journal to the impeller seat (the 0.95 d rule with d_j = 0.75 d), with the diameters stated; "
                      "rounded up to 5 mm")
    else:
        rec.step("Seal sleeve diameter", r"d_s = 0.95\,d_{min}", {"d_{min}": (ex.get("d_small") or d, "m")}, d_s * 1e3, "mm", "d_s",
                 note="Rounded up to 5 mm; d_min is the smallest shaft diameter at the impellers (= d without a stepped shaft)")
    rec.step("Bearing span", r"L_s = z_{b2} - z_{b1}", {"z_{b1}": (z_b1, "m"), "z_{b2}": (z_b2, "m")}, span * 1e3, "mm", "L_s",
             note="Bearing positions from adding up the section lengths of the layout")
    rec.step("Span to diameter ratio", r"L_s / d", {"L_s": (span, "m"), "d": (d, "m")}, span / d, "", "", ui="Span / D")
    rec.step("Gross impeller thrust", r"F_g = \sum F_i", {}, F_g / 1e3, "kN", "F_g", row=0,
             note="Sum of the impeller thrusts from the impeller design", ui="Gross kN")
    if ex.get("drum"):
        _drum_steps(rec, ex["drum"], F_g, F_r)
    else:
        dp = P_d - P_s
        if sd.balance_piston_diameter_mm:
            rec.step("Balance piston diameter", r"d_{bp} = d_{bp,stated}", {}, d_bp * 1e3, "mm", "d_{bp}",
                     note="As entered: from the vendor datasheet when the case book rates the vendor's machine; the residual thrust follows",
                     ui="Balance piston")
        elif ex.get("bp_area"):
            rec.sym(**{"A_{bp}": ("Stated balance-piston area (pressurised annulus)", "m²"), "c_{bp}": ("Piston radial clearance", "m")})
            c = (ex.get("c_bp") or 0.0) / 1e3
            rec.step("Balance piston diameter", r"d_{bp} = \sqrt{\frac{4\,A_{bp}}{\pi} + d_s^2}", {"A_{bp}": (ex["bp_area"], "m²"), "d_s": (d_s, "m")},
                     d_bp * 1e3, "mm", "d_{bp}", ui="Balance piston",
                     note="The stated area taken as the annulus the piston pressure difference acts on, from the piston land to the shaft-end seal "
                          "sleeve (the full disc would be smaller than the shaft)"
                          + (f"; to the middle of the {c * 1e3:.3f} mm radial gap the diameter would be {(d_bp + c) * 1e3:.1f} mm "
                             f"({200 * c / d_bp:.2f} % more area): the land diameter is used" if c else ""))
        elif F_g > F_t and dp > 0 and d_bp > d * 1.05 + 1e-12:
            rec.step("Balance piston diameter", r"d_{bp} = \sqrt{\frac{4\,(F_g - F_t)}{\pi\,\Delta p} + d_s^2}",
                     {"F_g": (F_g, "N"), "F_t": (F_t, "N"), r"\Delta p": (dp, "Pa"), "d_s": (d_s, "m")}, d_bp * 1e3, "mm", "d_{bp}",
                     note="Piston sized so that the target thrust remains toward the coupling end", ui="Balance piston")
        else:
            rec.step("Balance piston diameter", r"d_{bp} = 1.05\,d", {"d": (d, "m")}, d_bp * 1e3, "mm", "d_{bp}", note="Smallest piston that clears the shaft", ui="Balance piston")
        rec.step("Balance piston force", r"F_{bp} = \Delta p\,\frac{\pi}{4}\,(d_{bp}^2 - d_s^2)", {r"\Delta p": (dp, "Pa"), "d_{bp}": (d_bp, "m"), "d_s": (d_s, "m")},
                 F_bp / 1e3, "kN", "F_{bp}", row=0, ui="Piston kN",
                 note="Δp from the pressure next to the piston (discharge in-line; the inlet of the last section back-to-back) to the balance line at suction")
        rec.step("Residual thrust", r"F_r = F_g - F_{bp}", {"F_g": (F_g, "N"), "F_{bp}": (F_bp, "N")}, F_r / 1e3, "kN", "F_r")
        rec.step("Residual thrust", r"F_r = F_g - F_{bp}", {"F_g": (F_g, "N"), "F_{bp}": (F_bp, "N")}, F_r / 1e3, "kN", "F_r", row=0, ui="Residual kN")
    rec.step("Thrust swing", r"F_{sw} = 0.3\,|F_g|", {"F_g": (F_g, "N")}, F_sw / 1e3, "kN", "F_{sw}")
    rec.step("Thrust bearing design load", r"F_d = \max(|F_r| + F_{sw},\ 5\ \mathrm{kN})", {"F_r": (F_r, "N"), "F_{sw}": (F_sw, "N")}, F_d / 1e3, "kN", "F_d", row=0, ui="Design load kN")
    rec.step("Thrust pad area", r"A_p = F_d / p_a", {"F_d": (F_d, "N"), "p_a": (p_a * 1e6, "Pa")}, A_p * 1e4, "cm²", "A_p")
    beta_t = ex.get("beta_t", 0.2 * math.pi)
    rec.step("Thrust collar diameter", r"D_c = \max\Big(\sqrt{\frac{4\,A_p}{0.8\,\pi} + d_{in}^2},\ 2\,r_o\Big),\quad d_{in} = 1.1\,d_j,"
             r"\quad r_o:\ F_d \le f_{max}\,W_{cap}(r_o)\ \text{for}\ r_o/r_i = 1.3 \ldots \frac{1 + \beta_t/2}{1 - \beta_t/2}",
             {"A_p": (A_p, "m²"), "d_{in}": (d_in, "m"), r"\beta_t": (beta_t, "rad"), "F_d": (F_d, "N")}, D_c * 1e3, "mm", "D_c", row=0,
             note=f"Collar: {ex.get('collar_src', '')}. W_cap: tilting-pad film capacity at the rated speed (bearings.thrust_film); "
                  "pad-area rule: pads cover 80 % of the ring", ui="Collar mm")
    if sd.masses_override:
        return
    rho_i, rho_s = imp_mat["density_kg_m3"], shaft_mat["density_kg_m3"]
    for i, m in enumerate(masses):
        if m.kind == "coupling":
            rec.step("Attached mass", r"m = 8\,\left(\frac{1.5\,T}{1000}\right)^{0.7}", {"T": (T, "N·m")}, m.mass, "kg", "m", row=i,
                     note="Typical disc coupling half with half spacer", ui="Mass kg")
        elif m.kind == "balance_piston":
            rec.step("Attached mass", r"m = 0.7\,\rho\,\frac{\pi}{4}\,(d_{bp}^2 - d^2)\,L_{bp}",
                     {r"\rho": (rho_i, "kg/m³"), "d_{bp}": (d_bp, "m"), "d": (ex.get("d_nde") or d, "m"), "L_{bp}": (L_bp, "m")}, m.mass, "kg", "m", row=i,
                     note="0.7 allows for the labyrinth grooves", ui="Mass kg")
        elif m.kind == "thrust_collar":
            rec.step("Attached mass", r"m = \rho\,\frac{\pi}{4}\,(D_c^2 - d_j^2)\cdot 0.04\ \mathrm{m}",
                     {r"\rho": (rho_s, "kg/m³"), "D_c": (D_c, "m"), "d_j": (d_j, "m")}, m.mass, "kg", "m", row=i, ui="Mass kg")
        elif m.kind == "impeller":
            rec.step("Attached mass", "m = m_{imp}", {}, m.mass, "kg", "m", row=i, note="From the impeller design", ui="Mass kg")


def fe_model(rotor: dict, shaft_mat: dict, supports: list[Support], max_el: float = 0.06) -> RotorModel:
    sections = [Section(s["z0_m"], s["z1_m"], s["od_m"], s["id_m"], s["label"]) for s in rotor["sections"]]
    masses = [PointMass(m["label"], m["z_m"], m["mass_kg"], m["ip_kgm2"], m["it_kgm2"], m["kind"]) for m in rotor["masses"]]
    return RotorModel(sections, masses, supports, shaft_mat["E_pa"], shaft_mat["shear_modulus_pa"],
                      shaft_mat["density_kg_m3"], max_element_length=max_el)
