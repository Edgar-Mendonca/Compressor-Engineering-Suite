"""Pseudo-components (petroleum fractions such as "C7*" or "C20+") for the Peng-Robinson model.

A process simulation report gives each pseudo-component its molecular weight and
liquid density (sometimes the normal boiling point). The constants the equation
of state needs are estimated from these:

- normal boiling point Tb from MW and specific gravity (Riazi-Daubert 1980) when not given;
- critical temperature and pressure from Tb and SG (Kesler-Lee 1976);
- acentric factor from Tb, Tc, Pc (Lee-Kesler 1975; Kesler-Lee for heavy fractions, Tbr > 0.8);
- ideal-gas heat capacity from the n-alkane of the same molecular weight (pseudo-components are
  a few per cent of a compressor gas, so this simple estimate moves k by well under 1 %).

A pseudo-component is stored in the composition under the key "PS:<name>".
"""

from __future__ import annotations

import math

from compsuite.thermo.components import COMPONENTS, COOLPROP_NAMES, Component

PREFIX = "PS:"
_ALKANES = ["CH4", "C2H6", "C3H8", "nC4H10", "nC5H12", "nC6H14", "nC7H16", "nC8H18"]


def key(name: str) -> str:
    return name if name.startswith(PREFIX) else PREFIX + name.strip()


def _cp_alkane(n: float) -> tuple[float, float, float, float]:
    """Ideal-gas cp coefficients of a (fractional) n-alkane CnH2n+2, linear in n; extrapolated past n-octane."""
    cps = [COMPONENTS[k].cp for k in _ALKANES]
    if n <= 1:
        return cps[0]
    if n >= 8:
        return tuple(c8 + (n - 8) * (c8 - c7) for c7, c8 in zip(cps[6], cps[7]))
    i = int(n) - 1
    f = n - int(n)
    return tuple(a + f * (b - a) for a, b in zip(cps[i], cps[min(i + 1, 7)]))


def estimate(name: str, mw: float, liquid_density_kg_m3: float | None = None, tb_c: float | None = None) -> Component:
    """EOS constants of a pseudo-component from its MW and liquid density (or normal boiling point)."""
    if not mw or mw <= 0:
        raise ValueError(f"pseudo-component {name}: molecular weight is required")
    n = (mw - 2.016) / 14.027  # carbon number of the n-alkane with the same MW
    sg = (liquid_density_kg_m3 / 999.0) if liquid_density_kg_m3 else 0.6 + 0.08 * math.log(max(n, 1.0))  # typical paraffinic SG
    if tb_c is not None:
        tb = tb_c + 273.15
    else:
        tb = (mw / (1.6607e-4 * sg ** -1.0164)) ** (1 / 2.1962)  # Riazi-Daubert 1980, Tb in K
    tbr_r = tb * 1.8  # Rankine
    tc_r = 341.7 + 811 * sg + (0.4244 + 0.1174 * sg) * tbr_r + (0.4669 - 3.2623 * sg) * 1e5 / tbr_r
    ln_pc = (8.3634 - 0.0566 / sg - (0.24244 + 2.2898 / sg + 0.11857 / sg ** 2) * 1e-3 * tbr_r
             + (1.4685 + 3.648 / sg + 0.47227 / sg ** 2) * 1e-7 * tbr_r ** 2 - (0.42019 + 1.6977 / sg ** 2) * 1e-10 * tbr_r ** 3)
    pc_psia = math.exp(ln_pc)
    tbr = tbr_r / tc_r
    if tbr < 0.8:
        omega = ((-math.log(pc_psia / 14.696) - 5.92714 + 6.09648 / tbr + 1.28862 * math.log(tbr) - 0.169347 * tbr ** 6)
                 / (15.2518 - 15.6875 / tbr - 13.4721 * math.log(tbr) + 0.43577 * tbr ** 6))
    else:
        kw = tbr_r ** (1 / 3) / sg
        omega = -7.904 + 0.1352 * kw - 0.007465 * kw ** 2 + 8.359 * tbr + (1.408 - 0.01063 * kw) / tbr
    return Component(key(name), f"Pseudo-component {name.removeprefix(PREFIX)}", float(mw), tc_r / 1.8, pc_psia * 6894.757,
                     float(omega), _cp_alkane(max(n, 1.0)))


_DEFS_CACHE: dict = {}


def _as_dict(p) -> dict:
    return p if isinstance(p, dict) else p.model_dump()


def definitions(pseudo: list | None) -> dict:
    """0.7.13 (audit CF-002): the constants of a gas's own pseudo-components, {"PS:<name>": Component}, without touching the
    shared component table. Pure: the same definitions always give the same constants (cached by their values)."""
    out = {}
    for p in pseudo or []:
        d = _as_dict(p)
        sig = (key(d["name"]), float(d["mw"]), d.get("liquid_density_kg_m3"), d.get("tb_c"))
        c = _DEFS_CACHE.get(sig)
        if c is None:
            c = _DEFS_CACHE[sig] = estimate(d["name"], d["mw"], d.get("liquid_density_kg_m3"), d.get("tb_c"))
        out[c.key] = c
    return out


def merged(*lists) -> list:
    """Pseudo-component lists merged by name, the first list that names one wins (a case's own gas before the project's)."""
    seen, out = set(), []
    for lst in lists:
        for p in lst or []:
            n = key(_as_dict(p)["name"])
            if n not in seen:
                seen.add(n)
                out.append(p)
    return out


def register(pseudo: list) -> list[str]:
    """Add pseudo-components to the component table (objects or dicts with name, mw, liquid_density_kg_m3, tb_c)."""
    keys = []
    for p in pseudo or []:
        d = p if isinstance(p, dict) else p.model_dump()
        c = estimate(d["name"], d["mw"], d.get("liquid_density_kg_m3"), d.get("tb_c"))
        COMPONENTS[c.key] = c
        COOLPROP_NAMES.pop(c.key, None)
        keys.append(c.key)
    return keys
