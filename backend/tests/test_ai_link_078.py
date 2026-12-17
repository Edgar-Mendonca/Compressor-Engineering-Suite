"""AI Link (0.7.8): the bridge, the link in the app, the extension, Claude Desktop's settings and the file server.

After the Datum family's tests (AI-LINK.md §6): the bridge lists tools and says when the window is closed; a change through
the bridge lands in the open project and undoes; a wrong key is refused; the extension holds a manifest, the icon and the
bridge; a window keeps its link file and leaves another window's alone; keys differ. Invented data only (the examples and the
invented datasheet fixture)."""

from __future__ import annotations

import copy
import io
import json
import os
import socket
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from compsuite.ai import assist, bridge, link, tools as T
from compsuite.ai.mcpfile import FileServer

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CENTRIFORGE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CENTRIFORGE_DOWNLOADS", str(tmp_path / "dl"))
    monkeypatch.setenv("CENTRIFORGE_NO_LAUNCH", "1")
    yield tmp_path
    link.LINK.stop()


def rpc(method, params=None, i=1):
    return {"jsonrpc": "2.0", "id": i, "method": method, **({"params": params} if params is not None else {})}


# ---------------------------------------------------------------- the bridge
def test_the_bridge_lists_tools_and_says_when_the_window_is_closed(home):
    call = bridge.forward       # no link file: CentriForge is not open
    r = bridge.answer(rpc("initialize", {"protocolVersion": "2025-03-26"}), call)["result"]
    assert r["protocolVersion"] == "2025-03-26" and r["serverInfo"]["name"] == "centriforge"
    assert set(r["capabilities"]) == {"tools", "prompts"} and "Undo" in r["instructions"]
    tl = bridge.answer(rpc("tools/list"), call)["result"]["tools"]
    names = [t["name"] for t in tl]
    assert names == [t["name"] for t in T.tools("window")] and len(names) >= 40
    assert "open_view" in names and "print_pdf" in names
    ann = {t["name"]: t["annotations"] for t in tl}
    assert ann["get_checklist"]["readOnlyHint"] is True and ann["project_summary"]["readOnlyHint"] is True
    assert ann["set_inputs"]["readOnlyHint"] is False and ann["set_inputs"]["destructiveHint"] is False
    assert ann["delete_case"]["destructiveHint"] is True and ann["save_project"]["destructiveHint"] is True
    assert all(a["openWorldHint"] is False for a in ann.values())
    for t in tl:   # every schema is an object schema with known property types
        assert t["inputSchema"]["type"] == "object" and t["description"]
    c = bridge.answer(rpc("tools/call", {"name": "project_summary", "arguments": {}}), call)["result"]
    assert c["isError"] is True and "Tools › AI Link" in c["content"][0]["text"] and "another copy" in c["content"][0]["text"]
    assert bridge.answer(rpc("nope/nothing"), call)["error"]["code"] == -32601
    assert bridge.answer({"jsonrpc": "2.0", "method": "notifications/initialized"}, call) is None
    assert bridge.answer(rpc("ping"), call)["result"] == {}
    ps = bridge.answer(rpc("prompts/list"), call)["result"]["prompts"]
    assert {p["name"] for p in ps} == {"review_design", "explain_check", "compare_with_vendor", "what_if"}
    g = bridge.answer(rpc("prompts/get", {"name": "what_if", "arguments": {"input": "tip speed", "values": "280, 300"}}), call)["result"]
    assert "what_if" in g["messages"][0]["content"]["text"] and "280, 300" in g["messages"][0]["content"]["text"]
    assert bridge.answer(rpc("prompts/get", {"name": "explain_check", "arguments": {}}), call)["error"]["code"] == -32602
    # stdio framing: one message per line, a bad line gets -32700, a notification no reply
    inp = io.BytesIO(b'{"jsonrpc":"2.0","id":7,"method":"ping"}\nnot json\n{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
    out = io.BytesIO()
    bridge.serve(call, "window", inp, out)
    lines = [json.loads(x) for x in out.getvalue().decode().splitlines()]
    assert [x.get("id") for x in lines] == [7, None] and lines[1]["error"]["code"] == -32700


def test_the_exe_answers_mcp_without_a_window(home):
    """`CentriForge.exe --mcp` is desktop.main with --mcp: MCP on stdio, no window, back at once when stdin closes."""
    msgs = b"".join(json.dumps(m).encode() + b"\n" for m in (rpc("initialize", {}, 1), rpc("tools/list", None, 2),
                                                           rpc("tools/call", {"name": "list_cases", "arguments": {}}, 3)))
    env = {**os.environ, "PYTHONPATH": str(BACKEND)}
    t0 = time.time()
    p = subprocess.run([sys.executable, "-c", "import sys; from compsuite.desktop import main; sys.argv=['CentriForge','--mcp']; sys.exit(main())"],
                       input=msgs, capture_output=True, env=env, timeout=60)
    assert p.returncode == 0, p.stderr.decode()
    out = [json.loads(x) for x in p.stdout.decode().splitlines()]
    assert [x["id"] for x in out] == [1, 2, 3]
    assert out[2]["result"]["isError"] is True and "not open" in out[2]["result"]["content"][0]["text"]
    assert time.time() - t0 < 30
    # the bridge loads no engine: the module list of a bridge run has no numpy, pydantic or webview
    q = subprocess.run([sys.executable, "-c", "import sys, io; from compsuite.ai import bridge; bridge.serve(bridge.forward, 'window', io.BytesIO(b''), io.BytesIO());"
                        "print(sorted(m for m in ('numpy','pydantic','webview','fastapi') if m in sys.modules))"], capture_output=True, env=env, timeout=60)
    assert q.stdout.decode().strip() == "[]", q.stdout + q.stderr


# ---------------------------------------------------------------- the link with a window
class FakeWindow:
    """What frontend/src/shell/ai.tsx does, without a browser: asks for calls, runs them on its open project through the
    engine (/api/ai/exec), applies a change as an Undo step, and answers."""

    def __init__(self, client: TestClient, project: dict):
        self.c, self.project, self.undo, self.notes = client, project, [], []
        self.stop = False
        self.t = threading.Thread(target=self.loop, daemon=True)
        self.t.start()

    def loop(self):
        while not self.stop:
            call = self.c.get("/api/ai/next?wait=1").json()
            if not call.get("id"):
                continue
            try:
                if call["name"] == "undo":
                    if not self.undo:
                        raise RuntimeError("Nothing to undo")
                    self.project = self.undo.pop()
                    ans = {"ok": {"undone": True}}
                else:
                    out = self.c.post("/api/ai/exec", json={"name": call["name"], "arguments": call["arguments"],
                                                            "doc": {"project": self.project, "dirty": False}}).json()
                    if out.get("err"):
                        raise RuntimeError(out["err"])
                    if out.get("project"):
                        self.undo.append(self.project)
                        self.project = out["project"]
                        self.notes.append(out.get("what"))
                    ans = {"ok": out["result"]}
            except RuntimeError as e:
                ans = {"err": str(e)}
            self.c.post("/api/ai/done", json={"id": call["id"], **ans})


def test_a_change_through_the_bridge_lands_in_the_open_project_and_undoes(home):
    from compsuite.api.app import app
    from compsuite.examples import export_gas
    c = TestClient(app)
    st = c.post("/api/ai/link", json={"on": True}).json()
    assert st["on"] and st["remembered"] and link.remembered()
    f = link.link_file()
    info = json.loads(f.read_text())
    assert info["pid"] == os.getpid() and len(info["key"]) == 32 and 0 < info["port"] < 65536
    if os.name == "posix":
        assert f.stat().st_mode & 0o077 == 0          # only the user can read the key
    # the bridge reaches the link, but no window asks for calls: it hears so at once
    with pytest.raises(bridge.CallError, match="not answering"):
        bridge.forward("project_summary", {})
    # the window's tool list comes through the bridge (_tools)
    tl = bridge.answer(rpc("tools/list"), bridge.forward)["result"]["tools"]
    assert len(tl) == len(T.tools("window"))
    w = FakeWindow(c, export_gas().model_dump(mode="json"))
    try:
        time.sleep(0.3)
        s = bridge.forward("project_summary", {})
        assert s["name"] == "Example export gas compressor" and s["run"].startswith("not run")
        r = bridge.forward("set_inputs", {"changes": [{"path": "design_basis.max_tip_speed_m_s", "value": 310}, {"path": "cases.Normal.flow_value", "value": "50"}],
                                          "what": "raised the tip speed limit"})
        assert [(x["path"], x["old"], x["new"], x["unit"]) for x in r["changed"]] == [
            ("design_basis.max_tip_speed_m_s", 300.0, 310.0, "m/s"), ("cases.1.flow_value", 52.0, 50.0, "kg/s")]
        assert w.project["design_basis"]["max_tip_speed_m_s"] == 310 and w.project["cases"][1]["flow_value"] == 50.0
        assert w.notes == ["raised the tip speed limit"] and len(w.undo) == 1
        # the app's own checks refuse a bad value; nothing changes
        with pytest.raises(bridge.CallError, match="outside 50 to 600"):
            bridge.forward("set_inputs", {"changes": [{"path": "design_basis.max_tip_speed_m_s", "value": 900}]})
        with pytest.raises(bridge.CallError, match="must be above suction"):
            bridge.forward("set_inputs", {"changes": [{"path": "cases.Rated.discharge_pressure_bara", "value": 20}]})
        assert w.project["design_basis"]["max_tip_speed_m_s"] == 310 and len(w.undo) == 1
        bridge.forward("undo", {})
        assert w.project["design_basis"]["max_tip_speed_m_s"] == 300 and w.project["cases"][1]["flow_value"] == 52.0
        with pytest.raises(bridge.CallError, match="Nothing to undo"):
            bridge.forward("undo", {})
        # a tool the window does not have
        with pytest.raises(bridge.CallError, match="No tool"):
            bridge.forward("format_disk", {})
    finally:
        w.stop = True
        w.t.join(5)
    # a wrong key is refused, before anything runs
    with socket.create_connection(("127.0.0.1", info["port"]), timeout=3) as s:
        s.sendall(json.dumps({"key": "0" * 32, "name": "project_summary", "arguments": {}}).encode() + b"\n")
        assert "Wrong key" in json.loads(s.makefile().readline())["err"]
    # the routes answer the app's own page only
    assert c.get("/api/ai/state", headers={"origin": "https://example.com"}).status_code == 403
    assert c.get("/api/ai/state", headers={"host": "evil.example:80"}).status_code == 403
    # off: the file goes, nothing listens, and the choice is remembered
    c.post("/api/ai/link", json={"on": False})
    assert not f.exists() and not link.remembered()
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", info["port"]), timeout=1).close()
    with pytest.raises(bridge.CallError, match="not open"):
        bridge.forward("project_summary", {})


def test_a_window_keeps_its_link_file_and_leaves_another_windows_alone(home):
    link.LINK.start()
    f = link.link_file()
    mine = f.read_text()
    f.unlink()                                  # a second copy of the app removed "its" file when it closed
    for _ in range(40):
        if f.exists():
            break
        time.sleep(0.1)
    assert f.read_text() == mine
    other = json.dumps({"port": 1, "key": "x" * 32, "pid": os.getpid() + 1})
    f.write_text(other)                        # another window's link
    link.LINK.stop()
    assert f.read_text() == other               # left alone


def test_a_window_that_leaves_mid_poll_gets_no_call(home, monkeypatch):
    """A page that closes while its long poll waits (bye) is never handed a call; a window that took a call and went silent
    (no heartbeat) gives the bridge the 'not answering' message instead of a ten-minute wait."""
    L = link.LINK
    L.start()
    got = []
    t = threading.Thread(target=lambda: got.append(L.next_call(5.0)), daemon=True)
    t.start()
    time.sleep(0.3)
    L.bye()
    t.join(3)
    assert got == [None]
    t0 = time.time()
    assert "not answering" in L.run("project_summary", {})["err"] and time.time() - t0 < 10
    monkeypatch.setattr(link, "BEAT_S", 1.0)
    taker = threading.Thread(target=lambda: got.append(L.next_call(5.0)), daemon=True)
    taker.start()
    time.sleep(0.2)
    t0 = time.time()
    r = L.run("project_summary", {})            # taken, then silence
    assert got[-1]["name"] == "project_summary" and "not answering" in r["err"] and time.time() - t0 < 5


def test_keys_differ():
    ks = {link.new_key() for _ in range(200)}
    assert len(ks) == 200 and all(len(k) == 32 and int(k, 16) >= 0 for k in ks)


# ---------------------------------------------------------------- Claude Desktop
def test_the_extension_holds_a_manifest_the_icon_and_the_bridge(tmp_path):
    exe = tmp_path / "CentriForge-link.exe"
    exe.write_bytes(b"MZ" + os.urandom(5000))
    f = bridge.extension(tmp_path / "out", exe)
    assert f.name == "CentriForge.mcpb"
    with zipfile.ZipFile(f) as z:
        m = json.loads(z.read("manifest.json"))
        assert z.read("icon.png")[:8] == b"\x89PNG\r\n\x1a\n"
        binp = m["server"]["entry_point"]
        assert z.getinfo(binp).file_size == exe.stat().st_size and z.read(binp) == exe.read_bytes()
        assert (z.getinfo(binp).external_attr >> 16) & 0o111
    assert m["manifest_version"] == "0.3" and m["name"] == "centriforge" and m["server"]["type"] == "binary"
    assert m["server"]["mcp_config"] == {"command": "${__dirname}/" + binp, "args": ["--mcp"]}
    assert m["tools_generated"] is True and m["prompts_generated"] is True and m["compatibility"]["platforms"]
    assert [t["name"] for t in m["tools"]] == [t["name"] for t in T.tools("window")]
    assert all(p["text"] for p in m["prompts"]) and m["icon"] == "icon.png"
    with pytest.raises(ValueError, match="installed CentriForge"):
        bridge.extension(tmp_path / "out2", tmp_path / "missing.exe")


def test_claude_desktop_settings_are_kept_backed_up_and_never_broken(tmp_path):
    cfg = tmp_path / "Claude" / "claude_desktop_config.json"
    cmd = {"command": "C:\\Apps\\CentriForge\\CentriForge.exe", "args": ["--mcp"]}
    assert bridge.setup_claude(cmd, cfg) == cfg               # no file yet: made
    assert json.loads(cfg.read_text())["mcpServers"]["centriforge"] == cmd
    cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}))
    bridge.setup_claude(cmd, cfg)
    v = json.loads(cfg.read_text())
    assert v["theme"] == "dark" and v["mcpServers"]["other"] == {"command": "x"} and v["mcpServers"]["centriforge"] == cmd
    assert json.loads(cfg.with_name(cfg.name + ".bak").read_text())["mcpServers"] == {"other": {"command": "x"}}
    assert bridge.config_names_us(cfg, cmd)
    cfg.write_text("{ not json")
    with pytest.raises(ValueError, match="not valid JSON"):
        bridge.setup_claude(cmd, cfg)
    assert cfg.read_text() == "{ not json"


