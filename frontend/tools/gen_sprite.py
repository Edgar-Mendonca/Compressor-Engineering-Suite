# The CentriForge icon sprite: the one icon source. It writes the <symbol>s into frontend/index.html between the
# <!-- sprite:begin --> and <!-- sprite:end --> markers, so the app has them inline (<use href="#i-name">).
# Edit the icons HERE and run it again (python frontend/tools/gen_sprite.py); do not edit index.html by hand.
# Style (FAMILY §7): 24x24, stroke currentColor 1.7, round caps/joins, at most one light fill (--icf = --sky),
# green only for pass, red only for fail, amber #F2B233 for the one highlight.
import math, os

F = 'style="fill:var(--icf)"'          # the one light fill
AMB = 'style="fill:#F2B233;stroke:none"'
GRN, RED, AMS = "#2E9D57", "#C0392B", "#B7791F"

def p(d, extra=""): return f'<path d="{d}" {extra}/>'
def c(x, y, r, extra=""): return f'<circle cx="{x}" cy="{y}" r="{r}" {extra}/>'
def r(x, y, w, h, extra="", rx=0): return f'<rect x="{x}" y="{y}" width="{w}" height="{h}"' + (f' rx="{rx}"' if rx else "") + f' {extra}/>'
def dia(x, y, s=2.4): return p(f"M{x} {y-s}l{s} {s}-{s} {s}-{s}-{s}z", AMB)
def t(x, y, s, txt, size=5.6): return f'<text x="{x}" y="{y}" font-family="IBM Plex Mono,Consolas,monospace" font-weight="700" font-size="{size}" text-anchor="middle" style="fill:currentColor;stroke:none">{txt}</text>'
def f2(v): return f"{v:.2f}".rstrip("0").rstrip(".")

def impeller_front(cx=12, cy=12, rh=3.2, rt=9.6, n=7, sweep=55):
    out = []
    for k in range(n):
        a0 = math.radians(k * 360 / n - 90)
        a1 = a0 - math.radians(sweep)             # backswept against rotation (rotation ccw)
        am = a0 - math.radians(sweep * 0.3)
        rm = (rh + rt) / 2
        x0, y0 = cx + rh * math.cos(a0), cy + rh * math.sin(a0)
        x1, y1 = cx + rt * math.cos(a1), cy + rt * math.sin(a1)
        xm, ym = cx + rm * 1.02 * math.cos(am), cy + rm * 1.02 * math.sin(am)
        out.append(f"M{f2(x0)} {f2(y0)}Q{f2(xm)} {f2(ym)} {f2(x1)} {f2(y1)}")
    return "".join(out)

ICONS = {}
G = {}  # group of each icon
def add(group, name, body, title):
    ICONS[name] = (body, title); G[name] = group

