"""Unit conversion for datasheet values and hand-over of one bundle / section to the single-machine analysis."""

from __future__ import annotations

import re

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


_MW_VARIANT = re.compile(r"\bMW\s*[+-]\s*\d", re.I)
_RATED = re.compile(r"\b(rated|design|guarantee)\b", re.I)


def case_label(c) -> str:
    """The unique name of a case of the case book: its name, with the variant label (group, e.g. "MW+3") added when the name
    does not carry it already. Every module refers to a case by this label (operating cases, run-all rows, datasheet keys)."""
    name, g = c.name.strip(), (c.group or "").strip()
    if not g or _MW_VARIANT.search(name) or re.sub(r"\s", "", g).lower() in re.sub(r"\s", "", name).lower():
        return name
    return f"{name} {g}"


def find_case(b, label: str | None):
    """The case of bundle b with this label (or, for files written before 0.7.4, this bare name when it is unique)."""
    if not label:
        return None
    hit = next((c for c in b.cases if case_label(c) == label), None)
    if hit is None:
        same = [c for c in b.cases if c.name == label or f"{c.name} {c.group}".strip() == label]
        hit = same[0] if len(same) == 1 else None
    return hit


def has_gas(sec: SectionCase) -> bool:
    return sum(v for v in sec.components.values() if v) > 0


def base_case(b, c, si: int):
    """The case whose composition a section without one inherits, and why. Only cases of the same bundle with a composition in
    the same section qualify (the stage-2 gas differs from the stage-1 gas after the interstage knockout, so a section never
    borrows another section's gas). Order: the case set on the case book (gas_from); else the case whose stated molecular
    weight is closest (same variant group first, then a rated / design case); else, without a stated MW, the bundle's design
    case, a rated / design / guarantee case, or the first case with a composition. Returns (case, reason) or (None, "")."""
    s = c.sections[si]
    cands = [x for x in b.cases if x is not c and si < len(x.sections) and has_gas(x.sections[si])]
    if not cands:
        return None, ""
    if s.gas_from:
        x = find_case(b, s.gas_from)
        if x is not None and x in cands:
            return x, "set on the case book"
    if s.mw:
        def mw(x):
            return x.sections[si].mw or mw_of(x.sections[si].components) or 0.0
        best = min(cands, key=lambda x: (round(abs(mw(x) - s.mw), 3), x.group != c.group, not _RATED.search(case_label(x))))
        return best, f"closest stated MW, {mw(best):.2f} vs {s.mw:.2f} kg/kmol"
    d = find_case(b, b.design_case)
    if d in cands:
        return d, "the bundle's design case"
    r = next((x for x in cands if _RATED.search(case_label(x))), None)
    return (r, "the rated case") if r is not None else (cands[0], "the first case with a composition")


def effective(b, c, si: int) -> tuple[SectionCase, str]:
    """The section as the analysis uses it: its own composition, or (when the datasheet gives none) the composition of the base
    case of the same bundle and section, with a note saying so. The case book itself is not changed."""
    s = c.sections[si]
    if has_gas(s):
        return s, ""
    x, why = base_case(b, c, si)
    if x is None:
        return s, ""
    name = b.section_names[si] if si < len(b.section_names) else f"section {si + 1}"
    note = f"no composition on the datasheet for {name}: the composition of {case_label(x)} is used ({why})"
    return s.model_copy(update={"components": dict(x.sections[si].components)}), note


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


def case_gas(components: dict[str, float], book: CaseBook, backend: str = "pr") -> GasComposition:
    """The gas of one case / section as a project gas: its components, the pseudo-components it uses, and Peng-Robinson when it has
    pseudo-components (CoolProp does not know them)."""
    comp = {k: v for k, v in components.items() if v}
    pseudo = [p for p in book.pseudo if PREFIX + p.name in comp or p.name in comp]
    return GasComposition(components=comp, backend="pr" if pseudo else backend, pseudo=pseudo)


def operating_case(c, s: SectionCase, barometer_bara: float, gas: GasComposition | None = None, gas_note: str = "") -> tuple[OperatingCase, str]:
    """One complete case / section as an analysis operating case, with its own gas when given; also the flow note (empty for a mass flow)."""
    f = flow(s)
    P1, P2 = to_bara(s.suction_pressure, s.suction_pressure_unit, barometer_bara), to_bara(s.discharge_pressure, s.discharge_pressure_unit, barometer_bara)
    oc = OperatingCase(name=case_label(c), suction_pressure_bara=round(P1, 5), suction_temperature_c=round(to_c(s.suction_temperature, s.temperature_unit), 4),
                       discharge_pressure_bara=round(P2, 5), flow_value=f[0], flow_unit=f[1], gas=gas, gas_note=gas_note)
    return oc, ("" if "mass flow" in f[2] else f[2])


