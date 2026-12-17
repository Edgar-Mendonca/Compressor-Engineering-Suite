"""The AI Link in the app (Datum Plan's ai.rs ``start``/``listen``/``serve``/``keep``/``ours``/``stop``/``run``), in the engine
process of the CentriForge window, with its routes for the window (/api/ai/...).

While the user has the link on, a listener on 127.0.0.1 (a free port the system picks) takes one JSON line per connection
from the bridge (``CentriForge.exe --mcp``): {"key", "name", "arguments"} and answers one line {"ok": result} or {"err": …}.
The key (128 bits, new each time the link is switched on) and the port are written to ``ai-link.json`` in the app's settings
folder (core.paths.data_dir, where settings.json is), readable only by the user; the key is compared in constant time.

The project lives in the window (the front-end store), so a tool call is handed to the window: the window asks for the next
call (GET /api/ai/next, a long poll while the link is on), runs it on the open project (on its own, or with POST
/api/ai/exec, which runs assist.call on the project it sends), applies a change through its Undo, shows a note, and posts the
answer (POST /api/ai/done). Calls are served one at a time. If no window asks for calls, the bridge hears so at once.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
import socket
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from compsuite.ai import tools as T
from compsuite.core.paths import FROZEN, data_dir

MAX_LINE = 8 << 20        # a request larger than this is refused
READ_TIMEOUT_S = 10.0     # to read the request line
TAKE_TIMEOUT_S = 8.0      # for the window to take a call (it asks again within a moment while it is open)
ANSWER_TIMEOUT_S = 590.0  # for the window to answer (a full run takes minutes; the bridge waits 600 s)
POLL_S = 20.0             # one long poll of the window
BEAT_S = 70.0             # a window running a call says so every few seconds; silent this long = gone (closed mid-call)

WINDOW_CLOSED = ("The CentriForge window is not answering (it is closed, or the page is reloading). Ask the user to open "
                 "CentriForge and switch on Tools › AI Link. Do not use the screen or start another copy of CentriForge.")


def link_file() -> Path:
    return data_dir() / "ai-link.json"


def settings_file() -> Path:
    return data_dir() / "settings.json"


def remembered() -> bool:
    try:
        return bool(json.loads(settings_file().read_text()).get("ai_link"))
    except (OSError, ValueError, AttributeError):
        return False


def remember(on: bool) -> None:
    f = settings_file()
    try:
        d = json.loads(f.read_text())
        if not isinstance(d, dict):
            d = {}
    except (OSError, ValueError):
        d = {}
    d["ai_link"] = bool(on)
    write_atomic(f, json.dumps(d, indent=1).encode())


def write_atomic(f: Path, data: bytes, private: bool = False) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f".{f.name}.{os.getpid()}.part")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if private else 0o644)
    with os.fdopen(fd, "wb") as h:
        h.write(data)
    os.replace(tmp, f)


def new_key() -> str:
    """128 bits from the system's random source, as 32 hex characters."""
    return secrets.token_hex(16)


def ours(f: Path) -> bool:
    """Whether the link file is this process's (another CentriForge window's file is left alone)."""
    try:
        return json.loads(f.read_text()).get("pid") == os.getpid()
    except (OSError, ValueError, AttributeError):
        return False


