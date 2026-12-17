"""AI Link (0.7.8): the user's own AI assistant (Claude Desktop, Claude Code) works on the project open in CentriForge
through the Model Context Protocol (MCP), after the Datum family's design (Datum Plan's AI Link).

  tools.py    the tool list, annotations, instructions and prompts (standard library only: the bridge loads it)
  assist.py   what each tool does on a project and its results (through the app's own model and engine)
  link.py     the link in the app: a 127.0.0.1 listener while the link is on, the key file, and the window's queue
  bridge.py   ``CentriForge.exe --mcp``: MCP on stdio for Claude, each call passed to the open window (standard library only)
  mcpfile.py  ``CentriForge.exe --mcp-file FILE``: the same tools on a .cfproj file, without the window

Nothing listens unless the user switches the link on; only programs on this computer can reach it, with a key that changes
each time; every change goes through the window's Undo and is shown; nothing is saved unless the user asks.
"""
