"""``python -m compsuite.ai --mcp`` (the bridge) or ``python -m compsuite.ai --mcp-file FILE`` (the file server), from the
source tree; the installed app does the same with ``CentriForge.exe --mcp`` / ``--mcp-file``."""

import sys

from compsuite.ai.entry import mcp_main

sys.exit(mcp_main(sys.argv[1:]) or 0)
