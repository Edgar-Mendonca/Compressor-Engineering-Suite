"""Data warnings of the case book (0.7.6): a gas analysis that does not belong to the molar mass stated for the same case and section.

The analysis runs every section on its gas composition; the molar mass (MW) the datasheet states beside it is only a cross-check.
When the two disagree, one of them is wrong and the run follows the composition, so the user must know which case, by how much,
and what the likely cause is. Two findings:

  * MW mismatch: the MW of the composition (mol %, normalised; pseudo-components with their stated MW) differs from the stated MW
    of the same case and section by more than MW_TOL_PCT. The tolerance covers the rounding of a datasheet (MW to two decimals,
    mol % to two or three) and the spread of pseudo-component properties; a real mix-up of two gases is larger.
  * Copied composition: a section's composition is the exact copy of another section's of the same case while the stated MWs of
    the two sections differ by more than the tolerance - the stated MWs say the gases differ (e.g. the interstage knockout removes
    heavy ends and water), so one analysis was repeated in the other column.

Likely causes are named from the data: the copy above; a MW on a dry basis (the composition without its water matches); a variant
(MW+3 / MW-3 ...) whose composition is shifted from its base case by another amount than its label says (the analysis of another
variant); else a typing error in the MW or the composition, or the composition of another case.
"""

from __future__ import annotations

import re

from compsuite.casebook.convert import case_label, has_gas, mw_of

MW_TOL_PCT = 1.0
_VAR = re.compile(r"\bMW\s*([+-])\s*(\d+(?:\.\d+)?)", re.I)


def _same(a: dict, b: dict) -> bool:
    ka = {k: round(v, 6) for k, v in a.items() if v}
    kb = {k: round(v, 6) for k, v in b.items() if v}
    return bool(ka) and ka == kb


def _labels(c) -> list[float]:
    """Every MW variant label of a case (its group, e.g. from the page title, and its name), in kg/kmol."""
    out = []
    for m in _VAR.finditer(f"{c.group or ''} {c.name}"):
        v = float(m.group(2)) * (1 if m.group(1) == "+" else -1)
        if v not in out:
            out.append(v)
    return out


def _variant(c) -> float | None:
    m = _VAR.search(f"{c.group or ''} {c.name}")
    return float(m.group(2)) * (1 if m.group(1) == "+" else -1) if m else None


def _base_of(b, c):
    """The base case of a variant: same name without the variant label, no variant of its own."""
    stem = re.sub(r"\s+", " ", _VAR.sub("", c.name)).strip(" -()").lower()
    plain = [x for x in b.cases if x is not c and _variant(x) is None]
    for x in plain:
        if x.name.strip().lower() == stem or stem.startswith(x.name.strip().lower()):
            return x
    key = re.search(r"\bcase\s*[-#:]?\s*(\w+)", stem)               # "Case 8 MW-2 ..." -> the plain "Case 8 ..."
    if key:
        hits = [x for x in plain if (m := re.search(r"\bcase\s*[-#:]?\s*(\w+)", x.name, re.I)) and m.group(1).lower() == key.group(1)]
        if len(hits) == 1:
            return hits[0]
    return None


