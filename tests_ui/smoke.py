"""Browser smoke test of the 0.7 window: open the app (File › Home), load the example, run the analysis and open every
view from the view bar; then the File page (Home, Export, Options), Tell Me and a help card. 0.7.2: the "Restore unsaved
projects" prompt (a recovery copy left by an earlier session), document tabs (new, switch, close with ask-to-save), the
Setup step panel, the Help panel's glossary, and that opening every view leaves the project unchanged. 0.7.3: File › Print, the
print preview of two views, a section switched off and Save as PDF (a PDF file through the server's headless browser). 0.7.4: every
view at a 1366 x 768 window without overlapping panels, content spilling out of a squeezed panel or a clipped page title. Fails on any page
error, console error or empty page. Needs a built frontend and Playwright with Chromium.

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


# sibling boxes of a page that intersect, and boxes whose content spills out of them (a panel squeezed below its content)
LAYOUT_JS = r"""() => {
  const out = [], main = document.querySelector('main') || document.body;
  const R = (e) => e.getBoundingClientRect();
  const shown = (e) => { const r = R(e), cs = getComputedStyle(e); return r.width >= 1 && r.height >= 1 && cs.visibility !== 'hidden' && cs.display !== 'none'; };
  const flow = (e) => !['absolute', 'fixed'].includes(getComputedStyle(e).position);
  const name = (e) => { const h = e.querySelector('h3, header b, h2'); return e.tagName.toLowerCase() + '.' + String(e.className).split(' ')[0] + (h ? ' "' + h.textContent.trim().slice(0, 40) + '"' : ''); };
  const pop = (e) => e.closest('.kxmenu, .kcpop, .ktip, [role=dialog]');
  const boxes = [...main.querySelectorAll('.kpanel, .ktw, .kcfr, .kst, .krow, .kempty, .card, .kres > *, .kscroll > *, .krow > *')].filter((e) => !pop(e));
  for (const p of new Set(boxes.map((e) => e.parentElement))) {
    const k = [...p.children].filter((c) => shown(c) && flow(c));
    for (let i = 0; i < k.length; i++) for (let j = i + 1; j < k.length; j++) {
      const a = R(k[i]), b = R(k[j]);
      if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 2 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 2) out.push(['overlap', name(k[i]), name(k[j])]);
    }
  }
  for (const e of main.querySelectorAll('.kpanel, .ktw, .kcfr, .kst, .krow, .kpanel > .bd, .kcpl')) {
    if (!shown(e) || pop(e)) continue;
    if (getComputedStyle(e).overflowY === 'visible' && e.scrollHeight > e.clientHeight + 3) out.push(['spill', name(e), `${e.scrollHeight - e.clientHeight}px`]);
  }
  const h1 = main.querySelector('.kphd h1');
  if (h1 && h1.scrollWidth > h1.clientWidth + 2) out.push(['clipped title', h1.textContent.trim(), '']);
  return out;
}"""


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
    # a recovery copy left by a window that did not close cleanly (api/recovery.py): offered back at start-up
    import json
    from compsuite.core.paths import data_dir
    rec = data_dir() / "recovery" / "smokeold"
    rec.mkdir(parents=True, exist_ok=True)
    (rec / "d1.json").write_text(json.dumps({"saved": time.time() - 600, "name": "Recovered K-9", "path": None, "project": {"name": "Recovered K-9"}}), encoding="utf-8")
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
        tabs = lambda: pg.locator("[data-testid=doctabs] .plantab")
        dirty = lambda: pg.locator("[data-testid=doctabs] .plantab.on .dot").count()
        # start-up: the recovery prompt, then File › Home with the templates
        pg.wait_for_selector("[data-testid=recovery]", timeout=60000)
        check("Recovery prompt", "Restore 1 unsaved project" in pg.inner_text("[data-testid=recovery]") and "Recovered K-9" in pg.inner_text("[data-testid=recovery]"), "no prompt")
        pg.click("[data-testid=recovery-restore]")
        pg.wait_for_selector("[data-testid=doctabs] .plantab.on >> text=Recovered K-9", timeout=30000)
        pg.wait_for_timeout(800)
        check("Restore", dirty() == 1 and not rec.exists(), "not restored as unsaved, or the copy is still there")
        pg.click("[data-testid=newtab]")
        pg.wait_for_selector("[data-testid=templates] .excard", timeout=60000)
        check("New tab", tabs().count() == 2 and pg.locator("[data-testid=doctabs] .plantab.on.empty").count() == 1, "no empty tab")
        check("File › Home", pg.locator("[data-testid=updates]").count() == 1, "no updates card")
        pg.click("[data-testid=templates] >> text=Export gas compressor")
        pg.wait_for_selector("[data-testid=viewbar] button[data-view=dashboard]:not([disabled])", timeout=30000)
        pg.click("[data-tab=home]")
        pg.click(".ribbon .splitbig [data-cmd=runall]")
        time.sleep(2)
        pg.wait_for_selector("[data-testid=statusbar] >> text=checks pass", timeout=600000)
        check("Run all", pg.locator("[data-testid=viewbar] .sd.ok, [data-testid=viewbar] .sd.warn, [data-testid=viewbar] .sd.fail").count() > 5, "no status dots")
        check("Example in the empty tab", tabs().count() == 2 and "Example export gas" in pg.title(), f"{tabs().count()} tabs, title {pg.title()!r}")
        # Setup: eight steps with marks; a step shows the page that holds its inputs; Next moves on
        pg.click("[data-testid=viewbar] button[data-view=setup]")
        pg.wait_for_selector("[data-testid=setup-panel]")
        marks = pg.eval_on_selector_all("[data-testid=setup-steps] li", "ls => ls.map(l => l.dataset.mark)")
        pg.click("[data-testid=setup-steps] li[data-step=seals] button")
        pg.wait_for_selector("[data-testid=setup-body] .island >> text=Seal inputs", timeout=20000)
        seals = "Seals" in pg.inner_text("[data-testid=setup-body] h3")
        pg.click("[data-testid=setup-next]")
        pg.wait_for_timeout(800)
        check("Setup panel", len(marks) == 8 and marks.count("ok") + marks.count("att") >= 6 and seals and "Materials" in pg.inner_text("[data-testid=setup-body] h3"), f"marks {marks}")
        views = pg.eval_on_selector_all("[data-testid=viewbar] button[data-view]", "bs => bs.map(b => [b.dataset.view, b.textContent.trim()])")
        if len(views) != 29:
            bad.append(f"view bar: {len(views)} views, 29 expected")
        for v, label in views:
            pg.click(f"[data-testid=viewbar] button[data-view={v}]")
            pg.wait_for_timeout(2500)
            txt = pg.inner_text("main")
            check(f"view {label}", len(txt.strip()) >= 80, "page is empty")
        check("Views leave the project unchanged", dirty() == 0, "the unsaved mark is set")
        # 0.7.4: at a laptop window (1366 x 768) no view has panels drawn over each other or content spilling out of a squeezed box
        pg.set_viewport_size({"width": 1366, "height": 768})
        for v, label in views:
            pg.click(f"[data-testid=viewbar] button[data-view={v}]")
            pg.wait_for_timeout(1500)
            found = pg.evaluate(LAYOUT_JS)
            check(f"layout 1366x768 {label}", not found, "; ".join(" ".join(x) for x in found[:4]))
        pg.set_viewport_size({"width": 1440, "height": 900})
        # File › Print (0.7.3): the print preview of two views, a section switched off, Save as PDF
        def preview(view: str) -> tuple[int, str]:
            pg.click(f"[data-testid=viewbar] button[data-view={view}]")
            pg.wait_for_timeout(1500)
            pg.keyboard.press("Control+p")
            pg.wait_for_selector("[data-testid=print-opts]")
            pg.wait_for_function("() => / pages? · /.test(document.querySelector('[data-testid=print-pages]')?.textContent ?? '')", timeout=120000)
            fr = pg.frame_locator("[data-testid=print-preview]")
            return fr.locator(".ppage").count(), fr.locator(".ppage").first.inner_text()
        n_imp, first = preview("impellers")
        fr = pg.frame_locator("[data-testid=print-preview]")
        steps = fr.locator(".pstep").count()
        check("Print preview: Impellers", n_imp >= 2 and "Impeller design" in first and "SUMMARY OF CHECKS" in first.upper() and steps > 10
              and fr.locator(".ptb").count() == n_imp and f"1 of {n_imp}" in first, f"{n_imp} sheets, {steps} steps")
        pg.click("[data-testid=pr-calc]")
        pg.wait_for_function(f"() => {{ const t = document.querySelector('[data-testid=print-pages]')?.textContent ?? ''; return / pages? · /.test(t) && parseInt(t) < {n_imp}; }}", timeout=60000)
        n_off = fr.locator(".ppage").count()
        check("Print: a section off", n_off < n_imp and fr.locator(".pstep").count() == 0, f"{n_off} sheets with the calculations off, {n_imp} with")
        pg.click("[data-testid=pr-calc]")
        with pg.expect_download(timeout=180000) as dl:
            pg.click("[data-testid=print-pdf]")
        pdf = Path(dl.value.path()).read_bytes()
        import pypdfium2
        n_pdf = len(pypdfium2.PdfDocument(pdf)) if pdf.startswith(b"%PDF") else 0
        check("Print: Save as PDF", len(pdf) > 20000 and n_pdf == n_imp and dl.value.suggested_filename.endswith(".pdf"), f"{len(pdf)} bytes, {n_pdf} pages, {n_imp} sheets")
        pg.click(".bs .back")
        n_lat, first = preview("lateral")
        check("Print preview: Lateral", n_lat >= 2 and "Lateral" in first and "Calculation sheet" in first, f"{n_lat} sheets")
        pg.click(".bs .back")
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
        # the card links to the Help panel's glossary; search it
        pg.click("[data-testid=hc-gl]")
        pg.wait_for_selector("[data-testid=helppanel] [data-testid=glossary]")
        n_all = pg.locator("[data-testid=glossary] dt").count()
        pg.fill("[data-testid=helppanel] .glq input", "surge")
        pg.wait_for_timeout(300)
        n_surge = pg.locator("[data-testid=glossary] dt").count()
        pg.click("[data-testid=helppanel] [data-hp=gs]")
        check("Glossary and Getting started", n_all >= 55 and 2 <= n_surge < n_all and pg.locator("[data-testid=gs-steps] li").count() >= 6, f"{n_all} terms, {n_surge} for surge")
        pg.click("[data-testid=helppanel] header .x")
        # document tabs: switch to the restored project and back, change it, close it (asks to save), close the example
        pg.click("[data-testid=doctabs] .plantab >> text=Recovered K-9")
        pg.wait_for_timeout(800)
        sw = "Recovered K-9" in pg.title() and pg.locator("[data-testid=statusbar] >> text=Not run yet").count() == 1
        pg.click("[data-testid=doctabs] .plantab >> text=Example export gas")
        pg.wait_for_timeout(800)
        back = "Example export gas" in pg.title() and pg.locator("[data-testid=statusbar] >> text=checks pass").count() == 1
        check("Switch tabs", sw and back, "results or title not swapped")
        pg.locator("[data-testid=doctabs] .plantab", has_text="Recovered K-9").locator(".x").click()
        pg.wait_for_selector("[data-testid=ask-close]")
        pg.click("[data-testid=ask-close] >> text=Don't save")
        pg.wait_for_timeout(500)
        one = tabs().count() == 1 and "Example export gas" in pg.title()
        pg.locator("[data-testid=doctabs] .plantab.on .x").click()
        pg.wait_for_timeout(800)
        check("Close tabs", one and tabs().count() == 1 and pg.locator("[data-testid=doctabs] .plantab.on.empty").count() == 1
              and pg.locator("[data-testid=backstage]").count() == 1, "tabs not closed")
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
