// 0.7.3 (group c3: drawings, 3D model, report, shop tests, running test, PTC 10): small parts the six pages share on top of the
// page kit – an editable grid for test readings, a key–value table, a status mark with its word and a list panel.
import type { ReactNode } from "react";
import type { Json } from "../api";
import { ChartFrame, MarkGlyph, markOf, ResultTable, useSys, type Legend } from "../kit/kit";
import type { Series } from "../components/LiveChart";
import { useTagDefaults, useTags, type TagRow } from "../components/testTags";
import { show, unitIn } from "../kit/units";
import { Val } from "../components/Calc";
import "./kc3.css";

const WORD: Record<string, string> = { pass: "pass", fail: "fail", attention: "attention", review: "open" };
/** A status as the kit shows it: the glyph and a word (never colour alone). */
export const StatusMark = ({ s, word }: { s: string; word?: string }) => (
  <span className="kc3st"><MarkGlyph m={markOf(s)} />{word ?? WORD[s] ?? s}</span>);

export type GridCol = {
  key: string; label: ReactNode; sym?: ReactNode; unit?: string; text?: boolean; w?: number;
  /** Read-only cell (calculated, a result or a control). */
  ro?: (r: Json, i: number) => ReactNode;
};
/** Readings typed in a table (test logs, record sheets): headers with units, an input per cell, results read-only. The values are
 *  kept as typed (instrument units, not converted). */
export function EditGrid({ title, sub, cols, rows, onCell, tools, foot, testid, max, empty, mark, onBlur }: {
  title: ReactNode; sub?: ReactNode; cols: GridCol[]; rows: Json[]; onCell: (i: number, key: string, v: string) => void; tools?: ReactNode; foot?: ReactNode;
  testid?: string; max?: number; empty?: ReactNode; mark?: (r: Json, i: number) => string | undefined;
  /** Hand a cell over when it is left (not at each key stroke). */
  onBlur?: boolean }) {
  return (
    <section className="ktw" data-testid={testid}>
      <div className="tb"><h3>{title}</h3>{sub && <small>{sub}</small>}<span className="grow" />{tools}</div>
      <div className="ktsc" style={max ? { maxHeight: max } : undefined}>
        <table className="krt kc3grid">
          <thead>
            <tr>{mark && <th className="mk l" />}{cols.map((c) => <th key={c.key} className={c.text ? "l" : ""} title={typeof c.label === "string" ? c.label : undefined}>{c.label}{c.sym && <span className="sym">{c.sym}</span>}</th>)}</tr>
            <tr className="un">{mark && <th className="mk l" />}{cols.map((c) => <th key={c.key} className={c.text ? "l" : ""}>{c.unit ?? "–"}</th>)}</tr>
          </thead>
          <tbody>{rows.map((r, i) => {
            const m = mark?.(r, i);
            return <tr key={i} className={m ? { pass: "ok", attention: "att", fail: "fail" }[m] ?? "" : ""}>
              {mark && <td className="mk"><MarkGlyph m={markOf(m)} /></td>}
              {cols.map((c) => <td key={c.key} className={c.text ? "l" : ""}>{c.ro ? c.ro(r, i)
                : onBlur ? <input key={`${i}:${String(r[c.key] ?? "")}`} className={c.text ? "txt" : ""} style={c.w ? { width: c.w } : undefined} defaultValue={r[c.key] ?? ""}
                  aria-label={`${typeof c.label === "string" ? c.label : c.key}, row ${i + 1}`} inputMode={c.text ? "text" : "decimal"}
                  onBlur={(e) => { if (e.target.value !== String(r[c.key] ?? "")) onCell(i, c.key, e.target.value); }} onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
                : <input className={c.text ? "txt" : ""} style={c.w ? { width: c.w } : undefined} value={r[c.key] ?? ""} aria-label={`${typeof c.label === "string" ? c.label : c.key}, row ${i + 1}`}
                  inputMode={c.text ? "text" : "decimal"} onChange={(e) => onCell(i, c.key, e.target.value)} />}</td>)}
            </tr>;
          })}</tbody>
        </table>
        {!rows.length && empty && <p className="kc3empty">{empty}</p>}
      </div>
      {foot && <div className="tf">{foot}</div>}
    </section>
  );
}

