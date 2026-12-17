/** @jsxImportSource solid-js */
// 0.7.3 File › Print (mock070 06-print): the options on the left, the print preview on the right. The preview is an
// iframe holding the paginated printout (printdoc.ts); Print prints that iframe (system dialog) and Save as PDF posts
// the same sheets to the server (api/printing.py), so screen, paper and PDF match.
import { For, Show, createEffect, createSignal, on, onCleanup, onMount } from "solid-js";
import { saveBlob, toast } from "../files";
import { registerPrintHelp } from "../kit/khelp_print";
import { ls, setProject } from "../store";
import { helpCard } from "./helpui";
import * as PD from "./printdoc";
import { viewTitle } from "./printdoc";
import { S } from "./state";
import { Help, Icon } from "./ui";
import { viewOf } from "./views";
import "./print.css";

registerPrintHelp();

const KEY = "centriforge.print";
/** Views collected at the same time for the whole-project printout (24: all of them at once). */
const PRINT_PARALLEL = 24;
const loadOpts = (): PD.PrintOpts => { try { return { ...PD.DEFAULT_OPTS, ...JSON.parse(ls.get(KEY) ?? "{}"), scope: "view", cases: null }; } catch { return { ...PD.DEFAULT_OPTS }; } };
const [opts, setOptsSig] = createSignal<PD.PrintOpts>(loadOpts());
const setOpts = (o: Partial<PD.PrintOpts>) => { const n = { ...opts(), ...o }; setOptsSig(n); ls.set(KEY, JSON.stringify({ ...n, cases: null, scope: "view" })); };
let version = "";
fetch("/api/health").then((r) => r.json()).then((j) => { version = j.version ?? ""; }).catch(() => undefined);

const TB: [string, string, string][] = [["document_no", "Document no.", "K101-CF-004"], ["doc_revision", "Rev", "A"], ["title", "Title", "blank = the view"], ["client", "Client", ""],
  ["company", "Company", ""], ["date", "Date", "blank = today"], ["prepared_by", "Prepared", ""], ["checked_by", "Checked", ""], ["approved_by", "Approved", ""]];

/** The title-block fields of the project (Setup and the Print page edit the same data). */
export const TitleBlockFields = (p: { cols?: number }) => {
  const rep = () => S().project?.report ?? {};
  const set = (k: string, v: string) => { const pr = S().project; if (pr && (pr.report?.[k] ?? "") !== v) setProject({ ...pr, report: { ...PD_DEFAULT_REPORT, ...(pr.report ?? {}), [k]: v } }); };
  return (
    <div class="prtb" style={{ "grid-template-columns": `repeat(${p.cols ?? 2}, minmax(0, 1fr))` }} data-testid="titleblock-fields">
      <For each={TB}>{([k, l, ph]) => <label classList={{ wide: k === "title" }}>{l}<input value={rep()[k] ?? ""} placeholder={ph} data-tb={k} onChange={(e) => set(k, e.currentTarget.value.trim())} /></label>}</For>
    </div>
  );
};
const PD_DEFAULT_REPORT = { document_no: "", doc_revision: "A", title: "", client: "", company: "", prepared_by: "", checked_by: "", approved_by: "", date: "" };

/** For the AI Link's print_pdf (shell/ai.tsx): the scope, whether the sheets are laid out, and the finished sheets. */
export const aiPrint: { scope: (s: PD.PrintOpts["scope"]) => void; ready: () => boolean; sheets: () => { html: string; name: string } | null } = {
  scope: (s) => setOpts({ scope: s }), ready: () => false, sheets: () => null,
};

