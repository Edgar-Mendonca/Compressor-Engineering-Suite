// 0.7.3: Reports & projects (view Report, under Output), built with the page kit: the documents and exports, project revisions with the
// calculation history, and the projects saved on the server. Replaces the 0.6 ReportsPage of systems.tsx (Pages.tsx exports this one).
// The print preview in the calc-sheet style is a separate piece of 0.7.3: its button goes into the header through PRINT_PREVIEW.
import { useEffect, useState, type ReactNode } from "react";
import { api, download, type Json } from "../api";
import { store } from "../store";
import { saveProject } from "../files";
import { checksFor, counts, type Ctx } from "./common";
import { CheckBar, EmptyState, Field, Fold, InputsPanel, KitPage, KpiStrip, PageHeader, Panel, ResultTable, SplitLayout, usePageTab } from "../kit/kit";
import { ErrLine } from "./kc3";

/** Exports grouped by kind; each row downloads one file. */
export const REPORT_EXPORTS: [string, [string, string, string, string][]][] = [
  ["Reports", [["report.pdf", "Calculation report", "PDF", "Datasheet, figures, every module's results, the checklist and the calculation trace"],
    ["report.html", "Calculation report, printable", "HTML", "The same report as one page for the browser; print it or save it as PDF"]]],
  ["Data", [["results.xlsx", "Results workbook", "Excel", "Every result table, one sheet per module"], ["results.json", "Full results", "JSON", "The complete results of the run, for scripts and other tools"]]],
  ["CAD & FE models", [["rotor.stl", "Rotor CAD", "STL", "Triangle mesh of the rotor"], ["rotor.step", "Rotor CAD (needs CadQuery)", "STEP", "Solid model of the rotor for CAD"],
    ["calculix-beam.inp", "CalculiX beam deck: frequency check", "INP", "Beam model of the rotor for a free-free frequency check"],
    ["calculix-axisymmetric.inp", "CalculiX axisymmetric deck: centrifugal stress", "INP", "Axisymmetric impeller model at MCS"],
    ["scene.json", "3D scene", "JSON", "The rotor scene of the 3D view"]]],
];

/** The print preview's header button (set by the print preview module; nothing is shown until it is). */
export const PRINT_PREVIEW: { button?: (c: Ctx) => ReactNode } = {
  button: () => <button className="kbtn" data-testid="print-preview" title="File › Print (Ctrl+P)" onClick={() => store.set({ backstage: "print" })}>Print preview…</button>,
};

