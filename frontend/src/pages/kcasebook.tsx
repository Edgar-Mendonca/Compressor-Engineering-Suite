// 0.7.3: Datasheet import (view Import) and the Case book (view Case book), under Requirements, on the page kit. Everything of the 0.6
// pages is kept: the review next to the source (PDF page or Excel grid with every value marked), units per row, missing values, the gas
// analysis, the construction data, the rows not recognised and what a client's rows mean; the bundles, sections, cases, gas per
// section, pseudo-components, vendor data, the machine of each bundle and "Use for the analysis". The case book model is casebook.tsx.
import { useEffect, useMemo, useRef, useState } from "react";
import { api, fmt, type Json } from "../api";
import { sub, type Ctx } from "./common";
import { CheckBar, EmptyState, Field, Fold, foldMeta, InputsPanel, KitPage, markOf, PageHeader, Panel, ResultTable, Seg, Skeleton, SplitLayout, usePageTab } from "../kit/kit";
import { KActs, KBox, KBusy, KNote } from "./kc1";
import { machineState } from "./fingerprint";
import { OpenInSchema } from "../components/OpenInSchema";
import { CON, EMPTY_BOOK, ListInput, TextIn, F_UNITS, MachineEditor, Num, P_UNITS, T_UNITS, caseName, colsOf, conText, conditionRows, emptySection, findingField, fkey, importHook, kept, liveChecks,
  dataWarnings, inheritFrom, missingIn, mwOf, secOf, total, u3, useComponents, vendorLabel, vsort, withSection, type Col, type Sel } from "./casebook";

type Nav = Ctx & { open: (id: string) => void };

const liveItems = (xs: { status: string; text: string }[], reference: string): Json[] => xs.map((x) => {
  const i = x.text.indexOf(": ");
  return { status: x.status, check: i > 0 ? x.text.slice(0, i) : "Datasheet", value: i > 0 ? x.text.slice(i + 2) : x.text, criterion: "complete and consistent inputs", reference };
});
const markCol = (i: Json) => markOf(i.status);

