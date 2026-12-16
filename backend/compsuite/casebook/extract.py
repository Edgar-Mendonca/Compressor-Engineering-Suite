"""Read operating cases from a client datasheet laid out the usual way.

The layout this reads (API-style datasheets, process simulation summaries, most client Excel sheets):

- a header row naming the sections of each case ("Stage 1  Stage 2  Stage 1  Stage 2 ..."), with the case
  names written above each group of section columns, and the bundle (rotor) named in a title line;
- below it, one row per quantity: a label with its unit on the left ("PRESSURE (BAR g)", "TEMPERATURE (°C)",
  "MMSCFD (1.013 BAR & 15 °C DRY)") and one value per column;
- "INLET CONDITIONS" / "DISCHARGE CONDITIONS" sub-headings telling which pressure or temperature a row is;
- gas analysis tables in the same column layout, with pseudo-components and a pseudo-component property table;
- the site barometer, for gauge pressures.

Every value keeps the page and box it came from so the review screen can show it. Rows with numbers that
match nothing are returned as "unused" so the user can map them; the mapping is remembered for that client.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from compsuite.casebook.tokens import Page, Tok
from compsuite.core.model import BookCase, Bundle, CaseBook, Nozzle, PseudoComponent, SectionCase

# ------------------------------------------------------------------ labels
_BULLETS = "●○■□△▲◆◇•▪◦"


def norm_label(s: str) -> str:
    s = s.strip().lstrip(_BULLETS).strip()
    s = re.sub(r"^\d{1,3}\s+(?=\D)", "", s)          # leading row number
    s = s.strip().lstrip(_BULLETS).strip()
    return re.sub(r"\s+", " ", s).lower()


def num(text: str) -> float | None:
    t = text.strip().replace("−", "-").replace("–", "-")
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", t):
        t = t.replace(",", "")
    elif re.fullmatch(r"-?\d+,\d+", t):
        t = t.replace(",", ".")
    try:
        return float(t) if re.fullmatch(r"-?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?", t) else None
    except ValueError:
        return None


# (field, label pattern). Order matters: specific before general. Fields starting with "vendor." go to the vendor values.
RULES: list[tuple[str, str]] = [
    ("vendor.flow_std", r"(mmscfd|mmscmd|scfm|sm3|nm3).*vendor"),
    ("vendor.mass_flow_kg_h", r"(weight|mass)\s*flow.*vendor"),
    ("inlet_flow_am3_h", r"(inlet|actual|suction)\s*(vol\w*)?\s*flow|am3|acfm"),
    ("vendor.recycle_flow_kg_h", r"recycle\s*flow"),
    ("vendor.phi", r"flow\s*coefficient"),
    ("vendor.psi", r"head\s*coefficient"),
    ("vendor.surge_flow_m3_h", r"surge\s*(flow|point|capacity)"),
    ("vendor.turndown_pct", r"turn\s*-?down"),
    ("vendor.head_kj_kg", r"polytropic\s*head|\bhead\b.*(kj|n\.?m|j/kg|ft)"),
    ("vendor.eta_p_pct", r"polytropic\s*eff"),
    ("vendor.power_kw", r"gas\s*(power|hp|kw)"),
    ("vendor.train_power_kw", r"(train|brake|shaft)\s*(bhp|hp|power)|\bbhp\b"),
    ("vendor.speed_rpm", r"^speed\b|\bspeed\s*\(?rpm"),
    ("flow_std", r"mmscfd|mmscmd|scfm|\bsm3|\bnm3|standard\s*(vol\w*)?\s*flow|std\.?\s*flow"),
    ("mass_flow", r"(weight|mass)\s*flow"),
    ("mw", r"molecular\s*weight|\bmol\.?\s*wt\b|^mw\b"),
    ("z", r"compressibility|^z\b|\(z\d?\)"),
    ("k", r"cp\s*/\s*cv|isentropic\s*exp|\bk\s*value"),
    ("pressure", r"pressure"),
    ("temperature", r"temperature|\btemp\b"),
]
_SKIP = r"differential|settle|relief|barometer|rise|ratio|design|max\.?\s*allow|mawp|test"

COMPONENTS: list[tuple[str, str]] = [
    ("H2S", r"h2s|hydrogen\s*sul"), ("CO2", r"co2|carbon\s*dioxide"), ("CO", r"co\b|carbon\s*monoxide"),
    ("N2", r"n2\b|nitrogen"), ("O2", r"o2\b|oxygen"), ("H2O", r"h2o|water"), ("H2", r"h2\b|hydrogen"),
    ("Ar", r"argon|\bar\b"), ("He", r"helium|\bhe\b"),
    ("CH4", r"methane|c1\b|ch4"), ("C2H6", r"ethane|c2\b|c2h6"), ("C3H8", r"propane|c3\b|c3h8"),
    ("iC4H10", r"i-?\s*butane|iso-?\s*butane|i-?c4"), ("nC4H10", r"n-?\s*butane|n-?c4|^butane"),
    ("iC5H12", r"i-?\s*pentane|iso-?\s*pentane|neo-?\s*pentane|i-?c5"), ("nC5H12", r"n-?\s*pentane|n-?c5|^pentane"),
    ("nC6H14", r"n-?\s*hexane|^hexane|n?-?c6\b"), ("nC7H16", r"n-?\s*heptane|^heptane|n-?c7\b"),
    ("nC8H18", r"n-?\s*octane|^octane|n-?c8\b"),
]

FIELDS = {  # what the review screen offers when mapping an unknown row
    "suction_pressure": "Suction pressure", "suction_temperature": "Suction temperature", "discharge_pressure": "Discharge pressure",
    "discharge_temperature": "Discharge temperature", "flow_std": "Standard flow", "mass_flow": "Mass flow", "mw": "Molecular weight",
    "z1": "Compressibility Z1", "k1": "Cp/Cv k1", "inlet_flow_am3_h": "Inlet volume flow Am³/h",
    "vendor.power_kw": "Vendor gas power kW", "vendor.head_kj_kg": "Vendor polytropic head kJ/kg", "vendor.eta_p_pct": "Vendor polytropic efficiency %",
    "vendor.speed_rpm": "Vendor speed rpm", "vendor.surge_flow_m3_h": "Vendor surge flow m³/h", "vendor.turndown_pct": "Vendor turndown %",
    "vendor.train_power_kw": "Vendor train power kW", "vendor.recycle_flow_kg_h": "Vendor recycle flow kg/h",
    "vendor.phi": "Vendor flow coefficient φ", "vendor.psi": "Vendor head coefficient ψ", "ignore": "Ignore this row",
}
PER_CASE = {"vendor.train_power_kw", "vendor.speed_rpm"}


def pressure_unit(lab: str) -> tuple[str, bool]:
    """(unit, sure). Gauge or absolute from the label; bar without a or g is taken as absolute and flagged."""
    s = lab.replace(" ", "").replace("(", "").replace(")", "")
    for pat, u in [("kpag", "kPa(g)"), ("kpaa", "kPa(a)"), ("kpa", "kPa(a)"), ("mpag", "MPa(g)"), ("mpa", "MPa(a)"), ("psig", "psig"), ("psia", "psia"),
                   ("barg", "barg"), ("bara", "bara"), ("bar,g", "barg"), ("bar.g", "barg"), ("bar-g", "barg"), ("bar.a", "bara")]:
        if pat in s:
            return u, True
    return "bara", False


def temperature_unit(lab: str) -> str:
    s = lab.replace(" ", "")
    if re.search(r"°f|degf|\(f\)|of\)", s):
        return "°F"
    if re.search(r"\(k\)|kelvin", s):
        return "K"
    return "°C"


def flow_unit(lab: str) -> str | None:
    s = lab.replace(" ", "")
    for pat, u in [("mmscfd", "MMSCFD"), ("mmscmd", "MMSCMD"), ("nm3/h", "Nm3/h"), ("sm3/h", "Sm3/h"), ("kg/s", "kg/s"),
                   ("kg/h", "kg/h"), ("lb/h", "lb/h")]:
        if pat in s:
            return u
    return None


# ------------------------------------------------------------------ tables
@dataclass
class Col:
    label: str
    x0: float
    x1: float

    @property
    def xc(self):
        return (self.x0 + self.x1) / 2


@dataclass
class Table:
    page: int
    header_line: int
    bundle: str
    group: str
    cases: list[dict] = field(default_factory=list)   # {name, key, cols: [Col], left, right}
    label_limit: float = 0.0
    spacing: float = 0.0


_SEC = re.compile(r"^(stage|section|sect\.?|stg\.?)\s*(\d+|[ivx]+)$", re.I)


def section_columns(ln: list[Tok]) -> list[Col]:
    cols, i = [], 0
    while i < len(ln):
        t = ln[i]
        if _SEC.match(t.text.strip()):
            cols.append(Col(t.text.strip().title(), t.x0, t.x1))
        elif t.text.lower().rstrip(".") in ("stage", "section", "stg", "sect") and i + 1 < len(ln) and re.fullmatch(r"\d+|[ivxIVX]+", ln[i + 1].text):
            cols.append(Col(f"{t.text.title()} {ln[i + 1].text}", t.x0, ln[i + 1].x1))
            i += 1
        i += 1
    return cols


_TITLE_STOP = re.compile(r"operating conditions|all data|to be completed|gas analysis|mol\s*%|weight\s*%|information|applicable", re.I)


def _case_key(name: str, index: int) -> str:
    m = re.search(r"case\s*[-#:]?\s*(\w+)", name, re.I)
    if m:
        return "case " + m.group(1).lower()
    m = re.search(r"\b(rated|normal|turndown|minimum|maximum|max|min|guarantee|design|start-?up|settle-?out)\b", name, re.I)
    return m.group(1).lower() if m else f"#{index}"


def _bundle(page: Page, upto: int) -> tuple[str, str]:
    for ln in reversed(page.lines[:upto]):
        txt = " ".join(t.text for t in ln)
        m = re.search(r"(?:operating\s*conditions\s*[-–:]?\s*)?([^:]*?bundle)\s*[-–]?\s*(.*)$", txt, re.I)
        if m:
            name = re.split(r"\s*[-–:]\s*", re.sub(r"^[\W\d]+", "", m.group(1)).strip())[-1].strip()
            group = m.group(2).strip(" -–()")
            return name[:60] or "Bundle 1", group[:30]
    return "Bundle 1", ""


def find_table(page: Page, li: int, cols: list[Col], prev: Table | None = None) -> Table:
    first = cols[0].label
    groups: list[list[Col]] = []
    for c in cols:
        if not groups or c.label == first:
            groups.append([c])
        else:
            groups[-1].append(c)
    xs = [c.xc for c in cols]
    spacing = (xs[-1] - xs[0]) / max(len(xs) - 1, 1)
    bundle, group = _bundle(page, li + 1)
    tb = Table(page.index, li, bundle, group, spacing=spacing,
               label_limit=cols[0].x0 - (2 if page.kind == "excel" else spacing * 0.45))
    for k, g in enumerate(groups):
        left = tb.label_limit if k == 0 else (groups[k - 1][-1].x1 + g[0].x0) / 2
        right = (g[-1].x1 + groups[k + 1][0].x0) / 2 if k + 1 < len(groups) else g[-1].x1 + spacing * 0.6
        tb.cases.append({"cols": g, "left": left, "right": right, "name": ""})
    # case names: up to 6 lines above the header, inside each case's span
    above = []
    for ln in reversed(page.lines[max(0, li - 9):li]):
        txt = " ".join(t.text for t in ln)
        inside = [t for t in ln if t.xc >= tb.label_limit]
        if re.search(r"gas\s*handled|gas\s*properties|^\W*service", norm_label(" ".join(t.text for t in ln if t.xc < tb.label_limit))):
            continue
        if _TITLE_STOP.search(txt) and not inside:
            break
        if _TITLE_STOP.search(" ".join(t.text for t in inside)) or section_columns(ln) or (sum(num(t.text) is not None for t in inside) >= 2 and sum(num(t.text) is not None for t in inside) > 0.6 * len(inside)):
            break
        above.insert(0, inside)
    if not any(t for ln in above for t in ln) and prev is not None and len(prev.cases) == len(tb.cases):
        for c, p in zip(tb.cases, prev.cases):    # a second table under the first one: same cases
            c.update(name=p["name"], key=p["key"], group=p["group"])
        return tb
    for k, c in enumerate(tb.cases):
        words = [" ".join(t.text for t in ln if c["left"] <= t.xc < c["right"]) for ln in above]
        c["name"] = re.sub(r"\s+", " ", " ".join(w for w in words if w)).strip(" -") or f"Case {k + 1}"
        c["key"] = _case_key(c["name"], k)
        m = re.search(r"\bMW\s*([+-])\s*(\d+(?:\.\d+)?)", c["name"], re.I)
        c["group"] = tb.group or (f"MW{m.group(1)}{m.group(2)}" if m else "")
    return tb


# ------------------------------------------------------------------ result
@dataclass
class Found:
    bundle: str
    group: str
    case_key: str
    case_name: str
    section: int
    field: str
    value: float
    unit: str
    page: int
    box: list[float]
    label: str
    sure: bool = True


_NUMS = r"\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)*"
CONSTRUCTION = [  # field, pattern (group "v" = the value), kind
    ("vanes", rf"no\.?\s*(?:of\s*)?vanes\s*(?:ea\.?|each|per)?\s*impeller\w*\s*:?\s*(?P<v>{_NUMS})", "ints"),
    ("impellers_total", r"(?:no\.?|number)\s*(?:of\s*)?impellers?\s*:?\s*(?P<v>\d{1,2})\b", "int"),
    ("impeller_diameters_mm", rf"impellers?\s+(?:tip\s+)?dia(?:meter)?s?\.?\s*\(?mm\)?\s*:?\s*(?P<v>{_NUMS})", "floats"),
    ("shaft_diameters_impellers_mm", rf"dia(?:meter)?\.?\s*@\s*impellers?\s*\(?mm\)?\s*:?\s*(?P<v>{_NUMS})", "floats"),
    ("shaft_diameter_coupling_mm", r"dia(?:meter)?\.?\s*@\s*coupling\s*\(?mm\)?\s*:?\s*(?P<v>\d+(?:\.\d+)?)", "float"),
    ("critical_speeds_rpm", rf"(?:first|second|third|fourth|1st|2nd|3rd|4th)\s+critical\s*:?\s*(?P<v>{_NUMS})\s*rpm", "floats+"),
    ("casing_split", r"casing\s+split\s*:?\s*(?P<v>radial|horizontal|axial)", "text"),
    ("max_casing_capacity_am3_h", r"max(?:imum)?\.?\s*casing\s*capacity\s*\(?a?m3\s*/\s*hr?\)?\s*:?\s*(?P<v>\d[\d,]*(?:\.\d+)?)", "float"),
    ("settle_out_pressure_bara", r"settle[\s-]*out\s+pressure\D{0,80}?(?P<v>\d+(?:\.\d+)?)\s*(?P<u>barg|bara|bar\s*g|bar\s*a|bar)\b", "pressure"),
]
_NOZZLE = re.compile(r"^(?P<svc>(?:suction|discharge|inlet|outlet|side\s*stream)\b[^0-9]{0,40}?(?:\d(?:st|nd|rd|th)\s*(?:stage|section))?)\s*[-–]?\s*"
                     r"(?P<size>\d+(?:\.\d+)?)\s*(?:inch|in\b|\"|dn)\s*#?\s*(?P<rating>\d{3,4})?\s*(?P<facing>rf|rtj|ff)?\s*(?P<ori>top|bottom|side|up|down)?", re.I)


def construction_line(txt: str) -> list[tuple[str, object, str]]:
    """Construction data on one line (two-column lines give several): (field, value, matched text)."""
    out = []
    low = re.sub(r"^\d{1,3}\s+", "", txt.strip()).lstrip(_BULLETS + " ")
    for fld, pat, kind in CONSTRUCTION:
        for m in re.finditer(pat, low, re.I):
            raw = m.group("v")
            if kind == "text":
                out.append((fld, raw.lower(), m.group(0)))
                continue
            nums = [float(x.replace(",", "")) for x in re.split(r"\s*/\s*", raw) if x.strip()]
            if kind == "ints":
                v = [int(x) for x in nums]
            elif kind == "int":
                v = int(nums[0])
            elif kind in ("floats", "floats+"):
                v = nums
            elif kind == "float":
                v = nums[0]
            elif kind == "pressure":
                u = re.sub(r"\s", "", m.group("u").lower())
                v = {"value": nums[0], "gauge": u == "barg"}
            else:
                v = raw.lower()
            out.append((fld, v, m.group(0)))
    m = _NOZZLE.match(low)
    if m:
        out.append(("nozzles", {"service": re.sub(r"\s+", " ", m.group("svc")).strip(" -").lower().capitalize(), "size": m.group("size") + " in",
                                "rating": f"Class {m.group('rating')}" if m.group("rating") else "", "facing": (m.group("facing") or "").upper(),
                                "orientation": (m.group("ori") or "").title()}, m.group(0)))
    return out


@dataclass
class Result:
    book: CaseBook
    findings: list[dict]
    unused: list[dict]
    missing: list[dict]
    checks: list[dict]
    pages: list[dict]
    construction: list[dict] = field(default_factory=list)


def extract(pages: list[Page], learned: dict[str, str] | None = None) -> Result:
    learned = learned or {}
    found: list[Found] = []
    unused: list[dict] = []
    comps: list[tuple] = []          # (bundle, group, case_key, case_name, section, key, value, page, box, label)
    pseudo: dict[str, PseudoComponent] = {}
    barometer = None
    order: dict[tuple, list] = {}      # bundle -> [(group, key, name)] in reading order
    sections: dict[str, list[str]] = {}
    cons: list[dict] = []
    last_bundle = None
    for page in pages:
        text = page.text()
        if barometer is None:
            m = re.search(r"barometer\D{0,25}(\d+(?:\.\d+)?)\s*(mbar|bar|kpa|psi)?", text, re.I)
            if m:
                v = float(m.group(1))
                unit = (m.group(2) or "bar").lower()
                barometer = {"mbar": v / 1000, "bar": v, "kpa": v / 100, "psi": v * 0.0689476}[unit]
                if not 0.5 < barometer < 1.2:
                    barometer = None
        tb: Table | None = None
        block = ""
        props_mode = False
        for li, ln in enumerate(page.lines):
            cols = section_columns(ln)
            if len(cols) >= 2 or (len(cols) == 1 and page.kind == "excel"):
                tb = find_table(page, li, cols, tb)
                block = ""
                props_mode = False     # a new table ends a pseudo-component property table above it on the same page / sheet
                sections.setdefault(tb.bundle, [c.label for c in tb.cases[0]["cols"]])
                last_bundle = tb.bundle
                for c in tb.cases:
                    lst = order.setdefault(tb.bundle, [])
                    if (c["group"], c["key"]) not in [(g, k) for g, k, _ in lst]:
                        lst.append((c["group"], c["key"], c["name"]))
                continue
            txt = " ".join(t.text for t in ln)
            low = txt.lower()
            for fld_c, val, hit in construction_line(txt):
                cons.append({"bundle": last_bundle, "field": fld_c, "value": val, "page": page.index, "box": _box(ln), "label": hit.strip()})
            if re.search(r"ps(eu|ue)do", low) and "propert" in low:
                props_mode = True
            if props_mode:
                for m in re.finditer(r"ps(?:eu|ue)do\s+(\S.*?)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)", txt, re.I):
                    name = m.group(1).strip()
                    mw, rho = float(m.group(2)), float(m.group(3))
                    if 20 < mw < 2000:
                        pseudo[name] = PseudoComponent(name=name, mw=mw, liquid_density_kg_m3=rho if 300 < rho < 1300 else None)
                continue
            if tb is None:
                continue
            labtoks = [t for t in ln if t.x1 <= tb.label_limit + 2]
            label = " ".join(t.text for t in labtoks)
            lab = norm_label(label)
            vals = [(t, num(t.text)) for t in ln if t.xc > tb.label_limit and num(t.text) is not None]
            if re.search(r"(inlet|suction)\b.*conditions?|^(inlet|suction)$", lab):
                block = "in"
            elif re.search(r"(discharge|outlet)\b.*conditions?|^(discharge|outlet)$", lab):
                block = "out"
            if not vals or not lab:
                continue
            # which field
            fld, comp = learned.get(lab), None
            if fld == "ignore":
                continue
            if fld is None:
                core = re.sub(r"\s*\(?\s*(mol|mole)\s*(%|frac\w*)\)?\s*$", "", lab).strip()
                m = re.match(r"^pseudo\s+(.+)$", core)
                if m:
                    comp = "PS:" + re.sub(r"\s+", " ", label[label.lower().find("pseudo") + 6:]).strip()
                    comp = re.sub(r"\s*mol\s*%?$", "", comp, flags=re.I).strip()
                else:
                    for key, pat in COMPONENTS:
                        if re.match(rf"^({pat})", core) and len(core) <= 40:
                            comp = key
                            break
                if comp is None and not re.search(r"^total|^sum", lab):
                    for f, pat in RULES:
                        if re.search(pat, lab) and not (f in ("pressure", "temperature") and re.search(_SKIP, lab)):
                            fld = f
                            break
            if comp is None and fld is None:
                if not re.search(r"^total|^sum", lab) and sum(_locate(tb, t)[0] is not None for t, _ in vals) >= 2:
                    unused.append({"page": page.index, "label": label.strip(), "key": lab, "box": _box(labtoks or ln),
                                   "values": [v for _, v in vals][:12]})
                continue
            fld = _resolve(fld, lab, block) if fld else None
            if fld is None and comp is None:
                continue
            per_case = fld in PER_CASE
            if per_case:   # one value per case (e.g. centred under both stages) applies to every section of it
                hits = [_locate(tb, t)[0] for t, _ in vals]
                per_case = all(hits.count(h) <= 1 for h in hits if h is not None)
            for t, v in vals:
                ci, si = _locate(tb, t)
                if ci is None:
                    continue
                c = tb.cases[ci]
                box = [t.x0, t.top, t.x1, t.bottom]
                if comp:
                    comps.append((tb.bundle, c["group"], c["key"], c["name"], si, comp, v, page.index, box, label.strip()))
                    continue
                v2, unit, sure = _value(fld, v, lab)
                targets = range(len(c["cols"])) if per_case else [si]
                for s in targets:
                    found.append(Found(tb.bundle, c["group"], c["key"], c["name"], s, fld, v2, unit, page.index, box, label.strip(), sure))
    r = _build(found, comps, pseudo, barometer, order, sections, unused, pages)
    _apply_construction(r, cons)
    return r


def _apply_construction(r: Result, cons: list[dict]) -> None:
    """Construction findings to each bundle (lines before any bundle apply to all). The first value of a field wins, except
    nozzles and critical speeds, which collect. A bundle with an impeller count is set to rate the vendor's machine."""
    for b in r.book.bundles:
        c = b.construction
        for f in cons:
            if f["bundle"] not in (None, b.name):
                continue
            k, v = f["field"], f["value"]
            if k == "settle_out_pressure_bara":
                v = v["value"] + (r.book.barometer_bara if v["gauge"] else 0.0)
            if k == "nozzles":
                if v not in [n.model_dump() for n in c.nozzles]:
                    c.nozzles.append(Nozzle(**v))
            elif k == "critical_speeds_rpm":
                c.critical_speeds_rpm += [x for x in v if 300 < x < 100000 and x not in c.critical_speeds_rpm]
            elif getattr(c, k) in (None, "", []):
                setattr(c, k, v)
            else:
                continue
            c.source.setdefault(k, {"page": f["page"], "box": f["box"], "label": f["label"]})
            r.construction.append({**f, "bundle": b.name})
        if c.vanes and not c.impellers_total:
            c.impellers_total = len(c.vanes)
        if c.impellers_total:
            b.mode = "vendor"
            r.checks.append({"bundle": r.book.bundles.index(b), "case": None, "section": None, "status": "pass",
                             "text": f"{b.name}: vendor machine with {c.impellers_total} impellers read from the datasheet; the split per section "
                                     "follows the section heads until you set it"})


