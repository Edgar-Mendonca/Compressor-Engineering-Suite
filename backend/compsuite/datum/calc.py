"""CentriForge calculation records as a Datum Calc sheet (.dcalc, format 1) – 0.7.7.

Each record (core.trace.CalcRecord: module, method, assumptions, references, steps with a LaTeX formula, the values put
into it and the result) becomes a section of a calc sheet that Datum Calc works out itself:

* the values a step uses are inputs (name = value unit), each written once while it keeps its value, so a step that uses
  an earlier step's result reads it live from the line above;
* the step itself is a live formula in Calc's own syntax, translated from our LaTeX (fractions, roots, powers, the usual
  functions, implicit products, sub-definitions after a comma or \\quad);
* CentriForge's result is written beside it (name_CF) with a Calc check, abs(name - name_CF) <= 0.001·abs(name_CF), so the sheet
  shows PASS where its own result agrees and FAIL where it does not;
* a step that cannot be translated faithfully (a sum, an integral, an iteration, a table look-up, an implicit equation, a
  formula whose numbers carry a unit factor) is written as text with its formula and CentriForge's value, and that value is
  made an input so the steps after it still work out live. The text says so.

Before a translated step is written, it is worked out here with the same unit rules Calc uses (SI values, whole powers of
the base dimensions, absolute temperatures); a step whose own numbers do not give CentriForge's result is written as text
rather than as a formula that would fail on the sheet.

Format: Datum Calc .dcalc format 1 (crates/core/src/sheet.rs, FORMAT = 1, Calc 0.2.x): {format, name, title, page, units,
digits, subst, polar, exact, regions: [{id, kind, text, unit, style, data}], next_id, ui}. Region kinds used: text (styles
heading, subheading, note, ref), math (style input for inputs; unit = the unit the result is shown in) and check.
A sheet holds at most 5,000 regions (Calc's reader cuts the rest), so a larger hand-off is split into parts.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date
from fractions import Fraction
from typing import Any

from compsuite import __version__

FORMAT = 1
MAX_REGIONS = 4800            # Calc keeps 5,000; a margin for the title lines
TOL = 1e-3                    # agreement asked of each check (the records keep 6 significant figures)

# ------------------------------------------------------------------ units
# Base dimensions: m, kg, s, K, mol. Angles are numbers (Calc tags them but never refuses them).
_D = {"L": (1, 0, 0, 0, 0), "M": (0, 1, 0, 0, 0), "T": (0, 0, 1, 0, 0), "K": (0, 0, 0, 1, 0), "N": (0, 0, 0, 0, 1)}


def _dim(**e: int) -> tuple:
    out = [0] * 5
    for k, v in e.items():
        out["LMTKN".index(k)] = v
    return tuple(Fraction(x) for x in out)


NONE = _dim()
PA, FORCE, ENERGY, POWER = _dim(L=-1, M=1, T=-2), _dim(L=1, M=1, T=-2), _dim(L=2, M=1, T=-2), _dim(L=2, M=1, T=-3)
# atom: (Calc spelling, factor to SI, dimension)
ATOMS: dict[str, tuple[str, float, tuple]] = {
    "m": ("m", 1, _dim(L=1)), "mm": ("mm", 1e-3, _dim(L=1)), "cm": ("cm", 1e-2, _dim(L=1)), "km": ("km", 1e3, _dim(L=1)),
    "µm": ("µm", 1e-6, _dim(L=1)), "μm": ("µm", 1e-6, _dim(L=1)), "um": ("µm", 1e-6, _dim(L=1)), "in": ("in", 0.0254, _dim(L=1)),
    "kg": ("kg", 1, _dim(M=1)), "g": ("g", 1e-3, _dim(M=1)), "t": ("t", 1e3, _dim(M=1)),
    "s": ("s", 1, _dim(T=1)), "min": ("min", 60, _dim(T=1)), "h": ("h", 3600, _dim(T=1)),
    "y": ("yr", 31_557_600, _dim(T=1)), "yr": ("yr", 31_557_600, _dim(T=1)), "years": ("yr", 31_557_600, _dim(T=1)),
    "K": ("K", 1, _dim(K=1)),
    "Pa": ("Pa", 1, PA), "kPa": ("kPa", 1e3, PA), "MPa": ("MPa", 1e6, PA), "GPa": ("GPa", 1e9, PA),
    "bar": ("bar", 1e5, PA), "bara": ("bar", 1e5, PA), "barg": ("bar", 1e5, PA),
    "N": ("N", 1, FORCE), "kN": ("kN", 1e3, FORCE), "MN": ("MN", 1e6, FORCE),
    "J": ("J", 1, ENERGY), "kJ": ("kJ", 1e3, ENERGY), "MJ": ("MJ", 1e6, ENERGY),
    "W": ("W", 1, POWER), "kW": ("kW", 1e3, POWER), "MW": ("MW", 1e6, POWER),
    "Hz": ("Hz", 1, _dim(T=-1)), "rpm": ("rpm", 2 * math.pi / 60, _dim(T=-1)), "cpm": ("rpm", 2 * math.pi / 60, _dim(T=-1)),
    "rad": ("rad", 1, NONE), "°": ("deg", math.pi / 180, NONE), "deg": ("deg", math.pi / 180, NONE),
    "L": ("L", 1e-3, _dim(L=3)), "mol": ("mol", 1, _dim(N=1)), "kmol": ("kmol", 1e3, _dim(N=1)),
    "Nm": ("m", 1, _dim(L=1)),  # Nm³: normal cubic metre, a volume at the reference state
}
# whole unit strings Calc spells differently, or numbers with a word (counts)
WHOLE: dict[str, tuple[str, float, tuple]] = {
    "mPa·s": ("cP", 1e-3, _dim(L=-1, M=1, T=-1)), "cP": ("cP", 1e-3, _dim(L=-1, M=1, T=-1)),
    "cSt": ("cSt", 1e-6, _dim(L=2, T=-1)), "%": ("%", 0.01, NONE), "°C": ("°C", 1, _dim(K=1)),
    "µm pk-pk": ("µm", 1e-6, _dim(L=1)), "µm p-p": ("µm", 1e-6, _dim(L=1)),
}
COUNTS = {"", "-", "elements", "DOF", "nodes", "modes", "points", "time points", "stages", "impellers", "cycles"}
_SUP = {"²": "2", "³": "3", "⁴": "4", "⁻¹": "-1"}


def unit(u: str) -> tuple[str, float, tuple] | None:
    """CentriForge unit text → (Calc unit text, factor to SI, dimension); None when Calc has no such unit.
    Compound units are put in brackets, so a name on the sheet (s, m, N) is never read in their place."""
    u = (u or "").strip()
    if u in COUNTS:
        return ("", 1, NONE)
    if u in WHOLE:
        return WHOLE[u]
    s = re.sub(r"(?<=[A-Za-zµμ°)²³⁴])\s+(?=[A-Za-zµμ(])", "*", u.replace("·", "*").replace("⋅", "*"))
    for a, b in _SUP.items():
        s = s.replace(a, "^" + b)
    toks = re.findall(r"\^-?\d+|[A-Za-zµμ°]+|\d+|[*/()]", s)
    if "".join(toks) != s.replace(" ", ""):
        return None
    out, f, d = [], 1.0, [Fraction(0)] * 5
    stack: list[tuple[float, list]] = []
    sign = [1]          # sign of the exponent for the next atom (after '/', inside brackets after '/')
    i = 0
    nxt_div = False
    while i < len(toks):
        t = toks[i]
        if t == "(":
            stack.append((f, d[:], ))
            sign.append(-sign[-1] if nxt_div else sign[-1])
            nxt_div = False
            out.append(t)
        elif t == ")":
            if len(sign) < 2:
                return None
            sign.pop()
            stack.pop()
            out.append(t)
        elif t in "*/":
            nxt_div = t == "/"
            out.append(t)
        elif t.isdigit():
            if t != "1" or i + 1 >= len(toks) or toks[i + 1] != "/":
                return None
            out.append(t)          # 1/K: written K^-1 below
        else:
            if t not in ATOMS:
                return None
            sp, fa, da = ATOMS[t]
            p = 1
            if i + 1 < len(toks) and toks[i + 1].startswith("^"):
                p = int(toks[i + 1][1:])
                i += 1
            e = p * (-sign[-1] if nxt_div else sign[-1])
            f *= fa ** e
            d = [x + e * y for x, y in zip(d, da)]
            out.append(sp + (f"^{p}" if p != 1 else ""))
            nxt_div = False
        i += 1
    text = "".join(out)
    m = re.fullmatch(r"1/(\w+)", text)
    if m:
        text = f"{m.group(1)}^-1"
    if text.startswith("1/") or (len(sign) != 1):
        return None
    if re.search(r"[*/^]", text):
        text = f"({text})"
    return (text, f, tuple(d))


def is_diff(sym: str, u: str) -> bool:
    """A temperature difference (ΔT in °C): kelvin, without the offset."""
    return (u or "").strip() == "°C" and bool(re.match(r"\\[Dd]elta|Δ|δ", (sym or "").strip()))


def si(value: float, u: str, diff: bool = False) -> float | None:
    """A value in a CentriForge unit, in SI (absolute kelvin for °C, unless it is a difference)."""
    if (u or "").strip() == "°C":
        return value + (0 if diff else 273.15)
    q = unit(u)
    return None if q is None else value * q[1]


# ------------------------------------------------------------------ names
GREEK = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε", "zeta": "ζ", "eta": "η",
         "theta": "θ", "vartheta": "θ", "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "rho": "ρ",
         "sigma": "σ", "tau": "τ", "upsilon": "υ", "phi": "φ", "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
         "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π", "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ",
         "Omega": "Ω"}
ACCENT = {"dot": "dot", "ddot": "ddot", "bar": "bar", "hat": "hat", "tilde": "tilde", "overline": "bar", "vec": "vec"}
# names Calc keeps for its functions and constants, and unit words a name must not shadow in a unit
RESERVED = {"sqrt", "cbrt", "abs", "exp", "ln", "log", "sin", "cos", "tan", "asin", "acos", "atan", "atan2", "sinh", "cosh",
            "tanh", "min", "max", "round", "floor", "ceil", "if", "sum", "mean", "len", "interp", "hypot", "re", "im", "arg",
            "conj", "polar", "par", "db", "simplify", "expand", "factor", "transpose", "inv", "det", "lsolve", "identity",
            "dot", "points", "cross", "norm", "rows", "cols", "check", "solve", "plot", "for", "in", "to", "from", "with",
            "and", "or", "not", "π", "pi", "e", "i", "j", "g", "R", "c_0", "k_B", "N_A", "g_c", "σ_SB"}


def name(sym: str) -> str:
    """A LaTeX symbol (\\dot m, U_{2,max}, \\eta_{p,S}, f_y(T), \\Delta h_0) as a Calc name (mdot, U_2_max, η_p_S, f_y_T,
    Δh_0): Greek letters as letters, the subscript after the first _ with its parts joined by _ (Calc draws them as
    one subscript, comma-separated)."""
    s = sym.strip()
    s = re.sub(r"\\(?:mathrm|text|mathit|mathbf|boldsymbol|operatorname|rm)\s*\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\(" + "|".join(ACCENT) + r")\s*\{?\s*(\\?[A-Za-z]+)\s*\}?", lambda m: _grk(m.group(2)) + ACCENT[m.group(1)], s)
    s = re.sub(r"\\([A-Za-z]+)", lambda m: GREEK.get(m.group(1), m.group(1)), s)
    s = re.sub(r"\\[,;:! ]|\s+", "", s)
    base, _, sub = s.partition("_")
    base = re.sub(r"[^\w']", "", base)
    sub = re.sub(r"[{}]", "", sub).replace("_", "")
    parts = [p for p in re.split(r"[^\w']+", sub) if p]
    out = "_".join([base] + parts) if base else "_".join(parts)
    out = out.replace("'", "") if out.endswith("'") and len(out) > 1 and "'" in out[:-1] else out
    if not out or not (out[0].isalpha()):
        out = "x" + out
    if out in RESERVED:
        out += "_v"
    return out


def _grk(w: str) -> str:
    return GREEK.get(w.lstrip("\\"), w.lstrip("\\"))


# ------------------------------------------------------------------ LaTeX → expression tree
class NoTranslation(Exception):
    """The formula cannot be written as a Calc expression; the message says why (shown on the sheet)."""


FUNCS = {"ln": "ln", "log": "log", "lg": "log", "exp": "exp", "sin": "sin", "cos": "cos", "tan": "tan", "arctan": "atan",
         "arcsin": "asin", "arccos": "acos", "sinh": "sinh", "cosh": "cosh", "tanh": "tanh", "min": "min", "max": "max",
         "sqrt": "sqrt", "abs": "abs"}
SKIP = ("left", "right", "big", "Big", "bigg", "Bigg", "bigl", "bigr", "Bigl", "Bigr", "biggl", "biggr", "displaystyle",
        "textstyle", "limits", "middle")
SPACE = (",", ";", ":", "!", " ", "quad", "qquad")
BLOCKERS = {"sum": "a sum over many terms", "prod": "a product over many terms", "int": "an integral", "oint": "an integral",
            "partial": "a derivative", "arg": "an optimum (arg min/max)", "le": "a condition, not a value",
            "ge": "a condition, not a value", "leq": "a condition, not a value", "geq": "a condition, not a value",
            "lt": "a condition", "gt": "a condition", "rightarrow": "a choice or look-up", "to": "a limit or mapping",
            "Rightarrow": "a choice or look-up", "mathbf": "vectors and matrices", "boldsymbol": "vectors and matrices",
            "lVert": "a vector norm", "rVert": "a vector norm", "infty": "a limit", "pm": "two values (±)",
            "ldots": "a series", "cdots": "a series", "text": "words in the formula (a rule or table, not an expression)",
            "mathrm": "words in the formula", "operatorname": "a named procedure", "approx": "an approximation sign",
            "equiv": "a definition", "in": "a set or range", "forall": "a rule for many values", "mid": "a condition",
            "lim": "a limit", "det": "a determinant", "max_": "a maximum over many values"}


class Parser:
    """Recursive descent over the LaTeX text. Symbols with values (and local definitions) are placeholders \x01n\x02."""

    def __init__(self, s: str, known: dict[int, str], avail: set | frozenset = frozenset()):
        self.s, self.i, self.known, self.avail = s, 0, known, avail
        self.absd = 0           # open |…| (a bar then closes one rather than opening another)

    # -- low level
    def ws(self) -> None:
        while self.i < len(self.s):
            c = self.s[self.i]
            if c.isspace() or c == "~":
                self.i += 1
            elif c == "\\":
                m = re.match(r"\\([A-Za-z]+|.)", self.s[self.i:])
                w = m.group(1) if m else ""
                if w in SPACE or w in SKIP:
                    self.i += len(w) + 1
                    if w in ("left", "right", "middle") and self.s[self.i:self.i + 1] == ".":
                        self.i += 1
                else:
                    return
            else:
                return

    def peek(self) -> str:
        self.ws()
        return self.s[self.i:self.i + 1]

    def cmd(self) -> str:
        """The command at the position (without the backslash), or ''."""
        self.ws()
        m = re.match(r"\\([A-Za-z]+|[{}|])", self.s[self.i:])
        return m.group(1) if m else ""

    def eat(self, t: str) -> bool:
        self.ws()
        if self.s.startswith(t, self.i):
            self.i += len(t)
            return True
        return False

    def need(self, t: str) -> None:
        if not self.eat(t):
            raise NoTranslation(f"unexpected “{self.s[self.i:self.i + 12] or 'end'}” in the formula")

    # -- grammar
    def full(self):
        e = self.expr()
        self.ws()
        if self.i < len(self.s):
            rest = self.s[self.i:]
            m = re.match(r"\\([A-Za-z]+)", rest)
            if m and m.group(1) in BLOCKERS:
                raise NoTranslation(BLOCKERS[m.group(1)])
            raise NoTranslation(f"“{rest[:16]}” cannot be read as an expression")
        return e

    def expr(self):
        e = self.term()
        while True:
            c = self.peek()
            if c in "+-" and c:
                self.i += 1
                e = ("bin", c, e, self.term())
            elif self.s.startswith("−", self.i):
                self.i += 1
                e = ("bin", "-", e, self.term())
            else:
                return e

    def term(self):
        e = self.unary()
        while True:
            self.ws()
            c, k = self.peek(), self.cmd()
            if c in ("*", "·", "×") or k in ("cdot", "times"):
                self.i += 1 if c in ("*", "·", "×") else len(k) + 1
                e = ("bin", "*", e, self.unary())
            elif c == "/":
                self.i += 1
                e = ("bin", "/", e, self.unary())
            elif self.starts_factor():
                e = ("bin", "*", e, self.power())
            else:
                return e

    def starts_factor(self) -> bool:
        c = self.peek()
        if not c:
            return False
        if c in "\x01({[" or c.isalpha() or (c == "|" and not self.absd):
            return True
        if c.isdigit() or c == ".":
            return True
        if c == "\\":
            k = self.cmd()
            return k in FUNCS or k in GREEK or k in ("frac", "tfrac", "dfrac", "sqrt", "pi", "lceil", "lfloor", "{",
                                                     "exp") or k in ACCENT or k in BLOCKERS
        return False

    def unary(self):
        c = self.peek()
        if c == "-" or self.s.startswith("−", self.i):
            self.i += 1
            return ("neg", self.unary())
        if c == "+":
            self.i += 1
            return self.unary()
        return self.power()

    def power(self):
        b = self.primary()
        while self.peek() == "'":
            raise NoTranslation("a derivative (prime)")
        if self.peek() == "^":
            self.i += 1
            ex = self.group_or_char()
            if self.peek() == "_":
                raise NoTranslation("a subscript after a power")
            return ("pow", b, ex)
        return b

    def group_or_char(self):
        """The argument of ^, \\frac or \\sqrt: a {group} or one character (digit or letter)."""
        self.ws()
        if self.eat("{"):
            e = self.expr()
            self.need("}")
            return e
        c = self.s[self.i:self.i + 1]
        if c.isdigit():
            self.i += 1
            return ("num", float(c))
        if c == "-":
            self.i += 1
            return ("neg", self.group_or_char())
        return self.primary()

    def primary(self):
        self.ws()
        if self.i >= len(self.s):
            raise NoTranslation("the formula ends early")
        c = self.s[self.i]
        if c == "\x01":
            j = self.s.index("\x02", self.i)
            k = int(self.s[self.i + 1:j])
            self.i = j + 1
            if self.peek() == "_":
                raise NoTranslation("a symbol with a further subscript")
            if self.peek() == "(" and self.s[self.i:].lstrip().startswith("("):
                pass  # an implicit product with a bracket, e.g. P_{in}(1 + …)
            return ("var", self.known[k])
        m = re.match(r"\d+(?:\.\d*)?(?:[eE][-+]?\d+)?|\.\d+", self.s[self.i:])
        if m:
            self.i += len(m.group(0))
            v = float(m.group(0))
            if self.s.startswith("\\%", self.i):          # 5\% : a percentage
                self.i += 2
                v /= 100
            u = re.match(r"(?:\s|~|\\[ ,;:!])*(?:\\(?:mathrm|text|rm)\s*\{([^{}]+)\}|\\mu\s*(m)\b)", self.s[self.i:])
            q = unit(("µ" + u.group(2)) if u and u.group(2) else u.group(1).replace("\\,", "").strip()) if u else None
            if u and q and q[0]:                         # a number with its unit: 0.1\ \mathrm{mm}
                self.i += len(u.group(0))
                return ("lit", v * q[1], q[2], f"{_num(v)} {q[0]}")
            return ("num", v)
        for o, cl in (("(", ")"), ("[", "]"), ("{", "}")):
            if self.eat(o):
                e = self.expr()
                if self.peek() == ",":
                    raise NoTranslation("a list where one value is expected")
                self.need(cl)
                return ("grp", e)
        if self.eat("|"):
            self.absd += 1
            e = self.expr()
            self.need("|")
            self.absd -= 1
            return ("call", "abs", [e])
        k = self.cmd()
        if not k:
            if c.isalpha():
                return self.letter()
            raise NoTranslation(f"“{c}” cannot be read")
        if k in ("{",):
            self.i += 2
            e = self.expr()
            self.need("\\}")
            return ("grp", e)
        if k in ("lceil", "lfloor"):
            self.i += len(k) + 1
            e = self.expr()
            self.need("\\rceil" if k == "lceil" else "\\rfloor")
            return ("call", "ceil" if k == "lceil" else "floor", [e])
        if k in ("frac", "tfrac", "dfrac"):
            self.i += len(k) + 1
            a = self.group_or_char()
            b = self.group_or_char()
            return ("bin", "/", ("grp", a), ("grp", b))
        if k == "sqrt":
            self.i += 5
            n = None
            if self.eat("["):
                n = self.expr()
                self.need("]")
            a = self.group_or_char()
            if n is None:
                return ("call", "sqrt", [a])
            if n == ("num", 3.0):
                return ("call", "cbrt", [a])
            return ("pow", ("grp", a), ("bin", "/", ("num", 1.0), ("grp", n)))
        if k == "pi":
            self.i += 3
            return ("var", "π")
        if k in FUNCS:
            self.i += len(k) + 1
            if k == "log" and re.match(r"\s*_\{?\s*10\s*\}?", self.s[self.i:]):
                self.i += len(re.match(r"\s*_\{?\s*10\s*\}?", self.s[self.i:]).group(0))
            if self.peek() == "_":
                raise NoTranslation("a minimum or maximum over many values" if k in ("min", "max") else "a function with a subscript")
            pw = None
            if self.peek() == "^":
                self.i += 1
                pw = self.group_or_char()
            args = self.args(k)
            e = ("call", FUNCS[k], args)
            return ("pow", e, pw) if pw is not None else e
        if k in GREEK or k in ACCENT:
            return self.letter()
        if k in BLOCKERS:
            raise NoTranslation(BLOCKERS[k])
        raise NoTranslation(f"\\{k} has no counterpart in Calc")

    def args(self, k: str):
        """Arguments of a function: (a, b) in brackets, \\{a, b\\}, or the next factor (\\cos\\beta, \\ln 2)."""
        self.ws()
        opened = None
        for o, cl in (("(", ")"), ("[", "]"), ("{", "}"), ("\\{", "\\}")):
            if self.s.startswith(o, self.i):
                opened = (o, cl)
                break
        if opened:
            self.i += len(opened[0])
            out = [self.expr()]
            while self.eat(","):
                out.append(self.expr())
            self.need(opened[1])
            if len(out) > 1 and k not in ("min", "max"):
                raise NoTranslation(f"\\{k} with several arguments")
            return out
        if k in ("min", "max"):
            raise NoTranslation("a minimum or maximum over a set")
        return [self.power()]

    def letter(self):
        """A symbol that has no value in the record: a local definition when one exists (placeholders), else none."""
        start = self.i
        if self.s[self.i] == "\\":
            m = re.match(r"\\([A-Za-z]+)", self.s[self.i:])
            self.i += len(m.group(0))
            if m.group(1) in ACCENT:
                self.group_or_char_raw()
            elif m.group(1) in ("Delta", "delta"):         # \Delta h: one symbol (Δh)
                d = re.match(r"\s*[A-Za-z](?![A-Za-z])", self.s[self.i:])
                if d:
                    self.i += len(d.group(0))
        else:
            self.i += 1
        if self.s[self.i:self.i + 1] == "_":
            self.i += 1
            self.group_or_char_raw()
        sym = self.s[start:self.i]
        if name(sym) in self.avail:          # a value worked out higher up the sheet
            return ("var", name(sym))
        raise NoTranslation(f"{sym.strip()} has no value in the record")

    def group_or_char_raw(self) -> None:
        self.ws()
        if self.s[self.i:self.i + 1] == "{":
            depth = 0
            while self.i < len(self.s):
                c = self.s[self.i]
                depth += c == "{"
                depth -= c == "}"
                self.i += 1
                if depth == 0:
                    return
        elif self.s[self.i:self.i + 1] == "\\":
            m = re.match(r"\\[A-Za-z]+", self.s[self.i:])
            self.i += len(m.group(0)) if m else 1
        else:
            self.i += 1


def _split(s: str, seps: tuple[str, ...]) -> list[str]:
    """Split at separators outside brackets."""
    out, depth, cur, i = [], 0, "", 0
    while i < len(s):
        if s.startswith("\\left", i) or s.startswith("\\right", i):
            n = 5 if s.startswith("\\left", i) else 6
            cur += s[i:i + n + 1] if i + n < len(s) else s[i:]
            if i + n < len(s) and s[i + n] in "([{|":
                depth += 1 if n == 5 else 0
            if i + n < len(s) and s[i + n] in ")]}|":
                depth -= 1 if n == 6 else 0
            if n == 5 and s[i + n:i + n + 2] == "\\{":
                depth += 1
                cur += "{"
                i += 1
            if n == 6 and s[i + n:i + n + 2] == "\\}":
                depth -= 1
                cur += "}"
                i += 1
            i += n + 1
            continue
        c = s[i]
        if s.startswith("\\{", i) or s.startswith("\\}", i):
            depth += 1 if s[i + 1] == "{" else -1
            cur += s[i:i + 2]
            i += 2
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        hit = next((p for p in seps if depth == 0 and s.startswith(p, i)
                    and not (p[0] == "\\" and s[i + len(p):i + len(p) + 1].isalpha())), None)
        if hit:
            out.append(cur)
            cur = ""
            i += len(hit)
            continue
        if c == "\\" and i + 1 < len(s):
            cur += s[i:i + 2]
            i += 2
            continue
        cur += c
        i += 1
    out.append(cur)
    return [p.strip() for p in out if p.strip()]


def norm(s: str) -> str:
    """One spelling for the same symbol in keys and formulas: P_{d} → P_d, \\dot{m} → \\dot m, \\dot\\delta → \\dot \\delta."""
    s = re.sub(r"_\{(\w)\}", r"_\1", s.strip())
    s = re.sub(r"\\(" + "|".join(ACCENT) + r")\s*\{\s*(\\?[A-Za-z]+)\s*\}", r"\\\1 \2", s)
    s = re.sub(r"\\(" + "|".join(ACCENT) + r")\s*(?=\\)", r"\\\1 ", s)
    return s


def _in_sub(s: str, i: int) -> bool:
    """Position i is inside a subscript (U_{2b}: the b), where a symbol is never put."""
    j = i - 1
    while j >= 0 and (s[j].isalnum() or s[j] in ",{ "):
        if s[j] == "{":
            return j > 0 and s[j - 1] == "_"
        j -= 1
    return j >= 0 and s[j] == "_"


def _place(s: str, keys: list[str]) -> str:
    """Put placeholders \x01n\x02 for the record's symbols (n: index in the keys sorted longest first) into the text."""
    for n, k in enumerate(sorted(keys, key=len, reverse=True)):
        if not k:
            continue
        after = r"(?![_'])" if k[-1] in "})" else r"(?![A-Za-z0-9_'{\x02])"
        before = r"(?<![\\\x01])" if k[0] == "\\" else r"(?<![A-Za-z\\_\x01])"
        out, last = [], 0
        for m in re.finditer(before + re.escape(k) + after, s):
            if k[0] != "\\" and _in_sub(s, m.start()):
                continue
            out.append(s[last:m.start()] + f"\x01{n}\x02")
            last = m.end()
        s = "".join(out) + s[last:]
    return s


