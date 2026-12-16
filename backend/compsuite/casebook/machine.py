"""The machine of one bundle: every section on one shaft, at one speed, in one casing.

Each section has its own gas, mass flow and design-case conditions. The bundle is either the vendor's machine (impellers per
section, diameter and rated speed from the datasheet; mode "vendor") or a CentriForge design (mode "design"). Impeller counts
that are not given are split between the sections in proportion to their polytropic head. The result has the same shape as
aero.sizing.size_compressor, so the impeller, rotor, thrust, bearing, seal, lateral and torsional modules run on the whole bundle.
"""

from __future__ import annotations

import math
import re

from compsuite.aero.sizing import _distribute, _march, _type_selection
from compsuite.casebook.convert import case_label, effective, find_case, missing, operating_case
from compsuite.compression.process import mass_flow, polytropic_path
from compsuite.core.trace import record
from compsuite.core.units import c_to_k, bar_to_pa, rpm_to_rad
from compsuite.thermo.backends import make_gas
from compsuite.thermo.pseudo import PREFIX, register

_DESIGN = re.compile(r"\b(rated|design|guarantee)\b", re.I)


def gas_of(components: dict, backend: str = "pr"):
    """The property model of one case / section composition (cached per composition by make_gas)."""
    comp = {k: v for k, v in components.items() if v}
    return make_gas(comp, "pr" if any(k.startswith(PREFIX) for k in comp) else backend)


def complete_cases(book, b, si: int) -> list:
    """(BookCase, SectionCase, OperatingCase) of every used, complete case of section si. The SectionCase is the one the analysis
    uses: a section without a composition carries the composition of its base case (convert.effective) and the operating case
    the note saying so."""
    out = []
    for c in b.cases:
        if not c.use or si >= len(c.sections):
            continue
        s, note = effective(b, c, si)
        if missing(s):
            continue
        try:
            oc, _ = operating_case(c, s, book.barometer_bara, gas_note=note)
        except ValueError:
            continue
        out.append((c, s, oc))
    return out


def design_case_name(book, b) -> str | None:
    """The case the bundle is sized on (its label, convert.case_label): the one named on the bundle; else the highest vendor speed
    of any section (the rated point of API 617 covers every specified case); else a case called rated / design / guarantee; else
    the first complete case."""
    ok = [c for c in b.cases if c.use and any(not missing(effective(b, c, si)[0]) for si in range(len(c.sections)))]
    if not ok:
        return None
    named = find_case(b, b.design_case)
    if named is not None and named in ok:
        return case_label(named)
    sp = [(max((s.vendor.get("speed_rpm") or 0) for s in c.sections), -i, case_label(c)) for i, c in enumerate(ok)]
    if max(sp)[0] > 0:
        return max(sp)[2]
    return next((case_label(c) for c in ok if _DESIGN.search(case_label(c))), case_label(ok[0]))


def vendor_speed(b, case_name: str | None) -> float | None:
    c = find_case(b, case_name)
    v = max(((s.vendor.get("speed_rpm") or 0) for s in c.sections), default=0) if c else 0
    return float(v) if v else None


def control_margin(db, b, c=None, si: int | None = None) -> tuple[float, str]:
    """Anti-surge control-line margin (fraction of the machine flow from surge) for one section of a case, and where it comes from.

    Order: the bundle's own setting; else, where the vendor states a recycle flow and a turndown for this section of this case,
    that turndown (with the valve open the machine sits on its control line, so its distance from surge is the control margin);
    else the design basis."""
    if b.surge_control_pct is not None:
        return b.surge_control_pct / 100, f"bundle setting {b.surge_control_pct:g} %"
    if c is not None and si is not None and si < len(c.sections):
        v = c.sections[si].vendor
        if v.get("recycle_flow_kg_h") and v.get("turndown_pct"):
            return v["turndown_pct"] / 100, f"vendor's turndown {v['turndown_pct']:.1f} % in this recycle case (with the valve open the point sits on the control line)"
    return db.surge_control_margin, f"design basis {db.surge_control_margin * 100:g} %"


