"""An invented client datasheet (project, client and every number made up) in the usual layout:
two bundles, cases with Stage 1 / Stage 2 columns, gauge pressures, dry standard flow, a gas analysis
with pseudo-components and their property table, vendor rows, and the site barometer. Every case has its own
gas (a different MW per case, and a stage-2 gas that differs from the stage-1 gas); a max-flow case has no gas
analysis column; the Small Bundle is repeated for MW+3 / MW-3 with the variant named only in the page title.
Written as PDF (reportlab) and as Excel (openpyxl) so both readers are tested on the same content."""

from __future__ import annotations

import io

CASES = {
    "Main Bundle": [
        ("Case A - Design Summer", "Guarantee", [(5.0, 38.0, 21.0, 40.2, None), (19.6, 45.0, 52.0, 39.4, None)]),
        ("Case B - Normal Winter", "", [(5.0, 12.0, 20.5, 33.0, 22.0), (19.2, 45.0, 51.0, 32.6, 21.6)]),
        ("Case C - Turndown", "", [(5.0, 30.0, 18.0, 18.5, None), (17.8, 45.0, 50.0, 18.1, None)]),
        ("MAX FLOW CASE", "", [(5.0, 38.0, 21.0, 43.0, 24.66), (19.6, 45.0, 52.0, 42.1, 23.88)]),
    ],
    "Small Bundle": [
        ("Case D - Early Life", "", [(5.0, 35.0, 16.0, 9.5, None), (15.7, 45.0, 49.0, 9.4, None)]),
    ],
}
# (P1 barg, T1 °C, P2 barg, flow MMSCFD dry, MW) per stage. MW None = the MW of the case's composition (below); Case B states a
# wrong MW on purpose (the check must flag it). The max-flow case has no gas analysis column (it must inherit a composition).
SHIFT = {"Case A - Design Summer": 0.0, "Case B - Normal Winter": 0.0, "Case C - Turndown": -1.0, "MAX FLOW CASE": None,
         "Case D - Early Life": 1.0}
# The Small Bundle again for MW+3 and MW-3: the variant is named only in the page title (the case keeps the base case's name)
VARIANTS = {"Small Bundle": [("MW+3", 3.0), ("MW-3", -3.0)]}
GAS = {  # mol % per stage of the base gas (Cases A and B); the other cases shift it (gas_of); water and two pseudo-components included
    "Stage 1": {"H2S": 0.20, "CO2": 3.10, "Nitrogen": 0.90, "Methane": 68.00, "Ethane": 11.00, "Propane": 8.30, "i-Butane": 1.60,
                "n-Butane": 3.00, "i-Pentane": 0.90, "n-Pentane": 0.80, "n-Hexane": 0.50, "H2O": 1.20, "PSEUDO C7*": 0.40, "PSEUDO C8*": 0.10},
    "Stage 2": {"H2S": 0.20, "CO2": 3.20, "Nitrogen": 0.95, "Methane": 70.10, "Ethane": 11.20, "Propane": 7.90, "i-Butane": 1.40,
                "n-Butane": 2.50, "i-Pentane": 0.70, "n-Pentane": 0.60, "n-Hexane": 0.35, "H2O": 0.75, "PSEUDO C7*": 0.25, "PSEUDO C8*": 0.10},
}
PSEUDO = [("C7*", 98.0, 730.0), ("C8*", 109.0, 748.0)]
_MW = {"H2S": 34.081, "CO2": 44.010, "Nitrogen": 28.014, "Methane": 16.043, "Ethane": 30.070, "Propane": 44.097, "i-Butane": 58.123,
       "n-Butane": 58.123, "i-Pentane": 72.150, "n-Pentane": 72.150, "n-Hexane": 86.177, "H2O": 18.015, "PSEUDO C7*": 98.0, "PSEUDO C8*": 109.0}


def mw(g: dict) -> float:
    return sum(_MW[k] * v for k, v in g.items()) / sum(g.values())