class Link:
    """One link: the listener, the key file and the hand-over of calls to the window."""

    def __init__(self):
        self.lock = threading.Lock()          # one call at a time
        self.cv = threading.Condition()
        self.on = False
        self.port = 0
        self.key = ""
        self.sock: Optional[socket.socket] = None
        self.mine = ""
        self.pending: Optional[dict] = None   # {"id", "name", "arguments", "taken", "answer"}
        self.last_poll = 0.0
        self.waiting = 0                      # long polls of the window waiting now
        self.gen = 0                          # a page that leaves (bye) ends its long polls
        self.calls = 0
        self.last_tool = ""

    # ---- on / off
    def start(self) -> None:
        with self.cv:
            if self.on:
                return
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind(("127.0.0.1", 0))            # this computer only; the system picks a free port
            s.listen(4)
            self.sock, self.port, self.key, self.on = s, s.getsockname()[1], new_key(), True
            self.mine = json.dumps({"port": self.port, "key": self.key, "pid": os.getpid(), "app": T.NAME})
            write_atomic(link_file(), self.mine.encode(), private=True)
        threading.Thread(target=self._listen, args=(s, self.key), daemon=True, name="ai-link").start()
        threading.Thread(target=self._keep, args=(s,), daemon=True, name="ai-link-keep").start()

    def stop(self) -> None:
        with self.cv:
            s, self.sock, self.on, self.key = self.sock, None, False, ""
            if self.pending and self.pending.get("answer") is None:
                self.pending["answer"] = {"err": "The user switched the AI Link off."}
            self.cv.notify_all()
        if s is not None:   # wake the listener so it ends, and stop listening (shutdown first: close alone leaves accept() waiting)
            for f in (lambda: s.shutdown(socket.SHUT_RDWR), s.close):
                try:
                    f()
                except OSError:
                    pass
        f = link_file()
        if ours(f):                            # only this window's file: another window's link stays reachable
            try:
                f.unlink()
            except OSError:
                pass

    def _keep(self, s: socket.socket) -> None:
        """Writes the link file again if it disappears while the link is on (a second copy of the app may remove its own)."""
        while self.on and self.sock is s:
            time.sleep(2.0)
            if self.on and self.sock is s and not link_file().exists():
                try:
                    write_atomic(link_file(), self.mine.encode(), private=True)
                except OSError:
                    pass

    # ---- the listener
    def _listen(self, s: socket.socket, key: str) -> None:
        while True:
            try:
                c, _ = s.accept()
            except OSError:
                return                          # closed: the link is off
            if not self.on or self.sock is not s:
                c.close()
                return
            try:
                self._serve(c, key)
            except Exception as exc:  # noqa: BLE001 - one bad call never stops the link
                try:
                    c.sendall((json.dumps({"err": f"The AI Link failed: {exc}"}) + "\n").encode())
                except OSError:
                    pass
            finally:
                c.close()

    def _serve(self, c: socket.socket, key: str) -> None:
        c.settimeout(READ_TIMEOUT_S)
        buf = b""
        while b"\n" not in buf:
            part = c.recv(65536)
            if not part:
                break
            buf += part
            if len(buf) > MAX_LINE:
                c.sendall(b'{"err": "The request is too large."}\n')
                return
        try:
            msg = json.loads(buf.split(b"\n", 1)[0] or b"{}")
        except ValueError:
            c.sendall(b'{"err": "The request could not be read."}\n')
            return
        if not isinstance(msg, dict) or not hmac.compare_digest(str(msg.get("key", "")).encode(), key.encode()):
            c.sendall((json.dumps({"err": "Wrong key: ask the user to switch the AI Link off and on in CentriForge (Tools › AI Link)."}) + "\n").encode())
            return
        name, args = str(msg.get("name", "")), msg.get("arguments") or {}
        out = self.run(name, args)
        c.settimeout(30.0)
        c.sendall((json.dumps(out, default=str) + "\n").encode())

    def run(self, name: str, args: Any) -> dict:
        """One tool call: the list itself, else handed to the window and its answer waited for."""
        if name == "_tools":
            return {"ok": T.tools("window")}
        if name not in T.WHERE or T.WHERE[name] == "file":
            return {"err": f"No tool '{name}' (tools/list has them)"}
        with self.lock:
            cid = uuid.uuid4().hex
            with self.cv:
                if not self.on or (not self.waiting and time.time() - self.last_poll > 3.0):
                    return {"err": WINDOW_CLOSED}
                self.pending = {"id": cid, "name": name, "arguments": args if isinstance(args, dict) else {}, "taken": False, "answer": None}
                self.cv.notify_all()
                t0 = time.monotonic()
                while not self.pending["taken"] and self.pending["answer"] is None:
                    if time.monotonic() - t0 > TAKE_TIMEOUT_S:
                        self.pending = None
                        return {"err": WINDOW_CLOSED}
                    self.cv.wait(0.25)
                t1 = time.monotonic()
                self.pending["beat"] = t1
                while self.pending["answer"] is None:
                    if time.monotonic() - t1 > ANSWER_TIMEOUT_S:
                        self.pending = None
                        return {"err": "CentriForge did not finish in time (10 minutes). Ask the user what the window shows."}
                    if time.monotonic() - self.pending["beat"] > BEAT_S:
                        self.pending = None
                        return {"err": WINDOW_CLOSED}
                    self.cv.wait(0.5)
                ans = self.pending["answer"]
                self.pending = None
            self.calls += 1
            self.last_tool = name
            return ans

    # ---- the window's side
    def next_call(self, wait_s: float = POLL_S) -> Optional[dict]:
        t0 = time.monotonic()
        with self.cv:
            gen = self.gen
            self.waiting += 1
            try:
                while True:
                    self.last_poll = time.time()
                    p = self.pending
                    if p is not None and not p["taken"]:
                        p["taken"] = True
                        self.cv.notify_all()
                        return {"id": p["id"], "name": p["name"], "arguments": p["arguments"]}
                    if not self.on or self.gen != gen or time.monotonic() - t0 >= wait_s:
                        return None
                    self.cv.wait(min(1.0, wait_s))
            finally:
                self.waiting -= 1
                self.last_poll = time.time()

    def beat(self, cid: str) -> bool:
        """The window is still running call `cid`."""
        with self.cv:
            if self.pending is None or self.pending["id"] != cid:
                return False
            self.pending["beat"] = time.monotonic()
            return True

    def bye(self) -> None:
        """The page is leaving (closed or reloading): its long polls end, so no call is handed to it any more."""
        with self.cv:
            self.gen += 1
            self.last_poll = 0.0
            self.cv.notify_all()

    def done(self, cid: str, answer: dict) -> bool:
        with self.cv:
            if self.pending is None or self.pending["id"] != cid:
                return False
            self.pending["answer"] = answer
            self.cv.notify_all()
            return True


