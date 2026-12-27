"""Property backends behind one interface.

``pr`` is the built-in Peng-Robinson model (always available).
``coolprop`` uses CoolProp's multiparameter HEOS mixture model (GERG-type
departure functions where available) when the package is installed.
Both expose: mw(), z(), density(), h(), s(), state(), T_from_hP(), T_from_sP().
"""

from __future__ import annotations

import math

from compsuite.core.units import R
from compsuite.thermo.components import COOLPROP_NAMES, check_composition
from compsuite.thermo.eos import GasState, PengRobinson, lee_gonzalez_eakin, _bracket_solve


def coolprop_available() -> bool:
    try:
        import CoolProp  # noqa: F401
        return True
    except ImportError:
        return False


class CoolPropGas:
    engine = "CoolProp HEOS"

    def __init__(self, composition: dict[str, float], defs: dict | None = None):
        import CoolProp.CoolProp as CP
        self._CP = CP
        check_composition(composition, known=False)
        missing = [k for k, v in composition.items() if float(v) > 0 and k not in COOLPROP_NAMES]
        if missing:
            raise ValueError(f"Gas composition: {missing} not available in CoolProp; use the Peng-Robinson backend")
        items = [(k, float(v)) for k, v in composition.items() if float(v) > 0]
        total = sum(v for _, v in items)
        self.keys = [k for k, _ in items]
        self.x = [v / total for _, v in items]
        names = "&".join(COOLPROP_NAMES[k] for k in self.keys)
        self._as = CP.AbstractState("HEOS", names)
        if len(self.keys) > 1:
            self._as.set_mole_fractions(self.x)
        self.composition = dict(zip(self.keys, self.x))
        self._pr = PengRobinson(composition, defs=defs)

    def _upd(self, T, P):
        self._as.update(self._CP.PT_INPUTS, P, T)
        return self._as

    def mw(self, x=None) -> float:
        return self._as.molar_mass() * 1000.0

    def z(self, T, P, phase="vapor"):
        return self._upd(T, P).compressibility_factor()

    def density(self, T, P, phase="vapor"):
        return self._upd(T, P).rhomass()

    def h(self, T, P, phase="vapor"):
        return self._upd(T, P).hmass()

    def s(self, T, P, phase="vapor"):
        return self._upd(T, P).smass()

    def state(self, T, P, phase="vapor") -> GasState:
        a = self._upd(T, P)
        rho, cp, cv = a.rhomass(), a.cpmass(), a.cvmass()
        try:
            sound = a.speed_sound()
        except ValueError:
            sound = float("nan")
        k = cp / cv
        n_s = sound**2 * rho / P if math.isfinite(sound) else k
        mw = self.mw()
        return GasState(T=T, P=P, Z=a.compressibility_factor(), rho=rho, v=1 / rho, h=a.hmass(), s=a.smass(),
                        cp=cp, cv=cv, k=k, n_s=n_s, sound=sound, mw=mw, mu=lee_gonzalez_eakin(T, rho, mw),
                        phase=self._phase(a, T, P), phase_requested=phase)

    def _phase(self, a, T, P) -> str:
        """0.7.13 (audit CF-004): the phase CoolProp finds at (T, P), mapped to the labels of GasState. For a mixture CoolProp's
        single-phase label compares with a pseudo-critical point and can call a dense gas 'liquid', so only its two-phase
        result is used and the single phase is identified on the cubic model (phase identification parameter)."""
        CP = self._CP
        try:
            ip = a.phase()
        except ValueError:
            return self._pr.phase_of(T, P)
        m = {CP.iphase_gas: "vapor", CP.iphase_supercritical_gas: "vapor", CP.iphase_supercritical: "supercritical",
             CP.iphase_critical_point: "supercritical", CP.iphase_supercritical_liquid: "liquid", CP.iphase_liquid: "liquid",
             CP.iphase_twophase: "two-phase"}
        if len(self.keys) > 1:
            return "two-phase" if ip == CP.iphase_twophase else self._pr.phase_of(T, P)
        return m.get(ip) or self._pr.phase_of(T, P)

    def T_from_hP(self, h, P, T_guess=300.0):
        return _bracket_solve(lambda T: self.h(T, P) - h, T_guess)

    def T_from_sP(self, s, P, T_guess=300.0):
        return _bracket_solve(lambda T: self.s(T, P) - s, T_guess)

    # Phase equilibria are delegated to the cubic model.
    def __getattr__(self, name):
        return getattr(self._pr, name)


def stage_gas(sizing: dict, stage: dict, default):
    """The gas of the section a stage belongs to: a bundle machine (casebook.machine) carries one gas per section (the stage-2
    gas differs from the stage-1 gas after an interstage knockout); any other sizing has one gas for every stage."""
    gs = sizing.get("_section_gas")
    i = stage.get("section", 0)
    return gs[i] if gs and 0 <= i < len(gs) else default


_GAS_CACHE: dict = {}
_GAS_CACHE_MAX = 128


def _gas_key(composition: dict[str, float], defs: dict | None = None) -> tuple:
    """Cache key: the normalised composition, plus the constants of every pseudo-component in it (they can be re-registered
    with other properties)."""
    from compsuite.thermo.components import COMPONENTS
    items = [(k, float(v)) for k, v in composition.items() if v and float(v) > 0]
    tot = sum(v for _, v in items) or 1.0
    key = []
    for k, v in sorted(items):
        c = (defs or {}).get(k) or COMPONENTS.get(k)
        extra = (c.tc, c.pc, c.omega, c.mw, tuple(c.cp)) if c is not None and k.startswith("PS:") else ()
        key.append((k, round(v / tot, 12), extra))
    return tuple(key)


def make_gas(composition: dict[str, float], backend: str = "pr", pseudo: list | None = None):
    """The property model of a composition. Peng-Robinson set-ups are cached per composition (the parameters, the binary
    interaction matrix and the memo of the mixing rule are reused), so every case and section with its own gas costs a
    set-up once per run, and two cases with the same gas share it. A PR gas object holds no state that a call changes
    except that memo. CoolProp states are not shared (an AbstractState is updated in place by every call).

    ``pseudo``: the gas's own pseudo-component definitions (0.7.13, audit CF-002); they are used instead of the shared
    component table, and their constants are part of the cache key."""
    from compsuite.thermo.pseudo import definitions
    defs = definitions(pseudo) if pseudo else None
    if backend == "coolprop":
        if not coolprop_available():
            raise RuntimeError("CoolProp backend requested but CoolProp is not installed (pip install CoolProp)")
        return CoolPropGas(composition, defs)
    k = _gas_key(composition, defs)
    gas = _GAS_CACHE.get(k)
    if gas is None:
        gas = PengRobinson(composition, defs=defs)
        gas.engine = "Peng-Robinson (built-in)"
        if len(_GAS_CACHE) >= _GAS_CACHE_MAX:
            _GAS_CACHE.pop(next(iter(_GAS_CACHE)))
        _GAS_CACHE[k] = gas
    return gas


def ideal_density(T, P, mw):
    return P * mw / 1000.0 / (R * T)