def test_dialog_facts_name_the_commands(home):
    i = link.info()
    assert i["on"] is False and i["tools"] == len(T.tools("window")) and i["file_tools"] == len(T.tools("file"))
    assert i["code_line"].startswith("claude mcp add centriforge") and "--mcp" in i["code_line"]
    assert "--mcp-file" in i["file_line"] and json.loads(i["snippet"])["mcpServers"]["centriforge"]["args"][-1] == "--mcp"


# ---------------------------------------------------------------- the tools on a project
def test_inputs_are_read_with_units_and_ranges_and_set_all_or_nothing(home):
    from compsuite.examples import export_gas
    d = assist.Doc(project=export_gas().model_dump(mode="json"))
    g = assist.call(d, "get_inputs", {"group": "cases.Rated"})["result"]
    row = {x["path"]: x for x in g["inputs"]}
    assert row["cases.0.suction_pressure_bara"]["unit"] == "bara" and row["cases.0.suction_pressure_bara"]["range"] == [0.05, 1000]
    assert row["cases.0.suction_temperature_c"]["unit"] == "°C" and row["cases.0.flow_value"]["unit"] == "kg/s"
    assert row["cases.0.flow_unit"]["one_of"][0] == "kg/s"
    db = {x["path"]: x for x in assist.call(d, "get_inputs", {"group": "design_basis", "limit": 200})["result"]["inputs"]}
    assert db["design_basis.surge_control_margin"]["range"] == [0, 0.5]       # from the Field's ge/le
    with pytest.raises(assist.ToolError, match="outside 50 to 600"):
        assist.call(d, "set_inputs", {"changes": [{"path": "gas.components.CH4", "value": 80}, {"path": "design_basis.max_tip_speed_m_s", "value": 2000}]})
    assert d.project["gas"]["components"]["CH4"] == 85.0                     # nothing applied
    out = assist.call(d, "set_inputs", {"changes": [{"path": "gas.components.CO2", "value": 3.5}, {"path": "design_basis.speed_rpm_override", "value": None}]})
    assert out["project"]["gas"]["components"]["CO2"] == 3.5 and out["project"] is not d.project
    with pytest.raises(assist.ToolError, match="No input 'nonsense'"):
        assist.call(d, "set_inputs", {"changes": [{"path": "design_basis.nonsense", "value": 1}]})
    assert assist.unit_of("discharge_c") == "°C" and assist.unit_of("q_am3_h") == "Am³/h" and assist.unit_of("logdec_with_qa") == "-"