export function ReportsPage(c: Ctx) {
  const r = c.results;
  const [list, setList] = useState<Json[]>([]);
  const [revs, setRevs] = useState<Json[]>([]);
  const [hist, setHist] = useState<Json[]>([]);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const nDocs = REPORT_EXPORTS.reduce((a, [, x]) => a + x.length, 0);
  const tabs = [{ id: "exports", label: "Documents & exports", n: nDocs }, { id: "revisions", label: "Revisions & history", n: revs.length || "" },
    { id: "projects", label: "Saved projects", n: list.length || "" }];
  const [tab, setTab] = usePageTab("reports", tabs);
  const refresh = async () => {
    setList(await api.projects());
    if (c.savedId) { setRevs(await api.revisions(c.savedId)); setHist(await api.history(c.savedId)); }
  };
  useEffect(() => { refresh().catch(() => undefined); }, [c.savedId]); // eslint-disable-line react-hooks/exhaustive-deps
  const dl = async (kind: string) => {
    setBusy(kind); setErr("");
    try { await download(kind, c.project); } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  const save = async () => {
    setErr("");
    try {
      const rec = c.savedId ? await api.updateProject(c.savedId, c.project, note) : await api.createProject(c.project, note || "Created");
      c.setSavedId(rec.id);
      c.setProject(rec.project);
      setNote("");
      await refresh();
    } catch (e) { setErr((e as Error).message); }
  };
  const all = checksFor(r, ["*"]);
  const n = counts(all);
  const header = <PageHeader crumb={["Output"]} title="Reports & projects" help="reports" tabs={tabs} tab={tab} onTab={setTab} runLabel={null}
    tools={<span className="kc3tools" data-slot="print-preview">{PRINT_PREVIEW.button?.(c)}
      <button className="kbtn" disabled={!!busy} onClick={() => dl("report.pdf")} title="Download the calculation report (PDF)">{busy === "report.pdf" ? "PREPARING…" : "REPORT PDF"}</button></span>} />;

  const exportsTab = () => <div className="kscroll">
    <ErrLine text={err} />
    {r ? <KpiStrip items={[{ label: "Checks in the report", value: String(n.total), sub: "verification checklist, every module" },
      { label: "Pass", value: String(n.pass), state: "ok" }, { label: "Attention", value: String(n.attention), state: n.attention ? "att" : undefined },
      { label: "Fail", value: String(n.fail), state: n.fail ? "fail" : "ok" }, { label: "Inputs", value: c.stale ? "changed since the run" : "match the run", state: c.stale ? "att" : "ok",
        sub: c.stale ? "the documents use the current inputs" : undefined }]} />
      : <EmptyState title="Run the project to fill the report" text="The documents are made from the current inputs and results. Run all first so that the report carries every module's results and the checklist." />}
    {REPORT_EXPORTS.map(([group, items]) => (
      <ResultTable key={group} title={group} sub={group === "Reports" ? "Made from the current inputs and results" : undefined} rows={items} testid={`rep-${group.split(" ")[0].toLowerCase()}`}
        csvName={`exports_${group}`} cols={[
          { key: "d", label: "Document", text: true, get: (q) => <button className="kc3dl" disabled={!!busy} onClick={() => dl(q[0])} title={`Download ${q[0]}`}>↓ {q[1]}</button>, csv: (q) => q[1] },
          { key: "f", label: "Format", text: true, get: (q) => q[2] }, { key: "w", label: "What it holds", text: true, get: (q) => q[3], cls: () => "mut wrap" },
          { key: "k", label: "File", text: true, get: (q) => (busy === q[0] ? <span className="kc3busy"><i className="kspin" />Preparing…</span> : q[0]), csv: (q) => q[0], cls: () => "mut" }]} />))}
    <p className="kc3note">File › Export lists every export of the project in one place (drawings and 3D models too).</p>
  </div>;

  const revisionsTab = () => <SplitLayout page="reports" left={
    <InputsPanel page="reports" title="Revision">
      <Fold id="save" title={c.savedId ? `Project #${c.savedId} on the server` : "Not saved on the server"} help="c3-revisions">
        <Field label="Revision note" value={note} kind="text" wide onChange={(v) => setNote(String(v ?? ""))} hint="What changed in this revision" />
        <div className="kc3acts"><button className="kbtn pri" onClick={save} data-testid="rep-save">{c.savedId ? "SAVE NEW REVISION" : "SAVE PROJECT"}</button></div>
        {c.savedId ? <div className="kc3acts"><button className="kbtn" onClick={async () => { const res = await api.runSaved(c.savedId!); c.setResults(res, c.project); await refresh(); }}>RUN SAVED REVISION</button>
          <span className="hint">and record it in the history</span></div>
          : <p>Save the project on the server to keep revisions and a calculation history.</p>}
      </Fold>
    </InputsPanel>} right={<>
    <ErrLine text={err} />
    {revs.length ? <ResultTable title="Revisions" rows={revs} cols={[{ key: "r", label: "Revision", get: (x) => String(x.revision), text: true }, { key: "s", label: "Saved", get: (x) => x.created, text: true },
      { key: "n", label: "Note", get: (x) => x.note, text: true, cls: () => "wrap" }, { key: "h", label: "Input hash", get: (x) => x.input_hash, text: true, cls: () => "mut" }]} />
      : <EmptyState title="No revisions yet" text="Save the project on the server (left) to start its revision list." actions={<span />} />}
    {hist.length > 0 && <ResultTable title="Calculation history" rows={hist} cols={[{ key: "i", label: "Run", get: (h) => String(h.id), text: true },
      { key: "r", label: "Revision", get: (h) => String(h.revision), text: true }, { key: "w", label: "When", get: (h) => h.created, text: true },
      { key: "v", label: "Version", get: (h) => h.software_version, text: true }, { key: "n", label: "Speed", sym: "N", get: (h) => h.summary.speed_rpm, unit: "rpm", nd: 0 },
      { key: "p", label: "Shaft power", get: (h) => h.summary.shaft_power_kw, unit: "kW", nd: 0 }, { key: "f", label: "Failed checks", get: (h) => String(h.summary.checklist.fail), text: false }]} />}
  </>} />;

  const projectsTab = () => <div className="kscroll">
    <ErrLine text={err} />
    {list.length ? <ResultTable title="Saved projects" sub="On this computer's project database" rows={list} cols={[
      { key: "i", label: "#", get: (p) => String(p.id), text: true }, { key: "n", label: "Name", get: (p) => p.name, text: true },
      { key: "r", label: "Revision", get: (p) => String(p.current_revision), text: true }, { key: "u", label: "Updated", get: (p) => p.updated, text: true },
      { key: "o", label: "", get: (p) => <button className="kbtn" onClick={async () => { const rec = await api.getProject(p.id); c.setSavedId(p.id); c.setProject(rec.project); }}>OPEN #{p.id}</button>, text: true, csv: () => "" }]} />
      : <EmptyState title="No saved projects" text="No projects are saved on the server yet. Use Save project on the Revisions & history tab, or export a project file." actions={<span />} />}
    <Panel title="Project files" sub="Start from the example, or move a project between computers">
      <div className="kc3acts" style={{ margin: 0 }}>
        <button className="kbtn" onClick={async () => { const d = await api.defaults(); c.setSavedId(null); c.setProject(d); }}>NEW FROM EXAMPLE</button>
        <button className="kbtn" onClick={() => saveProject(c.project, null)}>EXPORT PROJECT FILE</button>
        <label className="kbtn" style={{ cursor: "pointer" }}>IMPORT PROJECT FILE
          <input type="file" accept=".json,application/json" hidden onChange={async (e) => {
            const f = e.target.files?.[0];
            if (!f) return;
            try { const p = JSON.parse(await f.text()); c.setSavedId(null); c.setProject({ ...(await api.defaults()), ...p }); }
            catch (x) { setErr(`Not a CentriForge project file: ${(x as Error).message}`); }
            e.target.value = "";
          }} /></label>
      </div>
    </Panel>
  </div>;

  return (
    <KitPage id="reports">
      {header}
      <CheckBar items={all} empty="Run the analysis: the report carries the verification checklist of every module." />
      {tab === "revisions" ? revisionsTab() : tab === "projects" ? projectsTab() : exportsTab()}
    </KitPage>
  );
}
