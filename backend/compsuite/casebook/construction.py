"""Construction data of the vendor's machine (0.7.5): reading it from the datasheet's construction / mechanical / materials pages,
mapping it to the analysis inputs, and handing it to the analysis when the bundle rates the vendor's machine.

Reading. API 617-style mechanical datasheets are two-column forms. Each half carries component headings ("IMPELLERS:",
"SHAFT", "BALANCE PISTON:", "CASING:", "DIAPHRAGMS:", "LABYRINTHS:", "BEARINGS ...", "WEIGHTS (KG):") followed by rows that
belong to them ("MATERIAL ...", "NO. 7 DIAMETERS ...", "TYPE ..."). A line is therefore split at the gap that separates the two
halves, and each half keeps its own current heading, so a "MATERIAL" row is given to the component above it in the same half.
Critical speeds under a torsional heading are not lateral critical speeds and are left out of the lateral list.

Use. In vendor mode (the bundle rates the vendor's machine) the values the datasheet states replace the CentriForge estimates:
materials (mapped to the materials database), maximum continuous and trip speed (as % of the rated speed), the balance-piston and
shaft diameters, the end seal and journal bearing type, the rotor weight (check), the impeller diameters and vane counts per
impeller, and, in the geometry, the casing split, MAWP and maximum design temperature. Every replacement is listed
(construction_use) so the hand-over notes and the calculation records name it; every value stays editable.
"""

from __future__ import annotations

import re

from compsuite.casebook.tokens import Page, Tok

BULLETS = "●○■□△▲◆◇•▪◦"
_ON = "●■▲◆"           # a ticked box / filled bullet
_NUM = r"\d[\d,]*(?:\.\d+)?"
_NUMS = r"\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)*"


def _f(s: str) -> float:
    s = s.strip()
    return float(s.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s) else s.replace(",", "."))


def _nums(s: str) -> list[float]:
    return [float(x) for x in re.split(r"\s*/\s*", s) if x.strip()]


# ------------------------------------------------------------------ units
def pressure_bar(v: float, unit: str, default_gauge: bool) -> tuple[float, bool | None]:
    """(value in bar, gauge?) of a pressure; None = the unit does not say gauge or absolute (the caller's default applies)."""
    u = re.sub(r"[\s().]", "", (unit or "").lower())
    f = 1.0
    if "kg/cm2" in u or "kgf/cm2" in u:
        f = 0.980665
    elif "mpa" in u:
        f = 10.0
    elif "kpa" in u:
        f = 0.01
    elif "psi" in u:
        f = 0.0689476
    g = True if u.endswith("g") else False if u.endswith("a") and not u.endswith("pa") else None
    if u.endswith("pa") and u not in ("mpa", "kpa"):
        g = None
    return v * f, (default_gauge if g is None else g)


def temperature_c(v: float, unit: str) -> float:
    u = (unit or "").lower().replace(" ", "")
    if re.search(r"°f|degf|\(f\)|^f$|of\b", u):
        return (v - 32) / 1.8
    if re.search(r"\(k\)|^k$|kelvin", u):
        return v - 273.15
    return v


# ------------------------------------------------------------------ line layout
def segments(page: Page, ln: list[Tok]) -> list[tuple[int, list[Tok]]]:
    """The halves of a two-column form line: [(column 0 / 1, tokens)]. A line is split at its widest gap whose right side starts
    near the middle of the page (PDF) or after at least one empty column in the right half (Excel)."""
    w = page.width or 1.0
    best, gbest = None, 0.0
    for i in range(1, len(ln)):
        g = ln[i].x0 - ln[i - 1].x1
        ok = (g >= 100 and ln[i].x0 >= 0.4 * w) if page.kind == "excel" else (g >= 6 and 0.49 * w <= ln[i].x0 <= 0.57 * w)
        if ok and g > gbest:
            best, gbest = i, g
    if best is None:
        right = ln[0].x0 >= (0.4 if page.kind == "excel" else 0.49) * w
        return [(1 if right else 0, ln)]
    return [(0, ln[:best]), (1, ln[best:])]


def _clean(s: str) -> str:
    s = re.sub(r"^\d{1,3}\s+(?=\D)", "", s.strip())
    return re.sub(r"\s+", " ", s.strip().lstrip(BULLETS).strip())


def _ticked(s: str) -> str | None:
    """The option after a ticked box ("○ STEEL BACKED ● COPPER BACKED" -> "copper backed"); None when there is no box."""
    if not re.search(f"[{BULLETS}]", s):
        return None
    m = re.search(rf"[{_ON}]\s*([^{BULLETS}]+)", s)
    return m.group(1).strip().lower() if m else ""


_COMPONENTS = r"(impellers?|shaft(?:\s+sleeves?)?|balance\s+(?:piston|drum)|casing|inner\s+casing|diaphragms?|labyrinths?|guide\s+vanes?|" \
              r"bearings?(?:\s+and\s+bearing\s+housings?)?|thrust\s+collar|shaft\s+seals?|seals?|weights?|coupling|rotor|" \
              r"(?:lateral|torsional)\s+critical\s+speeds?|speeds?)"
_SUBS = ("labyrinth", "sleeve", "seal", "bearing")      # headings whose bare sub-labels name a part of them


def _heading(raw: str, alone: bool) -> str | None:
    """A component heading in one half of a line, as its name; None if the half is not a heading."""
    s = raw.strip()
    bullet = s[:1] in BULLETS
    t = _clean(s)
    if not t or re.search(r"\d", t) or len(t) > 60:
        return None
    name = re.sub(r"\s*\(.*?\)\s*", " ", t).strip(" :").lower()
    if re.fullmatch(r"notes?|general\s+notes?|remarks?", name):
        return "notes"
    colon = t.endswith(":") or re.search(r":\s*[" + BULLETS + "]", s) is not None
    if colon:
        name = re.split(r"\s*:", t)[0]
        name = re.sub(r"\s*\(.*?\)\s*", " ", name).strip().lower()
        return name if 0 < len(name.split()) <= 5 else None
    if re.fullmatch(_COMPONENTS, name) and (bullet or alone):
        return name
    if bullet and len(name.split()) <= 4 and re.fullmatch(r"[a-z .&/-]+", name) and re.search(_COMPONENTS, name):
        return name
    return None