def test_the_file_server_runs_saves_and_never_overwrites_unasked(home, tmp_path):
    s = FileServer()
    with pytest.raises(bridge.CallError, match="without the window"):
        s.call("open_view", {"view": "lateral"})
    s.call("new_project", {"example": "export_gas"})
    with pytest.raises(bridge.CallError, match="unsaved changes"):
        s.call("new_project", {"example": "sour_reinjection"})      # never over unsaved work unasked
    s.call("set_inputs", {"changes": [{"path": "cases.Rated.flow_value", "value": 58}]})
    r = s.call("run", {"level": "fast"})
    ops = {o["case"]: o for o in r["operating_points"]}
    assert ops["Rated"]["mass_flow_kg_s"] == pytest.approx(58.0)
    assert r["units"]["shaft_power_kw"] == "kW" and r["summary"]["shaft_power_kw"] > 0
    ck = s.call("get_checklist", {"limit": 5})
    assert ck["total"] > 50 and ck["returned"] == 5 and ck["checks"][0]["id"].startswith("c")
    one = s.call("get_checklist", {"search": ck["checks"][0]["check"]})
    assert one["checks"][0]["id"] == ck["checks"][0]["id"]                  # ids are stable
    st = s.call("get_calculation_steps", {"module": "aero.sizing", "limit": 1})
    assert st["steps"][0]["given"] and st["references"] and st["more"] > 0
    assert s.call("project_summary", {})["run"].startswith("current")
    s.call("undo", {})
    assert s.call("project_summary", {})["run"].startswith("stale")
    s.call("redo", {})
    f = tmp_path / "study.cfproj"
    with pytest.raises(bridge.CallError, match="no file yet"):
        s.call("save_project", {})
    s.call("save_project_as", {"path": str(f)})
    saved = json.loads(f.read_text())
    assert saved["format"] == "centriforge-project" and saved["project"]["cases"][0]["flow_value"] == 58
    with pytest.raises(bridge.CallError, match="exists"):
        s.call("save_project_as", {"path": str(f)})
    s.call("save_project_as", {"path": str(f), "overwrite": True})
    e = s.call("export_file", {"kind": "results.json"})
    assert Path(e["file"]).parent == Path(os.environ["CENTRIFORGE_DOWNLOADS"]) and json.loads(Path(e["file"]).read_text())["summary"]
    e2 = s.call("export_file", {"kind": "results.json"})
    assert e2["file"] != e["file"]                                         # a new name, never over the first
    # a second server opens the saved file
    s2 = FileServer(str(f))
    assert s2.call("project_summary", {})["file"] == str(f.resolve())


