"""Datum Mesh (0.7.9): finds `datum-mesh-cli`, writes `.dmesh` models and runs them headless.

The `.dmesh` file is Datum Mesh's own model file: plain JSON in SI base units (m, N, Pa, K), format 1, read by
datum-core `model::from_json`. A 3D solid made elsewhere is a `volume`: a tetrahedral mesh (4- or 10-node), its named
faces (facets given as element and the corner the facet is opposite), each element's material (`mats`), with supports
and loads on the faces. Written for and checked against Datum Mesh 0.10.20 (crates/core/src/model.rs and
solids/tet.rs, crates/cli).

The CLI (`datum-mesh-cli`) runs a list of commands from a JSON file (`run SCRIPT.json`) on the same engine as the window
and prints each step's answer as JSON. CentriForge uses it as an external program, one model at a time: write the
models, run the script with a timeout, read the answers. Nothing is sent over a network.

Where the program is found, in this order: CENTRIFORGE_MESH_CLI (a developer and test override), the path set in
File › Options, `datum-mesh-cli.exe` beside the Datum Mesh installed for this user (Windows uninstall entry
"Datum Mesh", or %LOCALAPPDATA%\\Programs\\Datum Mesh), then PATH.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from glob import glob
from pathlib import Path
from typing import Any, Callable

from compsuite.core.paths import data_dir

FORMAT = 1                                   # crates/core/src/model.rs FORMAT
MAX_NODES = 66_000                           # crates/core/src/solids/tet.rs MAX_NODES (200 000 unknowns)
DOWNLOAD = "https://github.com/Edgar-Mendonca/Datum-Mesh/releases/latest"
EXE = "datum-mesh-cli.exe" if os.name == "nt" else "datum-mesh-cli"
SETTING = "datum_mesh_cli"


# ----------------------------------------------------------------------------------------------- settings
def _settings_file() -> Path:
    return data_dir() / "settings.json"


def _settings() -> dict:
    f = _settings_file()
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except ValueError:
        return {}


def set_cli_path(path: str) -> dict:
    """File › Options: the path of datum-mesh-cli (empty: find it again)."""
    s = _settings()
    s[SETTING] = path.strip().strip('"')
    _settings_file().write_text(json.dumps(s, indent=1), encoding="utf-8")
    _INFO.clear()
    return status()


# ----------------------------------------------------------------------------------------------- finding the program
def _registered() -> list[str]:
    """datum-mesh-cli.exe beside a Datum Mesh installed on Windows (the per-user uninstall entry, as Datum Home writes it)."""
    out: list[str] = []
    if os.name != "nt":
        return out
    try:
        import winreg  # type: ignore[import-not-found]
    except ImportError:
        return out
    key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, key) as k:
                for i in range(winreg.QueryInfoKey(k)[0]):
                    try:
                        with winreg.OpenKey(k, winreg.EnumKey(k, i)) as sub:
                            name = str(winreg.QueryValueEx(sub, "DisplayName")[0])
                            if not name.startswith("Datum Mesh"):
                                continue
                            for v in ("InstallLocation", "DisplayIcon"):
                                try:
                                    loc = str(winreg.QueryValueEx(sub, v)[0]).strip('"').split(",")[0]
                                except OSError:
                                    continue
                                d = Path(loc) if v == "InstallLocation" else Path(loc).parent
                                out.append(str(d / EXE))
                    except OSError:
                        continue
        except OSError:
            continue
    local = os.environ.get("LOCALAPPDATA")
    if local:
        out += glob(str(Path(local) / "Programs" / "Datum Mesh*" / EXE)) + glob(str(Path(local) / "Datum Mesh*" / EXE))
    return out


def find_cli() -> tuple[str | None, str]:
    """(path, where it was found) or (None, '')."""
    env = os.environ.get("CENTRIFORGE_MESH_CLI")
    if env and Path(env).is_file():
        return env, "CENTRIFORGE_MESH_CLI"
    p = _settings().get(SETTING)
    if p and Path(p).is_file():
        return p, "Options"
    for c in _registered():
        if Path(c).is_file():
            return c, "installed Datum Mesh"
    w = shutil.which("datum-mesh-cli")
    return (w, "PATH") if w else (None, "")


_INFO: dict[str, dict] = {}


def probe(path: str, timeout: float = 20.0) -> dict:
    """Version and capabilities of a datum-mesh-cli: the version from its banner, the command catalogue, and whether its
    engine takes a native centrifugal (spin) load (a body load the 0.10.x engine does not have; detected by asking the
    program to add one to a blank 3D solid, so a later Datum Mesh that has it is used without a CentriForge update)."""
    if path in _INFO:
        return _INFO[path]
    info: dict[str, Any] = {"path": path, "version": None, "commands": [], "native_centrifugal": False, "error": None}
    try:
        ban = subprocess.run([path], capture_output=True, text=True, timeout=timeout)  # noqa: S603 - the user's own Datum Mesh
        m = re.search(r"Datum Mesh\s+(\d+\.\d+\.\d+)", ban.stdout)
        info["version"] = m.group(1) if m else None
        cat = subprocess.run([path, "commands"], capture_output=True, text=True, timeout=timeout)  # noqa: S603
        info["commands"] = [c["name"] for c in json.loads(cat.stdout)] if cat.returncode == 0 else []
        with tempfile.TemporaryDirectory(prefix="cf-mesh-") as d:
            script = Path(d) / "probe.json"
            script.write_text(json.dumps([{"command": "new", "params": {"analysis": "solid"}},
                                          {"command": "apply", "params": {"ops": [native_centrifugal_op(1.0)]}}]), encoding="utf-8")
            r = subprocess.run([path, "run", str(script)], capture_output=True, text=True, timeout=timeout)  # noqa: S603
            info["native_centrifugal"] = native_supported(r.returncode, r.stdout, r.stderr)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        info["error"] = str(exc)
    _INFO[path] = info
    return info


def native_centrifugal_op(omega: float, axis=(0.0, 0.0, 1.0), at=(0.0, 0.0, 0.0), load_id: int = 0, case: int = 0) -> dict:
    """The edit that adds a centrifugal body load as Datum Mesh's plan names it (LoadKind Centrifugal: speed ω in rad/s about
    an axis through a point), for the feature probe and for models solved by a Datum Mesh that has it."""
    return {"Add": {"item": {"Load": {"id": load_id, "case": case, "at": {"on": "body"},
                                      "kind": {"kind": "centrifugal", "omega": omega, "axis": list(axis), "at": list(at)}}}}}


def native_supported(code: int, out: str, err: str) -> bool:
    """True when the program took the centrifugal edit (the probe's second step answered), False when it said the edit is
    not one it knows or failed in any other way."""
    if code != 0 or "not an edit Datum Mesh knows" in err:
        return False
    return '"step": 2' in out and "error" not in out.lower()


def status() -> dict:
    p, where = find_cli()
    info = probe(p) if p else {}
    return {"available": bool(p) and not info.get("error"), "path": p or "", "found_in": where, "configured": _settings().get(SETTING, ""),
            "version": info.get("version"), "native_centrifugal": bool(info.get("native_centrifugal")), "error": info.get("error"),
            "download": DOWNLOAD,
            "help": "Datum Mesh solves the impeller FEA as a second, independent solver. CentriForge finds datum-mesh-cli beside an "
                    "installed Datum Mesh, on PATH, or at the path given here."}


# ----------------------------------------------------------------------------------------------- the model file
def material(mid: int, name: str, e: float, nu: float, rho: float, fy: float = 0.0, alpha: float = 0.0, k: float = 0.0, source: str = "") -> dict:
    return {"id": int(mid), "name": name, "e": float(e), "nu": float(nu), "rho": float(rho), "fy": float(fy), "k": float(k),
            "alpha": float(alpha), "source": source}


def solid_model(name: str, notes: str, volume: dict, materials: list[dict], supports: list[dict], loads: list[dict],
                cases: list[dict] | None = None) -> dict:
    """A Datum Mesh 3D solid model (`analysis: solid`) whose solid is the given tetrahedral `volume`. Every id is unique across
    the items (Datum Mesh's rule); `next` is the next free one."""
    cases = cases or []
    ids = [x["id"] for x in materials + supports + loads + cases]
    return {"format": FORMAT, "name": name, "notes": notes, "analysis": "solid", "units": "SI", "grid": 0.005, "thickness": 0.01,
            "revolve": 0.0, "t_ref": 293.15, "nodes": [], "members": [], "shapes": [], "sections": [], "materials": materials,
            "supports": supports, "loads": loads, "mesh": {"size": 0.0, "order": 2, "min_angle": 25.0, "refine": [], "layers": 0},
            "cases": cases, "combos": [], "combo_rule": None, "check_settings": {"k": 1.0, "span_ratio": 300.0, "drift": 0.005},
            "steps": [], "volume": volume, "contacts": [], "design_members": [], "next": max(ids, default=0) + 1}


def face(i: int) -> dict:
    return {"on": "face", "face": int(i)}


def dumps(model: dict) -> str:
    return json.dumps(model, separators=(",", ":"), allow_nan=False)


# ----------------------------------------------------------------------------------------------- running it
class MeshError(RuntimeError):
    pass


def run_script(cli: str, steps: list[dict], workdir: Path, timeout: float = 600.0,
               progress: Callable[[int, int, str], None] | None = None) -> list[Any]:
    """Run `datum-mesh-cli run script.json` in `workdir`; returns each step's result in order. Progress is reported as
    each step's answer arrives. Raises MeshError with the program's own message when a step fails or the time runs out."""
    workdir.mkdir(parents=True, exist_ok=True)
    script = workdir / "script.json"
    script.write_text(json.dumps(steps, indent=1), encoding="utf-8")
    proc = subprocess.Popen([cli, "run", str(script)], cwd=str(workdir), stdout=subprocess.PIPE, stderr=subprocess.PIPE,  # noqa: S603
                            text=True, encoding="utf-8", bufsize=1 << 20)
    results: list[Any] = []
    err: list[str] = []
    timer = threading.Timer(timeout, proc.kill)
    timer.start()
    t_err = threading.Thread(target=lambda: err.append(proc.stderr.read() if proc.stderr else ""), daemon=True)
    t_err.start()
    dec = json.JSONDecoder()
    buf = ""
    t0 = time.time()
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            buf += line
            if line.rstrip() != "}":          # each answer is a pretty-printed object that ends with a "}" line of its own
                continue
            try:
                obj, end = dec.raw_decode(buf.strip())
            except ValueError:
                continue
            buf = ""
            results.append(obj.get("result"))
            if progress:
                progress(len(results), len(steps), f"{obj.get('command')} done after {time.time() - t0:.0f} s")
        proc.wait()
    finally:
        timer.cancel()
    t_err.join(5)
    if proc.returncode != 0 or len(results) < len(steps):
        msg = "".join(err).strip()
        if proc.returncode is not None and proc.returncode < 0 or (not msg and time.time() - t0 >= timeout):
            raise MeshError(f"Datum Mesh did not finish within {timeout:.0f} s.")
        raise MeshError(f"Datum Mesh stopped at step {len(results) + 1} of {len(steps)}: {msg or 'no message'}")
    return results