export type KvRow = [ReactNode, unknown, string?, number?, string?];
/** Label, value and unit (numbers in SI, shown in the project's unit system). */
export function KvTable({ title, sub, rows, foot, tools, testid }: { title: ReactNode; sub?: ReactNode; rows: KvRow[]; foot?: ReactNode; tools?: ReactNode; testid?: string }) {
  const sys = useSys();
  return (
    <section className="ktw" data-testid={testid}>
      <div className="tb"><h3>{title}</h3>{sub && <small>{sub}</small>}<span className="grow" />{tools}</div>
      <div className="ktsc"><table className="krt kc3kv"><tbody>{rows.map(([l, v, u, nd, calc], i) => {
        const [txt, uu] = typeof v === "number" ? show(v, u ?? "", sys, nd ?? 1) : [v as ReactNode, u ? unitIn(u, sys) : ""];
        return <tr key={i}><td className="l">{l}</td><td>{calc ? <Val label={calc}>{txt as ReactNode ?? "–"}</Val> : txt as ReactNode ?? "–"}</td><td className="l mut">{uu}</td></tr>;
      })}</tbody></table></div>
      {foot && <div className="tf">{foot}</div>}
    </section>
  );
}

/** A numbered or plain list in a panel body (procedures, rules). */
export const Steps = ({ items, ordered = true }: { items: ReactNode[]; ordered?: boolean }) =>
  ordered ? <ol className="kc3ol">{items.map((s, i) => <li key={i}>{s}</li>)}</ol> : <ul className="kc3ol">{items.map((s, i) => <li key={i}>{s}</li>)}</ul>;

/** An error line above the results (a failed page calculation). */
export const ErrLine = ({ text }: { text: string }) => (text ? <div className="kc3err" role="alert"><span aria-hidden="true">×</span>{text}</div> : null);

// ---------------------------------------------------------------- charts
/** The kit chart colours (Okabe–Ito, as the 0.7.2 pages). */
export const PAL = ["#0072B2", "#D55E00", "#009E73", "#E69F00", "#7B4FA8", "#5B6878", "#CC79A7", "#56B4E9"];
/** Traces with a colour each (the given one, else the next of PAL) and the ChartFrame legend that matches them. */
export function withLegend(data: Json[]): { data: Json[]; legend: Legend[] } {
  let k = 0;
  const out = data.map((t) => {
    const col = t.line?.color ?? t.marker?.color ?? PAL[k++ % PAL.length];
    return { ...t, line: { ...(t.line ?? {}), color: col }, ...(String(t.mode ?? "lines").includes("markers") ? { marker: { size: 5, ...(t.marker ?? {}), color: col } } : {}) };
  });
  const legend: Legend[] = out.filter((t) => t.name && t.showlegend !== false).map((t) => ({ label: t.name, color: t.line.color,
    kind: t.line?.dash === "dash" ? "dash" : t.line?.dash === "dot" ? "dot" : t.mode === "markers" ? "point" : "line" }));
  return { data: out, legend };
}
/** A ChartFrame whose legend is made from the traces' names. */
export function KChart({ title, sub, data, layout, height = 300, testid, tools }: { title: ReactNode; sub?: ReactNode; data: Json[]; layout?: Json; height?: number; testid?: string; tools?: ReactNode }) {
  const w = withLegend(data);
  return <ChartFrame title={title} sub={sub} data={w.data} legend={w.legend.length ? w.legend : undefined} layout={layout} height={height} testid={testid} tools={tools} />;
}
/** Series of the live charts (components/LiveChart) as chart traces: lines, dashed lines or dots. */
export const tracesOf = (s: Series[]): Json[] => s.map((q) => ({ x: q.x, y: q.y, name: q.name, mode: q.dots ? "markers" : "lines",
  line: { color: q.color, ...(q.dash ? { dash: "dash" } : {}), ...(q.width ? { width: q.width } : {}) }, ...(q.name ? {} : { showlegend: false }) }));