def recycle_arrangement(b, c=None) -> tuple[str, str]:
    """Anti-surge loops of a bundle: "section" (each section recycles from its discharge to its own suction, the usual
    arrangement) or "overall" (one loop from the last discharge to the first suction: the same recycle flows through every
    section). From the bundle setting, else from the datasheet: only a case whose sections have different net flows (a side
    stream or a knockout between them) but the same vendor recycle flow shows one loop around the bundle; equal recycle flows with
    equal net flows fit either arrangement. Else one loop per section."""
    if b.recycle:
        return b.recycle, "bundle setting"
    if len(b.section_names) < 2:
        return "section", "one section"
    from compsuite.casebook.convert import operating_case

    def evidence(x):
        r = [s.vendor.get("recycle_flow_kg_h") for s in x.sections[:len(b.section_names)]]
        if len(r) < len(b.section_names) or not all(r):
            return None
        try:
            net = [mass_flow(gas_of(s.components), operating_case(x, s, 1.01325)[0]) for s in x.sections[:len(b.section_names)]]
        except Exception:  # noqa: BLE001 - an incomplete section gives no evidence
            return None
        same_r = (max(r) - min(r)) <= 0.01 * max(r)
        same_net = (max(net) - min(net)) <= 0.01 * max(net)
        return None if same_net else ("overall" if same_r else "section")
    cases = [c] if c is not None else [x for x in b.cases if x.use]
    votes = [v for v in (evidence(x) for x in cases) if v]
    if c is not None and votes:
        return votes[0], ("the datasheet states the same recycle flow in every section of this case although their net flows differ: one loop "
                          "around the bundle" if votes[0] == "overall" else "the datasheet states a different recycle flow in each section: one loop per section")
    if c is not None:
        return recycle_arrangement(b)
    if votes and votes.count("overall") > votes.count("section"):
        return "overall", "the datasheet's recycle flows are the same in every section although the net flows differ: one loop around the bundle"
    return "section", "one anti-surge loop per section" + (" (from the datasheet's recycle flows)" if votes else " (assumed)")


def split(total: int, heads: list[float], fixed: list[int | None]) -> list[int]:
    """Impellers per section: the counts given are kept, the rest of the total is shared by head (at least one each)."""
    free = [i for i, f in enumerate(fixed) if not f]
    n = [f or 0 for f in fixed]
    rest = total - sum(n)
    if free:
        share = _distribute(max(rest, len(free)), [heads[i] for i in free]) if len(free) > 1 else [max(rest, 1)]
        for i, k in zip(free, share):
            n[i] = k
    return n