# ---------------- Commands ----------------
add("Commands", "new", p("M6 3h8l4 4v14H6z", F) + p("M14 3v4h4") + p("M12 11v6M9 14h6"), "New project")
add("Commands", "open", p("M3 19V5h6l2 2h7v3") + p("M3 19l3-9h15l-3 9z", F), "Open")
add("Commands", "save", p("M4 3h13l3 3v15H4z", F) + p("M8 3v5h8V3") + r(7, 13, 10, 8, 'style="fill:var(--bg2)"'), "Save")
add("Commands", "saveas", p("M3 3h11l3 3v4") + p("M3 3v16h8") + p("M6.5 3v4h6V3") + p("M13.5 21l.8-3.2 5.6-5.6 2.4 2.4-5.6 5.6z", F), "Save As")
add("Commands", "undo", p("M9 14L4 9l5-5") + p("M4 9h10.5a5.5 5.5 0 0 1 0 11H11"), "Undo")
add("Commands", "redo", p("M15 14l5-5-5-5") + p("M20 9H9.5a5.5 5.5 0 0 0 0 11H13"), "Redo")
add("Commands", "print", p("M6 9V3h12v6") + p("M6 18H3V9h18v9h-3", F) + r(7, 14, 10, 7, 'style="fill:var(--bg2)"') + c(17.5, 11.5, .6), "Print")
add("Commands", "pdf", p("M5 3h9l5 5v13H5z", F) + p("M14 3v5h5") + t(12, 17.6, 0, "PDF", 5.4), "Save as PDF")
add("Commands", "run", p("M7 4.5v15L19 12z", F), "Run all")
add("Commands", "run-stage", p("M3.5 6v12l8.5-6z", F) + p("M14 19h3v-4.5h3.5V10"), "Run stage")
add("Commands", "check", p("M4 6.5l1.5 1.5 3-3M4 12.5l1.5 1.5 3-3") + p("M11 7h9M11 13h9M11 19h9") + p("M4.3 17.3l3.4 3.4M7.7 17.3l-3.4 3.4"), "Checks")
add("Commands", "case", r(3, 5, 18, 14, F, 1) + p("M6 9.5h6M6 12.5h6M6 15.5h4") + dia(17, 12, 2.4), "Operating case")
add("Commands", "bundle", r(7, 3, 14, 11, F, 1) + p("M5 6v10h14") + p("M3 9v10h14"), "Bundle")
add("Commands", "import", p("M3 14v6h18v-6") + p("M12 3v11") + p("M8 10l4 4 4-4") + p("M6.5 17h11", 'style="stroke:var(--icf)"'), "Import")
add("Commands", "export", p("M3 14v6h18v-6") + p("M12 14V3") + p("M8 7l4-4 4 4"), "Export")
add("Commands", "step3d", p("M12 3l8 4.5v9L12 21l-8-4.5v-9z") + p("M4 7.5l8 4.5 8-4.5L12 3z", F) + p("M12 12v9"), "STEP 3D model")
add("Commands", "stl", p("M3 19L8 5l6 9 7-6-2 11z", F) + p("M8 5l-1 14M14 14L3 19M14 14l-7 5M14 14l5 5M14 14l7-6M7 19h12"), "STL mesh")
add("Commands", "dxf", p("M5 3h9l5 5v13H5z") + p("M14 3v5h5") + c(9.5, 11.5, 2.3, F) + p("M6 11.5h7M9.5 8v7", 'stroke-dasharray="1.2 1.4" stroke-width="1"') + t(12, 19.4, 0, "DXF", 4.6), "DXF drawing")
add("Commands", "png", r(3, 4, 18, 16, "", 1) + p("M3 17l5.5-5.5 4 4 2.5-2.5L21 19", "") + p("M3 17l5.5-5.5 4 4 2.5-2.5L20.5 18.5V20H3z", F + ' stroke="none"') + c(16, 8.5, 1.8, AMB), "Save picture (PNG)")
add("Commands", "zoom", c(10.5, 10.5, 6.5, F) + p("M15.5 15.5L21 21") + p("M10.5 7.5v6M7.5 10.5h6"), "Zoom")
add("Commands", "search", c(10.5, 10.5, 6.5) + p("M15.5 15.5L21 21"), "Tell me / search")
add("Commands", "theme", c(12, 12, 8.5) + p("M12 3.5a8.5 8.5 0 0 1 0 17z", 'style="fill:currentColor"'), "Theme")
add("Commands", "help", c(12, 12, 9, F) + p("M9.4 9.3a2.7 2.7 0 1 1 3.8 2.5c-.8.4-1.2.9-1.2 1.8v.6") + c(12, 17.2, .5, 'style="fill:currentColor"'), "Help")
add("Commands", "ai", p("M10 3.5l1.6 4.9 4.9 1.6-4.9 1.6L10 16.5l-1.6-4.9L3.5 10l4.9-1.6z", F) + p("M18 14.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"), "AI Link")
gear = []
for k in range(8):
    a = math.radians(k * 45)
    gear.append(f"M{f2(12+6.3*math.cos(a))} {f2(12+6.3*math.sin(a))}L{f2(12+9*math.cos(a))} {f2(12+9*math.sin(a))}")