def test_what_if_leaves_the_project_and_moves_the_result(home):
    """Physics pin: the shaft power goes with the mass flow (same head and efficiency) - +10 % flow gives about +10 % power."""
    from compsuite.examples import export_gas
    p = export_gas().model_dump(mode="json")
    d = assist.Doc(project=copy.deepcopy(p))
    r = assist.call(d, "what_if", {"path": "cases.Rated.flow_value", "values": [66.0]})["result"]
    assert d.project == p and r["unit"] == "kg/s"
    base, more = r["rows"]
    assert base["now"] and base["value"] == 60.0
    assert more["shaft_power_kw"] / base["shaft_power_kw"] == pytest.approx(1.10, abs=0.03)


def test_case_book_tools(home):
    sys.path.insert(0, str(Path(__file__).parent))
    from fixtures.sample_datasheet import pdf
    from compsuite.casebook.extract import extract
    from compsuite.casebook.tokens import read
    from compsuite.core.model import Project
    p = Project()
    p.case_book = extract(read(pdf(), "sample.pdf"), {}).book
    d = assist.Doc(project=p.model_dump(mode="json"))
    lc = assist.call(d, "list_cases", {})["result"]
    b1 = lc["case_book"]["bundles"][0]
    assert b1["bundle"] == 1 and b1["cases"]
    first = b1["cases"][0]["name"]
    g = assist.call(d, "get_case", {"bundle": 1, "case": first})["result"]
    assert g["sections"] and "suction_pressure" in g["sections"][0]["values"]
    out = assist.call(d, "set_vendor_data", {"bundle": 1, "case": first, "section": 1, "values": {"power_kw": 2222, "eta_p_pct": 79}})
    sec = out["project"]["case_book"]["bundles"][0]["cases"][0]["sections"][0]
    assert sec["vendor"]["power_kw"] == 2222.0 and sec["vendor"]["eta_p_pct"] == 79.0
    d.project = out["project"]
    out = assist.call(d, "add_case", {"bundle": 1, "name": "Extra", "like": first, "values": {"group": "MW+3"}})
    added = out["project"]["case_book"]["bundles"][0]["cases"][-1]
    assert added["name"] == "Extra" and added["group"] == "MW+3" and len(added["sections"]) == len(b1["sections"])
    con = assist.call(d, "get_construction", {"bundle": 1})["result"]
    assert "construction" in con and isinstance(con["use"], list)
    out = assist.call(d, "set_construction", {"bundle": 1, "values": {"mcs_rpm": 11000, "journal_diameter_mm": 90}})
    b = out["project"]["case_book"]["bundles"][0]
    assert b["construction"]["mcs_rpm"] == 11000 and b["construction_detail"]["journal_diameter_mm"] == 90
    with pytest.raises(assist.ToolError, match="No construction field"):
        assist.call(d, "set_construction", {"bundle": 1, "values": {"colour": "red"}})
    sc = assist.call(d, "set_scope", {"bundle": 1, "section": 1})
    assert sc["project"]["case_book"]["active_bundle"] == 0 and sc["what"].startswith("analysing")
    cv = assist.call(d, "compare_with_vendor", {"bundle": 1, "limit": 5})["result"]
    assert cv["summary"]["compared"] > 0 and cv["rows"] and {"ours", "vendor", "limit", "status"} <= set(cv["rows"][0])


