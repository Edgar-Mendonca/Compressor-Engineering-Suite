"""Start-up of the MCP modes, shared by CentriForge.exe (desktop.main), CentriForge-link.exe, ``python -m compsuite.ai`` and
``compsuite mcp``. Checked before anything else, so no window opens and nothing heavy is loaded for the bridge."""

from __future__ import annotations

from typing import Optional


def wants_mcp(argv: list) -> bool:
    return "--mcp" in argv or "--mcp-file" in argv


def mcp_main(argv: Optional[list] = None) -> Optional[int]:
    """Runs the bridge (--mcp) or the file server (--mcp-file [FILE]); None when neither is asked for."""
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--mcp-file" in argv:
        from compsuite.ai.mcpfile import main
        return main(argv)
    if "--mcp" in argv:
        from compsuite.ai.bridge import main
        return main(argv)
    return None