export const PrintPage = () => {
  let frame!: HTMLIFrameElement;
  let box!: HTMLDivElement;
  const view = () => { const v = S().page; return v === "setup" ? "project" : viewOf(v).id; };
  const [hs, setHs] = createSignal<PD.Harvest[] | null>(null);
  const [status, setStatus] = createSignal("");
  const [pages, setPages] = createSignal(0);
  const [zoom, setZoom] = createSignal(0);
  const [busy, setBusy] = createSignal(false);
  let gen = 0;

  // collect the view(s): again when the scope or the results change
  const collect = async () => {
    const g = ++gen, o = opts();
    setHs(null); setPages(0);
    if (!S().project) return;
    if (o.scope === "view") {
      setStatus(`Collecting ${viewTitle(view())}…`);
      const h = await PD.harvestView(view());
      if (g === gen) { setHs([h]); setStatus(""); }
      return;
    }
    // every view off screen, several at a time (their charts and server calculations load together), and the formulas
    // of the calculation steps rendered meanwhile
    const list = PD.PROJECT_VIEWS(), r = S().results, stop = () => g !== gen;
    setStatus(`Collecting ${list.length} views…`);
    void PD.warmCalc(r, stop);
    const got = await PD.harvestMany(list, PRINT_PARALLEL, (k) => { if (!stop()) setStatus(`Collecting the views… (${k} of ${list.length})`); }, stop);
    if (stop()) return;
    setHs(got.filter((h): h is PD.Harvest => !!h && PD.hasContent(h, r))); setStatus("");
  };
  createEffect(on(() => [opts().scope, S().results, S().active] as const, () => { void collect(); }));
  onCleanup(() => { gen++; });

  // lay out the sheets whenever the options, the title block or the harvest change
  let t = 0, rgen = 0;
  const render = async () => {
    const h = hs(), p = S().project, o = opts();
    if (!h || !p) return;
    const g = ++rgen;
    const flow = PD.buildFlow(h, p, S().results, o);
    const dark = !o.light && PD.isDark();
    await new Promise<void>((res) => { frame.onload = () => res(); frame.srcdoc = PD.flowDoc(flow, o, dark); });
    const d = frame.contentDocument;
    if (!d || g !== rgen) return;
    // every face of the sheet's fonts before measuring (a face loaded later would change the heights)
    try { await Promise.all([...(d.fonts as unknown as Iterable<FontFace>)].map((f) => f.load().catch(() => undefined))); await d.fonts.ready; } catch { /* no font loading API */ }
    if (g !== rgen) return;
    const td = PD.titleData(p, version || S().results?.software_version || "");
    const n = PD.paginate(d, flow, td, o.scope === "project" ? "Design calculations" : "Calculation sheet");
    applyZoom();
    setPages(n);
  };
  createEffect(on(() => [hs(), opts(), S().project?.report, S().project?.name] as const, () => { clearTimeout(t); t = window.setTimeout(() => void render(), 150); }));

  const [boxWH, setBoxWH] = createSignal<[number, number]>([800, 700]);
  const fit = () => {   // the whole sheet in view, as the mock-up
    const [w, h] = PD.sheetMM(opts()).map((x) => (x * 96) / 25.4), [bw, bh] = boxWH();
    return Math.max(25, Math.min(150, Math.floor(Math.min((bw - 60) / w, (bh - 70) / h) * 100)));
  };
  const applyZoom = () => { const d = frame?.contentDocument; if (d?.body) d.body.style.zoom = String((zoom() || fit()) / 100); };
  createEffect(on(zoom, applyZoom, { defer: true }));
  onMount(() => { const ro = new ResizeObserver(() => { setBoxWH([box.clientWidth, box.clientHeight]); if (!zoom()) applyZoom(); }); ro.observe(box); onCleanup(() => ro.disconnect()); });

  const fileName = () => `${String(S().project?.name ?? "CentriForge").replace(/[^\w-]+/g, "_")}_${opts().scope === "project" ? "project" : view()}_print`;
  const savePdf = async () => {
    const d = frame.contentDocument;
    if (!d || !pages()) return;
    setBusy(true);
    try {
      const r = await fetch("/api/print/pdf", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ html: PD.sheetsDoc(d), name: fileName() }) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText);
      await saveBlob(await r.blob(), `${fileName()}.pdf`);
    } catch (e) { toast({ text: (e as Error).message, error: true }); }
    finally { setBusy(false); }
  };
  aiPrint.ready = () => !!hs() && pages() > 0 && !status();
  aiPrint.sheets = () => { const d = frame?.contentDocument; return d && pages() ? { html: PD.sheetsDoc(d), name: fileName() } : null; };
  onCleanup(() => { aiPrint.ready = () => false; aiPrint.sheets = () => null; });
  const printNow = () => { const w = frame.contentWindow; if (w && pages()) { w.focus(); w.print(); } };

  const names = () => PD.caseNames(S().results, S().project);
  const caseOn = (i: number) => !opts().cases || opts().cases!.includes(i);
  const toggleCase = (i: number) => {
    const all = names().map((_, k) => k), cur = opts().cases ?? all;
    const next = cur.includes(i) ? cur.filter((k) => k !== i) : [...cur, i].sort((a, b) => a - b);
    setOpts({ cases: next.length === all.length ? null : next });
  };
  const chk = (k: "summary" | "results" | "calc" | "inputs" | "light" | "fullCharts", label: string) => (
    <label class="chk"><input type="checkbox" checked={opts()[k]} data-testid={`pr-${k}`} onChange={(e) => setOpts({ [k]: e.currentTarget.checked } as Partial<PD.PrintOpts>)} />{label}</label>);

  return (
    <div class="printpage" data-testid="print">
      <div class="pset" data-testid="print-opts">
        <h1>Print<Help k="print" open={helpCard} /></h1>
        <p class="lead">Printing: <Show when={opts().scope === "view"} fallback={<b>the whole project{hs() ? ` (${hs()!.length} views)` : ""}</b>}><b>{viewTitle(view())}</b></Show><br />
          <span class="muted">In the calc-sheet style: the title block on every sheet, the check summary first, formulas with their numbers.</span></p>
        <div class="pbtns">
          <button class="fb pri big" data-testid="print-pdf" disabled={!pages() || busy()} onClick={savePdf}><Icon n="pdf" />{busy() ? "Saving…" : "Save as PDF"}</button>
          <button class="fb" data-testid="print-print" disabled={!pages()} onClick={printNow}><Icon n="print" />Print…</button>
          <Help k="pr-pdf" open={helpCard} />
        </div>
        <p class="muted" data-testid="print-pages">{status() || (pages() ? `${pages()} page${pages() === 1 ? "" : "s"} · ${opts().paper} ${opts().orient}` : "Laying out…")}</p>

        <h4>What to print<Help k="pr-what" open={helpCard} /></h4>
        <select data-testid="print-scope" value={opts().scope} onChange={(e) => setOpts({ scope: e.currentTarget.value as PD.PrintOpts["scope"] })}>
          <option value="view">This view: {viewTitle(view())}</option>
          <option value="project">Whole project: every view with results</option>
        </select>
        <Show when={names().length > 1}>
          <span class="pl2">Cases</span>
          <div class="pcases" data-testid="print-cases"><For each={names()}>{(n, i) => <label class="chk"><input type="checkbox" checked={caseOn(i())} onChange={() => toggleCase(i())} />{n}</label>}</For></div>
        </Show>
        <h4>Sections<Help k="pr-sections" open={helpCard} /></h4>
        {chk("summary", "Summary of checks at the start")}
        {chk("inputs", "Inputs table")}
        {chk("results", "Results: tables and charts")}
        {chk("calc", "How it is calculated: formulas with substitution lines")}

        <h4>Sheet<Help k="pr-page" open={helpCard} /></h4>
        <div class="prow">
          <select style={{ flex: 1 }} data-testid="print-paper" value={opts().paper} onChange={(e) => setOpts({ paper: e.currentTarget.value as PD.Paper })}><option value="A4">A4</option><option value="A3">A3</option></select>
          <div class="seg" data-testid="print-orient">
            <button classList={{ on: opts().orient === "portrait" }} data-o="portrait" onClick={() => setOpts({ orient: "portrait" })}>Portrait</button>
            <button classList={{ on: opts().orient === "landscape" }} data-o="landscape" onClick={() => setOpts({ orient: "landscape" })}>Landscape</button></div>
        </div>
        {chk("fullCharts", "Charts at full width")}
        {chk("light", "Light print colours (white sheets in the dark theme)")}

        <h4>Title block<Help k="pr-title" open={helpCard} /></h4>
        <TitleBlockFields />
        <p class="muted small">Saved with the project (also in Setup). Blank fields take the drawing title block.</p>
      </div>
      <div class="pprev" ref={box}>
        <div class="pzoom"><span>Preview</span>
          <input type="range" min="25" max="150" step="5" aria-label="Preview zoom" value={zoom() || fit()} onInput={(e) => setZoom(Number(e.currentTarget.value))} />
          <button class="zv" title="Fit the sheet width" onClick={() => { setZoom(0); applyZoom(); }}>{zoom() || fit()} %</button></div>
        <Show when={status()}><div class="pwait"><i class="kspin" />{status()}</div></Show>
        <iframe ref={frame} class="pframe" title="Print preview" data-testid="print-preview" />
      </div>
    </div>
  );
};
