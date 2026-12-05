"""Unit conversion for datasheet values and hand-over of one bundle / section to the single-machine analysis."""

from __future__ import annotations

from compsuite.core.model import CaseBook, GasComposition, OperatingCase, Project, SectionCase
from compsuite.thermo.components import COMPONENTS
from compsuite.thermo.pseudo import PREFIX

_P = {"bara": (1.0, False), "barg": (1.0, True), "kPa(a)": (0.01, False), "kPa(g)": (0.01, True),
      "MPa(a)": (10.0, False), "MPa(g)": (10.0, True), "psia": (0.0689476, False), "psig": (0.0689476, True)}


def to_bara(v: float | None, unit: str, barometer_bara: float) -> float | None:
    """Pressure in bara; gauge units add the site barometric pressure."""
    if v is None:
        return None
    f, gauge = _P[unit]
    return v * f + (barometer_bara if gauge else 0.0)


def to_c(v: float | None, unit: str) -> float | None:
    if v is None:
        return None
    return {"°C": v, "°F": (v - 32) / 1.8, "K": v - 273.15}[unit]


def mw_of(components: dict[str, float]) -> float | None:
    """Molecular weight of a composition (mol %, normalised); None if a component is unknown or the total is 0."""
    tot = sum(v for v in components.values() if v)
    if tot <= 0 or any(k not in COMPONENTS for k, v in components.items() if v):
        return None
    return sum(COMPONENTS[k].mw * v for k, v in components.items() if v) / tot


def flow(sec: SectionCase) -> tuple[float, str, str] | None:
    """Flow for the analysis: the mass flow when given (unambiguous), else the standard flow made wet.
    Returns (value, engine unit, note)."""
    if sec.mass_flow_kg_h:
        return sec.mass_flow_kg_h, "kg/h", "mass flow from the datasheet"
    if sec.flow_value is None:
        return None
    v, u = sec.flow_value, sec.flow_unit
    note = f"{v:g} {u}"
    if u in ("lb/h",):
        return v * 0.45359237, "kg/h", note + " converted to kg/h"
    if u == "MMSCMD":
        v, u = v * 1e6 / 24.0, "Sm3/h"
    if sec.flow_basis == "dry" and u in ("MMSCFD", "Sm3/h", "Nm3/h"):
        tot = sum(sec.components.values()) or 100.0
        x = sec.components.get("H2O", 0.0) / tot
        if x > 0:
            v /= (1 - x)
            note += f" dry, + {100 * x:.2f} mol % water = {v:.4g} {u} wet"
    return v, u, note


def missing(sec: SectionCase) -> list[str]:
    """What the analysis still needs for this section."""
    out = []
    if sec.suction_pressure is None:
        out.append("suction pressure")
    if sec.suction_temperature is None:
        out.append("suction temperature")
    if sec.discharge_pressure is None:
        out.append("discharge pressure")
    if sec.mass_flow_kg_h is None and sec.flow_value is None:
        out.append("flow")
    if sum(sec.components.values()) <= 0:
        out.append("gas composition")
    return out


def operating_case(c, s: SectionCase, barometer_bara: float) -> tuple[OperatingCase, str]:
    """One complete case / section as an analysis operating case; also the flow note (empty for a mass flow)."""
    f = flow(s)
    P1, P2 = to_bara(s.suction_pressure, s.suction_pressure_unit, barometer_bara), to_bara(s.discharge_pressure, s.discharge_pressure_unit, barometer_bara)
    name = f"{c.name} {c.group}".strip()
    oc = OperatingCase(name=name[:60], suction_pressure_bara=round(P1, 5), suction_temperature_c=round(to_c(s.suction_temperature, s.temperature_unit), 4),
                       discharge_pressure_bara=round(P2, 5), flow_value=f[0], flow_unit=f[1])
    return oc, ("" if "mass flow" in f[2] else f[2])


def apply(project: Project, bundle: int | None = None, section: int | None = None) -> tuple[Project, list[str]]:
    """Copy one bundle / section of the case book into the project's gas and operating cases.
    The gas is taken from the first complete case (the analysis uses one gas); a note lists the cases whose
    molecular weight differs from it by more than 1 %."""
    book: CaseBook = project.case_book
    bi = book.active_bundle if bundle is None else bundle
    si = book.active_section if section is None else section
    if not book.bundles:
        raise ValueError("The case book is empty: import a datasheet or add a bundle first")
    b = book.bundles[bi]
    notes, cases, gas_from = [], [], None
    for c in b.cases:
        if not c.use or si >= len(c.sections):
            continue
        s = c.sections[si]
        if missing(s):
            notes.append(f"{c.name}: skipped, missing {', '.join(missing(s))}")
            continue
        oc, note = operating_case(c, s, book.barometer_bara)
        name = oc.name
        cases.append(oc)
        if note:
            notes.append(f"{name}: flow {note}")
        if gas_from is None:
            gas_from = (name, s)
    if not cases:
        raise ValueError(f"No complete case in {b.name} / {b.section_names[si] if si < len(b.section_names) else si}")
    cases[0].is_design = True
    used = {k for k, v in gas_from[1].components.items() if v}
    pseudo = [p for p in book.pseudo if PREFIX + p.name in used or p.name in used]
    gas = GasComposition(components={k: v for k, v in gas_from[1].components.items() if v}, backend="pr" if pseudo else project.gas.backend, pseudo=pseudo)
    mw0 = mw_of(gas.components)
    for c in b.cases:
        if c.use and si < len(c.sections) and c.sections[si].components and mw0:
            m = mw_of(c.sections[si].components)
            if m and abs(m - mw0) / mw0 > 0.01:
                notes.append(f"{c.name} {c.group}".strip() + f": gas MW {m:.2f} differs from the analysis gas ({mw0:.2f}, from {gas_from[0]}); this analysis uses one gas for every case")
    p = project.model_copy(deep=True)
    p.gas, p.cases = gas, cases
    p.case_book.active_bundle, p.case_book.active_section = bi, si
    p.case_book.bundle_analysis = True
    return p, notes