add("Commands", "settings", c(12, 12, 6.3, F) + p("".join(gear), 'stroke-width="2.6"') + c(12, 12, 2.4, 'style="fill:var(--bg2)"'), "Options")
add("Commands", "home", p("M3 11l9-7.5 9 7.5") + p("M5.5 9.5V20h13V9.5", F) + p("M10 20v-5.5h4V20"), "Home")
add("Commands", "updates", p("M20 12a8 8 0 1 1-2.4-5.7") + p("M20 4v5h-5") + p("M12 8v6.5M9.3 12l2.7 2.7 2.7-2.7"), "Updates")
add("Commands", "axes", p("M5 3v16h16") + p("M5 3L3.5 5M5 3l1.5 2M21 19l-2-1.5M21 19l-2 1.5") + p("M9 15v1.5M13 15v1.5M17 15v1.5M8 15H7.5M8 11H7.5M8 7H7.5", 'stroke-width="1.2"'), "Axes")
add("Commands", "legend", r(3, 4, 18, 16, "", 1) + p("M6 9h3M6 15h3", 'stroke-width="2.6"') + p("M12 9h6M12 15h6"), "Legend")
add("Commands", "gridlines", r(3, 3, 18, 18, F, 1) + p("M9 3v18M15 3v18M3 9h18M3 15h18", 'stroke-width="1.1"'), "Gridlines")
add("Commands", "units", r(2.5, 8, 19, 8, F, 1) + p("M6 8v3M9.5 8v4.5M13 8v3M16.5 8v4.5M20 8v3", 'stroke-width="1.3"'), "Units")