# ------------------------------------------------------------------ rules on one half-line
_PUNIT = r"(?P<u>bar\s*\(?[ga]\)?|barg|bara|bar|kg/cm2\s*\(?[ga]?\)?|kgf/cm2\s*\(?[ga]?\)?|psi[ga]?|kpa\s*\(?[ga]?\)?|mpa\s*\(?[ga]?\)?)"
RULES: list[tuple[str, str, str]] = [   # field, pattern (group v = value, u / u0 = unit), kind
    ("mcs_rpm", rf"\b(?:max(?:imum)?\.?\s*cont(?:inuous|\.)?(?:\s*speed)?|mcs)\s*(?:\(\s*rpm\s*\))?\s*:?\s*(?P<v>{_NUM})\s*(?P<u>rpm)?", "rpm"),
    ("trip_rpm", rf"\btrip(?:\s*speed)?\s*(?:\(\s*rpm\s*\))?\s*:?\s*(?P<v>{_NUM})\s*(?P<u>rpm)?", "rpm"),
    ("mawp_barg", rf"\b(?:max(?:imum)?\.?\s*allow(?:able|\.)?\s*(?:working\s*)?press(?:ure|\.)?|mawp)\s*(?:\((?P<u0>[^)]*)\))?\s*:?\s*(?P<v>{_NUM})\s*{_PUNIT}?", "pg"),
    ("hydrotest_barg", rf"\bhydro(?:static)?(?:\s*test)?(?:\s*press(?:ure|\.)?)?\s*(?:\((?P<u0>[^)]*)\))?\s*:?\s*(?P<v>{_NUM})\s*{_PUNIT}?", "pg"),
    ("relief_set_barg", rf"\b(?:relief\s*valve|psv)\s*(?:set\s*)?(?:pt\.?|point|press(?:ure|\.)?)?\s*(?:\((?P<u0>[^)]*)\))?\s*:?\s*(?P<v>{_NUM})\s*{_PUNIT}?", "pg"),
    ("bearing_span_mm", rf"\bbearing\s*span\s*(?:\((?P<u0>mm|in|inch)\))?\s*:?\s*(?P<v>{_NUM})\s*(?:mm)?", "dia"),
    ("journal_diameter_mm", rf"\bjournal\s*(?:shaft\s*)?dia(?:meter|\.)?\s*(?:\((?P<u0>mm|in|inch)\))?\s*:?\s*(?P<v>{_NUM})", "dia"),
    ("coupling_hub_mass_kg", rf"\bhub\s*(?:weight|mass)\s*(?:\(?kg\)?)?\s*:?\s*(?P<v>{_NUM})", "float"),
    ("relief_set_barg_per_section", rf"\brelief\s*valve\s*set\s*press(?:ures?|\.)?\s+for\s+.{{0,60}}?\b(?:are|:)\s*"
                                    rf"(?P<v>{_NUM}\s*(?:barg|bar\s*g|bar)?(?:\s*(?:,|and|&|/)\s*{_NUM}\s*(?:barg|bar\s*g|bar)?)+)", "pgl"),
    ("settle_out_pressure_bara", rf"\bsettl(?:e|ing)[\s-]*out\s+press(?:ure|\.)?.{{0,80}}?(?P<v>{_NUM})\s*{_PUNIT}(?![a-z])", "pa"),
    ("max_design_temperature_c", r"\bmax(?:imum)?\.?\s*(?:allow(?:able|\.)?|design)\s*(?:metal\s*|casing\s*)?temp(?:erature|\.)?\s*(?:\((?P<u0>[^)]*)\))?\s*:?\s*"
                                 r"(?P<s>[-−–])?(?P<v>\d+(?:\.\d+)?)\s*(?P<u>°\s*[cf]|℃|℉|deg\.?\s*[cf]\b)?", "t"),
    ("mdmt_c", r"\b(?:min(?:imum|\.)?\s*(?:design\s*)?metal\s*(?:design\s*)?temp(?:erature|\.)?|mdmt)\s*(?:\((?P<u0>[^)]*)\))?\s*:?\s*(?:shall\s+be\s+|is\s+)?"
               r"(?P<s>\(\s*-\s*\)|[-−–])?\s*(?P<v>\d+(?:\.\d+)?)\s*(?P<u>°\s*[cf]|℃|℉|deg\.?\s*[cf]\b)?", "t"),
    ("h2s_mol_pct", rf"\bh2s\b[^0-9]{{0,40}}?(?P<v>{_NUM})\s*(?P<u>ppm\w*|%\s*mol\w*|mol\w*\s*%|%)", "conc"),
    ("chlorides_ppm", rf"\bchlorides?\b(?:\s*ions?)?[^0-9]{{0,40}}?(?P<v>{_NUM})\s*(?P<u>ppm\w*|mg\s*/\s*l\b|mg\s*/\s*kg)", "conc"),
    ("vanes", rf"no\.?\s*(?:of\s*)?vanes\s*(?:ea\.?|each|per)?\s*impeller\w*\s*:?\s*(?P<v>{_NUMS})", "ints"),
    ("impeller_diameters_mm", rf"(?:no\.?|number)\s*(?:of\s*impellers?\s*)?(?P<n>\d{{1,2}})\s+dia(?:meter)?s?\.?\s*(?:\((?P<u0>mm|in|inch)\))?\s*:?\s*(?P<v>{_NUMS})", "diams"),
    ("impeller_diameters_mm", rf"impellers?\s+(?:tip\s+)?dia(?:meter)?s?\.?\s*(?:\((?P<u0>mm|in|inch)\))?\s*:?\s*(?P<v>{_NUMS})", "diams"),
    ("impellers_total", r"(?:no\.?|number)\s*(?:of\s*)?impellers?\s*:?\s*(?P<v>\d{1,2})\b", "int"),
    ("shaft_diameters_impellers_mm", rf"dia(?:meter)?\.?\s*@\s*impellers?\s*\(?mm\)?\s*:?\s*(?P<v>{_NUMS})", "floats"),
    ("shaft_diameter_coupling_mm", r"dia(?:meter)?\.?\s*@\s*coupling\s*\(?mm\)?\s*:?\s*(?P<v>\d+(?:\.\d+)?)", "float"),
    ("balance_piston_diameter_mm", rf"balance\s*(?:piston|drum)\s*dia(?:meter)?\.?\s*(?:\((?P<u0>mm|in|inch)\))?\s*:?\s*(?P<v>{_NUM})", "dia"),
    ("critical_speeds_rpm", rf"(?:first|second|third|fourth|1st|2nd|3rd|4th)\s+critical\s*(?:speed)?\s*:?\s*(?P<v>{_NUMS})\s*(?:rpm|cpm)", "crit"),
    ("casing_split", r"casing\s+split\s*:?\s*(?P<v>.*)$", "split"),
    ("max_casing_capacity_am3_h", r"max(?:imum)?\.?\s*casing\s*capacity\s*\(?a?m3\s*/\s*hr?\)?\s*:?\s*(?P<v>\d[\d,]*(?:\.\d+)?)", "float"),
    ("end_seal_type", r"\b(?:shaft\s*end\s*seals?|end\s*seals?|seal)\s*type\s*:?\s*(?P<v>(?!note)[a-z][a-z /-]*[a-z])", "seal"),
    ("end_seal_type", r"\b(?P<v>(?:tandem|double|single|triple)\s+(?:dry\s+gas|gas|oil(?:\s+film)?|labyrinth)\s+seals?)\b", "seal"),
    ("bearing_journal_type", r"\b(?:radial|journal)\s*bearings?\s*(?:type)?\s*:?\s*(?P<v>tilting[\s-]*pad|plain(?:\s*sleeve)?|sleeve|lemon|multi[\s-]*lobe|fixed[\s-]*pad|magnetic)", "text"),
    ("bearing_thrust_type", r"\bthrust\s*bearings?\s*(?:type)?\s*:?\s*(?P<v>tilting[\s-]*pad|tapered[\s-]*land|fixed[\s-]*pad|magnetic)", "text"),
    ("weights_kg", rf"\b(?P<k>rotor|bundle|upper\s*(?:casing|case)(?:\s*half)?|compressor|total\s*shipping|max(?:imum|\.)?\s*for\s*maintenance)\s*weight\s*"
                   rf"(?:\((?P<u0>kg|lb)\))?\s*:?\s*(?P<v>{_NUM})", "weight"),
]
_NOZZLE = re.compile(r"^(?P<svc>(?:suction|discharge|inlet|outlet|side\s*stream)\b[^0-9]{0,40}?(?:\d(?:st|nd|rd|th)\s*(?:stage|section))?)\s*[-–]?\s*"
                     r"(?P<size>\d+(?:\.\d+)?)\s*(?:inch|in\b|\"|dn)\s*#?\s*(?P<rating>\d{3,4})?\s*(?P<facing>rf|rtj|ff)?\s*(?P<ori>top|bottom|side|up|down)?", re.I)