def test_the_file_mode_serves_a_project_file_over_stdio(home, tmp_path):
    """`CentriForge.exe --mcp-file FILE` (here desktop.main with the same arguments): file tools only, the file's project open."""
    from compsuite.ai.assist import project_text
    from compsuite.examples import sour_reinjection
    f = tmp_path / "sour.cfproj"
    f.write_text(project_text(sour_reinjection().model_dump(mode="json")))
    msgs = b"".join(json.dumps(m).encode() + b"\n" for m in (rpc("initialize", {}, 1), rpc("tools/list", None, 2),
                                                           rpc("tools/call", {"name": "project_summary", "arguments": {}}, 3)))
    p = subprocess.run([sys.executable, "-c", "import sys; from compsuite.desktop import main; sys.exit(main())", "--mcp-file", str(f)],
                       input=msgs, capture_output=True, env={**os.environ, "PYTHONPATH": str(BACKEND)}, timeout=120)
    assert p.returncode == 0, p.stderr.decode()
    out = {x["id"]: x for x in map(json.loads, p.stdout.decode().splitlines())}
    assert out[1]["result"]["serverInfo"]["name"] == "centriforge-file" and "save_project" in out[1]["result"]["instructions"]
    names = [t["name"] for t in out[2]["result"]["tools"]]
    assert names == [t["name"] for t in T.tools("file")] and "open_view" not in names and "run" in names
    s = json.loads(out[3]["result"]["content"][0]["text"])
    assert s["name"] == "Example sour gas reinjection compressor" and s["file"] == str(f.resolve()) and s["unsaved_changes"] is False