def apply(project: Project, bundle: int | None = None, section: int | None = None) -> tuple[Project, list[str]]:
    """Copy one bundle / section of the case book into the project's operating cases, each case with its own gas (the composition
    at the inlet of that section in that case, inherited from a base case of the bundle when the datasheet gives none). The
    project gas becomes the gas of the design case (the case the bundle machine is sized on), so modules that need one gas
    (map, piping) use the design case's."""
    from compsuite.casebook.machine import design_case_name
    book: CaseBook = project.case_book
    bi = book.active_bundle if bundle is None else bundle
    si = book.active_section if section is None else section
    if not book.bundles:
        raise ValueError("The case book is empty: import a datasheet or add a bundle first")
    if not 0 <= bi < len(book.bundles):
        raise ValueError(f"No bundle {bi + 1} in the case book")
    b = book.bundles[bi]
    if not 0 <= si < len(b.section_names):
        raise ValueError(f"{b.name} has no section {si + 1}")
    from compsuite.thermo.pseudo import register
    register(book.pseudo)
    notes, cases = [], []
    for c in b.cases:
        if not c.use or si >= len(c.sections):
            continue
        s, gnote = effective(b, c, si)
        if missing(s):
            notes.append(f"{case_label(c)}: skipped, missing {', '.join(missing(s))}")
            continue
        oc, note = operating_case(c, s, book.barometer_bara, case_gas(s.components, book, project.gas.backend), gnote)
        cases.append(oc)
        if note:
            notes.append(f"{oc.name}: flow {note}")
        if gnote:
            notes.append(f"{oc.name}: {gnote}")
    if not cases:
        raise ValueError(f"No complete case in {b.name} / {b.section_names[si]}")
    dname = design_case_name(book, b)
    d = next((x for x in cases if x.name == (dname or "")), cases[0])
    d.is_design = True
    mws = [(x.name, mw_of(x.gas.components)) for x in cases]
    lo, hi = min(mws, key=lambda t: t[1] or 0), max(mws, key=lambda t: t[1] or 0)
    if lo[1] and hi[1] and (hi[1] - lo[1]) / lo[1] > 0.01:
        notes.append(f"Each case runs with its own gas: molecular weight {lo[1]:.2f} ({lo[0]}) to {hi[1]:.2f} ({hi[0]}) kg/kmol in {b.section_names[si]}")
    # data warnings of the bundle (casebook.datacheck): a gas analysis that does not belong to the MW stated beside it
    from compsuite.casebook.datacheck import data_warnings
    notes += [f"Data warning – {w['text']}" for w in data_warnings(book) if w["bundle"] == bi]
    p = project.model_copy(deep=True)
    p.gas = d.gas.model_copy(deep=True)
    p.cases = cases
    p.case_book.active_bundle, p.case_book.active_section = bi, si
    p.case_book.bundle_analysis = True
    # Rating the vendor's machine: the construction data the datasheet states replaces the CentriForge estimates (materials, speeds,
    # diameters, seal and bearing type ...); each replacement is listed in the notes and in the bundle's calculation record.
    from compsuite.casebook.construction import apply_construction
    notes += apply_construction(p, bi)
    return p, notes


def migrate(project: Project) -> Project:
    """Files written before 0.7.4: (1) operating cases handed over from the case book carried no gas of their own (the analysis
    used one gas for every case): each such case gets the composition of its case-book case and section again; (2) case
    labels "name group" whose name already states the variant become the name alone (case_label), so the datasheet's vendor
    values keyed by the old label are moved to the new one. Nothing changes for projects without a case book."""
    book = project.case_book
    if not book.bundles:
        return project
    for b in book.bundles:
        olds = {}
        for c in b.cases:
            for o in {f"{c.name} {c.group}".strip(), f"{c.name} {c.group}".strip()[:60]}:
                olds.setdefault(o, []).append(case_label(c))
        for c in b.cases:
            old, new = f"{c.name} {c.group}".strip(), case_label(c)
            if not project.datasheet.values:
                break
            for o in {old, old[:60]}:
                if o == new or len(olds.get(o, [])) != 1:      # an old label shared by several cases (truncated) cannot be moved
                    continue
                for k in [k for k in project.datasheet.values if k.split("|")[2:3] == [o]]:
                    parts = k.split("|")
                    parts[2] = new
                    project.datasheet.values.setdefault("|".join(parts), project.datasheet.values.pop(k))
    if not book.bundle_analysis or not any(c.gas is None for c in project.cases):
        return project
    bi, si = book.active_bundle, book.active_section
    if not (0 <= bi < len(book.bundles) and 0 <= si < len(book.bundles[bi].section_names)):
        return project
    b = book.bundles[bi]
    seen: dict[str, int] = {}
    for oc in project.cases:
        if oc.gas is not None:
            continue
        # before 0.7.4 the case name was cut at 60 characters, so variants with long names could share one: the k-th operating
        # case of a name is the k-th case of the book with it (apply keeps the book's order)
        same = [x for x in b.cases if x.use and oc.name in (case_label(x), f"{x.name} {x.group}".strip()[:60])]
        k = seen.get(oc.name, 0)
        seen[oc.name] = k + 1
        if k >= len(same) or si >= len(same[k].sections):
            continue
        c = same[k]
        s, note = effective(b, c, si)
        if has_gas(s):
            oc.gas, oc.gas_note = case_gas(s.components, book, project.gas.backend), note
            oc.name = case_label(c)
    return project