# ------------------------------------------------------------------ the tree: Calc text and the value it gives
PREC = {"+": 1, "-": 1, "*": 2, "/": 2}


def text(e, parent: int = 0, right: bool = False) -> str:
    """Calc spelling of the tree (brackets only where needed)."""
    t = e[0]
    if t == "num":
        return _num(e[1])
    if t == "lit":
        return f"({e[3]})"
    if t == "var":
        return e[1]
    if t == "grp":
        return text(e[1], parent, right)
    if t == "neg":
        s = "-" + text(e[1], 3)
        return f"({s})" if parent >= 2 or (parent == 1 and right) else s
    if t == "call":
        return f"{e[1]}({', '.join(text(a) for a in e[2])})"
    if t == "pow":
        b, x = text(e[1], 4), text(e[2], 5)
        if e[2][0] not in ("num", "var") or x.startswith("-"):
            x = f"({x})"
        return f"{b}^{x}"
    op, p = e[1], PREC[e[1]]
    s = f"{text(e[2], p)} {op} {text(e[3], p, True)}" if p == 1 else f"{text(e[2], p)}{op}{text(e[3], p, True)}"
    need = parent > p or (parent == p and right and op in "-/") or (parent == p and right and op in "+*" and parent in (1, 2) and False)
    if parent == 2 and right and p == 2:
        need = True
    return f"({s})" if need or parent >= 3 else s


