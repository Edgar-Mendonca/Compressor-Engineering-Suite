"""Browser test of the AI Link (0.7.8): Tools › AI Link, switch it on (the status bar mark), then the assistant's side through the
real bridge code (compsuite.ai.bridge.forward, as `CentriForge.exe --mcp` does): a change lands in the open project as an Undo
step with a note, Ctrl+Z in the window takes it back, the assistant's undo and redo, a run, a view, the checklist, a chart edited
and exported, an export and a printout as PDF, the 3D FEA and a transient, a datasheet read for review and then used, the
performance datasheet, a project opened in its own tab; a wrong key is refused, and with the window closed the bridge says so.

    python tests_ui/ailink.py [--dist PATH] [--port N] [--chromium PATH] [--shots DIR]
"""

from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests_ui"))


def arg(name: str, default: str | None = None) -> str | None:
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def main() -> int:
    os.environ.setdefault("CENTRIFORGE_HOME", tempfile.mkdtemp(prefix="cf-ai-"))
    out = Path(tempfile.mkdtemp(prefix="cf-ai-out-"))
    os.environ["CENTRIFORGE_DOWNLOADS"] = str(out)
    os.environ["CENTRIFORGE_NO_LAUNCH"] = "1"
    exe = arg("--chromium")
    if exe:
        os.environ.setdefault("CENTRIFORGE_BROWSER", exe)
    shots = Path(arg("--shots")) if arg("--shots") else None
    import smoke
    from playwright.sync_api import sync_playwright

    from compsuite.ai import bridge, link
    dist = Path(arg("--dist", str(ROOT / "frontend" / "dist"))).resolve()
    port = int(arg("--port", "8078"))
    smoke.serve(port, dist)
    bad: list[str] = []
    errs: list[str] = []

    def check(name: str, ok: bool, why: str = "") -> None:
        if not ok or errs:
            bad.append(f"{name}: {'; '.join(errs[:3]) or why}")
        print(("FAIL " if bad and bad[-1].startswith(name + ":") else "ok   ") + name, flush=True)
        errs.clear()

    pg = None

    def call(name: str, args: dict | None = None):
        """The assistant's call from another thread, while this one keeps serving the browser's events (a blocked Playwright
        stops relaying the page's messages, and a page that logs a lot then stalls)."""
        box: dict = {}

        def go():
            try:
                box["r"] = bridge.forward(name, args or {})
            except bridge.CallError as e:
                box["r"] = {"ERROR": str(e)}
        t = threading.Thread(target=go, daemon=True)
        t.start()
        while t.is_alive():
            if pg is not None and not pg.is_closed():
                pg.wait_for_timeout(100)
            else:
                t.join(0.1)
        return box["r"]

    with sync_playwright() as p:
        b = p.chromium.launch(**({"executable_path": exe} if exe else {}))
        pg = b.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2 if shots else 1).new_page()
        pg.on("pageerror", lambda e: errs.append(f"page error: {e}"))
        pg.on("console", lambda m: errs.append(f"console: {m.text}") if m.type == "error" and "WebGL" not in m.text else None)
        pg.goto(f"http://127.0.0.1:{port}/ui/")
        pg.wait_for_selector("[data-testid=templates] .excard", timeout=60000)
        pg.click("[data-testid=templates] >> text=Export gas compressor")
        pg.wait_for_selector("[data-testid=viewbar] button[data-view=dashboard]:not([disabled])", timeout=30000)
        check("Off by default", pg.locator("[data-testid=ai-mark]").count() == 0 and not link.link_file().exists(), "the link is on")
        # Tools › AI Link: the three steps; switch on
        pg.click("[data-tab=tools]")
        pg.click(".ribbon [data-cmd=ailink]")
        pg.wait_for_selector("[data-testid=ailink-dlg]")
        steps = all(pg.locator(f"[data-testid=ai-step{i}]").count() == 1 for i in (1, 2, 3))
        if shots:
            pg.locator("[data-testid=ailink-dlg]").screenshot(path=str(shots / "ailink-dialog-off-light.png"))
        pg.click("[data-testid=ai-toggle]")
        pg.wait_for_selector("[data-testid=ai-mark]", timeout=10000)
        pg.wait_for_selector("[data-testid=ai-state] >> text=tools", timeout=10000)
        code = pg.inner_text("[data-testid=ai-code-line]")
        check("Dialog and switch", steps and "claude mcp add centriforge" in code and "--mcp" in code and link.link_file().exists(),
              f"steps {steps}, code line {code!r}")
        if shots:
            pg.locator("[data-testid=ailink-dlg]").screenshot(path=str(shots / "ailink-dialog-on-light.png"))
        pg.click("[data-testid=ailink-dlg] header .x")
        if shots:
            pg.locator("[data-testid=statusbar]").screenshot(path=str(shots / "ailink-statusmark-light.png"))
            pg.screenshot(path=str(shots / "ailink-window-light.png"))
        # the assistant reads and changes the open project
        s = call("project_summary")
        check("Summary through the bridge", s.get("name") == "Example export gas compressor" and s.get("run", "").startswith("not run"), str(s)[:300])
        tl = call("_tools")
        check("Tool list from the window", len(tl) >= 40 and any(t["name"] == "print_pdf" for t in tl), f"{len(tl)} tools")
        r = call("set_inputs", {"changes": [{"path": "design_basis.max_tip_speed_m_s", "value": 310}], "what": "raised the tip speed limit to 310 m/s"})
        pg.wait_for_selector(".toasts >> text=The assistant raised the tip speed limit", timeout=5000)
        v = call("get_inputs", {"group": "design_basis.max_tip_speed_m_s"})
        dirty = pg.locator("[data-testid=doctabs] .plantab.on .dot").count() == 1
        check("A change lands in the open project", "changed" in r and v["inputs"][0]["value"] == 310 and dirty, f"{r} {v} dirty={dirty}")
        if shots:
            pg.screenshot(path=str(shots / "ailink-change-toast-light.png"))
        pg.click("main")
        pg.keyboard.press("Control+z")
        pg.wait_for_timeout(300)
        v = call("get_inputs", {"group": "design_basis.max_tip_speed_m_s"})
        check("Ctrl+Z takes it back", v["inputs"][0]["value"] == 300.0, str(v))
        call("redo")
        a = call("get_inputs", {"group": "design_basis.max_tip_speed_m_s"})["inputs"][0]["value"]
        call("undo")
        bb = call("get_inputs", {"group": "design_basis.max_tip_speed_m_s"})["inputs"][0]["value"]
        check("The assistant's redo and undo", a == 310 and bb == 300.0, f"{a} {bb}")
        bad_set = call("set_inputs", {"changes": [{"path": "cases.Rated.discharge_pressure_bara", "value": 10}]})
        check("A bad value is refused", "must be above suction" in bad_set.get("ERROR", ""), str(bad_set))
        # run, results, checks, a view and its charts
        r = call("run", {"level": "fast"})
        pg.wait_for_selector("[data-testid=statusbar] >> text=checks pass", timeout=300000)
        check("Run through the bridge", r.get("ran") == "fast" and r["summary"]["shaft_power_kw"] > 0 and r["units"]["shaft_power_kw"] == "kW", str(r)[:300])
        ck = call("get_checklist", {"status": "problems", "limit": 3})
        check("Checklist", "counts" in ck and ck["returned"] <= 3, str(ck)[:200])
        ov = call("open_view", {"view": "compressor"})
        pg.wait_for_timeout(2500)
        lc = call("list_charts")
        check("Open a view and list its charts", pg.locator("[data-testid=viewbar] button[data-view=compressor].on").count() == 1
              and len(lc.get("charts", [])) >= 1, f"{ov} {lc}")
        # every chart: its settings, an edit (shown at once), an export with the edit, a reset
        c1 = (lc.get("charts") or [{}])[0]
        check("A chart's axes and series", c1.get("x") and "[" in c1["x"] and any(x.get("points", 0) > 1 for x in c1.get("series", [])), str(c1)[:300])
        ed = call("edit_chart", {"chart": 1, "changes": {"title": "Map as the assistant drew it", "grid": "major", "series": {"1": {"dash": "dash"}}}})
        pg.wait_for_selector(".toasts >> text=The assistant edited the chart", timeout=5000)
        lc2 = call("list_charts")
        check("Edit a chart", ed.get("after", {}).get("title") == "Map as the assistant drew it" and lc2["charts"][0]["edits"].get("grid") == "major"
              and lc2["charts"][0]["series"][0].get("edits", {}).get("dash") == "dash", f"{ed} {lc2['charts'][0]}")
        if shots:
            pg.screenshot(path=str(shots / "ailink-chart-edit-light.png"))
        bad_ed = call("edit_chart", {"chart": 1, "changes": {"font_size": 99}})
        check("A bad chart setting is refused", "font_size" in bad_ed.get("ERROR", ""), str(bad_ed))
        png = call("export_chart", {"chart": 1, "format": "png"})
        csv = call("export_chart", {"chart": 1, "format": "csv"})
        check("Export a chart", Path(png.get("file", "/nonexistent")).read_bytes()[:4] == b"\x89PNG" and Path(csv.get("file", "/nonexistent")).read_text().count("\n") > 2
              and Path(png["file"]).parent == out, f"{png} {csv}")
        rs = call("edit_chart", {"chart": 1, "reset": True})
        check("Reset a chart", rs.get("after") == {}, str(rs))
        steps = call("get_calculation_steps", {"module": "aero.sizing", "limit": 2})
        check("Calculation steps", len(steps.get("steps", [])) == 2 and steps["steps"][0].get("formula"), str(steps)[:200])
        e = call("export_file", {"kind": "results.json"})
        check("Export", Path(e.get("file", "/nonexistent")).is_file() and Path(e["file"]).parent == out, str(e))
        pdf = call("print_pdf", {"scope": "view", "path": str(out / "view.pdf")})
        ok_pdf = Path(pdf.get("file", "/nonexistent")).is_file() and Path(pdf["file"]).read_bytes()[:4] == b"%PDF"
        check("Print to PDF", ok_pdf or "needs Microsoft Edge" in pdf.get("ERROR", ""), str(pdf))
        again = call("print_pdf", {"scope": "view", "path": str(out / "view.pdf")}) if ok_pdf else {"ERROR": "exists"}
        check("Never over a file unasked", "exists" in again.get("ERROR", ""), str(again))
        # the pages' own calculations through the window (the engine runs them on the open project)
        fea = call("impeller_fea", {"mesh": "coarse"})
        check("3D impeller FEA", isinstance(fea.get("qualified"), bool) and fea["units"].get("peak_vm_mcs_mpa") == "MPa" and fea["acceptance"], str(fea)[:300])
        tr = call("run_transient", {"scenario": "trip"})
        check("Transient", tr.get("summary", {}).get("verdict") and tr["units"]["max_pressure_bara"] == "bara", str(tr)[:300])
        sn = call("set_transient_network", {"changes": [{"id": "FV-100", "field": "stroke_s", "value": 1.5}]})
        pg.wait_for_selector(".toasts >> text=The assistant changed the transient network", timeout=5000)
        un = call("undo")
        check("A network change is an Undo step", sn.get("changed", [{}])[0].get("new") == 1.5 and un.get("undone"), f"{sn} {un}")
        # a datasheet the user names: the review on the import view, then the cases into the case book
        sys.path.insert(0, str(ROOT / "backend" / "tests"))
        from fixtures.sample_datasheet import pdf as sheet
        f = out / "invented datasheet.pdf"
        f.write_bytes(sheet())
        rv = call("import_datasheet", {"path": str(f), "limit": 3})
        pg.wait_for_selector("[data-testid=viewbar] button[data-view=import].on", timeout=10000)
        pg.wait_for_selector(".pgscroll .kptabs >> text=Review", timeout=10000)
        shown = pg.locator(".pgscroll >> text=invented datasheet.pdf").count() > 0 or "invented" in pg.inner_text(".pgscroll")
        check("Import: the review is shown, the project unchanged", rv.get("counts", {}).get("findings", 0) > 100 and "use_cases" in rv.get("next", "")
              and shown and not call("list_cases").get("case_book"), str(rv)[:300])
        if shots:
            pg.screenshot(path=str(shots / "ailink-import-review-light.png"))
        uc = call("import_datasheet", {"path": str(f), "use_cases": True, "limit": 1})
        pg.wait_for_selector("[data-testid=viewbar] button[data-view=cases].on", timeout=10000)
        cb = call("list_cases").get("case_book", {})
        check("Import: the cases into the case book", uc.get("used") and len(cb.get("bundles", [])) == 2, f"{uc.get('used')} {cb}"[:300])
        ds = call("get_performance_datasheet", {"bundle": 1, "section": 1, "case": 1, "group": "Performance"})
        sv = call("set_performance_datasheet", {"vendors": ["Vendor A"], "bundle": 1, "section": 1, "case": 1,
                                               "values": [{"line": "eta_p_pct", "vendor": 1, "value": 70}]})
        ds2 = call("get_performance_datasheet", {"bundle": 1, "section": 1, "case": 1, "group": "Performance"})
        eta = next((x for x in ds2.get("lines", []) if x["key"] == "eta_p_pct"), {})
        check("Performance datasheet", ds.get("lines") and sv.get("vendors") == ["Vendor A"] and eta.get("vendors") == {"Vendor A": "70"}
              and any(c["status"] == "attention" and c["vendor"] == "Vendor A" for c in ds2.get("checks", [])), f"{sv} {eta}"[:300])
        n = pg.locator("[data-testid=doctabs] .plantab").count()
        np_ = call("new_project", {"example": "sour_reinjection"})
        pg.wait_for_timeout(1500)
        check("A new project opens in its own tab", pg.locator("[data-testid=doctabs] .plantab").count() == n + 1 and "sour" in pg.title().lower(), f"{np_} {pg.title()}")
        docs = call("list_documents")
        check("Documents", len(docs.get("documents", [])) == n + 1, str(docs))
        # a wrong key is refused
        info = json.loads(link.link_file().read_text())
        with socket.create_connection(("127.0.0.1", info["port"]), timeout=3) as sk:
            sk.sendall(json.dumps({"key": "f" * 32, "name": "project_summary", "arguments": {}}).encode() + b"\n")
            ans = json.loads(sk.makefile().readline())
        check("Wrong key refused", "Wrong key" in ans.get("err", ""), str(ans))
        pg.close()
        time.sleep(4)
        t0 = time.time()
        gone = call("project_summary")
        check("Window closed: the bridge says so", "not answering" in gone.get("ERROR", "") and time.time() - t0 < 15, str(gone))
        b.close()
    link.LINK.stop()
    for x in bad:
        print("::error::" + x)
    return 1 if bad else 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)