# ---------------- Views ----------------
add("Views", "v-setup", r(4, 3, 16, 18, F, 1) + p("M8 8h8M8 12h8M8 16h4") + c(17.5, 17.5, 3.5, 'style="fill:#F2B233"'), "Setup")
add("Views", "v-dashboard", r(3, 3, 8, 8, F) + r(13, 3, 8, 5) + r(13, 10, 8, 11) + r(3, 13, 8, 8) + p("M14.5 18a2.5 2.5 0 0 1 5 0") + p("M17 18l1.3-1.6"), "Dashboard")
add("Views", "v-basis", p("M5 3h14v14H5z", F) + p("M8 7h8M8 10.5h8M8 14h5") + p("M8.5 21l3.5-4 3.5 4z", 'style="fill:currentColor"') , "Design basis")
add("Views", "v-import", p("M3 3h8l2 2v11H3z", F) + p("M6 7.5h4M6 10.5h4M6 13.5h2") + p("M13 12h4.5M15.5 10l2 2-2 2") + r(17.5, 6, 4, 14) + p("M17.5 10h4M17.5 14h4", 'stroke-width="1.2"'), "Datasheet import")
add("Views", "v-gas", r(7.5, 7, 9, 14.5, F, 4.5) + p("M10 7V4.5h4V7M14 5.5h3.5") + p("M10.5 13.5h3M10.5 16.5h3", 'stroke-width="1.3"'), "Gas")
add("Views", "v-cases", p("M5 3h13v18H5z", F) + p("M5 3a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2") + p("M18 6h2.5v3H18M18 11h2.5v3H18") + p("M8 8h7M8 12h7M8 16h4"), "Case book")
cells = "".join(r(3.5 + i * 6, 3.5 + j * 6, 5, 5, F if (i, j) == (1, 1) else "", 0.8) for i in range(3) for j in range(3))
add("Views", "v-allcases", cells, "All cases")
add("Views", "v-thermo", p("M4 3v17h17") + p("M6.5 19C7 10 10 5.5 13.5 5.5S19.5 11 20 19", F) + p("M9 16l7-7", 'stroke-dasharray="0.1 2.6" stroke-width="2"') + c(16, 9, 1.3, 'style="fill:currentColor"'), "Thermodynamics")
add("Views", "v-map", p("M3 3v18h18") + p("M7 18C8 13 9 8.5 10.5 5") + p("M8 16c4 0 8-1 11.5-3M8.8 12c3.5 0 7-.8 10.2-2.5M9.6 8.3c3 0 6-.6 8.6-2", 'stroke-width="1.4"') + dia(14.6, 11.4, 2.3), "Selection & maps")
add("Views", "v-datasheet", r(3, 3, 18, 18, "", 1) + r(3, 3, 18, 4, F) + p("M10 7v14M15.5 7v14M3 11.5h18M3 16h18", 'stroke-width="1.2"'), "Performance datasheet")
add("Views", "v-material", p("M2.5 8h5l2 2.5h5l2-2.5h5v8h-5l-2-2.5h-5l-2 2.5h-5z", F) + p("M12 3v3M12 18v3", 'stroke-width="1.3"'), "Materials")
add("Views", "v-impeller", c(12, 12, 9.6, F) + p(impeller_front(n=6, rh=3.6, sweep=60), 'stroke-width="1.5"') + c(12, 12, 3.6, 'style="fill:var(--bg2)"') + c(12, 12, 1, 'style="fill:currentColor"'), "Impellers")
# cyclic sector with a mesh
sec = "M12 20L5 6.5A11 11 0 0 1 19 6.5z"
add("Views", "v-fea", p("M12 21L2.3 7.1A17 17 0 0 1 21.7 7.1z", F) + p("M12 21V4M7.4 14.4a8 8 0 0 1 9.2 0M4.8 10.3a13 13 0 0 1 14.4 0M12 13l-4.6 1.4M12 13l4.6 1.4M12 8l-7.2 2.3M12 8l7.2 2.3", 'stroke-width="1.1"') + c(12, 17.8, 1.3, 'style="fill:#F2B233;stroke:none"'), "Impeller FEA")
add("Views", "v-cfd", p("M3 9c5 0 8-2 8-6h7c0 10-6 16-15 16z", F + ' stroke="none"') + p("M3 9c5 0 8-2 8-6M3 19c9 0 15-6 15-16") + p("M3 14c7 0 11.5-4 11.5-11", 'stroke-width="1.2" stroke-dasharray="2 1.8"') + p("M12.5 5l2-2 2 2", 'stroke-width="1.4"') + p("M2 21.5h20", 'stroke-width="1.2" stroke-dasharray="4 1.5 1 1.5"'), "CFD-lite")
add("Views", "v-rotor", p("M2 12h20") + r(6.5, 5, 2.4, 14, F, .6) + r(10.8, 5, 2.4, 14, F, .6) + r(15.1, 5, 2.4, 14, F, .6) + r(2.5, 10, 2.6, 4) + r(18.9, 10, 2.6, 4), "Rotor & thrust")
pads = "".join(f'<path d="M{f2(12+8.2*math.cos(math.radians(a-28)))} {f2(12+8.2*math.sin(math.radians(a-28)))}A8.2 8.2 0 0 1 {f2(12+8.2*math.cos(math.radians(a+28)))} {f2(12+8.2*math.sin(math.radians(a+28)))}" stroke-width="2.4"/>' for a in (45, 135, 225, 315))
add("Views", "v-bearing", c(12, 12, 10.2) + pads + c(12.6, 12.7, 5, F) + c(12.6, 12.7, 1.1, 'style="fill:currentColor"'), "Bearings & seals")
add("Views", "v-shoptest", p("M2.5 10h19") + r(9.2, 4.5, 5.6, 11, F, .8) + p("M4 18l2.5-6 2.5 6zM15 18l2.5-6 2.5 6z") + p("M2.5 21h19") + c(12, 6.8, 1.1, 'style="fill:#F2B233;stroke:none"'), "Shop tests")
add("Views", "v-lateral", p("M3 3v18h18") + p("M3 21L17 3M3 21l18-11", 'stroke-width="1.2"') + p("M3 15.5c6-.3 12-.9 18-1.7M3 8.6c6-.3 12-.8 18-1.6") + c(12.3, 14.9, 1.4, 'style="fill:#F2B233;stroke:none"'), "Lateral (Campbell)")
add("Views", "v-torsion", r(2.5, 6, 4, 12, F, .8) + r(17.5, 6, 4, 12, F, .8) + p("M6.5 12h1.5l1.3-3.5 1.8 7 1.8-7 1.8 7 1.3-3.5h1.5"), "Torsional train")
add("Views", "v-transient", p("M3 3v18h18") + p("M5 7h4l1.5 9 1.5-5 1.5 3 1.5-2 1.5 1h3.5", "") + p("M5 7h4l1.5 9 1.5-5 1.5 3 1.5-2 1.5 1h3.5V21H5z", F + ' stroke="none" opacity=".6"'), "Transients & anti-surge")
add("Views", "v-lube", p("M12 2.5c3 4 5 6.6 5 9a5 5 0 0 1-10 0c0-2.4 2-5 5-9z", F) + p("M3 20h18") + p("M5 17v3M19 17v3", 'stroke-width="1.3"') + p("M10 12.5a2 2 0 0 0 2 2", 'stroke-width="1.3"'), "Lube oil & piping")
add("Views", "v-drawing", r(2.5, 4, 19, 16, "", .5) + r(4.5, 6, 15, 12, "", 0) + r(13, 14.5, 6.5, 3.5, F) + p("M6.5 11h5M7.5 8.5v5M10.5 8.5v5", 'stroke-width="1.2"'), "Drawings")
add("Views", "v-model3d", p("M5 9.5v8c0 1.7 3.1 3 7 3s7-1.3 7-3v-8", F) + p("M5 9.5c0-1.7 3.1-3 7-3s7 1.3 7 3-3.1 3-7 3-7-1.3-7-3z") + p("M9.5 6.8V3.5h5v3.3") + p("M8.5 3.5h7", 'stroke-width="2"'), "3D model")
add("Views", "v-verify", r(4.5, 4, 15, 17.5, F, 1) + r(8.5, 2.5, 7, 3.5, 'style="fill:var(--bg2)"', .8) + p("M7.5 10.5l1.4 1.4 2.6-2.6M7.5 16l1.4 1.4 2.6-2.6") + p("M13.5 11h3M13.5 16.5h3"), "Verification")
add("Views", "v-report", p("M5 3h10l4 4v14H5z") + p("M15 3v4h4") + r(8, 11, 8, 6, F) + p("M9 15.5l2.2-2 1.8 1.2 2.2-2.4", 'stroke-width="1.3"') + p("M8 8h4"), "Report")
add("Views", "v-mrt", p("M4 14a8 8 0 0 1 16 0", F) + p("M12 14l4-4.5") + c(12, 14, 1.2, 'style="fill:currentColor"') + p("M3 19.5c1.5-2 3-2 4.5 0s3 2 4.5 0 3-2 4.5 0 3 2 4.5 0", 'stroke-width="1.4"'), "Mechanical running test")
add("Views", "v-ptc10", p("M15 18.5h5V5H4v13.5h5") + p("M9 15.5v6l6 1.5v-9z", F) + r(9.5, 3, 5, 4, 'style="fill:var(--bg2)"') + p("M10.5 6l1-2 1 2 1-2", 'stroke-width="1.1"') + p("M18.5 12l1.5-2 1.5 2M2.5 10l1.5 2 1.5-2", 'stroke-width="1.3"'), "Performance test (PTC 10)")
add("Views", "v-optimise", p("M3 3v18h18") + p("M5.5 6c2 9.5 4.5 11.5 7.5 11.5S18.5 13 20 7") + p("M13 17.5v3", 'stroke-dasharray="1 1.6" stroke-width="1.2"') + dia(13, 17.5, 2.4), "Optimisation")
add("Views", "v-theory", p("M12 6c-2-1.4-5-2-8.5-2v14c3.5 0 6.5.6 8.5 2 2-1.4 5-2 8.5-2V4C17 4 14 4.6 12 6z", F) + p("M12 6v14") + p("M5.8 9h4M5.8 12h4M14.2 9h4M14.2 12h2.5", 'stroke-width="1.2"'), "Theory handbook")