LINK = Link()


# ---------------------------------------------------------------- Claude Desktop and Claude Code (info for the dialog)
def exe_command() -> dict:
    """How the bridge is started: the installed app's exe with --mcp, or (from the source tree) Python with the module."""
    if FROZEN:
        return {"command": sys.executable, "args": ["--mcp"]}
    backend = str(Path(__file__).resolve().parents[2])
    return {"command": sys.executable, "args": ["-m", "compsuite.ai", "--mcp"], "env": {"PYTHONPATH": backend}}


def _q(s: str) -> str:
    return f'"{s}"' if any(ch in s for ch in ' &()') else s


def info() -> dict:
    from compsuite.ai import bridge
    cmd = exe_command()
    cfg = bridge.claude_config()
    line = " ".join(_q(x) for x in [cmd["command"], *cmd["args"]])
    file_args = [a for a in cmd["args"] if a != "--mcp"] + ["--mcp-file"]
    file_line = " ".join(_q(x) for x in [cmd["command"], *file_args]) + ' "C:\\path\\to\\project.cfproj"'
    env = "".join(f" -e {k}={_q(v)}" for k, v in (cmd.get("env") or {}).items())
    return {"on": LINK.on, "remembered": remembered(), "window": time.time() - LINK.last_poll < 30, "calls": LINK.calls,
            "last_tool": LINK.last_tool, "exe": cmd["command"], "frozen": FROZEN, "tools": len(T.tools("window")),
            "file_tools": len(T.tools("file")), "claude_config": str(cfg) if cfg else None,
            "claude_set": bridge.config_names_us(cfg, cmd), "extension": bridge.link_exe() is not None,
            "snippet": json.dumps({"mcpServers": {T.NAME: cmd}}, indent=2),
            "code_line": f"claude mcp add {T.NAME}{env} -- {line}",
            "file_line": f"claude mcp add {T.NAME}-file{env} -- {file_line}",
            "link_file": str(link_file()),
            "needs": T.NEEDS, "self": sorted(WINDOW_SELF)}