def _num(v: float) -> str:
    if v == int(v) and abs(v) < 1e15:
        return str(int(v))
    s = f"{v:.10g}"
    if "e" in s:
        m, x = s.split("e")
        s = f"{m}e{int(x)}"
    return s


class Q:
    """A value in SI with its dimension (the rules Calc applies, so a step that Calc would refuse is known here)."""
    __slots__ = ("v", "d")

    def __init__(self, v: float, d: tuple = NONE):
        self.v, self.d = v, d


class Refused(Exception):
    pass


def value(e, env: dict[str, Q]) -> Q:
    t = e[0]
    if t == "num":
        return Q(e[1])
    if t == "lit":
        return Q(e[1], e[2])
    if t == "var":
        if e[1] == "π":
            return Q(math.pi)
        if e[1] not in env:
            raise Refused(f"{e[1]} has no value")
        return env[e[1]]
    if t == "grp":
        return value(e[1], env)
    if t == "neg":
        a = value(e[1], env)
        return Q(-a.v, a.d)
    if t == "pow":
        a, x = value(e[1], env), value(e[2], env)
        if any(x.d):
            raise Refused("a power with units")
        if any(a.d):
            fx = Fraction(x.v).limit_denominator(12)
            if abs(float(fx) - x.v) > 1e-9:
                raise Refused("a unit raised to a non-rational power")
            d = tuple(fx * k for k in a.d)
            if any(k.denominator != 1 for k in d):
                raise Refused("a power that leaves broken unit powers (such as m^1.5)")
            return Q(_pow(a.v, x.v), d)
        return Q(_pow(a.v, x.v), NONE)
    if t == "call":
        f, args = e[1], [value(a, env) for a in e[2]]
        a = args[0]
        if f in ("min", "max"):
            if any(q.d != a.d for q in args):
                raise Refused(f"{f} of values with different units")
            return Q((min if f == "min" else max)(q.v for q in args), a.d)
        if f == "abs":
            return Q(abs(a.v), a.d)
        if f in ("sqrt", "cbrt"):
            n = 2 if f == "sqrt" else 3
            d = tuple(k / n for k in a.d)
            if any(k.denominator != 1 for k in d):
                raise Refused("a root that leaves broken unit powers (such as m^1.5)")
            if a.v < 0 and f == "sqrt":
                raise Refused("the root of a negative value")
            return Q(math.copysign(abs(a.v) ** (1 / n), a.v), d)
        if f in ("ceil", "floor"):
            return Q(float(math.ceil(a.v) if f == "ceil" else math.floor(a.v)), a.d)
        if any(a.d):
            raise Refused(f"{f} of a value with units")
        fn = {"ln": math.log, "log": math.log10, "exp": math.exp, "sin": math.sin, "cos": math.cos, "tan": math.tan,
              "atan": math.atan, "asin": math.asin, "acos": math.acos, "sinh": math.sinh, "cosh": math.cosh,
              "tanh": math.tanh}[f]
        try:
            return Q(fn(a.v))
        except (ValueError, OverflowError) as exc:
            raise Refused(f"{f} outside its range") from exc
    op = e[1]
    a, b = value(e[2], env), value(e[3], env)
    if op in "+-":
        if a.d != b.d:
            raise Refused("a sum of values with different units (a unit factor is folded into the formula)")
        return Q(a.v + b.v if op == "+" else a.v - b.v, a.d)
    if op == "*":
        return Q(a.v * b.v, tuple(x + y for x, y in zip(a.d, b.d)))
    if b.v == 0:
        raise Refused("a division by zero")
    return Q(a.v / b.v, tuple(x - y for x, y in zip(a.d, b.d)))