def _resolve(fld: str, lab: str, block: str) -> str | None:
    if fld in ("pressure", "temperature"):
        side = "in" if re.search(r"suction|inlet", lab) else "out" if re.search(r"discharge|outlet", lab) else block
        if not side:
            return None
        return f"{'suction' if side == 'in' else 'discharge'}_{fld}"
    if fld == "z":
        return "z1" if block != "out" and not re.search(r"discharge|outlet|z2|avg", lab) else None
    if fld == "k":
        return "k1" if block != "out" and not re.search(r"discharge|outlet|k2", lab) else None
    return fld


def _locate(tb: Table, t: Tok) -> tuple[int | None, int]:
    for ci, c in enumerate(tb.cases):
        if c["left"] <= t.xc < c["right"]:
            cols = c["cols"]
            si = min(range(len(cols)), key=lambda i: abs(cols[i].xc - t.xc))
            if abs(cols[si].xc - t.xc) > max(tb.spacing * 0.75, cols[si].x1 - cols[si].x0):
                return None, 0
            return ci, si
    return None, 0


def _value(fld: str, v: float, lab: str) -> tuple[float, str, bool]:
    if fld.endswith("pressure"):
        u, sure = pressure_unit(lab)
        return v, u, sure
    if fld.endswith("temperature"):
        return v, temperature_unit(lab), True
    if fld in ("flow_std", "vendor.flow_std"):
        u = flow_unit(lab) or "MMSCFD"
        return v, u, flow_unit(lab) is not None
    if fld in ("mass_flow", "vendor.mass_flow_kg_h"):
        u = flow_unit(lab) or "kg/h"
        f = {"kg/s": 3600.0, "lb/h": 0.45359237}.get(u, 1.0)
        return v * f, "kg/h", flow_unit(lab) is not None
    if fld == "vendor.head_kj_kg":
        s = lab.replace(" ", "")
        if re.search(r"n\.?m/kg|j/kg", s) and "kj" not in s:
            return v / 1000, "kJ/kg", True
        if "ft" in s:
            return v * 0.0029891, "kJ/kg", True
        return v, "kJ/kg", "kj" in s
    if fld == "vendor.eta_p_pct":
        return (v * 100 if v <= 1 else v), "%", True
    if fld in ("vendor.power_kw", "vendor.train_power_kw"):
        if re.search(r"\bhp\b|bhp", lab) and "kw" not in lab:
            return v * 0.7457, "kW", False
        return v, "kW", True
    if fld == "vendor.recycle_flow_kg_h":
        u = flow_unit(lab) or "kg/h"
        return v * {"kg/s": 3600.0, "lb/h": 0.45359237}.get(u, 1.0), "kg/h", True
    unit = {"mw": "kg/kmol", "inlet_flow_am3_h": "Am³/h", "vendor.speed_rpm": "rpm", "vendor.surge_flow_m3_h": "m³/h", "vendor.turndown_pct": "%"}.get(fld, "")
    return v, unit, True