def build_machine(project, bi: int) -> dict:
    """Size or rate the machine of bundle bi. Returns a sizing dict (see module doc) plus "bundle" and per-section data."""
    book = project.case_book
    b = book.bundles[bi]
    db = project.design_basis
    register(book.pseudo)
    dname = design_case_name(book, b)
    if dname is None:
        raise ValueError(f"{b.name}: no complete case to size the machine on")
    rec = record("aero.bundle", f"Machine of {b.name}: all sections on one shaft at one speed", [b.model_dump(), db],
                 assumptions=["Each section runs on its own gas and design-case conditions; all impellers have one tip diameter",
                              "Vendor machine: each section is rated on the vendor's mass flow at the design case when it is larger than "
                              "the specified flow (it includes the anti-surge recycle)",
                              "Impeller counts not given are shared between sections in proportion to their polytropic head",
                              "Stage efficiency from the generic flow-coefficient correlation"])
    secs = []
    for si, sname in enumerate(b.section_names):
        cc = complete_cases(book, b, si)
        if not cc:
            raise ValueError(f"{b.name} / {sname}: no complete case")
        c, s, oc = next((x for x in cc if case_label(x[0]) == dname), cc[0])
        gas = gas_of(s.components, project.gas.backend)
        T1, P1, P2 = c_to_k(oc.suction_temperature_c), bar_to_pa(oc.suction_pressure_bara), bar_to_pa(oc.discharge_pressure_bara)
        m_c = mass_flow(gas, oc)
        m_v = (s.vendor.get("mass_flow_kg_h") or 0.0) / 3600.0
        # Rating the vendor's machine: at its rated point the vendor states the mass flow through the machine, which includes the
        # anti-surge recycle when the specified flow is below the control line. The machine is sized on that flow (else on the
        # specified flow); a smaller vendor value is a typing or reading error and is not used.
        m = m_v if (b.mode == "vendor" and m_v > m_c * 1.001) else m_c
        secs.append({"name": sname, "case": oc.name, "oc": oc, "gas": gas, "m": m, "m_spec": m_c, "m_vendor": m_v or None, "T_in": T1, "P_in": P1,
                     "P_out": P2, "a1": gas.state(T1, P1).sound})
    eta = [0.80] * len(secs)
    for s, e in zip(secs, eta):
        r = polytropic_path(s["gas"], s["T_in"], s["P_in"], s["P_out"], e, steps=15)
        s["head"], s["T_out"] = r["head"], r["T2"]
    H = sum(s["head"] for s in secs)
    a1 = min(s["a1"] for s in secs)
    U2_max = min(db.max_tip_speed_m_s, db.max_machine_mach * a1)
    mach = (b.machine + [None] * len(secs))[:len(secs)]
    fixed = [m.impellers if m else None for m in mach]
    con = b.construction
    total_known = con.impellers_total or (len(con.vanes) if con.vanes else None)
    vendor = b.mode == "vendor"
    if all(fixed):
        n = list(fixed)
        how = "impellers per section as entered"
    elif total_known and (vendor or any(fixed)):
        n = split(total_known, [s["head"] for s in secs], fixed)
        how = f"{total_known} impellers from the datasheet, shared by section head"
    else:
        n_tot = max(len(secs), math.ceil(H / (db.head_coefficient * U2_max**2) - 1e-9), sum(f or 0 for f in fixed))
        n = split(n_tot, [s["head"] for s in secs], fixed)
        how = "impellers from the head and the tip-speed limit, shared by section head"
    n_tot = sum(n)
    diams = [d for m in mach if m for d in m.impeller_diameters_mm] or list(con.impeller_diameters_mm)
    speed = b.speed_rated_rpm or (vendor_speed(b, dname) if vendor or b.speed_rated_rpm is None else None) or db.speed_rpm_override
    D2 = (sum(diams) / len(diams) / 1e3) if diams and vendor else (db.impeller_diameter_mm_override / 1e3 if db.impeller_diameter_mm_override else None)
    if speed and D2:
        omega = rpm_to_rad(speed)
        U2 = omega * D2 / 2
    else:
        U2 = math.sqrt(H / (n_tot * db.head_coefficient))
        if speed:
            omega = rpm_to_rad(speed)
            D2 = 2 * U2 / omega
        else:
            if D2 is None:
                Q1 = secs[0]["m"] / secs[0]["gas"].density(secs[0]["T_in"], secs[0]["P_in"])
                D2 = math.sqrt(4 * Q1 / (math.pi * db.first_stage_flow_coefficient * U2))
            omega = 2 * U2 / D2
    for _ in range(4):
        stages = []
        for si, (s, k) in enumerate(zip(secs, n)):
            r = polytropic_path(s["gas"], s["T_in"], s["P_in"], s["P_out"], eta[si], steps=15)
            s["head"], s["T_out"] = r["head"], r["T2"]
            st = _march(s["gas"], s["m"], [s], [k], D2, U2, db, s["a1"])
            for x in st:
                x.update(index=len(stages), section=si, direction=-1 if (b.layout() == "back_to_back" and si % 2) else 1)
                stages.append(x)
        new = [sum(x["head"] for x in stages if x["section"] == i) / sum(x["head"] / x["eta"] for x in stages if x["section"] == i) for i in range(len(secs))]
        done = max(abs(a - c) for a, c in zip(new, eta)) < 2e-4
        eta = new
        if done:
            break
    speed_rpm = omega * 60 / (2 * math.pi)
    head_total = sum(x["head"] for x in stages)
    dh = [sum(x["head"] / x["eta"] for x in stages if x["section"] == i) for i in range(len(secs))]
    gas_power = sum(s["m"] * d for s, d in zip(secs, dh))
    fit = []
    for i, s in enumerate(secs):
        psi = s["head"] / n[i] / U2**2
        ok = 0.30 <= psi <= 0.70
        fit.append({"section": s["name"], "impellers": n[i], "head_kj_kg": s["head"] / 1e3, "psi": psi, "fits": ok})
        if not ok:
            rec.warn(f"{s['name']}: {n[i]} impellers at {speed_rpm:,.0f} rpm need a head coefficient ψ = {psi:.2f} (usual 0.30-0.70); "
                     "check the impeller split, the diameter or the speed")
    if n_tot > db.max_impellers_per_casing:
        rec.warn(f"{n_tot} impellers in one casing exceed the design-basis limit of {db.max_impellers_per_casing}")
    mach_u = U2 / a1
    if mach_u > db.max_machine_mach + 1e-6:
        rec.warn(f"Machine Mach number {mach_u:.2f} exceeds the limit {db.max_machine_mach}")
    rec.sym(**{"H_i": ("Section polytropic head", "J/kg"), "z_i": ("Impellers in the section", "-"), "U_2": ("Tip speed", "m/s"),
               "D_2": ("Impeller tip diameter", "m"), "N": ("Bundle speed", "rpm"), r"\psi_i": ("Section head coefficient", "-"),
               "z": ("Impellers in the bundle", "-"), r"\psi": ("Design head coefficient", "-")})
    rec.sym(**{r"\dot m_i": ("Section mass flow at the design case", "kg/s"), r"\dot m_{spec}": ("Specified mass flow", "kg/s"),
               r"\dot m_{v}": ("Vendor mass flow through the machine (with recycle)", "kg/s")})
    for i, s in enumerate(secs):
        if s["m_vendor"] and b.mode == "vendor":
            rec.step(f"Design mass flow, {s['name']}", r"\dot m_i = \max(\dot m_{spec},\ \dot m_{v})",
                     {r"\dot m_{spec}": (s["m_spec"], "kg/s"), r"\dot m_{v}": (s["m_vendor"], "kg/s")}, s["m"], "kg/s", r"\dot m_i", i,
                     note="The vendor's rated-point flow includes any anti-surge recycle; the machine is rated on the flow it passes")
    rec.step("Impellers in the bundle", r"z = \sum_i z_i", {"z": n_tot}, n_tot, "", "z", note=how, ui="Impellers")
    rec.step("Bundle speed", r"N = 60\,U_2/(\pi D_2)", {"U_2": (U2, "m/s"), "D_2": (D2, "m")}, speed_rpm, "rpm", "N",
             note="Vendor rated speed" if speed and (vendor or b.speed_rated_rpm) else "From the tip speed and diameter", ui="Design speed rpm")
    for i, f in enumerate(fit):
        rec.step(f"Head coefficient, {f['section']}", r"\psi_i = \frac{H_i}{z_i\,U_2^2}", {"H_i": (f["head_kj_kg"] * 1e3, "J/kg"), "z_i": f["impellers"],
                 "U_2": (U2, "m/s")}, f["psi"], "", r"\psi_i", i, note="0.30-0.70 is usual for process impellers")
    surge_fit = _anchor_surge(project, b, stages, D2, U2, omega, secs, rec) if vendor else []
    sec_out = [{"name": s["name"], "case": s["case"], "T_in": s["T_in"], "P_in": s["P_in"], "P_out": s["P_out"], "head": s["head"], "T_out": s["T_out"],
                "T_in_c": s["T_in"] - 273.15, "T_out_c": s["T_out"] - 273.15, "P_in_bara": s["P_in"] / 1e5, "P_out_bara": s["P_out"] / 1e5,
                "mass_flow_kg_s": s["m"], "mw": s["gas"].mw(), "impellers": n[i]} for i, s in enumerate(secs)]
    Q1 = secs[0]["m"] / secs[0]["gas"].density(secs[0]["T_in"], secs[0]["P_in"])
    return {
        "configuration": f"{b.name}: {' + '.join(str(k) for k in n)} impellers, {'back-to-back' if b.layout() == 'back_to_back' else 'in-line'}, one casing",
        "type_selection": _type_selection(Q1, secs[-1]["P_out"] / secs[0]["P_in"], secs[0]["m"]),
        "n_sections": len(secs), "n_casings": 1, "n_stages": n_tot, "stages_per_section": n, "casings": [list(range(n_tot))],
        "speed_rpm": speed_rpm, "impeller_diameter_m": D2, "tip_speed_m_s": U2, "machine_mach": mach_u, "inlet_sound_speed_m_s": a1,
        "suction_volume_flow_m3_s": Q1, "mass_flow_kg_s": secs[0]["m"], "section_mass_flow_kg_s": [s["m"] for s in secs],
        "polytropic_head_total_j_kg": head_total, "polytropic_efficiency_overall": head_total / sum(x["head"] / x["eta"] for x in stages),
        "section_efficiency": eta, "gas_power_kw": gas_power / 1e3, "shaft_power_kw": gas_power * (1 + db.mechanical_loss_fraction) / 1e3,
        "driver_rating_kw": gas_power * (1 + db.mechanical_loss_fraction) * db.driver_rating_margin / 1e3,
        "specific_speed": omega * math.sqrt(Q1) / (head_total / n_tot) ** 0.75, "specific_diameter": D2 * (head_total / n_tot) ** 0.25 / math.sqrt(Q1),
        "sections": sec_out, "stages": stages, "trace": rec,
        "bundle": {"name": b.name, "index": bi, "arrangement": b.layout(), "mode": b.mode, "design_case": dname, "fit": fit, "how": how,
                   "surge_anchor": surge_fit,
                   "speed_from": "vendor rated speed" if speed and (vendor or b.speed_rated_rpm) else ("design basis" if db.speed_rpm_override else "CentriForge sizing"),
                   "fixed": b.machine_fixed},
        "_section_gas": [s["gas"] for s in secs],
    }