def _pow(a: float, x: float) -> float:
    try:
        r = a ** x
    except (OverflowError, ZeroDivisionError) as exc:
        raise Refused("a power out of range") from exc
    if isinstance(r, complex):
        raise Refused("a negative value raised to a broken power")
    return r


def uses(e, out: set | None = None) -> set:
    out = set() if out is None else out
    if e[0] == "var":
        out.add(e[1])
    elif e[0] in ("grp", "neg"):
        uses(e[1], out)
    elif e[0] == "pow":
        uses(e[1], out)
        uses(e[2], out)
    elif e[0] == "call":
        for a in e[2]:
            uses(a, out)
    elif e[0] == "bin":
        uses(e[2], out)
        uses(e[3], out)
    return out


# ------------------------------------------------------------------ one step
def _close(a: float, b: float, tol: float = TOL) -> bool:
    return abs(a - b) <= tol * max(abs(a), abs(b)) or abs(a - b) < 1e-12


def _num_ok(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def translate(step: dict, ctx: dict[str, Q] | None = None) -> dict:
    """One step as Calc lines: {ok, reason, defs: [(name, tree)], main: tree, inputs: {name: (value, unit, key)}, result:
    name, pct: the formula has the ×100 of a percentage}. ok False with a reason when the step stays text. ctx: the names
    the sheet already holds above this step (name → value), which the formula may use when the record does not list them."""
    ctx = ctx or {}
    f = norm(step.get("formula") or "")
    given = {norm(k): v for k, v in (step.get("given") or {}).items()}
    res, ru_text = step.get("result"), (step.get("unit") or "").strip()
    out: dict[str, Any] = {"ok": False, "reason": "", "defs": [], "main": None, "inputs": {}, "result": "", "pct": False}
    inputs: dict[str, tuple] = {}
    env: dict[str, Q] = {}
    keyname: dict[str, str] = {}
    for k, gv in given.items():
        v, u = (list(gv) + ["", ""])[:2] if isinstance(gv, (list, tuple)) else (gv, "")
        q = unit(u or "")
        if not _num_ok(v) or q is None:
            continue
        n = name(k)
        keyname[k] = n
        inputs[n] = (v, u or "", k)
        env[n] = Q(si(v, u or "", is_diff(k, u)) or 0.0, q[2])
    out["inputs"] = inputs
    if not _num_ok(res):
        out["reason"] = "the result is not a number (a choice, a list or a table)"
        return out
    ru = unit(ru_text)
    if ru is None:
        out["reason"] = f"Calc has no unit “{ru_text}”"
        return out
    if not f:
        out["reason"] = "no formula in the record"
        return out
    if re.search(r"(?<![\\A-Za-z_{])[A-Za-z]{3,}\s+[A-Za-z]{2,}\b", re.sub(r"\\[A-Za-z]+(\{[^{}]*\})?", " ", f)):
        out["reason"] = "the formula is a description in words, not an expression"
        return out
    f = re.sub(r"\\(?:qquad|quad)\b", r"\\quad ", f)
    f = re.sub(r"\\text\{\s*(and|with|where|for|,)\s*\}", r"\\quad ", f)
    clauses = _split(f, ("\\quad", ",", ";"))
    # local definitions: name = expression in a clause after the first; their left side becomes a placeholder too
    sides = [_split(c, ("=",)) for c in clauses]
    local_keys = [c[0] for c in sides[1:] if len(c) >= 2]
    lhs0 = sides[0][0] if len(sides[0]) >= 2 else ""
    recip = re.fullmatch(r"\\[td]?frac\s*\{\s*1\s*\}\s*\{(.+)\}|1\s*/\s*(.+)", lhs0.strip()) if lhs0 else None
    keys = list(keyname) + [k for k in local_keys if k not in keyname]
    if recip:
        keys.append((recip.group(1) or recip.group(2)).strip())
    keys = list(dict.fromkeys(keys))
    ptext = [[_place(p, keys) for p in c] for c in sides]
    order = sorted(keys, key=len, reverse=True)          # placeholders are numbered as _place numbers them
    nm = {n: (keyname[k] if k in keyname else name(k)) for n, k in enumerate(order)}
    local = {}
    for c in ptext[1:]:
        m = re.fullmatch(r"\x01(\d+)\x02", c[0].strip()) if len(c) >= 2 else None
        if m and nm[int(m.group(1))] not in inputs:      # a value the record gives wins over its definition
            local[nm[int(m.group(1))]] = c[-1]
    target = name(step["symbol"]) if step.get("symbol") else ""
    main = ptext[0]
    if len(main) >= 2:
        lhs = main[0].strip()
        if recip:
            lhs = re.sub(r"^\\[td]?frac\s*\{\s*1\s*\}\s*\{(.+)\}$|^1\s*/\s*(.+)$", lambda m: (m.group(1) or m.group(2)).strip(), lhs)
        m = re.fullmatch(r"\x01(\d+)\x02", lhs)
        lname = nm[int(m.group(1))] if m else (name(lhs) if re.fullmatch(r"[\\A-Za-z{}_,0-9 ]+", lhs) else "")
        if not lname:
            out["reason"] = "the result is found from an implicit equation (solved in the code)"
            return out
        cands = main[1:][::-1]
        target = target or lname
    elif len(clauses) > 1:
        out["reason"] = "a list of values"
        return out
    else:
        cands = [main[0]]
    if not target:
        target = name("x_" + re.sub(r"\W+", "_", (step.get("name") or "step").strip())[:20].strip("_"))
    local_names = {nm[int(m.group(1))] for c in ptext[1:] for m in [re.fullmatch(r"\x01(\d+)\x02", c[0].strip())] if m}
    avail = frozenset(n for n in ctx if n not in env and n not in local_names)
    tree, err = None, None
    for c in cands:
        try:
            tree = Parser(c, nm, avail).full()
            break
        except NoTranslation as exc:
            err = err or str(exc)
    if tree is None:
        out["reason"] = err or "the formula cannot be read"
        return out
    if recip:
        tree = ("bin", "/", ("num", 1.0), ("grp", tree))
    # the local definitions it needs, each after what it uses
    known = set(env) | set(avail) | {"π"}
    defs: dict[str, Any] = {}
    need = [v for v in uses(tree) if v not in known]
    while need:
        v = need.pop(0)
        if v in defs:
            continue
        if v not in local:
            out["reason"] = f"{v} has no value in the record"
            return out
        try:
            defs[v] = Parser(local[v], nm, avail).full()
        except NoTranslation as exc:
            out["reason"] = f"{v}: {exc}"
            return out
        need += [u for u in uses(defs[v]) if u not in known and u not in defs]
    done: list[tuple[str, Any]] = []
    while len(done) < len(defs):
        nxt = next((d for d in defs.items() if d not in done and uses(d[1]) <= known | {x[0] for x in done}), None)
        if nxt is None:
            out["reason"] = "the definitions in the formula refer to each other"
            return out
        done.append(nxt)
    try:
        loc = {**{n: ctx[n] for n in avail}, **env}
        for n, t in done:
            loc[n] = value(t, loc)
        q = value(tree, loc)
    except Refused as exc:
        out["reason"] = str(exc)
        return out
    diff = is_diff(step.get("symbol") or "", ru_text)
    want = si(float(res), ru_text, diff)
    pct = ru_text == "%" and q.d == NONE and _close(q.v, float(res), TOL / 2) and not _close(q.v, float(res) / 100, TOL / 2)
    share = ""
    if ru_text == "%" and q.d != NONE:       # a share of a reference value (leakage in % of the flow)
        refs = {**{n: ctx[n] for n in avail}, **env}
        share = next((n for n, r in refs.items() if r.d == q.d and r.v and _close(q.v / r.v, float(res) / 100, TOL / 2)), "")
        if share:
            out.update(ok=True, defs=done, main=tree, result=target, pct=False, value=q, diff=False, share=share)
            return out
    if ru[2] != q.d:
        out["reason"] = "the units of the formula do not give the unit of the result (a unit factor is folded into the formula)"
        return out
    if want is None or not (pct or _close(q.v, want, TOL / 2)):
        out["reason"] = (f"the formula with these values gives {q.v:.6g} (SI), CentriForge {want:.6g}: "
                         "a correction, a rounding or a unit factor in the code is not in the formula")
        return out
    out.update(ok=True, defs=done, main=tree, result=target, pct=pct, value=q, diff=diff, share="")
    return out


# ------------------------------------------------------------------ the sheet
class Sheet:
    """The regions of one calc sheet, with the names it holds so far (env: name → CentriForge's value, SI)."""

    def __init__(self, title: str, project: str = ""):
        self.regions: list[dict] = []
        self.title, self.project = title, project
        self.env: dict[str, Q] = {}
        self.stats: dict[str, Any] = {"steps": 0, "translated": 0, "text": 0, "reasons": {}}
        self.report: list[dict] = []

    def add(self, kind: str, txt: str, style: str = "", unit_: str = "") -> None:
        self.regions.append({"id": len(self.regions) + 1, "kind": kind, "text": txt, "unit": unit_, "style": style, "data": None})

    def input(self, n: str, v: float, u: str, note: str, key: str = "") -> None:
        """name = value unit, unless the name already holds this value on the sheet (then the line above serves)."""
        diff = is_diff(key or n, u)
        s, q = si(v, u, diff), unit(u)
        if s is None or q is None:
            return
        if n in self.env and self.env[n].d == q[2] and _close(self.env[n].v, s, 1e-5):
            return
        ut = "K" if diff else q[0]
        self.add("math", f"{n} = {_num(float(v))}{(' ' + ut) if ut else ''}" + (f"  # {note}" if note else ""), "input")
        self.env[n] = Q(s, q[2])

    def record(self, tr: dict, case: str = "", only: int | None = None) -> None:
        mod = tr.get("module", "")
        self.add("text", f"{_label(mod)}: {tr.get('method', '')}" + (f" ({case})" if case else ""), "heading")
        self.env = {}
        if tr.get("assumptions"):
            self.add("text", "Assumptions: " + " ".join(f"({i}) {_plain(a)}" for i, a in enumerate(tr["assumptions"], 1)), "note")
        syms = dict(tr.get("symbols") or {})
        steps = [(i, s) for i, s in enumerate(tr.get("steps") or []) if only is None or i == only]
        rows = list(dict.fromkeys(s.get("row") for _, s in steps))
        for row in rows:
            if len(rows) > 1 or row is not None:
                self.add("text", "General" if row is None else f"Row {row + 1}", "subheading")
            for i, s in steps:
                if s.get("row") == row:
                    self.step(s, syms, mod, i)
        for w in tr.get("warnings") or []:
            self.add("text", "Warning (CentriForge): " + _plain(w), "note")
        for r in tr.get("references") or []:
            self.add("text", "Ref: " + _plain(r), "ref")

    def step(self, s: dict, syms: dict, mod: str, i: int) -> None:
        t = translate(s, self.env)
        self.stats["steps"] += 1
        res, u = s.get("result"), (s.get("unit") or "").strip()
        rq = unit(u)
        for n, (v, uu, k) in t["inputs"].items():
            self.input(n, v, uu, _plain((syms.get(k) or [""])[0]), k)
        label = _plain(s.get("name") or "")
        if t["ok"]:
            self.stats["translated"] += 1
            for n, tree in t["defs"]:
                self.add("math", f"{n} = {text(tree)}")
                self.env.pop(n, None)
            r, cf = t["result"], t["result"] + "_CF"
            ut = "" if t["pct"] or t["share"] else "K" if t["diff"] else (rq[0] if rq else "")
            self.add("math", f"{r} = {text(t['main'])}  # {label}", "", ut.strip("()"))
            if t["share"]:
                self.add("math", f"{cf} = {_num(float(res))} % * {t['share']}  # CentriForge result, {_num(float(res))} % of {t['share']}")
            else:
                self.add("math", f"{cf} = {_num(float(res))}{(' ' + ut) if ut else ''}  # CentriForge result" + (" in %" if t["pct"] else ""))
            if float(res) == 0:
                self.add("check", f"check abs({r}) <= 1e-9{(' ' + ut) if ut else ''}  # agrees with CentriForge")
            else:
                self.add("check", f"check abs({r} - {cf}) <= {_num(TOL)}*abs({cf})  # agrees with CentriForge within 0.1 %")
            if t["share"]:
                self.env[r] = Q(float(res) / 100 * self.env.get(t["share"], t["value"]).v, t["value"].d)
            else:
                self.env[r] = Q(float(res) if t["pct"] else si(float(res), u, t["diff"]) or 0.0, NONE if t["pct"] else rq[2])
            self.env.pop(cf, None)
        else:
            self.stats["text"] += 1
            key = _reason_key(t["reason"])
            self.stats["reasons"][key] = self.stats["reasons"].get(key, 0) + 1
            shown = f"{_plain(str(res))} {u}".strip()
            self.add("text", f"{label}: {_plain(s.get('formula') or '')} = {shown}. Not worked out by Calc ({t['reason']}); "
                             "the value is CentriForge's.", "note")
            if _num_ok(res) and rq is not None and s.get("symbol"):
                self.input(name(s["symbol"]), float(res), u, f"{label} (CentriForge value)", s["symbol"])
        if s.get("note"):
            self.add("text", _plain(s["note"]), "note")
        self.report.append({"module": mod, "step": i, "name": s.get("name"), "row": s.get("row"), "translated": t["ok"],
                            "reason": t["reason"]})

    def doc(self, part: str = "") -> dict:
        regs = [dict(r, id=i + 1) for i, r in enumerate(self.regions)]
        return {"format": FORMAT, "name": self.title + part,
                "title": {"project": self.project, "number": "", "title": self.title + part, "by": f"CentriForge {__version__}",
                          "checked": "", "date": date.today().isoformat(), "rev": "", "company": "", "client": "", "logo": ""},
                "page": {"paper": "A4", "margins": [15.0, 15.0, 15.0, 20.0]}, "units": "SI", "digits": 6, "subst": True,
                "polar": False, "exact": False, "regions": regs, "next_id": len(regs) + 1, "ui": None}


LABELS = {"aero": "Aerodynamics", "compression": "Compression", "impeller": "Impeller", "mechanical": "Mechanical",
          "rotordynamics": "Rotordynamics", "torsional": "Torsional", "seals": "Seals", "bearings": "Bearings",
          "materials": "Materials", "structural": "Structural", "piping": "Piping", "auxiliary": "Auxiliaries",
          "geometry": "Geometry", "thermo": "Gas properties", "testing": "Testing"}


def _label(mod: str) -> str:
    head, _, rest = mod.partition(".")
    return LABELS.get(head, head.title()) + (f" – {rest.replace('_', ' ')}" if rest else "")


def _plain(s: str) -> str:
    """LaTeX in notes as readable text."""
    s = str(s)
    s = re.sub(r"\$([^$]*)\$", r"\1", s)
    return s.replace("\n", " ").strip()


def _reason_key(r: str) -> str:
    r = re.sub(r"gives [^ ]+ \(SI\), CentriForge [^:]+:", "gives another value:", r)
    r = re.sub(r"^[^ ]+ has no value in the record", "a symbol has no value in the record", r)
    r = re.sub(r"^\S+: ", "", r) if ": " in r[:24] else r
    r = re.sub(r"“[^”]*”", "“…”", r)
    return r


def _intro(scope: str) -> list[tuple[str, str]]:
    return [("CentriForge calculation records, worked out by Datum Calc", "heading"),
            (f"Written by CentriForge {__version__} ({scope}). The inputs are CentriForge's values. Each step is a live "
             "formula worked out here and checked against CentriForge's result (agreement within 0.1 %; the records keep "
             "six significant figures). A step Calc cannot work out from its formula (a sum, an integral, an iteration, a "
             "table, a choice) is shown as text with CentriForge's value, which then serves the steps after it. A one-way "
             "copy: changes here do not go back to CentriForge.", "note")]


def build(traces: list[dict], title: str, scope: str = "page", step: int | None = None, project: str = "",
          cases: list[str] | None = None) -> tuple[list[dict], dict, list[dict]]:
    """The calc sheet(s) for these records: a list of .dcalc documents (several when one would pass Calc's region limit),
    the translation statistics and the per-step report."""
    sh = Sheet(title, project)
    for txt, st in _intro(scope):
        sh.add("text", txt, st)
    marks = []      # region index where each record starts (to split parts there)
    for n, tr in enumerate(traces):
        if not tr or not tr.get("steps"):
            continue
        marks.append(len(sh.regions))
        case = (cases[n] if cases and n < len(cases) else "") or ""
        sh.record(tr, case, step if scope == "step" else None)
    docs = []
    regs = sh.regions
    if len(regs) <= MAX_REGIONS:
        docs.append(sh.doc())
    else:
        head = regs[:2]
        chunks: list[list[dict]] = []
        cur: list[dict] = []
        bounds = marks + [len(regs)]
        for a, b in zip(bounds[:-1], bounds[1:]):
            block = regs[a:b]
            while len(block) > MAX_REGIONS - 2:       # one record larger than a sheet: cut at a subheading
                cut = max((k for k, r in enumerate(block[:MAX_REGIONS - 2]) if r.get("style") == "subheading" and k > 0),
                          default=MAX_REGIONS - 2)
                if cur:
                    chunks.append(cur)
                    cur = []
                chunks.append(block[:cut])
                block = block[cut:]
            if len(cur) + len(block) > MAX_REGIONS - 2:
                chunks.append(cur)
                cur = []
            cur += block
        if cur:
            chunks.append(cur)
        for k, c in enumerate(chunks, 1):
            sh.regions = head + c
            docs.append(sh.doc(f" (part {k} of {len(chunks)})"))
    return docs, sh.stats, sh.report


def dumps(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=1)
