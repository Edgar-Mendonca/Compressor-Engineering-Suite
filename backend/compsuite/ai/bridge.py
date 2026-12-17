"""The bridge: ``CentriForge.exe --mcp`` (no window), started by Claude Desktop or Claude Code (Datum Plan's ai.rs ``bridge``,
``answer``, ``forward``, ``extension``, ``setup_claude``).

It speaks MCP on stdio (JSON-RPC, one message per line) and passes each tool call to the open CentriForge window over
127.0.0.1, with the port and key the window wrote to ai-link.json when the user switched the link on. The tool list comes from
the open window (``_tools``), so a newer CentriForge's tools reach the assistant without reinstalling anything; with the window
closed it is this copy's list, and a call says plainly that the window is closed.

Standard library only (it must start in a moment, and the small CentriForge-link.exe of the Claude Desktop extension is built
from it).
"""

from __future__ import annotations

import json
import os
import socket
import sys
import zipfile
from pathlib import Path
from typing import Any, Callable, Optional

from compsuite import __version__
from compsuite.ai import tools as T

PROTOCOL = "2025-06-18"
CONNECT_S, ANSWER_S = 3.0, 600.0
MAX_LINE = 8 << 20
OFF = ("CentriForge is not open, or its AI Link is off. Ask the user to open CentriForge and click Tools › AI Link (off and on "
       "again if it says on). Do not use the screen or start another copy of CentriForge instead.")


def link_file() -> Path:
    from compsuite.core.paths import data_dir
    return data_dir() / "ai-link.json"


def forward(name: str, args: Any) -> Any:
    """One tool call to the open window; its result, or a ToolCallError with the reason."""
    try:
        link = json.loads(link_file().read_text())
        port = int(link["port"])
        if not 0 < port < 65536:
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        raise CallError(OFF) from None
    try:
        s = socket.create_connection(("127.0.0.1", port), timeout=CONNECT_S)
    except OSError:
        raise CallError(OFF) from None
    with s:
        s.settimeout(ANSWER_S)
        try:
            s.sendall((json.dumps({"key": link.get("key", ""), "name": name, "arguments": args or {}}) + "\n").encode())
            buf = b""
            while b"\n" not in buf:
                part = s.recv(1 << 16)
                if not part:
                    break
                buf += part
                if len(buf) > 4 * MAX_LINE:
                    raise CallError("CentriForge's answer is too large.")
        except OSError as exc:
            raise CallError(f"CentriForge did not answer: {exc}") from None
    try:
        r = json.loads(buf.split(b"\n", 1)[0])
    except ValueError:
        raise CallError("CentriForge's answer could not be read.") from None
    if isinstance(r, dict) and "ok" in r:
        return r["ok"]
    if isinstance(r, dict) and r.get("err"):
        raise CallError(str(r["err"]))
    raise CallError("CentriForge's answer was empty.")


class CallError(Exception):
    pass