export function ImportPage(c: Nav) {
  const [client, setClient] = useState(kept.v?.client ?? "");
  const [clients, setClients] = useState<Json[]>([]);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [res, setRes] = useState<Json>(kept.v?.res ?? null);
  const [book, setBook] = useState<Json>(kept.v?.book ?? null);
  const [bi, setBi] = useState(kept.v?.bi ?? 0);
  const [baro0, setBaro0] = useState(kept.v?.baro0 ?? 1.01325);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [sel, setSel] = useState<Sel | null>(null);
  const [page, setPage] = useState(0);
  const [map, setMap] = useState<Record<string, string>>({});
  const [askClient, setAskClient] = useState(false);
  const cm = useComponents();
  const reload = () => api.casebookClients().then(setClients).catch(() => undefined);
  useEffect(() => { reload(); api.casebookFields().then(setFields).catch(() => undefined); }, []);
  useEffect(() => { kept.v = res ? { res, book, client, bi, baro0 } : null; }, [res, book, client, bi, baro0]);

  const findings: Json[] = res?.findings ?? [];
  const unused: Json[] = res?.unused ?? [];
  const checks = res && book ? [
    ...liveChecks(book, cm.mw),
    ...(res.checks as Json[]).filter((k) => k.bundle == null && Math.abs(book.barometer_bara - baro0) < 1e-9).map((k) => ({ ...k, bundle: -1 })),
  ] : [];
  const nBad = checks.filter((k) => k.status === "fail" || k.status === "attention").length;
  const tabs = res ? [{ id: "review", label: "Review", n: findings.length }, { id: "checks", label: "Checks", n: nBad || "" },
    { id: "unused", label: "Rows not recognised", n: unused.length || "" }, { id: "open", label: "Open another file" }] : [{ id: "open", label: "Open file" }];
  const [tab, setTab] = usePageTab("import", tabs, res ? "review" : "open");

  const got = (r: Json) => {
    setRes(r); setBook(r.book); setBaro0(r.book.barometer_bara); setBi(0); setSel(null); setMap({});
    setPage(r.pages.find((p: Json) => p.used)?.index ?? 0); setTab("review");
  };
  useEffect(() => {   // a review the AI Link's assistant read (import_datasheet) lands here while the page is open
    importHook.got = (r: Json) => { if (r.book?.source?.client) setClient(r.book.source.client); got(r); };
    return () => { importHook.got = null; };
  });
  const readFile = (f: File) => {
    setErr(""); setBusy(`Reading ${f.name}…`);
    const fr = new FileReader();
    fr.onerror = () => { setBusy(""); setErr("The file could not be read."); };
    fr.onload = async () => {
      try {
        const b64 = String(fr.result).split(",", 2)[1] ?? "";
        got(await api.casebookImport({ filename: f.name, data_b64: b64, client: client.trim() || undefined }));
      } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
    };
    fr.readAsDataURL(f);
  };
  const reread = async () => {
    setErr(""); setBusy("Reading the datasheet again…");
    try { got(await api.casebookImport({ filename: res.book.source?.file ?? "", import_id: res.import_id, client: client.trim() || undefined })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  const learn = async (u: Json) => {
    const field = map[u.key];
    if (!client.trim()) { setAskClient(true); return; }
    setErr(""); setBusy("Remembering the row and reading the datasheet again…");
    try { await api.casebookLearn(client.trim(), u.key, field ?? ""); reload(); await reread(); }
    catch (e) { setErr((e as Error).message); setBusy(""); }
  };

  const byKey = useMemo(() => {
    const m: Record<string, Json> = {};
    findings.forEach((f) => { m[fkey(f.bundle, f.case, f.section, findingField(f))] = f; });
    return m;
  }, [findings]);
  const pick = (key: string) => {
    const f = byKey[key];
    if (f) { setSel({ key, page: f.page, box: f.box, text: `“${f.label}” → ${fmt(f.value, 4).replace(/\.?0+$/, "")} ${f.unit}` }); setPage(f.page); }
    else setSel({ key, page, box: null, text: "Typed in or missing: not read from the datasheet." });
  };
  const pickFinding = (f: Json) => { setBi(f.bundle); pick(fkey(f.bundle, f.case, f.section, findingField(f))); };

  const clientBox = (
    <span className="kc1-client">
      <input className="kc1-in" list="imp-clients" value={client} placeholder="Client, e.g. a client or project name" aria-label="Client"
        onChange={(e) => { setClient(e.target.value); setAskClient(false); }} />
      <datalist id="imp-clients">{clients.map((x) => <option key={x.name} value={x.name}>{`${x.labels} remembered rows`}</option>)}</datalist>
    </span>
  );
  const fileBtn = <label className={`kbtn pri ${busy ? "dis" : ""}`}>CHOOSE PDF OR EXCEL FILE…
    <input type="file" accept=".pdf,.xlsx,.xlsm" hidden disabled={!!busy} onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) readFile(f); }} /></label>;
  const openBody = <div className="kscroll">
    {busy ? <Skeleton caption={busy} rows={4} /> : <EmptyState title="Open a datasheet" text="Read the operating cases, gas analyses and vendor values of a client datasheet (PDF or Excel), check each value against the page it came from, then hand the cases to the Case book. The file is read on this PC only: nothing is uploaded or sent anywhere."
      actions={<>{clientBox}{fileBtn}</>} />}
    {err && <KNote kind="err">{err}</KNote>}
    <Panel title="What is read" sub="client remembers how its rows are labelled">
      <p style={{ margin: 0 }}>API-style datasheets and process simulation summaries: one column per case and section, quantities with their units on the left, gas analyses in the
        same column layout, and the construction pages (impellers, diameters, critical speeds, casing, nozzles). Every value keeps the page and position it came from so you can check it
        on the review.</p>
      {res && <KActs><span className="muted">Now open: <b>{res.book.source?.file}</b></span><button className="kbtn" onClick={() => setTab("review")}>BACK TO THE REVIEW</button></KActs>}
    </Panel>
  </div>;

  const prev = c.project.case_book?.bundles?.length ?? 0;
  const useCases = () => { if (!book?.bundles?.length) return; c.setProject({ ...c.project, case_book: book }); kept.v = null; c.open("cases"); };
  const header = <PageHeader crumb={["Requirements"]} title="Datasheet import" help="import" tabs={tabs} tab={tab} onTab={setTab}
    tools={busy ? <KBusy text={busy} /> : res && prev > 0 ? <span className="kc1-busy">replaces the {prev} bundle{prev === 1 ? "" : "s"} in this project</span> : undefined}
    runLabel={res && book?.bundles?.length ? "Use these cases" : null} onRun={useCases} />;
  if (!res || !book || tab === "open") return <KitPage id="import">{header}<CheckBar items={liveItems(checks, "Datasheet import")} empty="Open a datasheet: its checks show here." />{openBody}</KitPage>;

  const bIdx = Math.min(bi, book.bundles.length - 1);
  const b = book.bundles[bIdx];
  const cols = b ? colsOf(b) : [];
  const rows = b ? conditionRows(b) : [];
  const setAll = (patch: (s: Json) => Json) => {
    let nb = book;
    cols.forEach((x) => { nb = withSection(nb, bIdx, x.ci, x.si, patch); });
    setBook(nb);
  };
  const setCell = (x: Col, r: { set: (s: Json, v: number | null) => Json }, v: number | null) => setBook(withSection(book, bIdx, x.ci, x.si, (s) => r.set(s, v)));
  const gasKeys = b ? cm.sort([...new Set(cols.flatMap((x) => Object.keys(secOf(b, x).components ?? {})))]) : [];

  const head = (first: string) => (
    <thead>
      <tr><th rowSpan={2} className="q">{first}</th>{b.cases.map((cs: Json, ci: number) => <th key={ci} colSpan={b.section_names.length} className="case cg">{caseName(cs)}</th>)}</tr>
      <tr className="un">{cols.map((x) => <th key={`${x.ci}-${x.si}`} className={x.si === 0 ? "case" : ""}>{b.section_names[x.si]}</th>)}</tr>
    </thead>
  );
  const cell = (x: Col, field: string, value: number | null, unit: string, set: (v: number | null) => void, need = false) => {
    const k = fkey(bIdx, x.ci, x.si, field);
    const f = byKey[k];
    const unsure = f && !f.sure;
    return (
      <td key={`${x.ci}-${x.si}`} className={`${x.si === 0 ? "case" : ""} ${sel?.key === k ? "on" : ""} ${need ? "miss" : ""} ${f ? "src" : ""}`}>
        <Num value={value} onChange={set} onFocus={() => pick(k)} width={70} label={`${caseName(b.cases[x.ci])} ${b.section_names[x.si]} ${field}`}
          placeholder={need ? "missing" : ""} />
        {unit && <span className="u">{u3(unit)}</span>}
        {unsure && <span className="tag-unit" title={`Unit not stated clearly in “${f.label}”: check it`}>check unit</span>}
      </td>
    );
  };

  const conRows: { r: Json; i: number }[] = ((res.construction ?? []) as Json[]).map((r, i) => ({ r, i })).filter(({ r }) => r.bundle === b?.name);
  const pickCon = (r: Json, i: number) => { setSel({ key: `con:${i}`, page: r.page, box: r.box, text: `“${r.label}” → ${conText(r.field, r.value)}` }); setPage(r.page); };
  const conBoxes = conRows.map(({ r, i }) => ({ page: r.page, box: r.box, title: `${(CON[r.field] ?? [r.field])[0]}: ${conText(r.field, r.value)}`, pick: () => pickCon(r, i) }));

  const inputs = (
    <InputsPanel page="import">
      <Fold id="file" title="Datasheet" help="c1-imp-file" meta={<span>{res.kind === "pdf" ? "PDF" : "Excel"}</span>}>
        <Field label="File" value={book.source?.file ?? "–"} kind="text" calc wide />
        <Field label="Values read" value={findings.length} kind="int" unit="-" calc hint="Each keeps its page and position" />
        <Field label="Bundles" value={book.bundles.length} kind="int" unit="-" calc />
        <Field label="Client" value={client} kind="text" wide placeholder="e.g. a client or project name" hint="Remembers how this client's rows are labelled"
          state={askClient ? "attention" : undefined} msg={askClient ? "Name the client first, then press Remember again." : undefined}
          onChange={(v) => { setClient(String(v)); setAskClient(false); }} />
        {clients.length > 0 && <div className="kc1-chips">{clients.map((x) => <button key={x.name} className={x.name === client ? "on" : ""} title={`${x.labels} remembered rows`}
          onClick={() => setClient(x.name)}>{x.name}</button>)}</div>}
        <KActs>{fileBtn}</KActs>
      </Fold>
      {b && <Fold id="bundle" title={`Bundle · ${b.name}`} help="c1-imp-bundle" meta={<span>{b.cases.length} cases · {b.section_names.length} sections</span>}>
        {book.bundles.length > 1 && <Field label="Bundle" value={String(bIdx)} options={book.bundles.map((x: Json, i: number) => [String(i), x.name])} onChange={(v) => { setBi(Number(v)); setSel(null); }} />}
        <Field label="Site barometer" value={book.barometer_bara} unit="bar(a)" nd={5} range={[0.3, 1.2]} hint="Makes gauge pressures absolute"
          onChange={(v) => setBook({ ...book, barometer_bara: v })} />
      </Fold>}
      <Fold id="sel" title="Selected value" help="c1-imp-sel">
        <p className="kc1-txt">{sel?.text && !sel.text.startsWith("unused:") ? sel.text : sel?.text ? "Row not recognised (dashed box)." : "Click a value in a table, or a box on the source."}</p>
        {sel?.box && <p>Page {sel.page + 1} of the datasheet.</p>}
      </Fold>
    </InputsPanel>
  );

  const tables = b && <>
    <KBox testid="imp-conditions" title="Conditions and vendor values" sub={b.name}
      foot={<span>Click a value to see where it was read. Empty red cells are values the analysis needs: type them in. “Check unit” marks a pressure whose label does not say
        whether it is gauge or absolute (taken as absolute).</span>}>
      <table className="krt">{head("Quantity")}
        <tbody>{rows.map((r) => (
          <tr key={r.field}>
            <th scope="row" className="q">{r.label}{r.head && <span className="units">{r.head(b, setAll)}</span>}</th>
            {cols.map((x) => { const s = secOf(b, x); return cell(x, r.field, r.get(s), r.unit(s), (v) => setCell(x, r, v), !!r.need?.(s)); })}
          </tr>))}
        </tbody></table>
    </KBox>
    <KBox testid="imp-gas" title="Gas composition" sub="mol %"
      foot={book.pseudo?.length > 0 ? <span>Pseudo-components: {book.pseudo.map((p: Json) =>
        `${p.name} (MW ${fmt(p.mw, 1)}${p.liquid_density_kg_m3 ? `, ${fmt(p.liquid_density_kg_m3, 0)} kg/m³` : ""})`).join(" · ")}</span> : undefined}>
      {gasKeys.length ? <table className="krt">{head("Component")}
        <tbody>
          {gasKeys.map((k) => (
            <tr key={k}><th scope="row" className="q">{cm.label(k)}</th>
              {cols.map((x) => { const s = secOf(b, x); return cell(x, `gas.${k}`, s.components?.[k] ?? null, "", (v) =>
                setBook(withSection(book, bIdx, x.ci, x.si, (q) => { const g = { ...q.components }; if (v == null) delete g[k]; else g[k] = v; return { ...q, components: g }; }))); })}
            </tr>))}
          <tr className="tot"><th scope="row" className="q">Total</th>{cols.map((x) => { const t = total(secOf(b, x).components);
            return <td key={`${x.ci}-${x.si}`} className={`${x.si === 0 ? "case" : ""} ${t > 0 && Math.abs(t - 100) > 0.6 ? "warn" : ""}`}>{t > 0 ? fmt(t, 2) : "–"}</td>; })}</tr>
        </tbody></table> : <div className="kc1-pad">No gas analysis was found for this bundle. Enter it on the Case book after using the cases.</div>}
    </KBox>
    <KBox testid="imp-machine" id="imp-machine" title="Machine" sub={`construction pages · ${b.name}`}
      foot={<span>Click a value to see where it was read. These values describe the vendor's machine; the impeller count and diameters set the machine when the bundle is
        rated as the vendor's machine.{(() => { const con = b.construction ?? {}; const n = con.impellers_total ?? (con.vanes?.length || null);
          return n ? ` The bundle has ${n} impellers${con.vanes?.length ? " (one per vane count)" : ""}: ${b.mode === "vendor" ? "rated as the vendor machine" : "CentriForge design"}. Edit it on the Case book.` : ""; })()}</span>}>
      {!conRows.length ? <div className="kc1-pad">No construction data was read for this bundle (impellers, vanes, diameters, critical speeds, casing, nozzles). Type it in on the Case book, in the Machine card.</div>
        : <table className="krt"><thead><tr><th className="l">Item</th><th className="l">Value</th><th className="l">Read from</th></tr></thead>
          <tbody>{conRows.map(({ r, i }) => { const [l, u] = CON[r.field] ?? [r.field.replace(/_/g, " "), ""]; const on = sel?.key === `con:${i}`;
            return <tr key={i} className={`click ${on ? "sel" : ""}`} onClick={() => pickCon(r, i)}>
              <td className="l">{l}{u && typeof r.value !== "object" && <span className="u">{u}</span>}</td>
              <td className="l"><button className="klnk" title="Show where it was read">{conText(r.field, r.value)}</button></td>
              <td className="l mut">“{r.label}” · page {r.page + 1}</td></tr>; })}
          </tbody></table>}
    </KBox>
  </>;
  const source = <Source res={res} page={page} setPage={setPage} sel={sel} bundle={bIdx} onPick={pickFinding} extra={conBoxes} />;

  const checksTable = checks.length ? <ResultTable testid="imp-checks" title="Checks" sub="of the case book as it is now" rows={checks} mark={markCol} csvName="import_checks"
    cols={[{ key: "t", label: "Check", get: (i) => i.text, text: true, cls: () => "wrapc" }, { key: "s", label: "Result", get: (i) => i.status, text: true }]} /> : <KNote kind="ok">No checks.</KNote>;
  const unusedTable = <KBox testid="imp-unused" title="Rows not recognised" sub={`${unused.length}`}
    foot={<span>Rows with numbers that match no known quantity. Pick what a row means: it is remembered for this client and the file is read again (edits made in the review are
      replaced by the new reading).</span>}>
    {!unused.length ? <div className="kc1-pad">Every row with numbers was recognised.</div> : <table className="krt">
      <thead><tr><th className="l">Row label</th><th className="l">Values</th><th className="l">Means</th><th /></tr></thead>
      <tbody>{unused.map((u, i) => (
        <tr key={i} className={sel?.text === `unused:${i}` ? "sel" : ""}>
          <td className="l">{u.label}{u.page != null && <> <button className="klnk" onClick={() => { setSel({ page: u.page, box: u.box, text: `unused:${i}` }); setPage(u.page); }}>Show</button></>}</td>
          <td className="l mono">{(u.values ?? []).slice(0, 6).map((v: number) => fmt(v, 2).replace(/\.?0+$/, "")).join(" · ")}
            {u.count > 1 && <span className="kmini">appears {u.count} times</span>}</td>
          <td className="l">{u.key ? <select value={map[u.key] ?? ""} aria-label={`Meaning of ${u.label}`} onChange={(e) => setMap({ ...map, [u.key]: e.target.value })}>
            <option value="">Pick a quantity…</option>{Object.entries(fields).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select> : <span className="mut">–</span>}</td>
          <td className="l">{u.key && <button className="kbtn" disabled={!map[u.key] || !!busy} onClick={() => learn(u)}>REMEMBER</button>}</td>
        </tr>))}
      </tbody></table>}
  </KBox>;

  const left = tab === "checks" ? checksTable : tab === "unused" ? unusedTable : tables;
  const right = <>
    {busy && <Skeleton caption={busy} rows={1} />}
    {err && <KNote kind="err">{err}</KNote>}
    {!book.bundles.length ? <KNote kind="att">No operating cases were found in this file. Check that it is the process datasheet, or enter the cases on the Case book.</KNote>
      : <div className="kc1-imp"><div className="col">{left}</div>{source}</div>}
  </>;
  return (
    <KitPage id="import">
      {header}
      <CheckBar items={liveItems(checks, "Datasheet import")} onShow={() => { setTab("checks"); return true; }} />
      <SplitLayout page="import" left={inputs} right={right} />
    </KitPage>
  );
}

