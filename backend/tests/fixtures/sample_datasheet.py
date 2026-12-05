"""An invented client datasheet (project, client and every number made up) in the usual layout:
two bundles, cases with Stage 1 / Stage 2 columns, gauge pressures, dry standard flow, a gas analysis
with pseudo-components and their property table, vendor rows, and the site barometer.
Written as PDF (reportlab) and as Excel (openpyxl) so both readers are tested on the same content."""

from __future__ import annotations

import io

CASES = {
    "Main Bundle": [
        ("Case A - Design Summer", "Guarantee", [(5.0, 38.0, 21.0, 40.2, 24.6), (19.6, 45.0, 52.0, 39.4, 23.8)]),
        ("Case B - Normal Winter", "", [(5.0, 12.0, 20.5, 33.0, 22.0), (19.2, 45.0, 51.0, 32.6, 21.6)]),
        ("Case C - Turndown", "", [(5.0, 30.0, 18.0, 18.5, 24.6), (17.8, 45.0, 50.0, 18.1, 23.8)]),
    ],
    "Small Bundle": [
        ("Case D - Early Life", "", [(5.0, 35.0, 16.0, 9.5, 24.6), (15.7, 45.0, 49.0, 9.4, 23.8)]),
    ],
}
# (P1 barg, T1 °C, P2 barg, flow MMSCFD dry, MW) per stage; Case B states a wrong MW on purpose (the check must flag it)
GAS = {  # mol % per stage (same for every case), water and two pseudo-components included
    "Stage 1": {"H2S": 0.20, "CO2": 3.10, "Nitrogen": 0.90, "Methane": 68.00, "Ethane": 11.00, "Propane": 8.30, "i-Butane": 1.60,
                "n-Butane": 3.00, "i-Pentane": 0.90, "n-Pentane": 0.80, "n-Hexane": 0.50, "H2O": 1.20, "PSEUDO C7*": 0.40, "PSEUDO C8*": 0.10},
    "Stage 2": {"H2S": 0.20, "CO2": 3.20, "Nitrogen": 0.95, "Methane": 70.10, "Ethane": 11.20, "Propane": 7.90, "i-Butane": 1.40,
                "n-Butane": 2.50, "i-Pentane": 0.70, "n-Pentane": 0.60, "n-Hexane": 0.35, "H2O": 0.75, "PSEUDO C7*": 0.25, "PSEUDO C8*": 0.10},
}
PSEUDO = [("C7*", 98.0, 730.0), ("C8*", 109.0, 748.0)]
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
    """The datasheet as (label, [value per column]) rows, None = blank row, str values = headings."""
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


def comp_rows(cases):
    out = [("COMPOSITION", ["Stage 1", "Stage 2"] * len(cases))]
    for k in GAS["Stage 1"]:
        out.append((f"{k} Mol %", [GAS["Stage 1"][k], GAS["Stage 2"][k]] * len(cases)))
    return out


def pdf() -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    for bname, cases in CASES.items():
        for table in ("cond", "comp"):
            y = H - 50
            c.setFont("Helvetica-Bold", 9)
            c.drawString(40, y, "WORKED EXAMPLE PLANT - COMPRESSOR DATASHEET (INVENTED)")
            y -= 16
            c.drawString(40, y, f"Operating Conditions - {bname}" if table == "cond" else f"Gas analysis - {bname}")
            y -= 18
            c.setFont("Helvetica", 7)
            x0, dx = 250, 300 / (2 * len(cases))
            for i, (name, sub, _) in enumerate(cases):
                c.drawCentredString(x0 + dx * (2 * i + 0.5) + dx / 2, y, name)
                if sub:
                    c.drawCentredString(x0 + dx * (2 * i + 0.5) + dx / 2, y - 9, sub)
            y -= 22
            for lab, vals in (rows(cases) if table == "cond" else comp_rows(cases)):
                c.drawString(40, y, lab)
                for j, v in enumerate(vals or []):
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
    for bname, cases in CASES.items():
        ws = wb.create_sheet(bname[:30])
        ws.append([f"Operating Conditions - {bname}"])
        ws.append([""] + [x for name, _, _ in cases for x in (name, "")])
        for lab, vals in rows(cases) + [(None, None)] + comp_rows(cases):
            ws.append([lab or ""] + list(vals or []))
        ws.append([])
        ws.append(["PSEUDO COMPONENT PROPERTIES"])
        for n, mw, rho in PSEUDO:
            ws.append([f"PSEUDO {n} {mw} {rho}"])
        ws.append([f"BAROMETER {BAROMETER} BAR A"])
        ws.append([NOTE])
        ws.append([])
        ws.append([f"MECHANICAL DATA - {bname}"])
        for left, right in CONSTRUCTION[bname]:
            ws.append([left, "", "", "", right])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