// ---------------------------------------------------------------- instrument tags (running test, PTC 10)
/** Editable instrument tags and the report's document data (kit version of components/testTags TagsPanel). */
export function KTagsPanel({ project, setProject, groups }: { project: Json; setProject: (p: Json) => void; groups: string[] }) {
  const { table, glossary } = useTags(project);
  const d = useTagDefaults();
  const ov: Json = project?.test_tags ?? {};
  const doc: Json = project?.test_doc ?? {};
  const set = (k: string, f: string, v: string) => {
    const cur = typeof ov[k] === "string" ? { tag: ov[k] } : { ...(ov[k] ?? {}) };
    if (v === "" || v === d?.tags[k]?.[f as keyof TagRow]) delete cur[f]; else cur[f] = v;
    const next = { ...ov }; if (Object.keys(cur).length) next[k] = cur; else delete next[k];
    setProject({ ...project, test_tags: next });
  };
  const rows = Object.entries(table).filter(([, r]) => groups.includes(r.group)).map(([k, r]) => ({ key: k, ...r }));
  const DOC: [string, string][] = [["number", "Document no."], ["rev", "Revision"], ["client", "Client / purchaser"], ["equipment_tag", "Equipment tag"], ["vendor", "Vendor / works"],
    ["po", "Purchase order"], ["date", "Test date"]];
  const SIGN: [string, string][] = [["prepared", "Prepared by"], ["checked", "Checked by"], ["witnessed", "Witnessed by (purchaser)"], ["approved", "Approved by"]];
  return <>
    <EditGrid title="Instrument tags" sub="API 670 / ISO 20816 locations, ISA 5.1 letters" rows={rows} max={440} testid="test-tags"
      onCell={(i, k, v) => set(rows[i].key, k, v)} tools={<button className="kbtn" onClick={() => setProject({ ...project, test_tags: {} })}>RESET ALL</button>}
      cols={[{ key: "tag", label: "Tag", text: true, w: 110 }, { key: "description", label: "Description", text: true, w: 300 },
        { key: "unit", label: "Unit", text: true, ro: (r) => r.unit }, { key: "location", label: "Location", text: true, ro: (r) => <span className="mut">{r.location}</span> },
        { key: "group", label: "Group", text: true, ro: (r) => r.group }]}
      foot={<span>Generic defaults; type your plant tag or description over any row (blank = default). Pages, live tags and both PDF reports use these names. Saved with the project.</span>} />
    <div className="krow">
      <EditGrid title="Report document data" sub="Cover, running header and sign-off page" rows={[...DOC.map(([k, l]) => ({ k, l, v: doc[k] ?? "" })), ...SIGN.map(([k, l]) => ({ k, l, v: doc.signoff?.[k] ?? "", s: true }))]}
        onCell={(i, _k, v) => { const all: { k: string; s?: boolean }[] = [...DOC.map(([k]) => ({ k })), ...SIGN.map(([k]) => ({ k, s: true }))]; const q = all[i];
          setProject({ ...project, test_doc: q.s ? { ...doc, signoff: { ...(doc.signoff ?? {}), [q.k]: v } } : { ...doc, [q.k]: v } }); }}
        cols={[{ key: "l", label: "Item", text: true, ro: (r) => r.l }, { key: "v", label: "Value", text: true, w: 220 }]} />
      <ResultTable title="Glossary" rows={glossary} cols={[{ key: "a", label: "Term", get: (g) => g[0], text: true, cls: () => "id" }, { key: "b", label: "Meaning", get: (g) => g[1], text: true, cls: () => "wrap" }]} />
    </div>
  </>;
}

/** A text input in the kit's field layout that hands its value over when it is left (Field's text kind does at each key). */
export function BlurText({ label, value, hint, onCommit, placeholder }: { label: ReactNode; value: string; hint?: ReactNode; onCommit: (v: string) => void; placeholder?: string }) {
  return (
    <div className="kfld wide">
      <label>{label}</label>
      <input key={value} className="v txt" defaultValue={value} placeholder={placeholder} aria-label={typeof label === "string" ? label : undefined}
        onBlur={(e) => { if (e.target.value !== value) onCommit(e.target.value); }} onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
      {hint && <div className="h"><span>{hint}</span></div>}
    </div>
  );
}