def answer(msg: Any, call: Callable[[str, Any], Any], mode: str = "window") -> Optional[dict]:
    """The reply to one MCP message (None for a notification)."""
    if not isinstance(msg, dict) or "id" not in msg:
        return None
    mid, method, p = msg["id"], str(msg.get("method", "")), msg.get("params") or {}
    instr = T.INSTRUCTIONS if mode == "window" else T.FILE_INSTRUCTIONS

    def ok(result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def err(code, message):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}

    if method == "initialize":
        return ok({"protocolVersion": p.get("protocolVersion") or PROTOCOL, "capabilities": {"tools": {}, "prompts": {}},
                   "serverInfo": {"name": T.NAME if mode == "window" else f"{T.NAME}-file", "title": T.TITLE, "version": __version__},
                   "instructions": instr})
    if method == "ping":
        return ok({})
    if method == "prompts/list":
        return ok({"prompts": T.PROMPTS})
    if method == "prompts/get":
        try:
            text = T.prompt(str(p.get("name", "")), p.get("arguments") or {})
        except ValueError as e:
            return err(-32602, str(e))
        return ok({"messages": [{"role": "user", "content": {"type": "text", "text": text}}]})
    if method == "tools/list":
        tl = None
        if mode == "window":   # the open window's list (a newer CentriForge may have more tools), else this copy's
            try:
                got = call("_tools", {})
                tl = got if isinstance(got, list) and got else None
            except Exception:  # noqa: BLE001
                tl = None
        return ok({"tools": tl or T.tools(mode)})
    if method == "tools/call":
        try:
            v = call(str(p.get("name", "")), p.get("arguments") or {})
        except CallError as e:
            return ok({"content": [{"type": "text", "text": str(e)}], "isError": True})
        except Exception as e:  # noqa: BLE001 - a failing tool is an error result, never a crash
            return ok({"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True})
        content = []
        if isinstance(v, dict) and isinstance(v.get("_image"), dict):
            img = v.pop("_image")
            content.append({"type": "image", "data": img.get("data"), "mimeType": img.get("mimeType", "image/png")})
        content.append({"type": "text", "text": json.dumps(v, indent=1, ensure_ascii=False, default=str)})
        return ok({"content": content, "isError": False})
    return err(-32601, f"Method not found: {method}")


def _stdio():
    """Binary stdin/stdout, also in the windowed (no console) exe that Claude starts with pipes."""
    def std(n: int, mode: str):
        stream = sys.stdin if n == 0 else sys.stdout
        if stream is not None:
            try:
                return stream.buffer if hasattr(stream, "buffer") else stream
            except (AttributeError, ValueError):
                pass
        try:
            return os.fdopen(n, mode, buffering=0)
        except OSError:
            if sys.platform != "win32":
                raise
        import ctypes
        import msvcrt
        h = ctypes.windll.kernel32.GetStdHandle(-10 if n == 0 else -11)
        return os.fdopen(msvcrt.open_osfhandle(h, os.O_RDONLY if n == 0 else os.O_WRONLY), mode, buffering=0)
    return std(0, "rb"), std(1, "wb")


def serve(call: Callable[[str, Any], Any], mode: str = "window", inp=None, out=None) -> int:
    """MCP on stdio until the client closes stdin: one JSON-RPC message per line in, one reply per line out."""
    if inp is None or out is None:
        inp, out = _stdio()
        # stray prints of the engine must never reach the protocol stream
        sys.stdout = sys.stderr if sys.stderr is not None else open(os.devnull, "w")
    for raw in iter(inp.readline, b""):
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            rep = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            if isinstance(msg, list):   # a batch
                reps = [r for r in (answer(m, call, mode) for m in msg) if r is not None]
                rep = reps or None
            else:
                rep = answer(msg, call, mode)
        if rep is not None:
            out.write((json.dumps(rep, ensure_ascii=False) + "\n").encode("utf-8"))
            out.flush()
    return 0


def main(argv: Optional[list] = None) -> int:
    return serve(forward, "window")


# ---------------------------------------------------------------- Claude Desktop: the extension and the settings file
def claude_config() -> Optional[Path]:
    """Claude Desktop's settings file. On Windows, Claude Desktop installed as a packaged app keeps it in its own folder
    (%LOCALAPPDATA%\\Packages\\Claude_…\\LocalCache\\Roaming\\Claude); that one is looked for first."""
    if os.environ.get("CENTRIFORGE_CLAUDE_CONFIG"):
        return Path(os.environ["CENTRIFORGE_CLAUDE_CONFIG"])
    if sys.platform == "win32":
        pk = Path(os.environ.get("LOCALAPPDATA", "")) / "Packages"
        try:
            for d in sorted(pk.iterdir()) if pk.is_dir() else []:
                own = d / "LocalCache" / "Roaming" / "Claude"
                if d.name.startswith("Claude_") and own.is_dir():
                    return own / "claude_desktop_config.json"
        except OSError:
            pass
        base = os.environ.get("APPDATA")
        return Path(base) / "Claude" / "claude_desktop_config.json" if base else None
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    return Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "Claude" / "claude_desktop_config.json"


def config_names_us(cfg: Optional[Path], cmd: dict) -> bool:
    try:
        v = json.loads(cfg.read_text(encoding="utf-8")) if cfg else {}
        return (v.get("mcpServers") or {}).get(T.NAME, {}).get("command") == cmd["command"]
    except (OSError, ValueError, AttributeError):
        return False


def setup_claude(cmd: dict, cfg: Optional[Path] = None) -> Path:
    """Adds CentriForge to Claude Desktop's settings: everything else in the file is kept, a .bak copy is written first, the
    file is written atomically, and a file that is not valid JSON is left alone."""
    f = cfg or claude_config()
    if f is None:
        raise ValueError("Claude Desktop's settings folder was not found.")
    old = None
    try:
        old = f.read_text(encoding="utf-8")
    except FileNotFoundError:
        pass
    if old and old.strip():
        try:
            v = json.loads(old)
        except ValueError:
            raise ValueError(f"{f} is not valid JSON, so it was left as it is. Add CentriForge by hand (the text in this dialog).") from None
    else:
        v = {}
    if not isinstance(v, dict):
        raise ValueError(f"{f} has an unexpected layout; it was left as it is.")
    if not isinstance(v.get("mcpServers"), dict):
        v["mcpServers"] = {}
    v["mcpServers"][T.NAME] = cmd
    f.parent.mkdir(parents=True, exist_ok=True)
    if old is not None:
        f.with_name(f.name + ".bak").write_text(old, encoding="utf-8")
    tmp = f.with_name(f.name + ".part")
    tmp.write_text(json.dumps(v, indent=2), encoding="utf-8")
    os.replace(tmp, f)
    return f


LINK_EXE = "CentriForge-link.exe" if sys.platform == "win32" else "CentriForge-link"


def link_exe() -> Optional[Path]:
    """The small bridge program shipped beside CentriForge.exe (built from this module); None in the source tree."""
    if os.environ.get("CENTRIFORGE_LINK_EXE"):
        p = Path(os.environ["CENTRIFORGE_LINK_EXE"])
        return p if p.is_file() else None
    if getattr(sys, "frozen", False):
        p = Path(sys.executable).with_name(LINK_EXE)
        return p if p.is_file() else None
    return None


def manifest(bin_path: str) -> dict:
    platform = "win32" if sys.platform == "win32" else "darwin" if sys.platform == "darwin" else "linux"
    return {"manifest_version": "0.3", "name": T.NAME, "display_name": T.TITLE, "version": __version__,
            "description": "Read and change the compressor project open in CentriForge: inputs, cases, runs, results, checks and reports.",
            "long_description": ("Works with the project you have open in CentriForge, on this computer only. Switch it on in "
                                 "CentriForge (Tools › AI Link). Every change shows at once and is one Undo step in CentriForge; "
                                 "nothing is saved unless you ask."),
            "author": {"name": "CentriForge contributors", "url": "https://github.com/Edgar-Mendonca/Compressor-Engineering-Suite"},
            "homepage": "https://github.com/Edgar-Mendonca/Compressor-Engineering-Suite", "license": "MIT", "icon": "icon.png",
            "keywords": ["compressor", "engineering", "rotordynamics", "API 617"],
            "server": {"type": "binary", "entry_point": bin_path, "mcp_config": {"command": "${__dirname}/" + bin_path, "args": ["--mcp"]}},
            "tools": [{"name": t["name"], "description": t["description"]} for t in T.tools("window")],
            "prompts": [{"name": p["name"], "description": p["description"], "arguments": [a["name"] for a in p["arguments"]],
                         "text": T.prompt(p["name"], {a["name"]: "{" + a["name"] + "}" for a in p["arguments"]})} for p in T.PROMPTS],
            # newer CentriForge versions add tools: the client takes the list the server gives, not only these
            "tools_generated": True, "prompts_generated": True,
            "compatibility": {"platforms": [platform]}}


def icon_png() -> bytes:
    return (Path(__file__).resolve().parent.parent / "data" / "ai" / "icon.png").read_bytes()


def extension(folder: Path, exe: Optional[Path] = None) -> Path:
    """Makes CentriForge.mcpb in `folder`: the manifest, the icon and the bridge program (CentriForge-link.exe). Claude Desktop
    installs it with one click; it keeps working after CentriForge updates, as the bridge only passes calls on and asks the
    open window for the tool list."""
    exe = exe or link_exe()
    if exe is None or not Path(exe).is_file():
        raise ValueError("The extension is made by the installed CentriForge (it holds CentriForge-link.exe). From the source "
                         "tree, use 'Add to Claude Desktop's settings' or the Claude Code command instead.")
    bin_path = "server/" + LINK_EXE
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / "CentriForge.mcpb"
    tmp = folder / "CentriForge.mcpb.part"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data, mode in (("manifest.json", json.dumps(manifest(bin_path), indent=2).encode(), 0o644),
                                 ("icon.png", icon_png(), 0o644), (bin_path, Path(exe).read_bytes(), 0o755)):
            zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (0o100000 | mode) << 16
            z.writestr(zi, data)
    os.replace(tmp, f)
    return f

