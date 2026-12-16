"""Grid Convergence Index (GCI) from one quantity on three grids.

Method of Roache (1994) in the three-grid form of Celik, Ghia, Roache, Freitas, Coleman and Raad (2008, J. Fluids Eng. 130):
the apparent order p is found by fixed-point iteration of

    p = | ln|e32 / e21| + q(p) | / ln r21,   q(p) = ln( (r21^p - s) / (r32^p - s) ),   s = sign(e32 / e21)

with e21 = phi2 - phi1, e32 = phi3 - phi2 (1 = finest grid) and r = h_coarse / h_fine. Richardson extrapolation then gives
the value at zero cell size, phi_ext = (r21^p phi1 - phi2) / (r21^p - 1), and the fine-grid index
GCI_fine = Fs |(phi1 - phi2) / phi1| / (r21^p - 1) with the safety factor Fs = 1.25 for a three-grid study.

The order used in the extrapolation and the index is held between 1/2 and the formal order of the scheme, so that a lucky
pair of nearly equal fine-grid values cannot shrink the band to nothing (same rule as the Datum Flow verification crate,
ported here). s < 0 (values that go up and then down) is flagged as oscillatory convergence: the band is then indicative only.
"""

from __future__ import annotations

import math

FS = 1.25


def gci(h: tuple[float, float, float], phi: tuple[float, float, float], formal: float = 2.0) -> dict:
    """``h`` and ``phi`` from the finest grid to the coarsest. Returns order (apparent), order_used, extrapolated, gci
    (fine grid, as a fraction), oscillating and the refinement ratios."""
    r21, r32 = h[1] / h[0], h[2] / h[1]
    e21, e32 = phi[1] - phi[0], phi[2] - phi[1]
    den = max(abs(phi[0]), 1e-300)
    rel = abs(e21 / den)
    out = {"r21": r21, "r32": r32, "phi": list(phi), "h": list(h)}
    if e21 == 0.0 or e32 == 0.0 or not (r21 > 1.0 and r32 > 1.0):
        # no change between grids: nothing to extrapolate, the band is the change itself
        g = FS * max(rel, abs(e32 / den)) / max(r21 ** formal - 1.0, 1e-300)
        return {**out, "order": formal, "order_used": formal, "extrapolated": phi[0], "gci": g,
                "oscillating": e21 != e32}
    s = math.copysign(1.0, e32 / e21)
    p = formal
    for _ in range(100):
        try:
            q = math.log(abs((r21 ** p - s) / (r32 ** p - s)))
            nxt = abs(math.log(abs(e32 / e21)) + q) / math.log(r21)
        except (ValueError, ZeroDivisionError, OverflowError):
            break
        if not math.isfinite(nxt):
            break
        if abs(nxt - p) < 1e-12:
            p = nxt
            break
        p = nxt
    used = min(max(p, 0.5), formal) if math.isfinite(p) else 0.5
    rp = r21 ** used
    return {**out, "order": p, "order_used": used, "extrapolated": (rp * phi[0] - phi[1]) / (rp - 1.0),
            "gci": FS * rel / (rp - 1.0), "oscillating": s < 0.0}
