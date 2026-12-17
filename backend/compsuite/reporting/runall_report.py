"""Performance report for all cases (run-all) in Word, PDF and Excel, in the CentriForge style.

One list of blocks (headings, text, tables, figures) is written once and rendered to each format."""

from __future__ import annotations

import io
from datetime import date

from compsuite import __version__
from compsuite.casebook import datasheet as DS
from compsuite.core.model import Project


def _n(v, nd=1):
    if v is None or v == "":
        return "-"
    if isinstance(v, str):
        return v
    return f"{v:,.{nd}f}"


def section_map(sec: dict, units: str = "SI") -> bytes:
    """Combined map of one section: the design-case speed lines with surge and stonewall, and every case's operating point
    (each case at its own gas and suction conditions, so the points are approximate on the design-case lines)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fq, uq = (0.588578, "ACFM") if units == "US" else (1.0, "Am³/h")
    fh, uh = (334.553, "ft·lbf/lb") if units == "US" else (1.0, "kJ/kg")
    fig, ax = plt.subplots(figsize=(7.2, 4.0))
    d = next((c for c in sec["cases"] if c["is_design"] and c.get("map")), next((c for c in sec["cases"] if c.get("map")), None))
    if d:
        for ln in d["map"]["lines"]:
            ax.plot([p["q_am3_h"] * fq for p in ln["points"]], [p["head_kj_kg"] * fh for p in ln["points"]], color="#7d8a99", lw=1)
            p = ln["points"][-1]
            ax.annotate(f"{ln['speed_frac'] * 100:.0f} %", (p["q_am3_h"] * fq, p["head_kj_kg"] * fh), fontsize=7, color="#5b6878", xytext=(3, 0), textcoords="offset points")
        for k, ls, lab in (("surge_line", "--", "Surge"), ("stonewall_line", ":", "Stonewall")):
            ax.plot([p["q_am3_h"] * fq for p in d["map"][k]], [p["head_kj_kg"] * fh for p in d["map"][k]], ls, color="#b03a2e" if k == "surge_line" else "#5b6878", lw=1.2, label=lab)
    for i, c in enumerate(sec["cases"]):
        if c.get("q_am3_h") and c.get("head_kj_kg"):
            ax.plot(c["q_am3_h"] * fq, c["head_kj_kg"] * fh, "o" if c["feasible"] else "x", ms=6, color=f"C{i % 10}", label=c["case"][:34])
    ax.set_xlabel(f"Inlet volume flow {uq}")
    ax.set_ylabel(f"Polytropic head {uh}")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, loc="upper left", bbox_to_anchor=(1.01, 1.0), frameon=False)
    ax.set_title(f"{sec['bundle']} / {sec['section']} - speed lines of {d['case'] if d else '-'}", fontsize=9)
    b = io.BytesIO()
    fig.savefig(b, format="png", dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return b.getvalue()


def vendor_blocks(run: dict) -> list[tuple]:
    """0.7.5: the vendor comparison - tolerances with their basis, a summary per bundle and quantity, the worst deviations and the
    bundle (speed, train power) and rotor (MCS, trip, critical speeds) rows."""
    vc = run.get("vendor_comparison")
    if not vc or not vc["rows"]:
        return []
    pu = {"%": "%", "K": "K", "points": "pts"}
    out: list[tuple] = [("h2", "Comparison with the vendor"),
                        ("p", f"{vc['summary']['within']} of {vc['summary']['compared']} vendor values within tolerance. " + ". ".join(vc["notes"]) + "."),
                        ("table", ["Quantity", "Tolerance", "Basis"], [[t["item"], f"±{t['limit']:g} {'%' if t['kind'] == 'pct' else t['kind'].replace('pts', 'points')}",
                                                                       t["basis"]] for t in vc["tolerances"]])]
    for b in vc["bundles"]:
        sm = b["summary"]
        w = sm.get("worst")
        out.append(("p", f"{b['bundle']}: {sm['within']} of {sm['compared']} within tolerance"
                         + (f"; worst {w['item']} {w['diff']:+.1f} {pu.get(w['diff_unit'], w['diff_unit'])} ({w['case'] or 'rotor'}, {w['section']}, tolerance ±{w['limit']:g})" if w else "") + "."))
        out.append(("table", ["Quantity", "Within", "Mean |deviation|", "Worst", "Case / section"],
                    [[q["item"], f"{q['within']} / {q['n']}", "-" if q["mean_abs"] is None else f"{q['mean_abs']:.1f}",
                      "-" if not q["worst"] else f"{q['worst']['diff']:+.1f} {pu.get(q['worst']['diff_unit'], '')}",
                      "-" if not q["worst"] else f"{q['worst']['case'] or 'rotor'} / {q['worst']['section']}"] for q in sm["by_quantity"]]))
        bad = sorted((x for x in vc["rows"] if x["bundle_index"] == b["bundle_index"] and x["status"] != "pass"), key=lambda x: -(x.get("ratio") or 0))[:25]
        if bad:
            out.append(("table", ["Section", "Case", "Quantity", "CentriForge", "Vendor", "Deviation", "Tolerance", "Status"],
                        [[x["section"], x["case"] or "-", x["item"], _n(x["ours"], 1), _n(x["vendor"], 1),
                          "-" if x["diff"] is None else f"{x['diff']:+.1f} {pu.get(x['diff_unit'], '')}", f"±{x['limit']:g}", x["status"]] for x in bad]))
        for a in b.get("surge_anchor") or []:
            out.append(("p", f"Surge line {b['bundle']} / {a['section']}: {a['cases']} cases anchored on the vendor's surge points (scale {a['min']:.3f}-{a['max']:.3f}, "
                             f"map median {a['scale']:.3f}); cases without a vendor surge flow: {(a.get('fit') or {}).get('text', 'median')}."))
    return out


def blocks(project: Project, run: dict) -> list[tuple]:
    u = project.datasheet.units
    sm = run["summary"]
    out: list[tuple] = [
        ("h1", "1  Summary"),
        ("p", f"{project.name}. All cases of the case book run on CentriForge {__version__}: {sm['sections']} sections, {sm['cases']} cases, "
              f"{sm['feasible']} feasible, {sm['skipped']} not run for missing data; {sm['within']} of {sm['compared']} vendor values within the comparison limits. "
              "Preliminary engineering results - not a guarantee; vendor curves govern."),
        *[("p", "• " + n) for n in run["notes"]],
        ("table", ["Bundle / section", "Design case", "Impellers", f"Impeller {DS.unit_label('mm', u)}", "Design speed rpm", "Cases", "Feasible"],
         [[f"{s['bundle']} / {s['section']}", s.get("design_case", "-"), _n(s.get("machine", {}).get("stages"), 0),
           DS.show(s.get("machine", {}).get("impeller_diameter_mm"), "mm", u), _n(s.get("machine", {}).get("speed_rpm"), 0),
           str(len(s["cases"])), str(sum(c["feasible"] for c in s["cases"]))] for s in run["sections"]]),
    ]
    out += vendor_blocks(run)
    for bu in run.get("bundles", []):
        mc = bu.get("machine", {})
        bd = mc.get("bundle", {})
        out.append(("h2", f"{bu['bundle']}: one machine, one speed per case"))
        if mc:
            out.append(("p", f"{mc['configuration']}; {mc['speed_rpm']:,.0f} rpm ({bd.get('speed_from', '-')}); sized on {bd.get('design_case', '-')}; "
                             f"{'vendor machine rated' if bd.get('mode') == 'vendor' else 'CentriForge design'}. {bd.get('how', '')}."))
        if bu["cases"]:
            kw = DS.unit_label('kW', u)
            ls = lambda c, k: DS.show((c.get("losses") or {}).get(k), "kW", u)  # noqa: E731
            gear = (bu.get("train_power") or {}).get("gear")
            out.append(("table", ["Case", "Bundle speed rpm", "Speed %", "Set by", f"Gas power {kw}", f"Leakage {kw}", f"Seals {kw}", f"Bearings {kw}",
                                  f"Train power {kw}"] + ([f"At the driver {kw}"] if gear else []) + ["Status"],
                        [[c["case"], _n(c["speed_rpm"], 0), _n(c["speed_pct"]), c["governing_section"] or "-", ls(c, "gas_kw"), ls(c, "leak_kw"), ls(c, "seal_kw"),
                          ls(c, "bearing_kw"), DS.show(c["power_kw"], "kW", u)] + ([DS.show(c.get("driver_power_kw"), "kW", u)] if gear else [])
                         + ["pass" if c["feasible"] else "fail"] for c in bu["cases"]]))
            out.append(("p", "Train power at the compressor coupling = gas power + balance piston / division wall leakage compressed again (labyrinths at "
                             "twice the design clearance) + dry gas seal losses + bearing losses" + ("; at the driver adds the gear losses" if gear else "") + "."))
        for x in bu.get("checks", []):
            out.append(("p", f"{x['item']}: {x['text']}"))
    if run["checks"]:
        out += [("h2", "Checks"), ("table", ["Status", "Where", "Case", "Finding"],
                                    [[c["status"], c["where"], c["case"], c["text"]] for c in sorted(run["checks"], key=lambda c: ["fail", "attention", "review", "pass"].index(c["status"]))])]
    for n, s in enumerate(run["sections"], 2):
        out += [("h1", f"{n}  {s['bundle']} / {s['section']}")]
        if not s["cases"]:
            out.append(("p", "No case was run in this section."))
            continue
        mc = s["machine"]
        out.append(("p", f"Machine sized on {mc['design_case']}: {mc['stages']} impellers, {DS.show(mc['impeller_diameter_mm'], 'mm', u)} {DS.unit_label('mm', u)} impeller, "
                         f"{mc['speed_rpm']:,.0f} rpm design speed, tip speed {DS.show(mc['tip_speed_m_s'], 'm/s', u)} {DS.unit_label('m/s', u)}."))
        heads = ["Case", "MW", "k1", "Z1", f"Ps {DS.unit_label('bara', u)}", f"Ts {DS.unit_label('°C', u)}", f"Pd {DS.unit_label('bara', u)}", f"Flow {DS.unit_label('kg/h', u)}",
                 "Speed %", f"Head {DS.unit_label('kJ/kg', u)}", "ηp %", f"Power {DS.unit_label('kW', u)}", f"Td {DS.unit_label('°C', u)}", "Turndown %", "Status"]
        out.append(("table", heads, [[c["case"], _n(c["mw"], 2), _n(c.get("k1"), 3), _n(c.get("z1"), 3), DS.show(c["suction_bara"], "bara", u), DS.show(c["suction_c"], "°C", u),
                                      DS.show(c["discharge_req_bara"], "bara", u), DS.show(c["mass_flow_kg_h"], "kg/h", u), _n(c["speed_pct"]),
                                      DS.show(c["head_kj_kg"], "kJ/kg", u), _n(c["eta_p_pct"]), DS.show(c["power_kw"], "kW", u), DS.show(c["discharge_c"], "°C", u),
                                      _n(c["turndown_pct"]), "pass" if c["feasible"] else "fail"] for c in s["cases"]]))
        for c in s["cases"]:
            if c.get("gas_note"):
                out.append(("p", f"{c['case']}: {c['gas_note']}."))
        cmp = [[c["case"], x["item"], DS.show(x["ours"], x["unit"], u), DS.show(x["vendor"], x["unit"], u),
                "-" if x["diff"] is None else f"{x['diff']:+.1f} {x['diff_unit']}", f"±{x['limit']:g}", x["status"]] for c in s["cases"] for x in c["compare"]]
        if cmp:
            out += [("h2", "Comparison with the vendor"), ("table", ["Case", "Item", "CentriForge", "Vendor", "Difference", "Limit", "Status"], cmp)]
        if any(c.get("map") for c in s["cases"]):
            out.append(("fig", section_map(s, u), "Combined map: speed lines of the design case and the operating point of every case"))
        if s["skipped"]:
            out.append(("p", "Not run: " + "; ".join(f"{k['case']} (missing {', '.join(k['missing'])})" for k in s["skipped"])))
    out += [("h1", f"{len(run['sections']) + 2}  Datasheets")]
    for s in run["sections"]:
        for c in s["cases"]:
            try:
                d = DS.build(project, run, s["bundle_index"], s["section_index"], c["case"])
            except ValueError:
                continue
            out.append(("h2", f"{d['bundle']} / {d['section']} / {d['case']}"))
            out.append(("table", ["Line", "Unit", "Specified", "CentriForge", *d["vendors"]],
                        [[ln["label"], DS.unit_label(ln["unit"], u), DS.show(ln["specified"], ln["unit"], u), DS.show(ln["ours"], ln["unit"], u),
                          *[DS.show(v, ln["unit"], u) for v in ln["vendors"]]] for ln in d["lines"]]))
    return out


def _cols(head, rows, fs):
    """Column x positions on the A4 page from the longest text in each column (capped), squeezed to fit 0.86 of the width."""
    cw = fs * 0.52 / 595            # one character as a fraction of the page width
    lens = [min(max([len(str(h)) for h in [head[j]]] + [len(str(r[j])) for r in rows]), 48 if j == len(head) - 1 else 34) for j in range(len(head))]
    w = [n * cw + 0.012 for n in lens]
    k = min(1.0, 0.86 / sum(w))
    xs, x = [], 0.07
    for wi in w:
        xs.append(x)
        x += wi * k
    return xs, [max(4, int((wi * k - 0.008) / cw)) for wi in w]


def report_pdf(project: Project, run: dict) -> bytes:
    from matplotlib.backends.backend_pdf import PdfPages

    from compsuite.testing.drawings import Doc
    from compsuite.testing.mrt import cover_info, doc_info
    info = doc_info(project, "Performance report - all cases")
    buf = io.BytesIO()
    sm = run["summary"]
    with PdfPages(buf) as pdf:
        d = Doc(pdf, f"Compressor performance, all cases - CentriForge {__version__}", info)
        d.cover("Performance report - all cases", cover_info(project, info, [("Sections", str(sm["sections"])), ("Cases", str(sm["cases"]))]), None, None,
                [("Cases feasible", f"{sm['feasible']} / {sm['cases']}", "pass" if sm["feasible"] == sm["cases"] else "attention"),
                 ("Vendor values within limits", f"{sm['within']} / {sm['compared']}", "pass" if sm["within"] == sm["compared"] else "attention"),
                 ("Cases not run", str(sm["skipped"]), "attention" if sm["skipped"] else "pass")])
        for b in blocks(project, run):
            if b[0] == "h1":
                d.page(b[1])
            elif b[0] == "h2":
                d.heading(b[1])
            elif b[0] == "p":
                d.line(b[1], 7.8)
            elif b[0] == "table":
                fs = 6.2 if len(b[1]) > 8 else 6.8
                xs, cuts = _cols(b[1], b[2], fs)
                d.table(b[1], [[str(v)[:c] for v, c in zip(r, cuts)] for r in b[2]], xs, fs, 200)
            elif b[0] == "fig":
                h = 0.31
                if d.y - h < 0.07:
                    d.page("(continued)")
                d.line(b[2], 7.5, bold=True)
                d.image(b[1], [0.07, d.y - h, 0.86, h])
                d.y -= h + 0.015
        d.close()
    return buf.getvalue()


def report_docx(project: Project, run: dict) -> bytes:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.shared import Cm, Pt, RGBColor
    doc = Document()
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Cm(1.8)
    st = doc.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(9.5)
    info = dict(project.test_doc or {})
    hdr = sec.header.paragraphs[0]
    hdr.text = f"{project.name} - Performance report, all cases    {info.get('number', '')} Rev {info.get('rev', '0')}"
    hdr.runs[0].font.size = Pt(8)
    t = doc.add_heading("Performance report - all cases", 0)
    t.runs[0].font.color.rgb = RGBColor(0x0C, 0x1A, 0x2B)
    doc.add_paragraph(f"{project.name} · CentriForge {__version__} · {date.today().isoformat()}")
    colours = {"pass": RGBColor(0x1E, 0x7B, 0x34), "fail": RGBColor(0xB0, 0x3A, 0x2E), "attention": RGBColor(0xA8, 0x65, 0x0C), "review": RGBColor(0x5B, 0x68, 0x78)}
    for b in blocks(project, run):
        if b[0] == "h1":
            doc.add_heading(b[1], 1)
        elif b[0] == "h2":
            doc.add_heading(b[1], 2)
        elif b[0] == "p":
            doc.add_paragraph(b[1])
        elif b[0] == "fig":
            doc.add_picture(io.BytesIO(b[1]), width=Cm(17))
            cap = doc.add_paragraph(b[2])
            cap.runs[0].italic = True
        elif b[0] == "table":
            tb = doc.add_table(rows=1, cols=len(b[1]))
            tb.style = "Light Grid Accent 1"
            tb.alignment = WD_TABLE_ALIGNMENT.CENTER
            for j, h in enumerate(b[1]):
                tb.rows[0].cells[j].text = h
            for r in b[2]:
                cells = tb.add_row().cells
                for j, v in enumerate(r):
                    cells[j].text = str(v)
                    if v in colours:
                        run_ = cells[j].paragraphs[0].runs[0]
                        run_.text, run_.bold = {"pass": "OK", "fail": "Fail", "attention": "Check", "review": "Review"}[v], True
                        run_.font.color.rgb = colours[v]
            fs = Pt(7 if len(b[1]) > 8 else 8)
            for row in tb.rows:
                for c in row.cells:
                    for p in c.paragraphs:
                        for r_ in p.runs:
                            r_.font.size = fs
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def report_xlsx(project: Project, run: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.drawing.image import Image as XImage
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    bold, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0C1A2B")

    def sheet(ws, head, rows):
        ws.append(head)
        for c in ws[ws.max_row]:
            c.font, c.fill = bold, fill
        for r in rows:
            ws.append(r)
        for i, h in enumerate(head, 1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = max(10, min(40, len(str(h)) + 4))
        ws.freeze_panes = "A2"
    ws = wb.active
    ws.title = "Cases"
    keys = [("bundle", "Bundle", ""), ("section", "Section", ""), ("case", "Case", ""), ("mw", "MW", "kg/kmol"), ("suction_bara", "Suction pressure", "bara"),
            ("suction_c", "Suction temperature", "°C"), ("discharge_req_bara", "Discharge pressure required", "bara"), ("discharge_bara", "Discharge pressure reached", "bara"),
            ("mass_flow_kg_h", "Mass flow", "kg/h"), ("q_am3_h", "Inlet flow", "Am³/h"), ("speed_rpm", "Speed", "rpm"), ("speed_pct", "Speed", "%"),
            ("head_kj_kg", "Polytropic head", "kJ/kg"), ("eta_p_pct", "Polytropic efficiency", "%"), ("gas_power_total_kw", "Gas power (with leakage and seals)", "kW"), ("power_kw", "Section power (with bearing share)", "kW"),
            ("discharge_c", "Discharge temperature", "°C"), ("surge_flow_am3_h", "Surge flow", "Am³/h"), ("turndown_pct", "Turndown", "%"), ("feasible", "Feasible", "")]
    sheet(ws, [f"{h} {u}".strip() for _k, h, u in keys],
          [[s["bundle"] if k == "bundle" else s["section"] if k == "section" else (float(c[k]) if isinstance(c.get(k), (int, float)) and not isinstance(c.get(k), bool) else
            ("yes" if c[k] else "no") if isinstance(c.get(k), bool) else c.get(k)) for k, _h, _u in keys] for s in run["sections"] for c in s["cases"]])
    sheet(wb.create_sheet("Vendor comparison"), ["Bundle", "Section", "Case", "Item", "Unit", "CentriForge", "Vendor", "Difference", "Unit of difference", "Tolerance", "Status"],
          [[x["bundle"], x["section"], x["case"], x["item"], x["unit"], x["ours"], x["vendor"], x["diff"], x["diff_unit"], x["limit"], x["status"]]
           for x in (run.get("vendor_comparison") or {}).get("rows", [])])
    sheet(wb.create_sheet("Checks"), ["Status", "Where", "Case", "Finding"], [[c["status"], c["where"], c["case"], c["text"]] for c in run["checks"]])
    sheet(wb.create_sheet("Maps"), ["Bundle", "Section", "Case", "Speed %", "Inlet flow Am³/h", "Head kJ/kg", "Efficiency %", "Pressure ratio", "Power kW"],
          [[s["bundle"], s["section"], c["case"], ln["speed_frac"] * 100, p["q_am3_h"], p["head_kj_kg"], p["eta_p"] * 100, p["pressure_ratio"], p["power_kw"]]
           for s in run["sections"] for c in s["cases"] for ln in (c.get("map") or {}).get("lines", []) for p in ln["points"]])
    u = project.datasheet.units
    for s in run["sections"]:
        if not s["cases"]:
            continue
        ws = wb.create_sheet(f"DS {s['bundle'][:12]} {s['section'][:10]}"[:31].replace("/", "-"))
        for c in s["cases"]:
            d = DS.build(project, run, s["bundle_index"], s["section_index"], c["case"])
            ws.append([f"{d['bundle']} / {d['section']} / {d['case']}"])
            ws.cell(ws.max_row, 1).font = Font(bold=True, size=12)
            ws.append(["Line", "Unit", "Specified", "CentriForge", *d["vendors"]])
            for cell in ws[ws.max_row]:
                cell.font, cell.fill = bold, fill
            for ln in d["lines"]:
                ws.append([ln["label"], DS.unit_label(ln["unit"], u), DS.show(ln["specified"], ln["unit"], u), DS.show(ln["ours"], ln["unit"], u),
                           *[DS.show(v, ln["unit"], u) for v in ln["vendors"]]])
            ws.append([])
        for col, w in zip("ABCDEFGH", (30, 12, 14, 14, 14, 14, 14, 14)):
            ws.column_dimensions[col].width = w
        if any(c.get("map") for c in s["cases"]):
            img = XImage(io.BytesIO(section_map(s, u)))
            img.width, img.height = 640, 355
            ws.add_image(img, "J2")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