def data_warnings(book, tol_pct: float = MW_TOL_PCT) -> list[dict]:
    """[{bundle, case, section, kind, computed, stated, diff_pct, cause, text, status}] for every section of every case.
    kind: "mw_mismatch" or "copied_composition". Pseudo-components must be registered (thermo.pseudo.register)."""
    out = []
    for bi, b in enumerate(book.bundles):
        for ci, c in enumerate(b.cases):
            name = case_label(c)
            for si, s in enumerate(c.sections):
                if not has_gas(s):
                    continue
                sec = b.section_names[si] if si < len(b.section_names) else f"Section {si + 1}"
                mw = mw_of(s.components)
                copy_of = next((sj for sj, o in enumerate(c.sections) if sj != si and has_gas(o) and _same(o.components, s.components)), None)
                o = c.sections[copy_of] if copy_of is not None else None
                stated_differ = bool(o is not None and o.mw and s.mw and abs(o.mw - s.mw) / s.mw * 100 > tol_pct)
                d = 100 * (mw - s.mw) / s.mw if (mw and s.mw) else None
                bad = d is not None and abs(d) > tol_pct
                # a copy warns once, on the section whose stated MW the copied gas does not match (else the later section)
                copy_here = stated_differ and (bad or (copy_of < si and not _bad(c.sections[copy_of], tol_pct)))
                if not bad and not copy_here:
                    continue
                osec = b.section_names[copy_of] if copy_of is not None and copy_of < len(b.section_names) else ""
                if copy_here:
                    kind = "copied_composition"
                    cause = (f"the composition of {osec} is repeated in this column, while the stated molar masses differ ({o.mw:.2f} in "
                             f"{osec}, {s.mw:.2f} here): one gas analysis was probably given for both sections; the {sec} gas usually loses "
                             "heavy ends and water in the interstage knockout")
                else:
                    kind = "mw_mismatch"
                    cause = _cause(b, c, si, s, mw, tol_pct)
                txt = (f"{name} · {sec}: molar mass from the composition {mw:.2f} vs {s.mw:.2f} kg/kmol stated ({d:+.1f} %, tolerance "
                       f"±{tol_pct:g} %). Likely cause: {cause}. The run uses the composition: check it against the datasheet."
                       if d is not None else
                       f"{name} · {sec}: same composition as {osec} although the stated molar masses differ. Likely cause: {cause}.")
                out.append({"bundle": bi, "bundle_name": b.name, "case": ci, "case_name": name, "section": si, "section_name": sec,
                            "kind": kind, "computed": mw, "stated": s.mw, "diff_pct": d, "cause": cause, "text": txt, "status": "attention",
                            "copy_of": copy_of})
    return out


def _bad(s, tol_pct) -> bool:
    mw = mw_of(s.components) if has_gas(s) else None
    return bool(mw and s.mw and abs(mw - s.mw) / s.mw * 100 > tol_pct)


def _cause(b, c, si, s, mw, tol_pct) -> str:
    comp = s.components
    w = comp.get("H2O") or 0.0
    if w > 0:
        dry = mw_of({k: v for k, v in comp.items() if k != "H2O"})
        if dry and abs(dry - s.mw) / s.mw * 100 <= tol_pct / 2:
            return f"the stated MW is on a dry basis: without its {w:g} mol % water the composition gives {dry:.2f}"
    labels = _labels(c)
    base = _base_of(b, c) if labels else None
    if base is not None and si < len(base.sections) and has_gas(base.sections[si]):
        bmw = mw_of(base.sections[si].components)
        if bmw:
            shift = mw - bmw
            st = (s.mw - base.sections[si].mw) if base.sections[si].mw else None
            near = lambda x: next((f"MW{v:+g}" for v in labels if abs(x - v) <= tol_pct / 100 * s.mw), None)  # noqa: E731
            if st is None or abs(shift - st) > tol_pct / 100 * s.mw:
                lab = " / ".join(f"MW{v:+g}" for v in labels)
                return (f"the composition is {shift:+.2f} kg/kmol from its base case {case_label(base)} ({bmw:.2f})"
                        + (f", as {near(shift)}" if near(shift) else "")
                        + (f", while the stated MW is {st:+.2f} from the base" + (f", as {near(st)}" if near(st) else "") if st is not None else "")
                        + f" (case labelled {lab}): probably the analysis of another variant")
    same = [case_label(x) for x in b.cases if x is not c and si < len(x.sections) and x.sections[si].mw
            and abs(x.sections[si].mw - mw) / mw * 100 <= 0.2]
    if same:
        return f"the composition matches the stated MW of {', '.join(same[:3])}: probably that case's analysis"
    return "a typing error in the stated MW or in the composition, or the composition of another case"