/** The source: page picker and the page picture (PDF) or the sheet as a grid (Excel), with every value read marked. */
type ExtraBox = { page: number; box: number[]; title: string; pick: () => void };
function Source({ res, page, setPage, sel, bundle, onPick, extra = [] }: { res: Json; page: number; setPage: (n: number) => void; sel: Sel | null; bundle: number;
  onPick: (f: Json) => void; extra?: ExtraBox[] }) {
  const [zoom, setZoom] = useState("1");
  const z = Number(zoom);
  const view = useRef<HTMLDivElement>(null);
  const pages: Json[] = res.pages;
  const unusedOn = (res.unused as Json[]).filter((u) => u.page != null);
  const shown = pages.filter((p) => p.used || p.index === page || unusedOn.some((u) => u.page === p.index) || extra.some((x) => x.page === p.index));
  const pg = pages.find((p) => p.index === page) ?? pages[0];
  const here = (res.findings as Json[]).filter((f) => f.page === pg?.index && f.bundle === bundle);
  const strong = sel && sel.box && sel.page === pg?.index ? sel.box : null;
  useEffect(() => {
    const v = view.current, el = v?.querySelector(".on") as HTMLElement | null;
    if (!v || !el) return;
    const a = v.getBoundingClientRect(), r = el.getBoundingClientRect();
    v.scrollTo({ top: v.scrollTop + r.top - a.top - a.height / 2 + r.height / 2, left: v.scrollLeft + r.left - a.left - a.width / 2 + r.width / 2, behavior: "smooth" });
  }, [sel, page, zoom]);
  const count = (i: number) => (res.findings as Json[]).filter((f) => f.page === i).length + extra.filter((x) => x.page === i).length;
  return (
    <div className="kc1-srcp" data-testid="imp-source">
      <Panel title="Source" sub={pg?.name} tools={<Seg value={zoom} items={[["1", "Fit width"], ["1.5", "150 %"], ["2", "200 %"]]} onChange={setZoom} label="Zoom" />}>
        <div className="imp-thumbs" role="tablist" aria-label="Pages">{shown.map((p) => (
          <button key={p.index} role="tab" aria-selected={p.index === pg?.index} className={`imp-thumb ${p.index === pg?.index ? "on" : ""}`} onClick={() => setPage(p.index)}>
            {res.kind === "pdf" && <img src={api.casebookPageUrl(res.import_id, p.index)} alt="" loading="lazy" />}
            <span>{p.name}</span><span className="muted">{count(p.index)} values</span></button>))}</div>
        <p className="imp-caption">{sel?.text && !sel.text.startsWith("unused:") ? sel.text : sel?.text ? "Row not recognised (dashed box)." : "Click a value on the left, or a box here."}</p>
        <div className="imp-view" ref={view}>
          {pg && (res.kind === "pdf"
            ? <div className="imp-page" style={{ width: `${z * 100}%`, aspectRatio: `${pg.width} / ${pg.height}` }}>
                <img src={api.casebookPageUrl(res.import_id, pg.index)} alt={`${pg.name} of the datasheet`} />
                {here.map((f, i) => <Box key={i} box={f.box} pg={pg} title={`${f.label}: ${f.value} ${f.unit}`} onClick={() => onPick(f)} />)}
                {extra.filter((x) => x.page === pg.index).map((x, i) => <Box key={`c${i}`} box={x.box} pg={pg} cls="con" title={x.title} onClick={x.pick} />)}
                {unusedOn.filter((u) => u.page === pg.index).map((u, i) => <Box key={`u${i}`} box={u.box} pg={pg} cls="unused" title={`Not recognised: ${u.label}`} />)}
                {strong && <Box box={strong} pg={pg} cls="on" title="Selected" />}
              </div>
            : <Sheet sheet={(res.sheets as Json[])?.find((s) => s.index === pg.index)} findings={here} strong={strong} zoom={z} onPick={onPick}
                unused={unusedOn.filter((u) => u.page === pg.index)} />)}
        </div>
      </Panel>
    </div>
  );
}