def gas_of(stage: str, shift: float | None) -> dict | None:
    """The stage's composition shifted by about `shift` kg/kmol: heavier = methane replaced by n-butane, lighter = propane, then
    n-butane, replaced by methane. None = no gas analysis for the case."""
    if shift is None:
        return None
    g = dict(GAS[stage])
    if shift >= 0:
        x = shift / (_MW["n-Butane"] - _MW["Methane"]) * 100
        g["Methane"], g["n-Butane"] = g["Methane"] - x, g["n-Butane"] + x
    else:
        left = -shift
        for k in ("Propane", "n-Butane"):
            x = min(g[k] - 0.05, left / (_MW[k] - _MW["Methane"]) * 100)
            g[k], g["Methane"] = g[k] - x, g["Methane"] + x
            left -= x * (_MW[k] - _MW["Methane"]) / 100
    return {k: round(v, 3) for k, v in g.items()}


def tables():
    """(title suffix, bundle, cases with the MW filled in, shift per case) for every conditions / gas-analysis page."""
    out = []
    for bname, cases in CASES.items():
        out.append(("", bname, cases, [SHIFT[c[0]] for c in cases]))
        for label, d in VARIANTS.get(bname, []):
            out.append((f" ({label})", bname, cases, [None if SHIFT[c[0]] is None else SHIFT[c[0]] + d for c in cases]))
    res = []
    for suffix, bname, cases, shifts in out:
        full = []
        for (name, sub, ss), sh in zip(cases, shifts):
            ref = sh if sh is not None else 0.0
            full.append((name, sub, [st[:4] + (st[4] if st[4] is not None and not suffix else round(mw(gas_of(f"Stage {i + 1}", ref)), 2),)
                                     for i, st in enumerate(ss)]))
        res.append((suffix, bname, full, shifts))
    return res
VENDOR = [("GAS POWER REQUIRED (kW)", (2100, 1650)), ("POLYTROPIC HEAD (N.m/kg)", (98000, 76000)), ("POLYTROPIC EFFICIENCY (%)", (80.5, 78.2)),
          ("SURGE FLOW RATE (m3/hr)", (6100, 1500)), ("TURNDOWN (%)", (25.0, 30.0)), ("TOLERANCE POWER (kW)", (2180, 1710))]
BAROMETER = 1.008
CONSTRUCTION = {  # two-column lines, as on a mechanical datasheet page (left, right)
    "Main Bundle": [("FIRST CRITICAL 4200 RPM", "NO. VANES EA. IMPELLER 15/15/17/15/13/13/11"),
                    ("SECOND CRITICAL 11800 RPM", "IMPELLER DIAMETER (MM) 340/330/320"),
                    ("CASING SPLIT RADIAL", "DIA @ IMPELLERS (MM) 120 DIA @ COUPLING (MM) 95"),
                    ("MAX. CASING CAPACITY (M3/h) 12000", ""),
                    ("SUCTION - 1ST STAGE 12 inch # 300 RF TOP", ""), ("DISCHARGE - 2ND STAGE 8 inch # 600 RF TOP", "")],
    "Small Bundle": [("FIRST CRITICAL 5100 RPM", "NO. VANES EA. IMPELLER 17/15/15/13/13/11/11/11"),
                     ("CASING SPLIT RADIAL", "DIA @ IMPELLERS (MM) 220/215")],
}
NOTE = "SETTLE OUT PRESSURE FOR THE COMPRESSOR TRAIN WITH COMMON CASING IS 18 BARG."


def rows(cases):
    """The datasheet as (label, [value per column]) rows, None = blank row, str values = headings (cases with the MW filled in)."""
    out = [("GAS PROPERTIES", ["Stage 1", "Stage 2"] * len(cases))]
    st = lambda i: [s[i] for _, _, ss in cases for s in ss]
    out.append(("MMSCFD (1.013 BAR & 15 °C DRY) / BY CLIENT", st(3)))
    out.append(("INLET CONDITIONS", None))
    out.append(("PRESSURE (At Inlet Flange) (BAR g)", st(0)))
    out.append(("TEMPERATURE (°C)", st(1)))
    out.append(("MOLECULAR WEIGHT (kg/kmol)", st(4)))
    out.append(("DISCHARGE CONDITIONS", None))
    out.append(("PRESSURE (At Outlet Flange) (BAR g)", st(2)))
    for lab, (a, b) in VENDOR:
        out.append((lab, [a, b] * len(cases)))
    return out