# ---------------------------------------------------------------- round 2: every page's calculation has a tool
def test_every_ribbon_command_has_a_tool():
    """The coverage table has no 'planned' rows left; the lists the tools copy from the engine match it; annotations follow."""
    from compsuite.dynamics.network import SCENARIOS
    from compsuite.optimization.studies import METRICS
    doc = (BACKEND.parent / "docs" / "AI-TOOLS.md").read_text(encoding="utf-8")
    assert "🔜" not in doc
    win, fil = T.tools("window"), T.tools("file")
    for t in win:
        assert f"`{t['name']}`" in doc, f"{t['name']} is not in the coverage table"
    names = {t["name"] for t in win}
    assert {"import_datasheet", "get_performance_datasheet", "set_performance_datasheet", "impeller_fea", "shop_tests", "running_test",
            "ptc10_test", "get_transient_model", "set_transient_network", "run_transient", "parametric_study", "sensitivity_study",
            "optimise_design", "edit_chart", "export_chart"} <= names
    assert {t["name"] for t in fil} == {n for n in names if T.WHERE[n] == "both"}
    assert {n for n in names if T.WHERE[n] == "window"} <= link.WINDOW_SELF
    assert T.STUDY_METRICS == list(METRICS) and T.SCENARIOS == list(SCENARIOS)
    ann = {t["name"]: t["annotations"] for t in win}
    for n in ("impeller_fea", "shop_tests", "running_test", "ptc10_test", "run_transient", "parametric_study", "get_performance_datasheet"):
        assert ann[n]["readOnlyHint"] is True, n
    for n in ("import_datasheet", "set_performance_datasheet", "set_transient_network", "optimise_design", "edit_chart", "export_chart"):
        assert ann[n]["readOnlyHint"] is False and ann[n]["destructiveHint"] is False, n
    assert set(assist.HANDLERS) - assist.INTERNAL == {n for n in names if T.WHERE[n] == "both"}


def _sheet(tmp_path, kind="pdf"):
    sys.path.insert(0, str(Path(__file__).parent))
    from fixtures.sample_datasheet import pdf, xlsx
    f = tmp_path / f"invented datasheet.{kind}"
    f.write_bytes(pdf() if kind == "pdf" else xlsx())
    return f


def test_a_datasheet_is_read_for_review_and_used_only_when_asked(home, tmp_path):
    from compsuite.core.model import Project
    d = assist.Doc(project=Project().model_dump(mode="json"))
    f = _sheet(tmp_path)
    out = assist.call(d, "import_datasheet", {"path": str(f), "limit": 5})
    r = out["result"]
    assert "project" not in out and out["ui"]["import"]["book"]["bundles"]           # the review goes to the window, the project stays
    assert [b["name"] for b in r["bundles"]] == ["Main Bundle", "Small Bundle"] and r["bundles"][0]["sections"] == ["Stage 1", "Stage 2"]
    assert r["counts"]["findings"] > 100 and r["returned"] == 5 and r["findings"][0]["unit"] and "page" in r["findings"][0]
    assert "use_cases" in r["next"]
    ck = assist.call(d, "import_datasheet", {"path": str(f), "show": "checks"})["result"]
    assert ck["checks"] and {c["status"] for c in ck["checks"]} <= {"pass", "attention", "fail", "review"}
    x = assist.call(d, "import_datasheet", {"path": str(_sheet(tmp_path, "xlsx")), "limit": 1})["result"]
    assert x["kind"] == "excel" and x["bundles"][1]["cases"] == r["bundles"][1]["cases"]
    for bad, why in ((tmp_path / "notes.txt", "Only PDF and Excel"), ("relative.pdf", "full path"), (tmp_path / "none.pdf", "No file")):
        with pytest.raises(assist.ToolError, match=why):
            assist.call(d, "import_datasheet", {"path": str(bad)})
    used = assist.call(d, "import_datasheet", {"path": str(f), "use_cases": True, "limit": 1})
    assert used["project"]["case_book"]["bundles"][0]["name"] == "Main Bundle" and used["ui"] == {"view": "cases"}
    assert d.project["case_book"]["bundles"] == []                                    # the caller applies it (one Undo step)
    s = FileServer()                                                                  # file mode: in memory, undo restores
    s.call("new_project", {"example": "export_gas"})
    s.call("import_datasheet", {"path": str(f), "use_cases": True, "limit": 1})
    assert len(s.doc.project["case_book"]["bundles"]) == 2 and s.doc.dirty
    s.call("undo", {})
    assert s.doc.project["case_book"]["bundles"] == []


def test_the_performance_datasheet_takes_vendor_columns_and_checks_them(home, tmp_path):
    from compsuite.core.model import Project
    d = assist.Doc(project=Project().model_dump(mode="json"))
    d.project = assist.call(d, "import_datasheet", {"path": str(_sheet(tmp_path)), "use_cases": True, "limit": 1})["project"]
    g = assist.call(d, "get_performance_datasheet", {"bundle": 1, "section": 1, "case": 1, "limit": 100})["result"]
    lines = {ln["key"]: ln for ln in g["lines"]}
    assert g["bundle"] == "Main Bundle" and g["section"] == "Stage 1" and g["case"] == "Case A - Design Summer Guarantee"
    assert lines["suction_bara"]["unit"] == "bara" and lines["suction_bara"]["specified"] == pytest.approx(lines["suction_bara"]["centriforge"])
    ours = lines["power_kw"]["centriforge"]
    with pytest.raises(assist.ToolError, match="vendor columns first|No line"):
        assist.call(d, "set_performance_datasheet", {"case": 1, "values": [{"line": "nope", "vendor": 1, "value": 1}]})
    out = assist.call(d, "set_performance_datasheet", {"vendors": ["Vendor A", "Vendor B"], "bundle": 1, "section": 1, "case": 1,
                                                       "values": [{"line": "power_kw", "vendor": "Vendor B", "value": round(ours * 1.2)},
                                                                  {"line": "power_kw", "vendor": 1, "value": round(ours * 1.01)}],
                                                       "add_lines": [{"label": "Sound pressure level", "unit": "dB(A)"}], "hide_lines": ["k1"]})
    ds = out["project"]["datasheet"]
    assert ds["vendors"] == ["Vendor A", "Vendor B"] and ds["hidden"] == ["k1"] and ds["custom"][0]["key"] == "sound_pressure_level"
    d.project = out["project"]
    g = assist.call(d, "get_performance_datasheet", {"bundle": 1, "section": 1, "case": 1, "limit": 100})["result"]
    keys = [ln["key"] for ln in g["lines"]]
    assert "k1" not in keys and "sound_pressure_level" in keys
    pw = next(ln for ln in g["lines"] if ln["key"] == "power_kw")
    assert pw["vendors"] == {"Vendor A": str(round(ours * 1.01)), "Vendor B": str(round(ours * 1.2))}
    att = [c for c in g["checks"] if c["line"].startswith("Gas power") and c["status"] == "attention"]
    assert [c["vendor"] for c in att] == ["Vendor B"]                                   # 20 % off is outside the limit, 1 % is not
    with pytest.raises(assist.ToolError, match="standard lines are hidden"):
        assist.call(d, "set_performance_datasheet", {"remove_lines": ["power_kw"]})