function Box({ box, pg, cls = "", title, onClick }: { box: number[]; pg: Json; cls?: string; title: string; onClick?: () => void }) {
  const pad = 1.5;
  const [x0, t, x1, b] = box;
  return <div className={`imp-box ${cls}`} title={title} onClick={onClick} style={{
    left: `${((x0 - pad) / pg.width) * 100}%`, top: `${((t - pad) / pg.height) * 100}%`,
    width: `${((x1 - x0 + 2 * pad) / pg.width) * 100}%`, height: `${((b - t + 2 * pad) / pg.height) * 100}%` }} />;
}

const colName = (i: number) => { let s = ""; i += 1; while (i > 0) { const m = (i - 1) % 26; s = String.fromCharCode(65 + m) + s; i = Math.floor((i - 1) / 26); } return s; };

/** An Excel sheet drawn as a grid: boxes are on 100 units per column and 10 per row. */
function Sheet({ sheet, findings, strong, zoom, onPick, unused }: { sheet: Json; findings: Json[]; strong: number[] | null; zoom: number;
  onPick: (f: Json) => void; unused: Json[] }) {
  const grid = useMemo(() => {
    const cells: Record<string, string> = {};
    let nc = 1, nr = 1;
    (sheet?.cells ?? []).forEach(([t, x, y]: [string, number, number]) => {
      const c = Math.floor(x / 100), r = Math.floor(y / 10);
      cells[`${r},${c}`] = cells[`${r},${c}`] ? `${cells[`${r},${c}`]} ${t}` : t;
      nc = Math.max(nc, c + 1); nr = Math.max(nr, r + 1);
    });
    return { cells, nc, nr };
  }, [sheet]);
  if (!sheet) return <p className="muted" style={{ padding: 12 }}>This sheet is not available.</p>;
  const span = (box: number[]) => { const out: string[] = []; const r = Math.floor(box[1] / 10);
    for (let c = Math.floor(box[0] / 100); c <= Math.floor((box[2] - 1) / 100); c++) out.push(`${r},${c}`); return out; };
  const hit: Record<string, Json> = {}, un = new Set<string>(), on = new Set<string>(strong ? span(strong) : []);
  findings.forEach((f) => span(f.box).forEach((k) => { hit[k] = f; }));
  unused.forEach((u) => span(u.box).forEach((k) => un.add(k)));
  return (
    <table className="sheet" style={{ fontSize: `${12 * zoom}px` }}>
      <thead><tr><th />{Array.from({ length: grid.nc }, (_, c) => <th key={c}>{colName(c)}</th>)}</tr></thead>
      <tbody>{Array.from({ length: grid.nr }, (_, r) => (
        <tr key={r}><th>{r + 1}</th>{Array.from({ length: grid.nc }, (_, c) => {
          const k = `${r},${c}`, f = hit[k];
          return <td key={c} className={`${f ? "hit" : ""} ${un.has(k) ? "unused" : ""} ${on.has(k) ? "on" : ""}`} title={grid.cells[k] ?? ""}
            onClick={f ? () => onPick(f) : undefined}>{grid.cells[k] ?? ""}</td>;
        })}</tr>))}
      </tbody>
    </table>
  );
}