def _box(toks: list[Tok]) -> list[float]:
    return [min(t.x0 for t in toks), min(t.top for t in toks), max(t.x1 for t in toks), max(t.bottom for t in toks)]


def _build(found, comps, pseudo, barometer, order, sections, unused, pages) -> Result:
    book = CaseBook(barometer_bara=barometer or 1.01325)
    where: dict[tuple, tuple[int, int]] = {}
    for bname, lst in order.items():
        names = sections.get(bname, ["Stage 1"])
        b = Bundle(name=bname, section_names=names)
        for g, k, name in lst:
            if (bname, g, k) in where:
                continue
            if k.startswith("#") and any(b2 == bname and g2 == g for b2, g2, _ in where):
                a = set(re.findall(r"[a-z0-9]+", name.lower())) - {"case", "mw", "summer", "winter"}
                if any(len(a & set(re.findall(r"[a-z0-9]+", c.name.lower()))) / max(len(a), 1) >= 0.5 for c in b.cases if c.group == g):
                    continue
            # a key seen first in a composition table may have a fuller name in the conditions table: keep the longest
            b.cases.append(BookCase(name=name, group=g, sections=[SectionCase() for _ in names]))
            where[(bname, g, k)] = (len(book.bundles), len(b.cases) - 1)
        book.bundles.append(b)

    words = lambda t: set(re.findall(r"[a-z0-9]+", t.lower())) - {"case", "mw", "summer", "winter"}

    def match(bname, g, k, name):
        if (bname, g, k) in where:
            return where[(bname, g, k)]
        best, score = (None, None), 0.0
        for (b2, g2, k2), loc in where.items():
            if b2 == bname and g2 == g:
                a, c = words(name), words(book.bundles[loc[0]].cases[loc[1]].name)
                j = len(a & c) / max(len(a | c), 1)
                if j > score:
                    best, score = loc, j
        return best if score >= 0.35 else (None, None)

    def sec(bname, g, k, si, name=""):
        bi, ci = match(bname, g, k, name)
        if bi is None:
            return None, None, None
        c = book.bundles[bi].cases[ci]
        while len(c.sections) <= si:
            c.sections.append(SectionCase())
        return bi, ci, c.sections[si]

    findings = []
    for f in found:
        bi, ci, s = sec(f.bundle, f.group, f.case_key, f.section, f.case_name)
        if s is None:
            continue
        ok = True
        if f.field.startswith("vendor."):
            name = f.field[7:]
            if name == "flow_std":
                name = "flow_std_" + f.unit.lower()
            s.vendor[name] = round(f.value, 6)
        elif f.field.endswith("_pressure"):
            if getattr(s, f.field) is not None:
                ok = False
            else:
                setattr(s, f.field, f.value)
                setattr(s, f.field + "_unit", f.unit)
        elif f.field.endswith("_temperature"):
            if getattr(s, f.field) is not None:
                ok = False
            else:
                setattr(s, f.field, f.value)
                s.temperature_unit = f.unit
        elif f.field == "flow_std":
            if s.flow_value is not None:
                ok = False
            else:
                s.flow_value, s.flow_unit = f.value, f.unit
                s.flow_basis = "dry" if re.search(r"\bdry\b", f.label, re.I) else "wet"
        elif f.field == "mass_flow":
            if s.mass_flow_kg_h is not None:
                ok = False
            else:
                s.mass_flow_kg_h = round(f.value, 6)
        elif f.field in ("mw", "z1", "k1", "inlet_flow_am3_h"):
            if getattr(s, f.field) is None:
                setattr(s, f.field, f.value)
            else:
                ok = False
        if ok:
            findings.append({"bundle": bi, "case": ci, "section": f.section, "field": f.field, "value": f.value, "unit": f.unit,
                             "page": f.page, "box": f.box, "label": f.label, "sure": f.sure})
    for bname, g, k, cname, si, key, v, page, box, label in comps:
        bi, ci, s = sec(bname, g, k, si, cname)
        if s is None:
            continue
        s.components[key] = v
        findings.append({"bundle": bi, "case": ci, "section": si, "field": f"gas.{key}", "value": v, "unit": "mol %",
                         "page": page, "box": box, "label": label, "sure": True})
    used = {k for b in book.bundles for c in b.cases for s in c.sections for k in s.components}
    book.pseudo = [p for n, p in pseudo.items() if "PS:" + n in used]
    for k in used:
        if k.startswith("PS:") and k[3:] not in pseudo:
            unused.append({"page": None, "label": f"Pseudo-component {k[3:]}: no molecular weight found", "key": "", "box": None, "values": []})
    for b in book.bundles:   # drop empty columns (e.g. a vendor-only extra case without data)
        for c in b.cases:
            for s in c.sections:
                s.components = {k: v for k, v in s.components.items() if v}
    from compsuite.casebook.convert import case_label, effective, missing as miss, mw_of
    for b in book.bundles:
        # Unique case names that keep the variant label: a datasheet that states the variant (MW+3 / MW-3) only in the page
        # title gives every variant column the base case's name; the label is added to the name, and any name still repeated
        # in the bundle is numbered.
        seen: dict[str, int] = {}
        for c in b.cases:
            c.name = case_label(c)
            k = c.name.lower()
            seen[k] = seen.get(k, 0) + 1
            if seen[k] > 1:
                c.name = f"{c.name} ({seen[k]})"
    missing, checks = [], []
    for bi, b in enumerate(book.bundles):
        for ci, c in enumerate(b.cases):
            for si, s in enumerate(c.sections):
                m = miss(s)
                if m:
                    missing.append({"bundle": bi, "case": ci, "section": si, "items": m})
                if "gas composition" in m and len(m) == 1:
                    note = effective(b, c, si)[1]
                    if note:
                        checks.append({"bundle": bi, "case": ci, "section": si, "status": "attention", "text": f"{c.name}: {note}"})
                tot = sum(s.components.values())
                where_s = f"{c.name} {c.group} · {b.section_names[si] if si < len(b.section_names) else si + 1}".replace("  ", " ")
                if s.components and abs(tot - 100) > 0.6:
                    checks.append({"bundle": bi, "case": ci, "section": si, "status": "attention", "text": f"{where_s}: composition adds up to {tot:.2f} mol % (normalised to 100 in the analysis)"})
                if s.components and s.mw:
                    book.pseudo and __import__("compsuite.thermo.pseudo", fromlist=["register"]).register(book.pseudo)
                    mw = mw_of(s.components)
                    if mw:
                        d = 100 * (mw - s.mw) / s.mw
                        checks.append({"bundle": bi, "case": ci, "section": si, "status": "pass" if abs(d) <= 1 else "attention",
                                       "text": f"{where_s}: MW from the composition {mw:.2f} vs datasheet {s.mw:.2f} ({d:+.1f} %)"})
    pinfo = [{"index": p.index, "name": p.name, "width": p.width, "height": p.height, "kind": p.kind,
              "used": any(f["page"] == p.index for f in findings)} for p in pages]
    if barometer is None:
        checks.append({"bundle": None, "case": None, "section": None, "status": "attention",
                       "text": "No site barometer found: 1.01325 bara used for gauge pressures. Set it on the review screen if the site is not at sea level."})
    seen, uniq = {}, []
    for u in unused:                 # one entry per label, with how often it appears
        k = u["key"] or u["label"]
        if k in seen:
            seen[k]["count"] += 1
        else:
            seen[k] = {**u, "label": re.sub(r"^\d{1,3}\s+", "", u["label"]).lstrip(_BULLETS + " "), "count": 1}
            uniq.append(seen[k])
    return Result(book, findings, uniq, missing, checks, pinfo)