def test_the_pages_calculations_give_headlines_parts_and_steps(home):
    from compsuite.examples import export_gas
    d = assist.Doc(project=export_gas().model_dump(mode="json"))
    f = assist.call(d, "impeller_fea", {"mesh": "coarse"})["result"]
    assert f["impeller"] == 1 and f["impellers"] == 4 and isinstance(f["qualified"], bool)
    assert {a["unit"] for a in f["acceptance"]} >= {"MPa", "%"} and {a["status"] for a in f["acceptance"]} <= {"pass", "fail"}
    assert f["units"]["peak_vm_mcs_mpa"] == "MPa" and 0 < f["summary"]["yield_utilisation_mcs"] < 2
    assert {p["part"] for p in f["parts"]} >= {"modes", "safe", "acceptance", "steps"}
    m = assist.call(d, "impeller_fea", {"mesh": "coarse", "part": "modes", "limit": 3})["result"]
    assert m["returned"] == 3 and m["more"] > 0 and m["units"]["f_mcs_hz"] == "Hz"
    st = assist.call(d, "impeller_fea", {"mesh": "coarse", "part": "steps", "limit": 2})["result"]
    assert st["module"] == "structural.impeller3d" and st["steps"][0]["formula"]
    with pytest.raises(assist.ToolError, match="No impeller 9"):
        assist.call(d, "impeller_fea", {"impeller": 9})
    # shop tests: a residual unbalance of 30 g·mm at 40° read back from amplitudes at six trial-weight angles (sensitivity 0.2 µm per g·mm)
    import cmath
    import math
    u0, trial = cmath.rect(30, math.radians(40)), 100.0
    angles = [0, 60, 120, 180, 240, 300]
    amps = [0.2 * abs(u0 + cmath.rect(trial, math.radians(t))) for t in angles]
    sh = assist.call(d, "shop_tests", {"residual": {"angles_deg": angles, "amplitudes": amps, "trial_g_mm": trial, "allowable_g_mm": 50}})["result"]
    assert sh["residual_check"]["residual_g_mm"] == pytest.approx(30, rel=1e-3) and sh["residual_check"]["residual_angle_deg"] == pytest.approx(40, abs=0.1)
    assert sh["residual_check"]["status"] == "pass" and sh["rotor_class"]["class"] and sh["thrust"]["load_ratio"] > 0
    with pytest.raises(assist.ToolError, match="at least 4"):
        assist.call(d, "shop_tests", {"residual": {"angles_deg": [0, 90], "amplitudes": [1, 2]}})
    mrt = assist.call(d, "running_test", {})["result"]
    mcs = mrt["speeds"]["mcs_rpm"]
    assert mrt["vibration_limit_um"] == pytest.approx(min(25.4, 25.4 * math.sqrt(12000 / mcs)), rel=1e-4)   # API 617
    assert mrt["acceptance"] and mrt["status"] == "review"                                                 # no readings yet
    hot = assist.call(d, "running_test", {"log": [{"time": "0:00", "N1": mcs, "V1-X": 2 * mrt["vibration_limit_um"]}]})["result"]
    assert hot["status"] == "fail"
    pt = assist.call(d, "ptc10_test", {})["result"]
    assert pt["test_type"] == 2 and pt["simulated_log"] is True and pt["test_point"]["gas"] and pt["acceptance"]
    assert {a["unit"] for a in pt["acceptance"]} >= {"kJ/kg", "kW"}


