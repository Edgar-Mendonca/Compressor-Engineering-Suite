"""PyInstaller entry point of CentriForge-link.exe: the AI Link's bridge alone (MCP on stdio, standard library only), the
program inside the Claude Desktop extension (CentriForge.mcpb). CentriForge.exe --mcp does the same from the installed app."""

import sys

from compsuite.ai.bridge import main

if __name__ == "__main__":
    sys.exit(main())