// ------------------------------------------------------------------ case book
export function CaseBookPage(c: Nav) {
  const book: Json = c.project.case_book ?? EMPTY_BOOK;
  const [err, setErr] = useState("");
  const setBook = (b: Json) => { setErr(""); sub(c, "case_book", b); };
  const [bi, setBi] = useState(Math.max(0, Math.min(book.active_bundle ?? 0, (book.bundles?.length ?? 1) - 1)));
  const [si, setSi] = useState(book.active_section ?? 0);
  const [notes, setNotes] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const cm = useComponents();
  const bundles: Json[] = book.bundles ?? [];
  const bIdx = Math.min(bi, bundles.length - 1);
  const b = bundles[bIdx];
  const live = b ? liveChecks(book, cm.mw, bIdx) : [];
  const tabs = [{ id: "cond", label: "Conditions", n: b?.cases?.length }, { id: "gas", label: "Gas per section", n: (book.pseudo?.length ?? 0) ? `${book.pseudo.length} pseudo` : "" },
    { id: "vendor", label: "Vendor data" }, { id: "construction", label: "Construction", n: Object.keys(b?.construction ?? {}).filter((k) => k !== "source" && !blankCon(b.construction[k])).length || "" },
    { id: "checks", label: "Checks", n: live.filter((k) => k.status !== "pass").length || "" }];
  const [tab, setTab] = usePageTab("cases", tabs);
  const addBundle = () => {
    setBook({ ...book, bundles: [...bundles, { name: `Bundle ${bundles.length + 1}`, section_names: ["Stage 1"],
      cases: [{ name: "Case 1", group: "", use: true, sections: [emptySection()] }] }] });
    setBi(bundles.length);
  };

  // which bundle / section the analysis is using now: the project's cases carry the book's case names
  const ab = book.active_bundle ?? 0, as = book.active_section ?? 0;
  const activeB = bundles[ab];
  const names = new Set((activeB?.cases ?? []).map((x: Json) => `${x.name} ${x.group}`.trim().slice(0, 60)));
  const inUse = !!activeB && c.project.cases.length > 0 && c.project.cases.every((x: Json) => names.has(x.name));
  const secN = b?.section_names.length ?? 1;
  const siA = Math.min(si, secN - 1);
  const apply = async () => {
    if (!b || busy) return;
    setBusy(true); setErr(""); setNotes(null);
    try {
      const r = await api.casebookApply({ ...c.project, case_book: book }, bIdx, siA);
      const q = r.project;
      c.setProject({ ...c.project, gas: q.gas, cases: q.cases, case_book: q.case_book, shaft: q.shaft, casing_material: q.casing_material,
        design_basis: q.design_basis, seals: q.seals, bearings: q.bearings, impeller_vendor: q.impeller_vendor });
      setNotes(r.notes ?? []);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const header = <PageHeader crumb={["Requirements"]} title="Case book" help="cases" tabs={b ? tabs : undefined} tab={tab} onTab={setTab}
    tools={busy ? <KBusy text="Applying…" /> : b ? <OpenInSchema project={c.project} pick /> : undefined} runLabel={b ? "Use for the analysis" : null} onRun={apply} />;

  if (!b) {
    return <KitPage id="cases">{header}<CheckBar items={[]} empty="The checks of the case book show once it has cases." /><div className="kscroll">
      <EmptyState title="Import a datasheet or add a bundle" text="The case book holds every bundle (rotor), operating case and section with its own gas. It is empty: read the client datasheet, or start a bundle and type the cases in."
        actions={<><button className="kbtn pri" onClick={() => c.open("import")}>IMPORT A DATASHEET</button><button className="kbtn" onClick={addBundle}>+ ADD BUNDLE</button></>} />
      <KNote>Until the case book is handed to the analysis, it uses the cases on the Gas page.</KNote></div></KitPage>;
  }

  const setBundle = (nb: Json) => setBook({ ...book, bundles: bundles.map((x, i) => (i === bIdx ? nb : x)) });
  const setCase = (ci: number, patch: Json) => setBundle({ ...b, cases: b.cases.map((x: Json, j: number) => (j === ci ? { ...x, ...patch } : x)) });
  const setSec = (ci: number, s: number, patch: (q: Json) => Json) => setBook(withSection(book, bIdx, ci, s, patch));
  const removeSection = (k: number, n: string) => {
    if (!confirm(`Remove section ${n} from every case of ${b.name}?`)) return;
    setBundle({ ...b, section_names: b.section_names.filter((_: string, j: number) => j !== k), machine: (b.machine ?? []).filter((_: Json, j: number) => j !== k),
      cases: b.cases.map((x: Json) => ({ ...x, sections: x.sections.filter((_: Json, j: number) => j !== k) })) });
  };
  const addSection = () => setBundle({ ...b, section_names: [...b.section_names, `Stage ${secN + 1}`],
    cases: b.cases.map((x: Json) => ({ ...x, sections: [...x.sections, ...Array.from({ length: Math.max(0, secN + 1 - x.sections.length) }, emptySection)] })) });
  const removeBundle = () => { if (confirm(`Remove ${b.name} and its cases?`)) { setBook({ ...book, bundles: bundles.filter((_, i) => i !== bIdx),
    active_bundle: Math.max(0, ab > bIdx ? ab - 1 : ab === bIdx ? 0 : ab) }); setBi(0); } };
  const nMiss = live.filter((k) => k.status === "fail").length, nAtt = live.filter((k) => k.status === "attention").length;

  const inputs = (
    <InputsPanel page="cases">
      <Fold id="analysis" title="In the analysis" help="c1-cb-analysis" meta={inUse ? <span className="k">✓ in use</span> : <span>not handed over</span>}>
        <Field label="Section for the analysis" value={String(siA)} options={b.section_names.map((n: string, k: number) => [String(k), `${b.name} · ${n}`])} onChange={(v) => setSi(Number(v))}
          hint="Its curves are used; the rotor uses every impeller of the bundle" />
        <p className="kc1-txt">{inUse ? <><b>In the analysis now:</b> {activeB.name} · {activeB.section_names[as] ?? `section ${as + 1}`}.</>
          : <>Not handed to the analysis yet: it uses the cases on the Gas page.</>}</p>
        <KActs><button className="kbtn pri" disabled={busy} onClick={apply}>{busy ? "APPLYING…" : "USE FOR THE ANALYSIS"}</button></KActs>
      </Fold>
      <Fold id="bundle" title={`Bundle · ${b.name}`} help="c1-cb-bundle" meta={foldMeta(0, nAtt, nMiss)}>
        {bundles.length > 1 && <Field label="Bundle" value={String(bIdx)} options={bundles.map((x, i) => [String(i), `${x.name}${i === ab && inUse ? " ●" : ""}`])} onChange={(v) => setBi(Number(v))} />}
        <Field label="Bundle name" value={b.name} kind="text" wide onChange={(v) => setBundle({ ...b, name: String(v) })} />
        <Field label="Site barometer" value={book.barometer_bara} unit="bar(a)" nd={5} range={[0.3, 1.2]} hint="Makes gauge pressures absolute" onChange={(v) => setBook({ ...book, barometer_bara: v })} />
        <KActs><button className="kbtn" onClick={addBundle}>+ ADD BUNDLE</button><button className="kbtn" onClick={removeBundle}>REMOVE {b.name.toUpperCase()}</button></KActs>
      </Fold>
      <Fold id="sections" title="Sections" help="c1-cb-sections" meta={<span>{secN}</span>}>
        {b.section_names.map((n: string, k: number) => <Field key={k} label={`Section ${k + 1}`} value={n} kind="text" wide
          onChange={(v) => setBundle({ ...b, section_names: b.section_names.map((x: string, j: number) => (j === k ? String(v) : x)) })}
          hint={secN > 1 ? <button className="klnk" aria-label={`Remove section ${n}`} onClick={() => removeSection(k, n)}>remove</button> : undefined} />)}
        <KActs><button className="kbtn" onClick={addSection}>+ ADD SECTION</button></KActs>
      </Fold>
    </InputsPanel>
  );

  const warns = dataWarnings(book, cm.mw).filter((w) => w.bundle === bIdx);
  const status = <>
    {err && <KNote kind="err">{err}</KNote>}
    {warns.length > 0 && <KNote kind="att" testid="cb-data-warnings"><b>Data warning{warns.length > 1 ? `s (${warns.length})` : ""}: the gas analysis does not match the stated molar mass</b>
      <ul>{warns.map((w) => <li key={`${w.ci}-${w.si}`}>{w.text}</li>)}</ul></KNote>}
    {notes && <KNote kind="ok" testid="cb-applied">
      <b>{b.name} · {b.section_names[siA]} is now in the analysis</b> ({c.project.cases.length} case{c.project.cases.length === 1 ? "" : "s"} on the Gas page):
      the rotor and the mechanical pages use every impeller of {b.name}, the curves are those of {b.section_names[siA]}. Press Run all to update the results.
      {notes.length > 0 && <ul>{notes.map((n) => <li key={n}>{n}</li>)}</ul>}
      <KActs><button className="kbtn" onClick={() => c.open("gas")}>OPEN GAS ›</button><button className="kbtn" onClick={() => setNotes(null)}>CLOSE</button></KActs>
    </KNote>}
  </>;

  const sel = (val: string, opts: string[], label: string, on: (v: string) => void) =>
    <select value={val} aria-label={label} onChange={(e) => on(e.target.value)}>{opts.map((u) => <option key={u} value={u}>{u3(u)}</option>)}</select>;
  const conditions = () => <>
    <KBox testid="cb-conditions" title="Operating conditions" sub={b.name}
      tools={<button className="kbtn" onClick={() => setBundle({ ...b, cases: [...b.cases,
        { name: `Case ${b.cases.length + 1}`, group: "", use: true, sections: b.section_names.map(() => emptySection()) }] })}>+ ADD CASE</button>}
      foot={<span>Gauge pressures (barg, kPa(g), psig) are made absolute with the site barometer. A dry standard flow is made wet with the water in the section's gas. When a mass
        flow is given it is used instead of the standard flow. Unticked cases are left out of the analysis.</span>}>
      <table className="krt">
        <thead><tr><th className="l">Use</th><th className="l">Case</th><th className="l">Group</th><th className="l">Section</th><th className="l">Suction pressure</th><th className="l">Suction temperature</th>
          <th className="l">Discharge pressure</th><th className="l">Flow</th><th className="l">Mass flow</th><th /></tr>
          <tr className="un"><th className="l" /><th className="l" /><th className="l" /><th className="l" /><th className="l">p₁</th><th className="l">T₁</th><th className="l">p₂</th>
            <th className="l">standard or volume</th><th className="l">kg/h, used when given</th><th /></tr></thead>
        <tbody>{b.cases.map((cs: Json, ci: number) => b.section_names.map((sn: string, k: number) => {
          const s = cs.sections[k] ?? emptySection();
          const m = missingIn(b, ci, k);
          const inh = inheritFrom(b, ci, k, cm.mw, book.pseudo ?? []);
          const mwc = mwOf(s.components ?? {}, cm.mw, book.pseudo ?? []);
          const lab = `${caseName(cs)} ${sn}`;
          return (
            <tr key={`${ci}-${k}`} className={`${k === 0 ? "first" : ""} ${cs.use ? "" : "off"} ${m.length && cs.use ? "fail" : ""}`}>
              {k === 0 && <>
                <td className="l" rowSpan={secN}><input type="checkbox" checked={cs.use} aria-label={`Use ${cs.name}`} onChange={(e) => setCase(ci, { use: e.target.checked })} style={{ width: "auto" }} /></td>
                <td className="l" rowSpan={secN}><input className="txt" value={cs.name} style={{ width: 150 }} aria-label="Case name" onChange={(e) => setCase(ci, { name: e.target.value })} /></td>
                <td className="l" rowSpan={secN}><input className="txt" value={cs.group} style={{ width: 80 }} placeholder="e.g. MW+3" aria-label={`${cs.name} group`}
                  onChange={(e) => setCase(ci, { group: e.target.value })} /></td></>}
              <td className={`l ${k === siA ? "secon" : ""}`}>{sn}{m.length > 0 && cs.use && <span className="kmini" style={{ color: "var(--err-fg)" }}>missing {m.join(", ")}</span>}
                {mwc != null && <span className="kmini" title="Molecular weight of this case's own gas at the section inlet">MW {fmt(mwc, 2)}</span>}
                {inh && cs.use && <span className="kmini" data-testid="cb-inherit" style={{ color: "var(--warn-fg)" }} title={`No composition on the datasheet: ${inh.why}`}>gas of {inh.from}</span>}</td>
              <td className="l"><span className="pair"><Num value={s.suction_pressure} label={`${lab} suction pressure`} width={64} className={s.suction_pressure == null ? "missing" : ""}
                onChange={(v) => setSec(ci, k, (q) => ({ ...q, suction_pressure: v }))} />
                {sel(s.suction_pressure_unit, P_UNITS, `${lab} suction pressure unit`, (u) => setSec(ci, k, (q) => ({ ...q, suction_pressure_unit: u })))}</span></td>
              <td className="l"><span className="pair"><Num value={s.suction_temperature} label={`${lab} suction temperature`} width={56} className={s.suction_temperature == null ? "missing" : ""}
                onChange={(v) => setSec(ci, k, (q) => ({ ...q, suction_temperature: v }))} />
                {sel(s.temperature_unit, T_UNITS, `${lab} temperature unit`, (u) => setSec(ci, k, (q) => ({ ...q, temperature_unit: u })))}</span></td>
              <td className="l"><span className="pair"><Num value={s.discharge_pressure} label={`${lab} discharge pressure`} width={64} className={s.discharge_pressure == null ? "missing" : ""}
                onChange={(v) => setSec(ci, k, (q) => ({ ...q, discharge_pressure: v }))} />
                {sel(s.discharge_pressure_unit, P_UNITS, `${lab} discharge pressure unit`, (u) => setSec(ci, k, (q) => ({ ...q, discharge_pressure_unit: u })))}</span></td>
              <td className="l"><span className="pair"><Num value={s.flow_value} label={`${lab} flow`} width={64} className={s.flow_value == null && s.mass_flow_kg_h == null ? "missing" : ""}
                onChange={(v) => setSec(ci, k, (q) => ({ ...q, flow_value: v }))} />
                {sel(s.flow_unit, F_UNITS, `${lab} flow unit`, (u) => setSec(ci, k, (q) => ({ ...q, flow_unit: u })))}
                {sel(s.flow_basis, ["wet", "dry"], `${lab} flow basis`, (u) => setSec(ci, k, (q) => ({ ...q, flow_basis: u })))}</span></td>
              <td className="l"><Num value={s.mass_flow_kg_h} label={`${lab} mass flow kg/h`} width={80} onChange={(v) => setSec(ci, k, (q) => ({ ...q, mass_flow_kg_h: v }))} /></td>
              {k === 0 && <td className="l" rowSpan={secN}><span className="pair">
                <button className="kbtn" title={`Duplicate ${cs.name}`} aria-label={`Duplicate ${cs.name}`} onClick={() => setBundle({ ...b, cases: [...b.cases.slice(0, ci + 1),
                  { ...structuredClone(cs), name: `${cs.name} (copy)` }, ...b.cases.slice(ci + 1)] })}>COPY</button>
                <button className="kbtn" title={`Remove ${cs.name}`} aria-label={`Remove ${cs.name}`} disabled={b.cases.length < 2}
                  onClick={() => setBundle({ ...b, cases: b.cases.filter((_: Json, j: number) => j !== ci) })}>×</button></span></td>}
            </tr>
          );
        }))}</tbody></table>
    </KBox>
    <div className="content-06 kc1-mach"><MachineEditor b={b} setBundle={setBundle} fixed={machineState(c.project, bIdx)}
      used={c.results?.bundle?.index === bIdx && c.results?.bundle?.name === b.name ? c.results.sizing : undefined} /></div>
  </>;

  const right = tab === "gas" ? <GasBook book={book} setBook={setBook} bi={bIdx} cm={cm} /> : tab === "vendor" ? <VendorTable b={b} />
    : tab === "construction" ? <ConstructionBook project={{ ...c.project, case_book: book }} b={b} bi={bIdx} setBundle={setBundle} />
    : tab === "checks" ? (live.length ? <ResultTable testid="cb-checks" title={`Checks · ${b.name}`} rows={live} mark={(i) => markOf(i.status)} csvName="case_book_checks"
      cols={[{ key: "t", label: "Check", get: (i) => i.text, text: true, cls: () => "wrapc" }, { key: "s", label: "Result", get: (i) => i.status, text: true }]} />
      : <KNote kind="ok">No checks for this bundle.</KNote>) : conditions();
  return (
    <KitPage id="cases">
      {header}
      <CheckBar items={liveItems(live, "Case book")} onShow={() => { setTab("checks"); return true; }} empty="No checks for this bundle." />
      <SplitLayout page="cases" left={inputs} right={<>{status}{right}</>} />
    </KitPage>
  );
}

const blankCon = (v: Json) => v == null || v === "" || (Array.isArray(v) && !v.length) || (typeof v === "object" && !Array.isArray(v) && !Object.keys(v).length);
const CON_ORDER = ["impellers_total", "vanes", "impeller_diameters_mm", "impeller_material", "shaft_material", "shaft_diameters_impellers_mm", "shaft_diameter_coupling_mm",
  "balance_piston_diameter_mm", "balance_piston_material", "diaphragm_material", "casing_split", "casing_material", "materials", "end_seal_type",
  "bearing_journal_type", "bearing_thrust_type", "mcs_rpm", "trip_rpm", "critical_speeds_rpm", "mawp_barg", "hydrotest_barg", "relief_set_barg",
  "max_design_temperature_c", "mdmt_c", "settle_out_pressure_bara", "max_casing_capacity_am3_h", "sour_service", "h2s_mol_pct", "chlorides_ppm", "weights_kg"];
/** Construction items the datasheet states beyond the Construction fields (the bundle's construction detail). */
const DETAIL: [string, string, string][] = [["journal_diameter_mm", "Journal diameter", "mm"], ["journal_length_mm", "Journal bearing length", "mm"],
  ["bearing_span_mm", "Bearing span", "mm"], ["balance_piston_clearance_diametral_mm", "Balance-piston clearance (diametral)", "mm"],
  ["balance_piston_leakage_kg_h", "Balance-piston leakage (normal / 2x clearance)", "kg/h"], ["coupling_hub_mass_kg", "Coupling hub mass", "kg"],
  ["torsional_critical_speeds_rpm", "Torsional critical speeds", "rpm"], ["relief_set_barg_per_section", "Relief valve set pressure per section", "barg"]];
const CON_INT = new Set(["vanes", "impellers_total"]);
const CON_LIST = new Set(["vanes", "impeller_diameters_mm", "shaft_diameters_impellers_mm", "critical_speeds_rpm"]);

/** Every construction item of a bundle: editable, the datasheet page it was read from, and what the analysis does with it
 *  (vendor mode: the input it replaces when the case book is used for the analysis). */
function ConstructionBook({ project, b, bi, setBundle }: { project: Json; b: Json; bi: number; setBundle: (nb: Json) => void }) {
  const con: Json = b.construction ?? {};
  const src: Json = con.source ?? {};
  const setCon = (patch: Json) => setBundle({ ...b, construction: { ...con, ...patch } });
  const [use, setUse] = useState<Record<string, Json>>({});
  const key = JSON.stringify([con, b.construction_detail, b.mode, b.speed_rated_rpm, b.cases?.length]);
  useEffect(() => {
    let live = true;
    const t = setTimeout(() => { api.casebookConstruction(project, bi).then((r) => { if (live) setUse(Object.fromEntries((r.rows as Json[]).map((x) => [x.field, x]))); }).catch(() => live && setUse({})); }, 300);
    return () => { live = false; clearTimeout(t); };
  }, [key, bi]); // eslint-disable-line react-hooks/exhaustive-deps
  const edit = (f: string) => {
    const v = con[f];
    const label = CON[f]?.[0] ?? f;
    if (f === "sour_service") return <select className="inp" aria-label={label} value={v == null ? "" : v ? "yes" : "no"}
      onChange={(e) => setCon({ sour_service: e.target.value === "" ? null : e.target.value === "yes" })}><option value="">Not stated</option><option value="yes">Yes</option><option value="no">No</option></select>;
    if (f === "casing_split") return <select className="inp" aria-label={label} value={v ?? ""} onChange={(e) => setCon({ casing_split: e.target.value })}>
      <option value="">Not given</option><option value="horizontal">Horizontal (axial split)</option><option value="radial">Radial (barrel)</option></select>;
    if (CON_LIST.has(f)) return <ListInput value={v ?? []} label={label} integer={CON_INT.has(f)} onChange={(x) => setCon({ [f]: x })} />;
    if (f === "materials" || f === "weights_kg") {
      const d: Record<string, Json> = v ?? {};
      return <div className="kc1-dict">{Object.entries(d).map(([k, x]) => <div key={k}><span className="muted small">{k}</span> {f === "materials"
        ? <TextIn value={String(x ?? "")} label={`${label}: ${k}`} onChange={(y) => setCon({ [f]: { ...d, [k]: y } })} />
        : <Num value={x as number} label={`${label}: ${k} kg`} width={90} onChange={(y) => { const n = { ...d }; if (y == null) delete n[k]; else n[k] = y; setCon({ [f]: n }); }} />}</div>)}
        {!Object.keys(d).length && "–"}</div>;
    }
    if (typeof v === "string" || ["casing_material", "impeller_material", "shaft_material", "diaphragm_material", "balance_piston_material", "end_seal_type",
      "bearing_journal_type", "bearing_thrust_type"].includes(f)) return <TextIn value={v ?? ""} label={label} onChange={(x) => setCon({ [f]: x })} />;
    return <Num value={v ?? null} label={`${label} ${CON[f]?.[1] ?? ""}`.trim()} width={90} onChange={(x) => setCon({ [f]: CON_INT.has(f) && x != null ? Math.round(x) : x })} />;
  };
  const stated = CON_ORDER.filter((f) => !blankCon(con[f]));
  const rest = CON_ORDER.filter((f) => blankCon(con[f]));
  const useCell = (f: string) => {
    const u = use[f];
    if (!u) return <span className="muted">Shown / checked only</span>;
    const what = u.target ? `→ ${u.target}` : "";
    return <span className={u.used ? "" : "muted"}>{u.used ? `Used ${what}` : "Not used"}{u.value != null && u.used ? ` = ${conText(f, u.value)}` : ""}{u.note ? ` – ${u.note}` : ""}</span>;
  };
  const row = (f: string) => <tr key={f}><th scope="row" className="q">{CON[f]?.[0] ?? f}{CON[f]?.[1] && <span className="u">{CON[f][1]}</span>}</th>
    <td className="l">{edit(f)}</td><td>{src[f]?.page != null ? `p. ${src[f].page + 1}` : "–"}</td><td className="l wrapc">{useCell(f)}</td></tr>;
  const nozzles: Json[] = con.nozzles ?? [];
  const det: Json = b.construction_detail ?? {};
  const setDet = (patch: Json) => setBundle({ ...b, construction_detail: { ...det, ...patch } });
  return (
    <KBox testid="cb-construction" title={`Construction · ${b.name}`} sub={`${stated.length} items stated · ${b.mode === "vendor" ? "vendor mode: stated values replace the estimates" : "design mode: shown and checked only"}`}
      foot={<span>Read from the datasheet's construction pages; every value can be edited here. In vendor mode, "Use for the analysis" writes the used values into the
        project inputs (Rotor, Casing, Seals, Bearings, Impeller) and lists each replacement in the notes and in the calculation steps; the inputs stay editable there.</span>}>
      <table className="krt">
        <thead><tr><th className="q">Item</th><th className="l">Value</th><th>Page</th><th className="l">Analysis</th></tr></thead>
        <tbody>{stated.map(row)}
          {DETAIL.filter(([k]) => !blankCon(det[k])).map(([k, l, u]) => <tr key={k}><th scope="row" className="q">{l}{u && <span className="u">{u}</span>}</th>
            <td className="l">{Array.isArray(det[k]) ? <ListInput value={det[k]} label={l} onChange={(x) => setDet({ [k]: x })} />
              : <Num value={det[k]} label={`${l} ${u}`.trim()} width={90} onChange={(x) => setDet({ [k]: x })} />}</td>
            <td>{det.source?.[k]?.page != null ? `p. ${det.source[k].page + 1}` : "–"}</td><td className="l wrapc">{useCell(`detail.${k}`)}</td></tr>)}
          {nozzles.length > 0 && <tr><th scope="row" className="q">Nozzles</th><td className="l wrapc" colSpan={2}>{nozzles.map((z, i) => <div key={i}>{conText("nozzles", z)}</div>)}</td>
            <td className="l"><span className="muted">Shown only (edit in the Machine card)</span></td></tr>}
        </tbody>
      </table>
      {rest.length > 0 && <Fold id="con-rest" open={false} title={`Not stated (${rest.length})`}><table className="krt"><tbody>{rest.map(row)}</tbody></table></Fold>}
    </KBox>
  );
}

function VendorTable({ b }: { b: Json }) {
  const cols = colsOf(b);
  const keys = vsort([...new Set(cols.flatMap((x) => Object.keys(secOf(b, x).vendor ?? {})))]);
  return (
    <KBox testid="cb-vendor" title="Vendor data" sub={keys.length ? `${keys.length} quantities, read-only` : "none in this bundle"}
      foot={<span>Values the vendor stated on the datasheet, kept for comparison with the analysis (All cases, Performance datasheet). They are not used as inputs.</span>}>
      {keys.length ? <table className="krt">
        <thead>
          <tr><th rowSpan={2} className="q">Quantity</th>{b.cases.map((cs: Json, ci: number) => <th key={ci} colSpan={b.section_names.length} className="case cg">{caseName(cs)}</th>)}</tr>
          <tr className="un">{cols.map((x) => <th key={`${x.ci}-${x.si}`} className={x.si === 0 ? "case" : ""}>{b.section_names[x.si]}</th>)}</tr>
        </thead>
        <tbody>{keys.map((k) => { const [l, u] = vendorLabel(k); return (
          <tr key={k}><th scope="row" className="q">{l}{u && <span className="u">{u}</span>}</th>
            {cols.map((x) => { const v = secOf(b, x).vendor?.[k]; return <td key={`${x.ci}-${x.si}`} className={x.si === 0 ? "case" : ""}>
              {v == null ? "–" : fmt(v, Math.abs(v) < 10 ? 3 : Math.abs(v) < 1000 ? 1 : 0)}</td>; })}</tr>); })}</tbody>
      </table> : <div className="kc1-pad">The datasheet gave no vendor values for this bundle.</div>}
    </KBox>
  );
}

function GasBook({ book, setBook, bi, cm }: { book: Json; setBook: (b: Json) => void; bi: number; cm: ReturnType<typeof useComponents> }) {
  const b = book.bundles[bi];
  const cols = colsOf(b);
  const [extra, setExtra] = useState<string[]>([]);
  const [add, setAdd] = useState("");
  const [src, setSrc] = useState(0);
  const [dst, setDst] = useState(cols.length > 1 ? 1 : 0);
  const [msg, setMsg] = useState("");
  const pseudo: Json[] = book.pseudo ?? [];
  const keys = cm.sort([...new Set([...cols.flatMap((x) => Object.keys(secOf(b, x).components ?? {})), ...extra])]);
  const avail = [...cm.comps.map((x) => x.key), ...pseudo.map((p) => `PS:${p.name}`)].filter((k) => !keys.includes(k));
  const colLabel = (x: Col) => `${caseName(b.cases[x.ci])} · ${b.section_names[x.si]}`;
  const setComp = (x: Col, k: string, v: number | null) => setBook(withSection(book, bi, x.ci, x.si, (q) => {
    const g = { ...q.components }; if (v == null) delete g[k]; else g[k] = v; return { ...q, components: g }; }));
  const normalise = (x: Col) => setBook(withSection(book, bi, x.ci, x.si, (q) => { const t = total(q.components);
    return t > 0 ? { ...q, components: Object.fromEntries(Object.entries(q.components).map(([k, v]) => [k, Math.round((Number(v) * 1e6) / t) / 1e4])) } : q; }));
  const copy = () => {
    const from = cols[src], to = cols[dst];
    if (!from || !to || src === dst) return;
    setBook(withSection(book, bi, to.ci, to.si, (q) => ({ ...q, components: { ...secOf(b, from).components } })));
    setMsg(`Copied the gas of ${colLabel(from)} to ${colLabel(to)}.`);
  };
  const setPseudo = (i: number, patch: Json) => {
    const old = pseudo[i], np = pseudo.map((p, j) => (j === i ? { ...p, ...patch } : p));
    let nb = { ...book, pseudo: np };
    if (patch.name !== undefined && patch.name !== old.name) {   // keep the composition keys in step with the name
      const ok = `PS:${old.name}`, nk = `PS:${patch.name}`;
      nb = { ...nb, bundles: nb.bundles.map((bb: Json) => ({ ...bb, cases: bb.cases.map((cc: Json) => ({ ...cc, sections: cc.sections.map((s: Json) =>
        ok in (s.components ?? {}) ? { ...s, components: Object.fromEntries(Object.entries(s.components).map(([k, v]) => [k === ok ? nk : k, v])) } : s) })) })) };
    }
    setBook(nb);
  };
  return <>
    <KBox testid="cb-gas" title="Gas composition per case and section" sub="mol %"
      tools={<span className="pair kc1-copy"><small>Copy gas from</small>
        <select value={src} aria-label="Copy gas from" onChange={(e) => setSrc(Number(e.target.value))}>{cols.map((x, i) => <option key={i} value={i}>{colLabel(x)}</option>)}</select>
        <small>to</small>
        <select value={dst} aria-label="Copy gas to" onChange={(e) => setDst(Number(e.target.value))}>{cols.map((x, i) => <option key={i} value={i}>{colLabel(x)}</option>)}</select>
        <button className="kbtn" disabled={src === dst} onClick={copy}>COPY</button></span>}
      foot={<><span>Each section has its own gas (water knocked out between stages changes it). A blank cell is 0. The analysis normalises to 100 %.</span>{msg && <span><b>{msg}</b></span>}</>}>
      <table className="krt">
        <thead>
          <tr><th rowSpan={2} className="q">Component</th>{b.cases.map((cs: Json, ci: number) => <th key={ci} colSpan={b.section_names.length} className="case cg">{caseName(cs)}</th>)}</tr>
          <tr className="un">{cols.map((x) => <th key={`${x.ci}-${x.si}`} className={x.si === 0 ? "case" : ""}>{b.section_names[x.si]}</th>)}</tr>
        </thead>
        <tbody>
          {keys.map((k) => <tr key={k}><th scope="row" className="q">{cm.label(k)}</th>{cols.map((x) => <td key={`${x.ci}-${x.si}`} className={x.si === 0 ? "case" : ""}>
            <Num value={secOf(b, x).components?.[k] ?? null} width={70} label={`${colLabel(x)} ${k} mol %`} onChange={(v) => setComp(x, k, v)} /></td>)}</tr>)}
          <tr className="tot"><th scope="row" className="q">Total<span className="u">mol %</span></th>{cols.map((x) => { const t = total(secOf(b, x).components); return (
            <td key={`${x.ci}-${x.si}`} className={`${x.si === 0 ? "case" : ""} ${t > 0 && Math.abs(t - 100) > 0.6 ? "warn" : ""}`}>{t > 0 ? fmt(t, 2) : "–"}
              {t > 0 && Math.abs(t - 100) > 1e-6 && <span className="kmini"><button className="klnk" onClick={() => normalise(x)} title={`Normalise ${colLabel(x)} to 100 %`}>normalise</button></span>}</td>); })}</tr>
          <tr><th scope="row" className="q">Molar mass<span className="u">kg/kmol, from the composition</span></th>{cols.map((x) => { const s = secOf(b, x);
            const m = mwOf(s.components ?? {}, cm.mw, pseudo); return <td key={`${x.ci}-${x.si}`} className={x.si === 0 ? "case" : ""}>{m ? fmt(m, 2) : "–"}
              {s.mw ? <span className="kmini">datasheet {fmt(s.mw, 2)}</span> : null}</td>; })}</tr>
        </tbody></table>
      <div className="kc1-pad kc1-acts">
        <select value={add} aria-label="Component to add" onChange={(e) => setAdd(e.target.value)}>
          <option value="">Add component…</option>{avail.map((k) => <option key={k} value={k}>{cm.label(k)}</option>)}</select>
        <button className="kbtn" disabled={!add} onClick={() => { setExtra([...extra, add]); setAdd(""); }}>+ ADD</button>
      </div>
    </KBox>
    <KBox testid="cb-pseudo" title="Pseudo-components" sub="shared by every bundle"
      tools={<button className="kbtn" onClick={() => {
        let n = pseudo.length + 1; while (pseudo.some((p) => p.name === `C${n + 6}+`)) n++;
        setBook({ ...book, pseudo: [...pseudo, { name: `C${n + 6}+`, mw: 100, liquid_density_kg_m3: 720, tb_c: null }] }); }}>+ ADD PSEUDO-COMPONENT</button>}
      foot={<span>Pseudo-components appear in the composition under their name. Critical constants are estimated from molar mass and density (Riazi-Daubert, Kesler-Lee);
        the analysis then uses the Peng-Robinson model.</span>}>
      {pseudo.length ? <table className="krt">
        <thead><tr><th className="l">Name</th><th>Molar mass</th><th>Liquid density</th><th>Normal boiling point</th><th /></tr>
          <tr className="un"><th className="l" /><th>kg/kmol</th><th>kg/m³ at standard conditions</th><th>°C, blank = estimated</th><th /></tr></thead>
        <tbody>{pseudo.map((p, i) => <tr key={i}>
          <td className="l"><input className="txt" value={p.name} style={{ width: 110 }} aria-label={`Pseudo-component ${i + 1} name`} onChange={(e) => setPseudo(i, { name: e.target.value })} /></td>
          <td><Num value={p.mw} nullable={false} width={80} label={`${p.name} molecular weight`} onChange={(v) => v && v > 0 && setPseudo(i, { mw: v })} /></td>
          <td><Num value={p.liquid_density_kg_m3} width={80} label={`${p.name} liquid density`} onChange={(v) => setPseudo(i, { liquid_density_kg_m3: v })} /></td>
          <td><Num value={p.tb_c} width={96} placeholder="estimated" label={`${p.name} boiling point`} onChange={(v) => setPseudo(i, { tb_c: v })} /></td>
          <td className="l"><button className="kbtn" title={`Remove ${p.name}`} onClick={() => setBook({ ...book, pseudo: pseudo.filter((_, j) => j !== i) })}>REMOVE</button></td>
        </tr>)}</tbody></table> : <div className="kc1-pad">No pseudo-components. Add one for a petroleum fraction such as C7+ given by its molar mass and density.</div>}
    </KBox>
  </>;
}