def comp_rows(cases, shifts):
    out = [("COMPOSITION", ["Stage 1", "Stage 2"] * len(cases))]
    gs = [(gas_of("Stage 1", sh), gas_of("Stage 2", sh)) for sh in shifts]
    for k in GAS["Stage 1"]:
        out.append((f"{k} Mol %", [g[k] if g else None for pair in gs for g in pair]))
    return out


def pdf() -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    for suffix, bname, cases, shifts in tables():
        for table in ("cond", "comp"):
            y = H - 50
            c.setFont("Helvetica-Bold", 9)
            c.drawString(40, y, "WORKED EXAMPLE PLANT - COMPRESSOR DATASHEET (INVENTED)")
            y -= 16
            c.drawString(40, y, f"Operating Conditions - {bname}{suffix}" if table == "cond" else f"Gas analysis - {bname}{suffix}")
            y -= 18
            c.setFont("Helvetica", 7)
            x0, dx = 200, 380 / (2 * len(cases))
            for i, (name, sub, _) in enumerate(cases):
                c.drawCentredString(x0 + dx * (2 * i + 0.5) + dx / 2, y, name)
                if sub:
                    c.drawCentredString(x0 + dx * (2 * i + 0.5) + dx / 2, y - 9, sub)
            y -= 22
            for lab, vals in (rows(cases) if table == "cond" else comp_rows(cases, shifts)):
                c.drawString(40, y, lab)
                for j, v in enumerate(vals or []):
                    if v is None:
                        continue
                    c.drawRightString(x0 + dx * (j + 1) - 6, y, v if isinstance(v, str) else f"{v:.2f}")
                y -= 11
            if table == "comp":
                y -= 8
                c.drawString(40, y, "PSEUDO COMPONENT PROPERTIES   Molecular Weight kg/kgmol   Liquid Density kg/m3")
                y -= 11
                for n, mw, rho in PSEUDO:
                    c.drawString(40, y, f"PSEUDO {n}   {mw}   {rho}")
                    y -= 11
            else:
                y -= 8
                c.drawString(40, y, f"SITE DATA   BAROMETER {BAROMETER} BAR A")
                y -= 11
                c.drawString(40, y, NOTE)
            c.showPage()
        if suffix:
            continue
        c.setFont("Helvetica-Bold", 9)
        c.drawString(40, H - 50, f"MECHANICAL DATA - {bname}")
        c.setFont("Helvetica", 7)
        for i, (left, right) in enumerate(CONSTRUCTION[bname]):
            c.drawString(40, H - 80 - 11 * i, left)
            c.drawString(320, H - 80 - 11 * i, right)
        c.showPage()
    c.save()
    return buf.getvalue()


def xlsx() -> bytes:
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    sheets = {}
    for suffix, bname, cases, shifts in tables():
        ws = sheets.get(bname) or wb.create_sheet(bname[:30])
        if bname in sheets:
            ws.append([])
        ws.append([f"Operating Conditions - {bname}{suffix}"])
        ws.append([""] + [x for name, _, _ in cases for x in (name, "")])
        for lab, vals in rows(cases) + [(None, None)] + comp_rows(cases, shifts):
            ws.append([lab or ""] + list(vals or []))
        if bname in sheets:
            continue
        sheets[bname] = ws
        ws.append([])
        ws.append(["PSEUDO COMPONENT PROPERTIES"])
        for n, mw_, rho in PSEUDO:
            ws.append([f"PSEUDO {n} {mw_} {rho}"])
        ws.append([f"BAROMETER {BAROMETER} BAR A"])
        ws.append([NOTE])
        ws.append([])
        ws.append([f"MECHANICAL DATA - {bname}"])
        for left, right in CONSTRUCTION[bname]:
            ws.append([left, "", "", "", right])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