_MAT = re.compile(r"^(?P<pre>(?:[a-z.]+\s+){0,4}?)(?:material|matl|moc)\b\.?\s*:?\s*(?P<v>.*)$", re.I)
_MAT_STOP = re.compile(r"^(?:selection|of\b|shall|is\b|for\b|certification|inspection|requisition|class\b|test|and\b|to\b|compliance)", re.I)
_MAT_CUT = re.compile(r"\s+(?:area|type|dia\.?|diameter|thickness|hardness|min\.?\s*yield|yield|fixation|clearance|length)\b.*$", re.I)


def _value(kind: str, m: re.Match, seg: str):
    g = m.groupdict()
    raw = (g.get("v") or "").strip()
    if kind == "rpm":
        if "rpm" not in m.group(0).lower():
            return None
        return _f(raw)
    if kind in ("pg", "pa"):
        unit = g.get("u") or g.get("u0") or (re.search(_PUNIT, seg, re.I).group(0) if re.search(_PUNIT, seg, re.I) else "")
        if g.get("u0") and not re.search(r"bar|kg|psi|pa", g["u0"], re.I):
            unit = g.get("u") or ""
        return {"value": _f(raw), "unit": unit.strip()}
    if kind == "t":
        v = _f(raw) * (-1 if g.get("s") else 1)
        return round(temperature_c(v, (g.get("u") or "") + (g.get("u0") or "")), 3)
    if kind == "conc":
        v, u = _f(raw), g["u"].lower().replace(" ", "")
        if m.re.pattern.startswith(r"\bh2s"):
            return v / 1e4 if u.startswith("ppm") else v
        return v
    if kind == "ints":
        return [int(x) for x in _nums(raw)]
    if kind == "int":
        return int(_f(raw))
    if kind == "pgl":    # several gauge pressures, one per section (bar g unless stated absolute)
        return [round(float(x) - (1.01325 if "bara" in raw else 0.0), 4) for x in re.findall(r"\d+(?:\.\d+)?", raw)]
    if kind in ("floats", "crit"):
        return _nums(raw)
    if kind == "diams":
        f = 25.4 if (g.get("u0") or "").lower().startswith("in") else 1.0
        return [round(x * f, 3) for x in _nums(raw)]
    if kind == "float":
        return _f(raw)
    if kind == "dia":
        return _f(raw) * (25.4 if (g.get("u0") or "").lower().startswith("in") else 1.0)
    if kind == "split":
        t = _ticked(raw)
        word = t if t else raw.lower()
        hit = re.search(r"radial|horizontal|axial|vertical", word or "")
        return hit.group(0) if hit else None
    if kind == "seal":
        v = re.sub(r"\s+", " ", raw.lower()).strip()
        return v if len(v) >= 3 and not v.startswith("note") else None
    if kind == "text":
        return re.sub(r"[\s-]+", " ", raw.lower()).strip()
    if kind == "weight":
        k = re.sub(r"\s+", " ", g["k"].lower())
        k = {"total shipping": "total shipping"}.get(k, k)
        k = re.sub(r"^max(?:imum|\.)?\s*for", "maximum for", k)
        return {k: _f(raw) * (0.45359237 if (g.get("u0") or "").lower() == "lb" else 1.0)}
    return raw