def _anchor_surge(project, b, stages, D2, U2, omega, secs, rec) -> list[dict]:
    """Rating the vendor's machine: the generic stage curves put the surge line where the stage flow ratio falls to r_s; the
    vendor states the surge flow of each case at its own speed. Each section's surge ratio is scaled so that our surge flow at
    the vendor's speed matches the vendor's surge flows (median of the ratios over the cases that state both, limited to
    0.7-1.4). Sets stage["surge_scale"]; returns one row per section anchored."""
    from compsuite.aero.performance import _limit_flow
    db = project.design_basis
    speed_rpm = omega * 60 / (2 * math.pi)
    out = []
    for si, sec in enumerate(secs):
        sub = {"stages": [dict(x, section=0) for x in stages if x["section"] == si], "impeller_diameter_m": D2, "tip_speed_m_s": U2,
               "mass_flow_kg_s": sec["m"]}
        ratios = []
        for c, s, oc in complete_cases(project.case_book, b, si):
            qv, nv = s.vendor.get("surge_flow_m3_h"), s.vendor.get("speed_rpm")
            if not qv or not nv:
                continue
            gas = gas_of(s.components, project.gas.backend)
            T1, P1 = c_to_k(oc.suction_temperature_c), bar_to_pa(oc.suction_pressure_bara)
            try:
                ms = _limit_flow(gas, sub, db, T1, P1, nv / speed_rpm, sec["m"], "surge")
                ratios.append(qv / (ms / gas.density(T1, P1) * 3600))
            except Exception:  # noqa: BLE001 - a case the stack cannot evaluate gives no ratio
                continue
        if not ratios:
            continue
        ratios.sort()
        k = ratios[len(ratios) // 2] if len(ratios) % 2 else 0.5 * (ratios[len(ratios) // 2 - 1] + ratios[len(ratios) // 2])
        k = min(max(k, 0.7), 1.4)
        for x in stages:
            if x["section"] == si:
                x["surge_scale"] = k
        out.append({"section": sec["name"], "scale": k, "cases": len(ratios), "min": ratios[0], "max": ratios[-1]})
        rec.sym(**{"k_s": ("Surge-flow scale of the section (vendor / generic curves)", "-"), "r_s": ("Generic surge flow ratio", "-")})
        rec.step(f"Surge line anchored on the vendor, {sec['name']}", r"k_s = \mathrm{median}\left(\frac{Q_{s,vendor}}{Q_{s}(N_{vendor})}\right)",
                 {"r_s": 0.70}, k, "", "k_s", si,
                 note=f"{len(ratios)} cases with a vendor surge flow; ratios {ratios[0]:.3f}-{ratios[-1]:.3f}; the stage surge ratio becomes k_s r_s")
    if out:
        rec.assumptions.append("Vendor machine: the surge line of each section is scaled to the vendor's stated surge flows (median over the cases, "
                               "each at the vendor's speed); the shape of the generic stage curves is kept")
    return out


def section_sizing(sizing: dict, si: int) -> dict:
    """The part of a bundle machine that belongs to section si, for stacking that section alone (performance, operating points)."""
    st = [dict(x, section=0) for x in sizing["stages"] if x["section"] == si]
    return {**{k: v for k, v in sizing.items() if k not in ("_op_rec", "trace")}, "stages": st, "n_stages": len(st), "n_sections": 1,
            "mass_flow_kg_s": sizing["section_mass_flow_kg_s"][si], "trace": sizing["trace"]}


def construction_checks(b, criticals_rpm: list[float] | None = None, max_inlet_am3_h: float | None = None,
                        design_pressure_bara: float | None = None) -> list[dict]:
    """Our results against the vendor's construction data: critical speeds, casing capacity, settle-out pressure."""
    c, out = b.construction, []
    ours = sorted({round(x, -1) for x in (criticals_rpm or []) if x})
    for v in c.critical_speeds_rpm if ours else []:
        near = min(ours, key=lambda x: abs(x - v))
        d = (near - v) / v * 100
        out.append({"status": "pass" if abs(d) <= 10 else "attention", "item": "Critical speed",
                    "text": f"Datasheet critical {v:,.0f} rpm: nearest CentriForge critical {near:,.0f} rpm ({d:+.1f} %, limit ±10 %)"})
    if c.max_casing_capacity_am3_h and max_inlet_am3_h:
        ok = max_inlet_am3_h <= c.max_casing_capacity_am3_h
        out.append({"status": "pass" if ok else "attention", "item": "Casing capacity",
                    "text": f"Highest inlet flow {max_inlet_am3_h:,.0f} Am³/h {'within' if ok else 'above'} the maximum casing capacity {c.max_casing_capacity_am3_h:,.0f} Am³/h"})
    if c.settle_out_pressure_bara and design_pressure_bara:
        ok = c.settle_out_pressure_bara <= design_pressure_bara
        out.append({"status": "pass" if ok else "fail", "item": "Settle-out pressure",
                    "text": f"Settle-out pressure {c.settle_out_pressure_bara:.1f} bara {'≤' if ok else '>'} casing design pressure {design_pressure_bara:.1f} bara"})
    return out
