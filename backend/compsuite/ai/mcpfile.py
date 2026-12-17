"""The tools on a project file without the window: ``CentriForge.exe --mcp-file [FILE]`` and ``compsuite mcp [FILE]``
(Datum Plan's mcpfile.rs), for assistants such as Claude Code:

    claude mcp add centriforge-file -- "C:\\...\\CentriForge.exe" --mcp-file "C:\\work\\study.cfproj"

MCP on stdio, served directly (no bridge, no window). The project is held in memory with its own undo and redo; the engine runs
in this process. Nothing is written to the project file until save_project (save_project_as replaces an existing file only with
overwrite). Window tools (views, tabs, charts, print preview) are left out.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Optional

from compsuite.ai import tools as T
from compsuite.ai.bridge import CallError, serve

UNDO_MAX = 100


class FileServer:
    def __init__(self, path: Optional[str] = None):
        from compsuite.ai.assist import Doc
        self.doc = Doc(project=None, mode="file")
        if path:
            self.open(path)

    def open(self, path: str) -> None:
        from compsuite.ai.assist import read_project
        p = Path(path).expanduser().resolve()
        self.doc.project = read_project(str(p))
        self.doc.file_path = str(p)
        self.doc.results, self.doc.runall, self.doc.dirty, self.doc.undo, self.doc.redo = None, None, False, [], []

    def _stale(self) -> None:
        from compsuite.ai.assist import run_key
        d = self.doc
        d.stale = bool(d.results) and d.ran_key != run_key(d.project)

    def call(self, name: str, args: Any) -> Any:
        from compsuite.ai import assist
        if name not in T.WHERE or T.WHERE[name] == "window":
            raise CallError(f"No tool '{name}' without the window (tools/list has them)")
        d = self.doc
        self._stale()
        try:
            out = assist.call(d, name, args if isinstance(args, dict) else {})
        except assist.ToolError as e:
            raise CallError(str(e)) from None
        except Exception as e:  # noqa: BLE001 - an error for the assistant, never a crash
            raise CallError(f"{name} failed: {type(e).__name__}: {e}") from None
        if "open" in out:
            o = out["open"]
            d.project, d.file_path, d.results, d.runall = o["project"], o.get("path"), None, None
            d.dirty, d.undo, d.redo = o.get("path") is None, [], []
        if "project" in out:
            d.undo = (d.undo + [d.project])[-UNDO_MAX:]
            d.redo = []
            d.project, d.dirty = out["project"], True
            d.runall = None
        if out.get("undo"):
            d.redo.append(d.project)
            d.project, d.dirty, d.runall = d.undo.pop(), True, None
        if out.get("redo"):
            d.undo.append(d.project)
            d.project, d.dirty, d.runall = d.redo.pop(), True, None
        if "results" in out:
            d.results, d.ran_key, d.stale = out["results"], assist.run_key(d.project), False
        if "runall" in out:
            d.runall = out["runall"]
        if (out.get("ui") or {}).get("saved"):
            d.file_path, d.dirty = out["ui"]["saved"], False
        res = out.get("result")
        if out.get("project") is not None and isinstance(res, dict):
            res = {**res, "unsaved": "changed in memory; save_project writes it to the file when the user asks"}
        return res


def main(argv: Optional[list] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    path = None
    if "--mcp-file" in argv:
        i = argv.index("--mcp-file")
        path = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("--") else None
    elif argv and not argv[0].startswith("-"):
        path = argv[0]
    try:
        srv = FileServer(path)
    except Exception as e:  # noqa: BLE001 - start anyway; the assistant can open another file
        srv = FileServer(None)
        if sys.stderr is not None:
            sys.stderr.write(f"CentriForge: {path} could not be opened: {e}\n")
    return serve(srv.call, "file")