# ------------------------------------------------------------------ materials: datasheet text -> materials database key
MATERIAL_KEYS: list[tuple[str, str]] = [   # pattern on the stated text, database key (first match wins)
    (r"\b(?:b637|alloy\s*718|inconel\s*718|in\s*718|n07718|\b718\b)", "Alloy 718"),
    (r"\b(?:alloy\s*625|inconel\s*625|n06625|b443|b446)\b", "Alloy 625"),
    (r"17[\s-]*4\s*ph|\b630\b.*(?:h1150|h1100)?|s17400", "17-4PH H1150"),
    (r"\bf\s*6\s*nm\b|\bca\s*6\s*nm\b|13cr[\s-]*4ni", "ASTM A182 F6NM"),
    (r"\bf\s*51\b|22\s*cr\s*duplex|\bs31803\b|\bs32205\b|\bduplex\b", "22Cr Duplex (F51)"),
    (r"\bf\s*22\b", "ASTM A182 F22"),
    (r"(?:aisi|sae|uns\s*g)?\s*4340\b", "AISI 4340 Q&T"),
    (r"(?:aisi|sae)?\s*4140\b.*(?:22\s*hrc|a668)|a668.*4140", "AISI 4140 A668 Cl L <=22 HRC"),
    (r"(?:aisi|sae)?\s*41[34]0\b", "AISI 4140 Q&T"),
    (r"\ba?\s*350\s*(?:gr\.?\s*)?lf\s*2\b|\blf2\b", "ASTM A350 LF2"),
    (r"\ba?\s*350\s*(?:gr\.?\s*)?lf\s*3\b|\blf3\b", "ASTM A350 LF3"),
    (r"\ba?\s*352\s*(?:gr\.?\s*)?lcb\b|\blcb\b", "ASTM A352 LCB (Mod)"),
    (r"\ba?\s*352\s*(?:gr\.?\s*)?lcc\b|\blcc\b", "ASTM A352 LCC"),
    (r"\ba?\s*216\s*(?:gr\.?\s*)?wcb\b|\bwcb\b", "ASTM A216 WCB"),
    (r"\ba?\s*516\s*(?:gr\.?\s*)?70\b", "ASTM A516 Gr.70"),
    (r"\b316\s*l\b", "AISI 316L"),
    (r"ti[\s-]*6\s*al[\s-]*4\s*v|grade\s*5\s*titanium", "Ti-6Al-4V"),
    (r"\b6082\b", "AA6082-T6"),
]


def material_key(text: str, use: str | None = None) -> tuple[str | None, str]:
    """The materials-database key for a material as stated on a datasheet (e.g. "ASTM B637-Gr.718" -> "Alloy 718"), and why not
    when there is none. Several materials ("A350 LF2 / A352 LCB / N06625"): the first one that maps. `use` (shaft, impeller,
    casing ...) must be listed for the key in the database."""
    from compsuite.materials.database import get_material
    if not text or not text.strip():
        return None, "not stated"
    low = text.lower()
    for part in [p for p in re.split(r"\s*/\s*(?=[a-z]*\s*[a-z]?\d|astm|aisi|uns|alloy)|\s*;\s*|\s+or\s+", low) if p.strip()] or [low]:
        for pat, key in MATERIAL_KEYS:
            if re.search(pat, part):
                try:
                    m = get_material(key)
                except KeyError:
                    return None, f"maps to {key}, which is not in the materials database"
                if use and use not in m.get("uses", []):
                    return None, f"{key} is not listed for {use} use in the materials database"
                return key, ""
    try:                            # the database's own reader of material names (several designations, grades)
        from compsuite.materials.database import find_materials
    except ImportError:
        return None, "not in the materials database"
    for key in find_materials(text) or []:
        m = get_material(key)
        if not use or use in m.get("uses", []):
            return key, ""
    return None, "not in the materials database"


# ------------------------------------------------------------------ the reader
class Reader:
    """Construction findings of a document, line by line (state: the current heading of each half of the page)."""

    def __init__(self) -> None:
        self.page = -1
        self.head: list[str | None] = [None, None]
        self.sub: list[str | None] = [None, None]

    def line(self, page: Page, ln: list[Tok]) -> list[dict]:
        if page.index != self.page:
            self.page, self.head, self.sub = page.index, [None, None], [None, None]
        segs = segments(page, ln)
        out: list[dict] = []
        for col, toks in segs:
            raw = " ".join(t.text for t in toks)
            box = [min(t.x0 for t in toks), min(t.top for t in toks), max(t.x1 for t in toks), max(t.bottom for t in toks)]
            h = _heading(raw, len(segs) == 1)
            if h is not None:
                cols = [0, 1] if len(segs) == 1 else [col]
                for c in cols:
                    self.head[c], self.sub[c] = (None if h == "notes" else h), None
                if h != "notes" and "weight" not in h:
                    continue
            found = [dict(f, box=box) for f in self.half(raw, col)]
            if not found and self._sub_label(raw, col):
                continue
            out += found
        out += nozzle(" ".join(t.text for t in ln), [min(t.x0 for t in ln), min(t.top for t in ln), max(t.x1 for t in ln), max(t.bottom for t in ln)])
        return out

    def _sub_label(self, raw: str, col: int) -> bool:
        h = self.head[col]
        t = _clean(raw).lower()
        if not h or raw.strip()[:1] in BULLETS or ":" in t or re.search(r"\d", t) or not re.fullmatch(r"[a-z .&/-]+", t) or len(t.split()) > 3:
            return False
        if any(k in h for k in _SUBS):
            if "bearing" in h:
                t = "journal" if re.match(r"radial|journal", t) else "thrust" if t.startswith("thrust") else self.sub[col] or t
            self.sub[col] = t
            return True
        return False

    def half(self, raw: str, col: int) -> list[dict]:
        """Findings in one half-line: [{field, value, label}]."""
        txt = _clean(raw)
        low = txt.lower()
        head = self.head[col] or ""
        out = []
        if "bearing" in head:
            m = re.match(r"(radial|journal|thrust)\b", low)
            if m:
                self.sub[col] = "thrust" if m.group(1) == "thrust" else "journal"
        for fld, pat, kind in RULES:
            for m in re.finditer(pat, low, re.I):
                if fld == "critical_speeds_rpm" and ("torsional" in head or "torsional" in low):
                    v = _value(kind, m, low)
                    if v:
                        out.append({"field": "torsional_critical_speeds_rpm", "value": v, "label": txt[m.start():m.end()].strip() or txt})
                    continue
                if fld == "settle_out_pressure_bara" and "kg/cm2" in low and not m.group("u"):
                    continue
                v = _value(kind, m, low)
                if v is None or v == [] or v == "":
                    continue
                out.append({"field": fld, "value": v, "label": txt[m.start():m.end()].strip() or txt})
                if kind == "diams" and m.groupdict().get("n"):
                    out.append({"field": "impellers_total", "value": int(m.group("n")), "label": txt[m.start():m.end()].strip()})
        if "bearing" in head and self.sub[col] in ("journal", "thrust"):
            m = re.match(r"type\s*:?\s*([a-z][a-z \-]+?)(?:\s+\1)?$", low)
            if m:
                out.append({"field": f"bearing_{self.sub[col]}_type", "value": re.sub(r"[\s-]+", " ", m.group(1)), "label": txt})
        if "weight" in head:
            out += self._weights(txt)
        if "balance" in head and ("piston" in head or "drum" in head):
            m = re.match(rf"(?:dia(?:meter)?\.?|d)\s*(?:\((?P<u0>mm|in|inch)\))?\s*:?\s*(?P<v>{_NUM})", low)
            if m:
                out.append({"field": "balance_piston_diameter_mm", "value": _value("dia", m, low), "label": txt})
            m = re.match(rf"(?:normal\s*)?clearance\s*(?:\((?P<u0>mm|in|inch)\))?\s*:?\s*(?P<v>{_NUM})\s*(?P<r>\(?\s*radial)?", low)
            if m:   # API 617 sheets state the piston clearance on the diameter; "(radial)" doubles it
                out.append({"field": "balance_piston_clearance_diametral_mm", "value": _value("dia", m, low) * (2 if m.group("r") else 1), "label": txt})
            m = re.search(rf"\barea\s*(?:\((?P<u0>m2|m²|mm2|mm²|cm2|cm²|in2|in²|sq\.?\s*in)\))?\s*:?\s*(?P<v>{_NUM})\s*(?:\((?P<u>m2|m²|mm2|mm²|cm2|cm²|in2|in²)\))?", low)
            if m and _f(m.group("v")) > 0:      # "0" = not filled in
                u = (m.group("u") or m.group("u0") or "m2").replace("²", "2")
                f = {"m2": 1.0, "mm2": 1e-6, "cm2": 1e-4}.get(u, 0.00064516)
                out.append({"field": "balance_piston_area_m2", "value": _f(m.group("v")) * f, "label": txt})
            m = re.match(rf"flow\s*with\s*(?:normal|(?:2\s*x|twice)\s*normal)\s*clearance\s*\(kg/h\)\s*:?\s*(?P<v>{_NUM})", low)
            if m:
                out.append({"field": "balance_piston_leakage_kg_h", "value": [_f(m.group("v"))], "label": txt})
        if "bearing" in head and self.sub[col] == "journal":     # journal block: shaft diameter and pad length at the bearings
            m = re.match(rf"(?:shaft\s*)?(?P<k>dia(?:meter|\.)?|length)\s*\((?P<u0>mm|in|inch)\)\s*:?\s*(?P<v>{_NUM})", low)
            if m:
                out.append({"field": "journal_diameter_mm" if m.group("k").startswith("dia") else "journal_length_mm",
                            "value": _value("dia", m, low), "label": txt})
        out += self._material(txt, head, col)
        if "sour" in low or re.search(r"nace\s*mr\s*-?\s*0175|iso\s*15156", low):
            s = self._sour(low)
            if s is not None:
                out.append({"field": "sour_service", "value": s, "label": txt[:80]})
        return out

    def _weights(self, txt: str) -> list[dict]:
        low = txt.lower()
        rotor = bool(re.match(r"rotors?\s*:", low))
        low = re.sub(r"^rotors?\s*:\s*", "", low)
        out = []
        if re.search(_PUNIT + r"(?![a-z])|\b(?:ppm|rpm|°c|relief|press(?:ure)?)\b", low):   # a note under the weights block, not a weight
            return out
        for m in re.finditer(rf"([a-z][a-z. ()/&-]*?)\s+({_NUMS})(?=\s|$)", low):
            k = re.sub(r"\(.*?\)", "", m.group(1)).strip(" .:")
            k = re.sub(r"\bcompr\b\.?|\bcomp\b\.?", "compressor", k).replace(" weight", "").strip()
            if not k or len(k) > 40:
                continue
            k = re.sub(r"^max(?:imum|\.)?\s*for", "maximum for", k)
            if rotor:
                k = "rotor" if k == "compressor" else f"{k} rotor"
            vals = _nums(m.group(2))
            for j, v in enumerate(vals):
                out.append({"field": "weights_kg", "value": {k + (f" {j + 1}" if len(vals) > 1 else ""): v}, "label": m.group(0).strip()})
        return out

    def _material(self, txt: str, head: str, col: int) -> list[dict]:
        m = _MAT.match(txt)
        if not m or not head:
            return []
        v = m.group("v")
        tick = _ticked(v)
        if tick is not None:
            v = tick
        v = re.sub(r"\s*\((?:note|see)[^)]*\)?", "", v, flags=re.I)
        v = _MAT_CUT.sub("", v)
        v = re.sub(rf"[{BULLETS}].*$", "", v).strip(" :;,.")
        words = v.split()
        if len(words) >= 2 and len(words) % 2 == 0 and words[: len(words) // 2] == words[len(words) // 2:]:
            v = " ".join(words[: len(words) // 2])            # "CuCr CuCr": the same for both bearings
        if not v or _MAT_STOP.match(v) or len(v) > 90:
            return []
        pre = m.group("pre").strip().lower()
        pre = "" if pre.startswith("type") else pre
        comp = re.sub(r"\s+and\s+bearing\s+housings?", "", head)
        sub = self.sub[col]
        canon = {"impeller": "impeller_material", "impellers": "impeller_material", "shaft": "shaft_material", "balance piston": "balance_piston_material",
                 "balance drum": "balance_piston_material", "casing": "casing_material", "diaphragm": "diaphragm_material",
                 "diaphragms": "diaphragm_material"}.get(comp)
        if canon and not sub and not pre:
            return [{"field": canon, "value": v, "label": txt}]
        name = comp + (f" – {sub}" if sub else "") + (f" ({pre})" if pre else "")
        return [{"field": "materials", "value": {name: v}, "label": txt}]

    @staticmethod
    def _sour(low: str) -> bool | None:
        m = re.search(r"sour\s*(?:gas\s*)?service\s*:?\s*(.*)", low)
        if m:
            t = _ticked(m.group(1))
            if t is not None:
                return t.startswith("yes") if t else None
            if re.match(r"(no|not)\b", m.group(1)):
                return False
            return True
        if re.search(r"non[\s-]?sour|not\s+sour|sweet\s+(?:gas|service)", low):
            return False
        return True


def nozzle(txt: str, box: list[float] | None = None) -> list[dict]:
    """A nozzle row (a table across the whole width: service, size, rating, facing, orientation)."""
    m = _NOZZLE.match(_clean(txt).lower())
    if not m:
        return []
    return [{"field": "nozzles", "label": m.group(0), "box": box, "value": {
        "service": re.sub(r"\s+", " ", m.group("svc")).strip(" -").lower().capitalize(), "size": m.group("size") + " in",
        "rating": f"Class {m.group('rating')}" if m.group("rating") else "", "facing": (m.group("facing") or "").upper(),
        "orientation": (m.group("ori") or "").title()}}]


def construction_line(txt: str) -> list[tuple[str, object, str]]:
    """Construction data on one line of text without layout (a heading-free reading): (field, value, matched text)."""
    return [(f["field"], f["value"], f["label"]) for f in Reader().half(txt, 0) + nozzle(txt)]


# ------------------------------------------------------------------ findings -> bundles
MAX_OF = {"h2s_mol_pct", "chlorides_ppm", "relief_set_barg"}     # several statements: the highest governs


def apply_findings(book, cons: list[dict], checks: list[dict], construction: list[dict]) -> None:
    """Construction findings to each bundle (findings before any bundle apply to all). The first value of a field wins, except
    nozzles, critical speeds, materials and weights (collected), H2S, chlorides and relief set pressure (the highest), and an end
    seal stated more fully later ("tandem dry gas seal" after "dry gas seal"). A bundle with an impeller count rates the vendor's
    machine."""
    from compsuite.core.model import Nozzle
    baro = book.barometer_bara
    for b in book.bundles:
        c = b.construction
        for f in cons:
            if f["bundle"] not in (None, b.name):
                continue
            k, v = f["field"], f["value"]
            if not hasattr(c, k):           # stated items Construction has no field for: the bundle's construction detail
                d = b.construction_detail
                cur = getattr(d, k)
                if k in ("torsional_critical_speeds_rpm", "balance_piston_leakage_kg_h"):      # one row per value: collected
                    v = [x for x in v if 0 < x < 1e6 and x not in cur]
                    if not v:
                        continue
                    setattr(d, k, cur + v)
                elif cur not in (None, []) or v in (None, []):
                    continue
                else:
                    setattr(d, k, list(v) if isinstance(cur, list) else v)
                d.source.setdefault(k, {"page": f["page"], "box": f["box"], "label": f["label"]})
                construction.append({**f, "bundle": b.name})
                if k == "relief_set_barg_per_section" and (c.relief_set_barg is None or max(v) > c.relief_set_barg):
                    c.relief_set_barg = max(v)
                    c.source["relief_set_barg"] = {"page": f["page"], "box": f["box"], "label": f["label"]}
                continue
            if isinstance(v, dict) and "unit" in v and "value" in v:
                bar, gauge = pressure_bar(v["value"], v["unit"], default_gauge=k != "settle_out_pressure_bara")
                v = round(bar + (baro if gauge else 0.0), 4) if k == "settle_out_pressure_bara" else round(bar - (0.0 if gauge else baro), 4)
            cur = getattr(c, k)
            if k == "nozzles":
                if v in [n.model_dump() for n in c.nozzles]:
                    continue
                c.nozzles.append(Nozzle(**v))
            elif k == "critical_speeds_rpm":
                new = [x for x in v if 300 < x < 100000 and x not in c.critical_speeds_rpm]
                if not new:
                    continue
                c.critical_speeds_rpm += new
            elif k in ("materials", "weights_kg"):
                new = {a: x for a, x in v.items() if a not in cur}
                if not new:
                    continue
                cur.update(new)
            elif k in MAX_OF and cur is not None:
                if v <= cur:
                    continue
                setattr(c, k, v)
                c.source[k] = {"page": f["page"], "box": f["box"], "label": f["label"]}
                construction.append({**f, "value": v, "bundle": b.name})
                continue
            elif k == "end_seal_type" and cur and re.match(r"(tandem|double|single|triple)\b", v) and not re.match(r"(tandem|double|single|triple)\b", cur) \
                    and cur.split()[0] in v:
                setattr(c, k, v)
            elif cur in (None, "", [], {}):
                setattr(c, k, v)
            else:
                continue
            c.source.setdefault(k, {"page": f["page"], "box": f["box"], "label": f["label"]})
            construction.append({**f, "value": v, "bundle": b.name})
        if c.vanes and not c.impellers_total:
            c.impellers_total = len(c.vanes)
        if c.impellers_total:
            b.mode = "vendor"
            checks.append({"bundle": book.bundles.index(b), "case": None, "section": None, "status": "pass",
                           "text": f"{b.name}: vendor machine with {c.impellers_total} impellers read from the datasheet; the split per section "
                                   "follows the section heads until you set it"})
        if c.impeller_diameters_mm and c.impellers_total and len(c.impeller_diameters_mm) not in (1, c.impellers_total):
            checks.append({"bundle": book.bundles.index(b), "case": None, "section": None, "status": "attention",
                           "text": f"{b.name}: {len(c.impeller_diameters_mm)} impeller diameters for {c.impellers_total} impellers: the mean "
                                   "diameter is used for every impeller"})


# ------------------------------------------------------------------ hand-over to the analysis
SEALS = [(r"tandem", "dry_gas_tandem"), (r"double", "dry_gas_double"), (r"dry\s*gas", "dry_gas_tandem"), (r"oil", "oil_film"), (r"labyrinth", "labyrinth")]
JOURNAL = [(r"tilting", "tilting_pad"), (r"plain|sleeve|cylindrical|lemon|lobe", "plain_cylindrical")]


def rated_speed(b) -> float | None:
    """The bundle's rated speed: as set on the bundle, else the vendor speed of its design case."""
    from compsuite.casebook.machine import design_case_name, vendor_speed
    return b.speed_rated_rpm or vendor_speed(b, design_case_name(None, b))


def construction_use(project, bi: int) -> list[dict]:
    """Every construction item of bundle bi and what the analysis does with it in vendor mode: one row per item, {field, label,
    stated, target, value, used, note}. `target` is the project input it replaces (None = checked / shown only); `value` the
    value written there; `used` False with a note when it cannot be used (not mapped, out of range, design mode)."""
    b = project.case_book.bundles[bi]
    c = b.construction
    vendor = b.mode == "vendor"
    rows: list[dict] = []

    def row(field, label, stated, target=None, value=None, note="", used=None):
        if stated in (None, "", [], {}):
            return
        ok = (value is not None) if used is None else used
        if target and not vendor:
            ok, note = False, "design mode: the vendor's construction is shown, CentriForge designs the machine"
        rows.append({"field": field, "label": label, "stated": stated, "target": target, "value": value, "used": bool(target) and ok, "note": note})

    for fld, use, target, label in (("impeller_material", "impeller", "shaft.impeller_material", "Impeller material"),
                                    ("shaft_material", "shaft", "shaft.material", "Shaft material"),
                                    ("casing_material", "casing", "casing_material", "Casing material")):
        txt = getattr(c, fld)
        key, why = material_key(txt, use)
        row(fld, label, txt, target, key, "" if key else why + " (helper: add it, or pick a database material)")
    for fld, label in (("diaphragm_material", "Diaphragm material"), ("balance_piston_material", "Balance-piston material")):
        txt = getattr(c, fld)
        key, why = material_key(txt)
        row(fld, label, txt, note=f"shown only{'; database: ' + key if key else '; ' + why}")
    for name, txt in c.materials.items():
        key, why = material_key(txt)
        row(f"materials.{name}", f"Material: {name}", txt, note=f"shown only{'; database: ' + key if key else '; ' + why}")
    n_r = rated_speed(b)
    for fld, target, lim, label in (("mcs_rpm", "design_basis.max_continuous_speed_pct", (90, 130), "Maximum continuous speed"),
                                    ("trip_rpm", "design_basis.trip_speed_pct", (95, 140), "Trip speed")):
        v = getattr(c, fld)
        if v is None:
            continue
        if not n_r:
            row(fld, label, v, target, None, "no rated speed: set the bundle's rated speed")
            continue
        pct = round(100 * v / n_r, 6)
        ok = lim[0] <= pct <= lim[1]
        row(fld, label, v, target, pct if ok else None,
            f"{v:.0f} rpm = {pct:.2f} % of the rated {n_r:.0f} rpm" + ("" if ok else f", outside {lim[0]}-{lim[1]} %: not used"))
    if c.impeller_diameters_mm:
        row("impeller_diameters_mm", "Impeller diameters", c.impeller_diameters_mm, "machine (tip diameter per impeller)", list(c.impeller_diameters_mm),
            "per impeller" if c.impellers_total and len(c.impeller_diameters_mm) == c.impellers_total else "mean diameter for every impeller")
    if c.vanes:
        row("vanes", "Vanes per impeller", c.vanes, "impeller_vendor.blades", list(c.vanes))
    if c.impellers_total:
        row("impellers_total", "Impellers", c.impellers_total, "machine (impeller count)", c.impellers_total)
    if c.shaft_diameters_impellers_mm:
        d = max(c.shaft_diameters_impellers_mm)
        row("shaft_diameters_impellers_mm", "Shaft diameter at the impellers", c.shaft_diameters_impellers_mm, "shaft.shaft_diameter_at_impellers_mm", d,
            "stepped shaft: each stated diameter at its location along the rotor (one per section, sections and the zones between them, "
            "or one per impeller); the largest sets the journal and seal-sleeve proportions" if len(c.shaft_diameters_impellers_mm) > 1 else "")
    d = b.construction_detail
    if c.shaft_diameter_coupling_mm:
        row("shaft_diameter_coupling_mm", "Shaft diameter at the coupling", c.shaft_diameter_coupling_mm, "shaft.coupling_diameter_mm", c.shaft_diameter_coupling_mm)
    if d.journal_diameter_mm:
        row("detail.journal_diameter_mm", "Journal diameter", d.journal_diameter_mm, "shaft.journal_diameter_mm", d.journal_diameter_mm)
    if d.journal_length_mm:
        ld = d.journal_length_mm / d.journal_diameter_mm if d.journal_diameter_mm else None
        ok = ld is not None and 0.1 <= ld <= 2.0
        row("detail.journal_length_mm", "Journal bearing length", d.journal_length_mm, "bearings.length_to_diameter", round(ld, 4) if ok else None,
            f"L/D = {d.journal_length_mm:g} / {d.journal_diameter_mm:g} mm" if ok else "needs the journal diameter (L/D 0.1-2)")
    if d.bearing_span_mm:
        row("detail.bearing_span_mm", "Bearing span", d.bearing_span_mm, "shaft.bearing_span_mm", d.bearing_span_mm,
            "the rotor layout is fitted to it: seal zones, division wall and stage pitches")
    if d.balance_piston_clearance_diametral_mm:
        row("detail.balance_piston_clearance_diametral_mm", "Balance-piston clearance (diametral)", d.balance_piston_clearance_diametral_mm,
            "seals.balance_piston_clearance_mm", round(d.balance_piston_clearance_diametral_mm / 2, 4), "radial = half the diametral clearance")
    if d.balance_piston_leakage_kg_h:
        row("detail.balance_piston_leakage_kg_h", "Balance-piston leakage (normal / 2x clearance)", d.balance_piston_leakage_kg_h,
            note="checked against the seal module's flow of the seal the balance piston is (see 'Balance piston is')")
    if d.balance_piston_clearance_diametral_mm or d.balance_piston_leakage_kg_h or d.balance_piston_area_m2 or d.balance_piston_role:
        # 0.7.10: on a back-to-back rotor vendors call the centre drum (the division-wall seal between the two sections) the
        # balance piston / drum; which seal it is decides where the stated clearance goes and which flow the stated leakage is.
        btb = b.layout() == "back_to_back"
        role = d.balance_piston_role or ("centre_drum" if btb else "separate_piston")
        row("detail.balance_piston_role", "Balance piston is", d.balance_piston_role or f"not stated ({'back-to-back' if btb else 'in-line'} bundle)",
            "seals.balance_piston_role", role,
            ("the centre drum (division wall between the sections): the rotor has no separate piston at its end, the drum balances the "
             "thrust; the stated diameter / area, clearance and leakage are the drum's (leakage held to the centre drum limit, a share of "
             "the section it passes again)"
             if role == "centre_drum" else "a separate piston at the rotor end, to the balance line"
             + ("; the centre drum (division wall) is then a seal only, held to the centre drum limit" if btb else ""))
            + ("" if d.balance_piston_role else "; from the arrangement - set it on the construction when the datasheet says otherwise"))
    if d.balance_piston_area_m2:
        if c.balance_piston_diameter_mm:
            row("detail.balance_piston_area_m2", "Balance-piston area", d.balance_piston_area_m2, note="shown only: the stated piston diameter is used")
        else:
            drum = b.layout() == "back_to_back" and (d.balance_piston_role or "centre_drum") == "centre_drum"
            row("detail.balance_piston_area_m2", "Balance-piston area", d.balance_piston_area_m2, "shaft.balance_piston_area_m2", d.balance_piston_area_m2,
                "the centre drum's annulus over the impeller hubs (back-to-back, no end piston); the rotor model derives the drum diameter"
                if drum else
                "taken as the pressurised annulus between the piston land and the shaft-end seal sleeve; the rotor model derives the piston diameter")
    if d.coupling_hub_mass_kg:
        row("detail.coupling_hub_mass_kg", "Coupling hub mass", d.coupling_hub_mass_kg, note="shown only (the rotor model estimates the coupling half from the torque)")
    if c.balance_piston_diameter_mm:
        drum = b.layout() == "back_to_back" and (d.balance_piston_role or "centre_drum") == "centre_drum"
        row("balance_piston_diameter_mm", "Balance-piston diameter", c.balance_piston_diameter_mm, "shaft.balance_piston_diameter_mm", c.balance_piston_diameter_mm,
            "the centre drum's diameter (back-to-back: the drum between the sections balances the thrust, no end piston)" if drum else "")
    if c.end_seal_type:
        key = next((k for p, k in SEALS if re.search(p, c.end_seal_type)), None)
        row("end_seal_type", "Shaft end seal", c.end_seal_type, "seals.shaft_end_seal", key, "" if key else "type not recognised")
    if c.bearing_journal_type:
        key = next((k for p, k in JOURNAL if re.search(p, c.bearing_journal_type)), None)
        row("bearing_journal_type", "Journal bearing", c.bearing_journal_type, "bearings.journal_type", key, "" if key else "type not recognised")
    row("bearing_thrust_type", "Thrust bearing", c.bearing_thrust_type, note="shown only")
    if c.weights_kg.get("rotor"):
        row("weights_kg.rotor", "Rotor weight", c.weights_kg["rotor"], "bearings.rotor_weight_drawing_kg", c.weights_kg["rotor"], "checked against the rotor model")
    row("casing_split", "Casing split", c.casing_split, "geometry (casing type)", c.casing_split or None)
    row("mawp_barg", "MAWP", c.mawp_barg, "geometry (casing design pressure)", c.mawp_barg)
    row("max_design_temperature_c", "Maximum design temperature", c.max_design_temperature_c, "geometry (casing design temperature)", c.max_design_temperature_c)
    for fld, label, note in (("critical_speeds_rpm", "Lateral critical speeds", "checked against the lateral analysis"),
                             ("max_casing_capacity_am3_h", "Maximum casing capacity", "checked against the highest inlet flow"),
                             ("settle_out_pressure_bara", "Settle-out pressure", "sets the casing design pressure when higher"),
                             ("mdmt_c", "Minimum design metal temperature", "pressure / temperature checks"),
                             ("hydrotest_barg", "Hydrotest pressure", "pressure checks"), ("relief_set_barg", "Relief valve set pressure", "pressure checks"),
                             ("sour_service", "Sour service", "material checks"), ("h2s_mol_pct", "H2S", "material checks"),
                             ("chlorides_ppm", "Chlorides", "material checks")):
        row(fld, label, getattr(c, fld), note=note)
    for k, v in c.weights_kg.items():
        if k != "rotor":
            row(f"weights_kg.{k}", f"Weight: {k}", v, note="shown only")
    if c.nozzles:
        row("nozzles", "Nozzles", len(c.nozzles), note="sizes and orientation shown with the CentriForge nozzles")
    return rows


def _set(obj, path: str, value) -> object:
    head, _, rest = path.partition(".")
    if not rest:
        old = getattr(obj, head)
        setattr(obj, head, value)
        return old
    return _set(getattr(obj, head), rest, value)


def apply_construction(project, bi: int) -> list[str]:
    """Vendor mode: write the stated construction values into the project inputs they replace (the project is changed in place).
    Returns the notes, one per replacement ("from the vendor datasheet") and one per value that could not be used."""
    from compsuite.core.model import ImpellerVendor
    b = project.case_book.bundles[bi]
    if b.mode != "vendor":
        return []
    notes = []
    for r in construction_use(project, bi):
        t = r["target"]
        if not t or "(" in t:
            continue
        if not r["used"]:
            if r["note"]:
                notes.append(f"{b.name}: {r['label']} '{r['stated']}' not used: {r['note']}")
            continue
        if t == "impeller_vendor.blades":
            continue
        old = _set(project, t, r["value"])
        notes.append(f"{b.name}: {r['label']} from the vendor datasheet: {round(r['value'], 2) if isinstance(r['value'], float) else r['value']}" + (f" ({r['stated']})" if str(r["stated"]) != str(r["value"]) else "")
                     + (f" – {r['note']}" if r["note"] else "") + (f"; was {old}" if old != r["value"] else "; same as before"))
    c = b.construction
    # Stepped shaft: the stated diameters at their locations (the scalar above holds the largest); one diameter clears the list.
    if any(r["field"] == "shaft_diameters_impellers_mm" and r["used"] for r in construction_use(project, bi)):
        project.shaft.shaft_diameters_at_impellers_mm = list(c.shaft_diameters_impellers_mm) if len(c.shaft_diameters_impellers_mm) > 1 else []
    n = c.impellers_total or len(c.vanes)
    per = c.impeller_diameters_mm if n and len(c.impeller_diameters_mm) == n else []
    if per or c.vanes:
        iv = {v.impeller: v for v in project.impeller_vendor}
        done = []
        for i in range(n or 0):
            v = iv.get(i + 1) or ImpellerVendor(impeller=i + 1)
            if per and v.D2_mm is None:
                v.D2_mm = per[i]
            if i < len(c.vanes) and v.blades is None:
                v.blades = c.vanes[i]
            iv[i + 1] = v
            done.append(i + 1)
        project.impeller_vendor = [iv[k] for k in sorted(iv)]
        notes.append(f"{b.name}: impeller data from the vendor datasheet for impellers {done[0]}-{done[-1]}: "
                     + ", ".join(x for x in ("tip diameters" if per else "", "vane counts" if c.vanes else "") if x))
    return notes