# ---------------- Status ----------------
add("Status", "pass", c(12, 12, 9, f'style="stroke:{GRN};fill:none"') + p("M7.8 12.3l2.8 2.8 5.6-5.8", f'style="stroke:{GRN}" stroke-width="2"'), "Pass")
add("Status", "warn", p("M12 3.5l9.5 16.5h-19z", f'style="stroke:{AMS};fill:#F2B233" fill-opacity=".35"') + p("M12 9.5v5", f'style="stroke:{AMS}" stroke-width="2"') + c(12, 17.3, .9, f'style="fill:{AMS};stroke:none"'), "Warning")
add("Status", "fail", c(12, 12, 9, f'style="stroke:{RED};fill:none"') + p("M8.6 8.6l6.8 6.8M15.4 8.6l-6.8 6.8", f'style="stroke:{RED}" stroke-width="2"'), "Fail")
add("Status", "provisional", c(12, 12, 9, f'style="stroke:{AMS}" stroke-dasharray="2.6 2.4"') + p("M12 7.5V12l3 2", f'style="stroke:{AMS}"'), "Provisional")

# ---------------- Datum links (the app's glyph, small, with a send arrow) ----------------
arrow = p("M15 3h6v6M21 3l-6.5 6.5", 'stroke-width="1.6"')
add("Datum links", "to-plot", p("M3 5v16h16") + p("M5.5 18c3-.5 5-4 7-7s3.5-3.5 5-3.8", "") + c(7.5, 16.5, 1.2, F) + c(10.5, 14.2, 1.2, F) + c(13.5, 11.3, 1.2, F) + arrow, "Send to Datum Plot")
add("Datum links", "to-mesh", p("M10 5L3 18l11.5 2z", F) + p("M10 5l7 9-2.5 6M3 18l14-4", 'stroke-dasharray=""') + arrow.replace("M15 3h6v6M21 3l-6.5 6.5", "M16 3h5v5M21 3l-4 4"), "Send to Datum Mesh")
add("Datum links", "to-schema", p("M3 9a3 3 0 0 1 6 0v8a3 3 0 0 1-6 0z", F) + p("M9 16.5h5") + c(16.5, 16.5, 3) + p("M16.5 13.5H21") + arrow.replace("M15 3h6v6M21 3l-6.5 6.5", "M15 3h6v6M21 3l-5 5"), "Send to Datum Schema")
add("Datum links", "to-calc", p("M3 13l2-1 3 6 3.5-12H21", "") + p("M13.5 9.5l4.5 5M18 9.5l-4.5 5", 'stroke-width="1.4"') + p("M9 21h6", 'style="stroke:var(--icf)" stroke-width="2"') + p("M17 3h4v4M21 3l-3.5 3.5", 'stroke-width="1.5"'), "Send to Datum Calc")
add("Datum links", "to-sim", r(9, 8, 8, 7, F, 1) + c(5, 11.5, 2) + p("M7 11.5h2M17 11.5h3v7H5v-5") + p("M15 2.5h6v6M21 2.5l-5 5", 'stroke-width="1.5"'), "Send to Datum Sim")

out = ['<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true">',
       '<!-- Generated by frontend/tools/gen_sprite.py: edit the generator, not this block. 24x24, stroke currentColor 1.7, round caps/joins, one light fill var(--icf). -->']
for name, (body, title) in ICONS.items():
    out.append(f'<symbol id="i-{name}" viewBox="0 0 24 24" data-group="{G[name]}" data-title="{title}"><g fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{body}</g></symbol>')
out.append("</svg>")
here = os.path.dirname(os.path.abspath(__file__))
index = os.path.join(here, "..", "index.html")
html = open(index, encoding="utf-8").read()
a, b = "<!-- sprite:begin -->", "<!-- sprite:end -->"
if a not in html or b not in html:
    raise SystemExit("index.html has no sprite markers")
html = html[:html.index(a) + len(a)] + "\n    " + "\n    ".join(out) + "\n    " + html[html.index(b):]
open(index, "w", encoding="utf-8").write(html)
print(len(ICONS), "icons written to index.html")
