"""Browser smoke test of the 0.7 window: open the app (File › Home), load the example, run the analysis and open every
view from the view bar; then the File page (Home, Export, Options), Tell Me and a help card. Fails on any page error,
console error or empty page. Needs a built frontend and Playwright with Chromium.

    python tests_ui/smoke.py [--dist PATH] [--port N] [--chromium PATH]

--dist serves another build (e.g. a scratch `vite build --outDir`); the default is frontend/dist.
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def arg(name: str, default: str | None = None) -> str | None:
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def serve(port: int, dist: Path):
    import uvicorn
    from starlette.responses import FileResponse
    from starlette.routing import Mount, Route
    from starlette.staticfiles import StaticFiles

    from compsuite.api.app import app
    # the build's own scripts and logo come first (the app serves frontend/dist at / when it is present)
    app.router.routes.insert(0, Mount("/ui", app=StaticFiles(directory=dist, html=True)))
    app.router.routes.insert(0, Route("/favicon.svg", lambda _r: FileResponse(dist / "favicon.svg")))
    app.router.routes.insert(0, Mount("/assets", app=StaticFiles(directory=dist / "assets")))
    threading.Thread(target=uvicorn.run, args=(app,), kwargs={"host": "127.0.0.1", "port": port, "log_level": "warning"}, daemon=True).start()
    time.sleep(3)


def main() -> int:
    from playwright.sync_api import sync_playwright
    exe = arg("--chromium")
    dist = Path(arg("--dist", str(ROOT / "frontend" / "dist"))).resolve()
    port = int(arg("--port", "8077"))
    serve(port, dist)
    bad: list[str] = []
    errs: list[str] = []

    def check(name: str, ok: bool, why: str = "") -> None:
        if not ok or errs:
            bad.append(f"{name}: {'; '.join(errs[:3]) or why}")
        print(("FAIL " if bad and bad[-1].startswith(name + ":") else "ok   ") + name, flush=True)
        errs.clear()

    with sync_playwright() as p:
        b = p.chromium.launch(**({"executable_path": exe} if exe else {}))
        pg = b.new_context(viewport={"width": 1440, "height": 900}).new_page()
        pg.on("pageerror", lambda e: errs.append(f"page error: {e}"))
        pg.on("console", lambda m: errs.append(f"console: {m.text}") if m.type == "error" and "WebGL" not in m.text else None)
        pg.goto(f"http://127.0.0.1:{port}/ui/")
        # start-up: File › Home with the templates
        pg.wait_for_selector("[data-testid=templates] .excard", timeout=60000)
        check("File › Home", pg.locator("[data-testid=updates]").count() == 1, "no updates card")
        pg.click("[data-testid=templates] >> text=Export gas compressor")
        pg.wait_for_selector("[data-testid=viewbar] button[data-view=dashboard]:not([disabled])", timeout=30000)
        pg.click("[data-tab=home]")
        pg.click(".ribbon .splitbig [data-cmd=runall]")
        time.sleep(2)
        pg.wait_for_selector("[data-testid=statusbar] >> text=checks pass", timeout=600000)
        check("Run all", pg.locator("[data-testid=viewbar] .sd.ok, [data-testid=viewbar] .sd.warn, [data-testid=viewbar] .sd.fail").count() > 5, "no status dots")
        views = pg.eval_on_selector_all("[data-testid=viewbar] button[data-view]", "bs => bs.map(b => [b.dataset.view, b.textContent.trim()])")
        if len(views) != 28:
            bad.append(f"view bar: {len(views)} views, 28 expected")
        for v, label in views:
            pg.click(f"[data-testid=viewbar] button[data-view={v}]")
            pg.wait_for_timeout(2500)
            txt = pg.inner_text("main")
            check(f"view {label}", len(txt.strip()) >= 80, "page is empty")
        # File page: Home, Export, Options, back
        pg.click(".tabs .file")
        pg.wait_for_selector("[data-testid=backstage]")
        pg.click("[data-bs=export]")
        check("File › Export", pg.locator("[data-testid=export] .xt").count() >= 6, "no export tiles")
        pg.click("[data-bs=options]")
        check("File › Options", pg.locator("[data-testid=options] .orow").count() >= 4, "no options")
        pg.click(".bs .back")
        check("File page closes", pg.locator("[data-testid=backstage]").count() == 0, "still open")
        # Tell Me: Ctrl+K, type, Enter opens the view
        pg.keyboard.press("Control+k")
        pg.wait_for_selector("[data-testid=tellme] input")
        pg.keyboard.type("campbell")
        n = pg.locator("[data-testid=tellme] .it").count()
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(1500)
        check("Tell Me", n >= 1 and pg.locator("[data-testid=viewbar] button[data-view=lateral].on").count() == 1, "did not open Lateral")
        # a help card from a ribbon group's ?
        pg.click(".ribbon .grp[data-group=Run] .cap .help")
        pg.wait_for_selector("[data-testid=helpcard]")
        check("Help card", "Run all" in pg.inner_text("[data-testid=helpcard]"), "empty card")
        pg.keyboard.press("Escape")
        b.close()
    for x in bad:
        print("::error::" + x)
    return 1 if bad else 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    # leave without interpreter teardown: the server runs in a daemon thread, and tearing it down while it
    # still writes can fail at exit (exit code 120) after every page has passed
    import os
    os._exit(code)