def test_transients_change_the_network_through_the_project(home):
    from compsuite.examples import export_gas
    d = assist.Doc(project=export_gas().model_dump(mode="json"))
    m = assist.call(d, "get_transient_model", {})["result"]
    assert [s["scenario"] for s in m["scenarios"]] == T.SCENARIOS and m["source"].startswith("the default")
    fv = next(x for x in m["network"]["links"] if x["id"] == "FV-100")
    r = assist.call(d, "run_transient", {"scenario": "esd"})["result"]
    assert r["summary"]["verdict"] in ("pass", "fail", "attention") and r["units"]["max_discharge_c"] == "°C"
    ser = assist.call(d, "run_transient", {"scenario": "esd", "part": "series"})["result"]["values"]
    assert ser["t_s"]["last"] == pytest.approx(40, abs=0.2) and ser["speed_frac"]["first"] == pytest.approx(1.0)
    out = assist.call(d, "set_transient_network", {"changes": [{"id": "FV-100", "field": "stroke_s", "value": fv["stroke_s"] / 2}]})
    assert out["project"]["dynamics"]["network"] and out["what"].startswith("changed the transient network")
    for bad, why in (({"id": "FV-100", "field": "colour", "value": 1}, "cannot be set"), ({"id": "XX", "field": "open", "value": 1}, "No item"),
                     ({"id": "FV-100", "field": "open", "value": 2}, "fraction")):
        with pytest.raises(assist.ToolError, match=why):
            assist.call(d, "set_transient_network", {"changes": [bad]})
    d.project = out["project"]
    m2 = assist.call(d, "get_transient_model", {})["result"]
    assert m2["source"].startswith("the project's own") and next(x for x in m2["network"]["links"] if x["id"] == "FV-100")["stroke_s"] == fv["stroke_s"] / 2
    own = assist.call(d, "run_transient", {"events": [{"t": 1, "action": "trip"}], "duration_s": 10})["result"]
    assert own["duration_s"] == 10 and own["scenario"] == "Assistant's scenario" and own["summary"]["verdict"]
    with pytest.raises(assist.ToolError, match="No scenario"):
        assist.call(d, "run_transient", {"scenario": "meteor"})
    reset = assist.call(d, "set_transient_network", {"reset": True})
    assert reset["project"]["dynamics"]["network"] is None


def test_studies_leave_the_project_unless_the_optimum_is_applied(home):
    from compsuite.examples import export_gas
    p = export_gas().model_dump(mode="json")
    p["bearings"]["length_to_diameter"] = 0.3  # the light-load case the film trend below was checked on
    d = assist.Doc(project=p)
    ps = assist.call(d, "parametric_study", {"variable": "bearings.preload", "values": [0.1, 0.4], "metrics": ["min_film_um", "logdec_with_qa"]})["result"]
    assert [r["value"] for r in ps["rows"]] == [0.1, 0.4] and all(r["ok"] for r in ps["rows"]) and ps["units"]["min_film_um"] == "µm"
    # 0.7.10 THD tilting-pad model, assembled clearance held: at this light load more preload gives a slightly thicker minimum film on
    # the loaded pads (a stronger converging wedge); the old short-bearing model gave the opposite
    assert ps["rows"][0]["min_film_um"] < ps["rows"][1]["min_film_um"]
    with pytest.raises(assist.ToolError, match="outside"):
        assist.call(d, "parametric_study", {"variable": "bearings.preload", "values": [5]})
    with pytest.raises(assist.ToolError, match="Unknown metrics"):
        assist.call(d, "parametric_study", {"variable": "bearings.preload", "values": [0.2], "metrics": ["happiness"]})
    with pytest.raises(assist.ToolError, match="No input"):
        assist.call(d, "sensitivity_study", {"variables": ["bearings.nonsense"]})
    o = assist.call(d, "optimise_design", {"variables": [{"path": "bearings.preload", "lower": 0.05, "upper": 0.5}], "objective": "logdec_with_qa",
                                           "constraints": [{"metric": "min_film_um", "op": ">=", "value": 10}], "max_evals": 4})
    assert "project" not in o and o["result"]["evaluations"] >= 1 and "apply" in o["result"]["next"]
    a = assist.call(d, "optimise_design", {"variables": [{"path": "bearings.preload", "lower": 0.05, "upper": 0.5}], "objective": "logdec_with_qa",
                                           "max_evals": 4, "apply": True})
    best = a["result"]["best_inputs"]["bearings.preload"]
    assert a["project"]["bearings"]["preload"] == pytest.approx(best) and d.project == p


def test_the_pages_reports_are_exports(home):
    from compsuite.examples import export_gas
    d = assist.Doc(project=export_gas().model_dump(mode="json"))
    got = {}
    for kind, opts in (("impeller-fea.inp", {"mesh": "coarse", "impeller": 2}), ("impeller-cfd.zip", {}), ("stability-analysis.pdf", {}),
                       ("dynamics.pdf", {"scenario": "trip"})):
        r = assist.call(d, "export_file", {"kind": kind, "options": opts})["result"]
        got[kind] = Path(r["file"]).read_bytes()[:4]
        assert Path(r["file"]).parent == Path(os.environ["CENTRIFORGE_DOWNLOADS"])
    assert got["stability-analysis.pdf"] == b"%PDF" and got["dynamics.pdf"] == b"%PDF" and got["impeller-cfd.zip"][:2] == b"PK"
    assert got["impeller-fea.inp"][:1] == b"*"                                           # a CalculiX keyword line
    with pytest.raises(assist.ToolError, match="No impeller 7"):
        assist.call(d, "export_file", {"kind": "impeller-fea.pdf", "options": {"impeller": 7}})
    s = FileServer()
    s.call("new_project", {"example": "export_gas"})
    with pytest.raises(bridge.CallError, match="without the window"):
        s.call("edit_chart", {"chart": 1, "changes": {"title": "x"}})
    assert s.call("run_transient", {"scenario": "trip"})["summary"]["verdict"]
