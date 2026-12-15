// 0.7.3 (page group c2): small helpers shared by the Materials, Impeller FEA, Rotor, Bearings, Lateral, Torsional, Transients and
// Lube oil pages, on top of the 0.7.2 page kit (kit/kit.tsx).
import type { ReactNode } from "react";
import type { Json } from "../api";
import { ChartFrame, markOf, ResultTable, type Col, type KItem, type Legend } from "../kit/kit";
import "../kit/khelp_c2";
import { splitUnit, Trace, type Kpi } from "./common";

/** Okabe–Ito based series colours (the kit's --c1…). */
export const PAL = ["#0072B2", "#D55E00", "#009E73", "#E69F00", "#7B4FA8", "#56B4E9", "#5B6878", "#CC79A7"];
export const pc = (i: number) => PAL[i % PAL.length];
export const tidy = (s: unknown) => String(s ?? "").replace(/degC/g, "°C").replace(/<=/g, "≤").replace(/>=/g, "≥");
/** Number text without "-0". */
export const nz = (t: string) => (/^[-−]0([.,]0*)?$/.test(t) ? t.slice(1) : t);

/** The frame legend from the traces (name, colour, line / dash / point), each name once. */
export function legendOf(data: Json[]): Legend[] {
  const seen = new Set<string>();
  const out: Legend[] = [];
  for (const d of data) {
    if (!d?.name || d.showlegend === false || seen.has(d.name)) continue;
    seen.add(d.name);
    const lines = String(d.mode ?? "lines").includes("lines");
    out.push({ label: d.name, color: d.line?.color ?? d.marker?.color ?? PAL[0], kind: lines ? (d.line?.dash && d.line.dash !== "solid" ? (d.line.dash === "dot" ? "dot" : "dash") : "line") : "point" });
  }
  return out;
}
/** ChartFrame with the legend built from the traces. */
export function Chart({ title, sub, data, layout, height, tools, testid, legend }: {
  title: ReactNode; sub?: ReactNode; data: Json[]; layout?: Json; height?: number; tools?: ReactNode; testid?: string; legend?: Legend[] }) {
  const lg = legend ?? legendOf(data);
  return <ChartFrame title={title} sub={sub} data={data} layout={layout} height={height} tools={tools} testid={testid} legend={lg.length ? lg : undefined} />;
}

/** The checks of the page as a kit table (failures first). */
export function ChecksTable({ items, title = "Checks", sub, empty }: { items: Json[]; title?: string; sub?: ReactNode; empty?: string }) {
  const order: Record<string, number> = { fail: 0, attention: 1, review: 2, pass: 3 };
  const rows = [...items].sort((a, b) => (order[a.status] ?? 9) - (order[b.status] ?? 9));
  return <ResultTable title={title} sub={sub ?? (items.length ? undefined : empty ?? "No checks for this page yet.")} rows={rows} mark={(i) => markOf(i.status)}
    cols={[{ key: "c", label: "Check", get: (i) => <>{tidy(i.check)}{i.note && <span className="mut" style={{ display: "block", fontSize: 11 }}>{tidy(i.note)}</span>}</>, text: true, cls: () => "wrap" },
      { key: "l", label: "Limit", get: (i) => tidy(i.criterion), text: true }, { key: "v", label: "Value", get: (i) => tidy(i.value), text: true },
      { key: "s", label: "Result", get: (i) => i.status, text: true }, { key: "r", label: "Reference", get: (i) => i.reference ?? "", text: true, cls: () => "mut" }]} />;
}

/** "How it is calculated": the traces with their formulas (KaTeX) and assumptions. */
export function HowTab({ traces, note }: { traces: Json[]; note?: ReactNode }) {
  return <div className="kscroll content-06">{note && <p className="muted">{note}</p>}{traces.filter(Boolean).map((t, i) => <Trace key={i} trace={t} />)}</div>;
}

/** A 0.6 key number [label, text, sub, status] as a kit KPI: "Rotor mass" "1 480 kg" -> value and unit apart. */
export function kpiOf([l, v, s, st]: Kpi): KItem {
  const [name, unit] = splitUnit(l);
  const m = unit ? null : /^(−?-?[\d.,  ]+(?:e[+-]?\d+)?)\s+(\S.*)$/.exec(v);
  return { label: name, value: m ? m[1] : v, unit: unit || (m ? m[2] : undefined), sub: s, calc: l, state: st === "pass" ? "ok" : st === "fail" ? "fail" : st === "attention" ? "att" : undefined };
}
/** Pass / fail word. */
export const pfw = (p: boolean | null | undefined, yes = "pass", no = "fail") => (p == null ? "–" : p ? yes : no);
/** Mark of a row with a boolean pass field. */
export const passMark = (k: string) => (r: Json) => (r[k] === false ? "fail" as const : r[k] === true ? "ok" as const : undefined);
/** A text column. */
export const tcol = (key: string, label: ReactNode, get: (r: Json, i: number) => unknown, extra: Partial<Col> = {}): Col => ({ key, label, get, text: true, ...extra });
/** A number column (SI unit). */
export const ncol = (key: string, label: ReactNode, get: (r: Json, i: number) => unknown, unit?: string, nd = 1, extra: Partial<Col> = {}): Col => ({ key, label, get, unit, nd, ...extra });

/** Vertical dotted line at x (chart shape). */
export const vline = (v: number, color = "#009E73", dash = "dot") => ({ type: "line", x0: v, x1: v, yref: "paper", y0: 0, y1: 1, line: { color, dash, width: 1 } });
/** Labels for vertical limit lines at the top of a chart with a known y range. */
export const vlabels = (lines: [number, string][], y: number, color = "#009E73") => lines.map(([x, text]) => ({ x, y, text: ` ${text}`, color, scale: 0.8 }));