# Tools the window runs itself (frontend/src/shell/ai.tsx); every other tool goes through /api/ai/exec.
WINDOW_SELF = {"run", "cancel_run", "pick_case", "get_view", "open_view", "list_documents", "switch_document", "list_charts",
               "send_chart_to_datum_plot", "edit_chart", "export_chart", "print_pdf", "undo", "redo"}


# ---------------------------------------------------------------- routes for the window
_LOCAL = ("127.0.0.1", "localhost", "[::1]", "testserver")


def _local_only(request: Request) -> None:
    """The AI routes answer the app's own page only: not a web page of another site (the app allows any origin for its other
    routes), and not a name that merely resolves to this computer (DNS rebinding)."""
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].lower()
    origin = request.headers.get("origin")
    o_host = origin.split("//", 1)[-1].rsplit(":", 1)[0].lower() if origin else None
    if host not in _LOCAL or (o_host is not None and o_host not in _LOCAL):
        raise HTTPException(403, "The AI Link answers CentriForge's own window only.")


router = APIRouter(prefix="/api/ai", tags=["ai"], dependencies=[Depends(_local_only)])


class LinkReq(BaseModel):
    on: bool


class DoneReq(BaseModel):
    id: str
    ok: Any = None
    err: Optional[str] = None


class ExecReq(BaseModel):
    name: str
    arguments: dict = {}
    doc: dict = {}


@router.get("/state")
def state():
    return info()


@router.post("/link")
def set_link(req: LinkReq):
    try:
        LINK.start() if req.on else LINK.stop()
    except OSError as exc:
        raise HTTPException(500, f"The AI Link could not start: {exc}") from exc
    remember(req.on)
    return info()


@router.get("/next")
def next_call(wait: float = POLL_S):
    """The window's long poll: the next tool call for it, or {} after a while."""
    if not LINK.on:
        return {"off": True}
    return LINK.next_call(max(0.0, min(wait, 30.0))) or {}


@router.post("/done")
def done(req: DoneReq):
    ans = {"err": req.err} if req.err is not None else {"ok": req.ok}
    return {"taken": LINK.done(req.id, ans)}


class BeatReq(BaseModel):
    id: str


@router.post("/beat")
def beat(req: BeatReq):
    return {"running": LINK.beat(req.id)}


@router.post("/bye")
def bye():
    LINK.bye()
    return {}


@router.post("/exec")
def exec_tool(req: ExecReq):
    """Runs a tool on the project the window sends (assist.call); the window applies a change through its Undo."""
    from compsuite.ai import assist
    d = req.doc or {}
    doc = assist.Doc(project=d.get("project"), results=d.get("results"), stale=bool(d.get("stale")), file_path=d.get("file_path"),
                     dirty=bool(d.get("dirty")), view=d.get("view"), runall=d.get("runall"), mode="window")
    if req.name not in T.WHERE and req.name not in assist.INTERNAL:
        return {"err": f"No tool '{req.name}'"}
    try:
        return assist.call(doc, req.name, req.arguments)
    except assist.ToolError as e:
        return {"err": str(e)}
    except Exception as e:  # noqa: BLE001 - a failing tool is an error for the assistant, never a crash (guard)
        return {"err": f"{req.name} failed: {type(e).__name__}: {e}"}


@router.post("/extension")
def make_extension():
    from compsuite.ai import bridge
    from compsuite.ai.assist import downloads
    try:
        f = bridge.extension(downloads())
    except (OSError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"path": str(f)}


@router.post("/setup-claude")
def setup_claude():
    from compsuite.ai import bridge
    try:
        return {"path": str(bridge.setup_claude(exe_command()))}
    except (OSError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc

