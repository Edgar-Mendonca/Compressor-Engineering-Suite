// 0.7.3 File › Print: the printout in the calc-sheet style (mock070 06-print). What the preview, the Print button and
// Save as PDF share: one HTML document of fixed-size sheets, laid out here, shown in an iframe, printed by the browser
// (system dialog) or posted to the server for a headless Chromium PDF (api/printing.py) - so the three are the same.
//
//   harvest*()   the view's results as on screen: tables, charts (vector SVG, no hover), KPI strips, the inputs
//   buildFlow()  the sections as blocks: check summary, results, "How it is calculated" (formula, substitution line)
//   paginate()   blocks into sheets (title block on every sheet, a table row or a chart is never split)
import { katexNow, loadKatex } from "../components/katexLazy";
import { fmt, type Json } from "../api";
import { MODULES } from "../modules";
import { checksFor, counts } from "../pages/common";
import { mountIsland } from "../islands";
import { VIEWS, viewOf, type View } from "./views";
import { viewTitle as vt } from "./viewtitle";

/** Full title of a view (the module name where the shell has none). */
export const viewTitle = (id: string) => { const t = vt(id); return t !== id ? t : MODULES.find((m) => m.id === viewOf(id).page)?.label ?? viewOf(id).label; };

// ------------------------------------------------------------------ options
export type Paper = "A4" | "A3";
export type PrintOpts = {
  scope: "view" | "project"; paper: Paper; orient: "portrait" | "landscape";
  summary: boolean; results: boolean; calc: boolean; inputs: boolean; light: boolean; fullCharts: boolean;
  /** Case indices to print (checks and calculation steps that belong to one case); null = every case. */
  cases: number[] | null;
};
export const DEFAULT_OPTS: PrintOpts = { scope: "view", paper: "A4", orient: "portrait", summary: true, results: true, calc: true, inputs: false,
  light: true, fullCharts: false, cases: null };
const PAPER: Record<Paper, [number, number]> = { A4: [210, 297], A3: [297, 420] };
export const sheetMM = (o: PrintOpts): [number, number] => { const [w, h] = PAPER[o.paper]; return o.orient === "portrait" ? [w, h] : [h, w]; };

// ------------------------------------------------------------------ small helpers
const esc = (s: unknown) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
const tidy = (s: unknown) => String(s ?? "").replace(/degC/g, "°C").replace(/<=/g, "≤").replace(/>=/g, "≥");
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const today = () => { const d = new Date(); return `${d.getDate()} ${MON[d.getMonth()]} ${d.getFullYear()}`; };
/** KaTeX HTML of a formula; kept (the same formulas come back on every layout of the printout and in every case). */
const TEX = new Map<string, string | null>();
const tex = (t: string, strict = false): string | null => {
  const k = `${strict ? 1 : 0}${t}`;
  let h = TEX.get(k);
  if (h === undefined) {
    const katex = katexNow();   // loaded by harvestView / harvestOffscreen before a printout is built
    if (!katex) return null;
    try { h = katex.renderToString(t, { throwOnError: true, strict: strict ? "error" : "ignore", output: "html" }); } catch { h = null; }
    if (TEX.size > 20000) TEX.clear();
    TEX.set(k, h);
  }
  return h;
};
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

// ------------------------------------------------------------------ which checks and calculations belong to a view
/** Checklist modules of the views that hold no module checks of their own. */
const VIEW_CHECKS: Record<string, string[]> = { drawings: ["drawings"], model3d: ["drawings"], dashboard: [], setup: [] };
/** Calculation record (trace) modules of each module page. */
const PAGE_TRACES: Record<string, string[]> = { thermo: ["compression"], compressor: ["aero"], materials: ["materials"], impellers: ["impeller", "structural.disk"],
  impfea: ["structural.impeller_fea", "structural.impeller3d"], rotor: ["mechanical"], bearings: ["bearings", "seals"], seals: ["seals"], lateral: ["rotordynamics"],
  torsional: ["torsional"], aux: ["auxiliary", "piping", "conditioning"], drawings: ["geometry"] };
const has = (mods: string[], m: string) => mods.some((c) => m === c || m.startsWith(c + "."));

export function viewChecks(r: Json, id: string): Json[] {
  if (!r) return [];
  if (VIEW_CHECKS[id]) return VIEW_CHECKS[id].length ? checksFor(r, VIEW_CHECKS[id]) : [];
  const m = MODULES.find((x) => x.id === viewOf(id).page);
  return m && m.checks.length ? checksFor(r, m.checks) : [];
}
export type Trace = { trace: Json; caseIdx: number | null };
/** Every calculation record in the results, with the operating case it belongs to (results.cases[i] / operating_points[i]). */
export function allTraces(r: Json): Trace[] {
  const out: Trace[] = [];
  const seen = new Set<Json>();
  const walk = (o: Json, ci: number | null, depth: number) => {
    if (!o || typeof o !== "object" || depth > 9) return;
    if (Array.isArray(o)) { o.forEach((x) => walk(x, ci, depth + 1)); return; }
    if (Array.isArray(o.steps) && typeof o.module === "string" && o.steps.length && !seen.has(o)) { seen.add(o); out.push({ trace: o, caseIdx: ci }); return; }
    for (const [k, v] of Object.entries(o)) {
      if ((k === "cases" || k === "operating_points") && Array.isArray(v) && depth === 0) v.forEach((x, i) => walk(x, i, depth + 2));
      else walk(v, ci, depth + 1);
    }
  };
  walk(r, null, 0);
  return out;
}
export function viewTraces(r: Json, id: string): Trace[] {
  const mods = PAGE_TRACES[viewOf(id).page];
  return mods && r ? allTraces(r).filter((t) => has(mods, t.trace.module)) : [];
}
/** Case names of the results (or the project). */
export const caseNames = (r: Json, p: Json): string[] => ((r?.operating_points ?? r?.cases ?? p?.cases ?? []) as Json[]).map((c, i) => String(c?.case ?? c?.name ?? `Case ${i + 1}`));
/** Drop the checks of the cases not printed ("Surge margin - Rated"). */
const caseFilter = (items: Json[], names: string[], keep: number[] | null) => {
  if (!keep) return items;
  const off = names.filter((_, i) => !keep.includes(i));
  return items.filter((it) => !off.some((n) => String(it.check ?? "").endsWith(` - ${n}`)));
};

// ------------------------------------------------------------------ utilisation of a check
const NUM = /[-+]?\d[\d\s]*(?:[.,]\d+)?(?:e[-+]?\d+)?/i;
const numOf = (s: string) => { const m = String(s ?? "").match(NUM); return m ? Number(m[0].replace(/\s/g, "").replace(",", ".")) : NaN; };
/** value / limit for "≤ limit" checks, limit / value for "≥ limit" checks; null when the check has no numeric ratio. */
export function utilisation(it: Json): number | null {
  let c = tidy(it.criterion).trim();
  const ops = c.match(/[≤≥<>]/g) ?? [];
  if (ops.length !== 1 || /\bor\b|\band\b/.test(c)) return null;
  c = c.slice(c.search(/[≤≥<>]/));
  const v = numOf(tidy(it.value)), lim = numOf(c);
  if (!Number.isFinite(v) || !Number.isFinite(lim) || lim === 0) return null;
  if (/^(≤|<)/.test(c)) return v >= 0 && lim > 0 ? v / lim : null;
  if (/^(≥|>)/.test(c)) return v > 0 && lim > 0 ? lim / v : null;
  return null;
}

// ------------------------------------------------------------------ the substitution line
type Tok = string;
const tokenize = (s: string): Tok[] => s.match(/\\[a-zA-Z]+|\\.|\s+|[\s\S]/g) ?? [];
type Item = { t: "tok"; v: Tok } | { t: "grp"; items: Item[] } | { t: "sym"; key: string; src: Item[] };
const ACCENT = new Set(["\\dot", "\\ddot", "\\bar", "\\hat", "\\tilde", "\\vec", "\\overline", "\\widehat", "\\widetilde"]);
const TEXTY = new Set(["\\mathrm", "\\text", "\\operatorname", "\\textrm", "\\textit", "\\mathbf", "\\mathit", "\\textbf", "\\mbox", "\\label", "\\begin", "\\end"]);
const GREEK = new Set(["alpha", "beta", "gamma", "delta", "epsilon", "varepsilon", "zeta", "eta", "theta", "vartheta", "iota", "kappa", "lambda", "mu", "nu", "xi", "pi", "varpi", "rho",
  "varrho", "sigma", "varsigma", "tau", "upsilon", "phi", "varphi", "chi", "psi", "omega", "Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma", "Upsilon", "Phi", "Psi", "Omega", "ell"].map((g) => "\\" + g));
/** Binary operators, relations and spacing: never the start or end of an operand. */
const OPS = new Set(["\\cdot", "\\times", "\\div", "\\pm", "\\mp", "\\le", "\\leq", "\\ge", "\\geq", "\\ne", "\\neq", "\\approx", "\\equiv", "\\to", "\\rightarrow", "\\Rightarrow",
  "\\quad", "\\qquad", "\\,", "\\;", "\\!", "\\:", "\\ ", "\\left", "\\right", "\\big", "\\Big", "\\bigl", "\\bigr", "\\Bigl", "\\Bigr", "\\lt", "\\gt", "\\sim", "\\propto", "\\\\", "\\in", "\\mid"]);
const SPACE = (x: Item) => x.t === "tok" && (/^\s+$/.test(x.v) || ["\\,", "\\;", "\\!", "\\:", "\\ ", "\\quad", "\\qquad"].includes(x.v));

function parse(toks: Tok[], i = 0, close = ""): [Item[], number] {
  const out: Item[] = [];
  while (i < toks.length) {
    const t = toks[i];
    if (t === close) return [out, i + 1];
    if (t === "{") { const [g, j] = parse(toks, i + 1, "}"); out.push({ t: "grp", items: g }); i = j; continue; }
    out.push({ t: "tok", v: t }); i++;
  }
  return [out, i];
}
const canon = (it: Item | Item[]): string => (Array.isArray(it) ? it.map(canon).join("") : it.t === "grp" ? it.items.map(canon).join("") : it.t === "sym" ? it.key : /^\s+$/.test(it.v) ? "" : it.v);
const isBase = (x: Item | undefined) => !!x && x.t === "tok" && (/^[A-Za-z]$/.test(x.v) || GREEK.has(x.v));
const toTex = (items: Item[]): string => items.map((x) => (x.t === "tok" ? (/^\\[a-zA-Z]+$/.test(x.v) ? x.v + " " : x.v) : x.t === "grp" ? `{${toTex(x.items)}}` : toTex(x.src))).join("");

/** Group "base [accent] _sub" into symbol items (recursively, but not inside text-like commands). */
function symbols(items: Item[]): Item[] {
  const out: Item[] = [];
  for (let i = 0; i < items.length; i++) {
    const x = items[i];
    if (x.t === "tok" && TEXTY.has(x.v)) { out.push(x); if (items[i + 1]?.t === "grp") out.push(items[++i]); continue; }
    if (x.t === "grp") { out.push({ t: "grp", items: symbols(x.items) }); continue; }
    let src: Item[] | null = null;
    if (x.t === "tok" && ACCENT.has(x.v)) {
      let j = i + 1; while (items[j] && SPACE(items[j]) && items[j].t === "tok" && /^\s+$/.test((items[j] as { v: string }).v)) j++;
      const a = items[j];
      if (a && (isBase(a) || a.t === "grp")) { src = items.slice(i, j + 1); i = j; }
    } else if (isBase(x)) src = [x];
    if (!src) { out.push(x); continue; }
    if (items[i + 1]?.t === "tok" && (items[i + 1] as { v: string }).v === "_" && items[i + 2]) { src = [...src, items[i + 1], items[i + 2]]; i += 2; }
    out.push({ t: "sym", key: canon(src).replace(/\s+/g, ""), src });
  }
  return out;
}
const keyOf = (k: string): string[] => symbols(parse(tokenize(k))[0]).filter((x) => !SPACE(x)).map((x) => (x.t === "sym" ? x.key : canon(x)).replace(/\s+/g, ""));

const SHOW: Record<string, [string, number]> = { Pa: ["bar", 1e5], "J/kg": ["kJ/kg", 1e3], W: ["kW", 1e3], "N/m": ["kN/m", 1e3] };
const shown = (v: unknown, u: string): [unknown, string] => {
  if (u === "Pa" && typeof v === "number" && Math.abs(v) >= 2e7) return [v / 1e6, "MPa"];       // stresses
  const c = SHOW[u]; return c && typeof v === "number" && Math.abs(v) >= 1e4 ? [v / c[1], c[0]] : [v, u];
};
const sig = (v: number) => {
  if (v === 0) return "0";
  const a = Math.abs(v);
  if (a >= 1e6 || a < 1e-3) { const e = Math.floor(Math.log10(a)); const m = v / 10 ** e; return `${Number(m.toPrecision(4))}\\times 10^{${e}}`; }
  const s = Number(v.toPrecision(4));
  const [ip, fp] = String(Math.abs(s)).split(".");
  const g = ip.replace(/\B(?=(\d{3})+(?!\d))/g, "\\,");
  return `${s < 0 ? "-" : ""}${g}${fp ? "." + fp : ""}`;
};
export const unitTex = (u: string) => {
  const t = String(u ?? "").trim();
  if (!t || t === "-" || t === "–") return "";
  const body = t.replace(/\\/g, "").replace(/[{}#&$_]/g, (c) => "\\" + c).replace(/%/g, "\\%").replace(/²/g, "^2").replace(/³/g, "^3").replace(/°/g, "^{\\circ}")
    .replace(/·/g, "\\cdot ").replace(/μ|µ/g, "\\mu ").replace(/Ω/g, "\\Omega ").replace(/√/g, "\\sqrt{}").replace(/ /g, "\\ ").replace(/\^(-?\d+(?:\.\d+)?)/g, "^{$1}");
  return `\\,\\mathrm{${body}}`;
};
const valTex = (v: unknown, u: string): string => {
  const [x, uu] = shown(v, u);
  if (typeof x === "number" && Number.isFinite(x)) return sig(x) + unitTex(uu);
  if (typeof x === "boolean") return `\\text{${x ? "yes" : "no"}}`;
  if (Array.isArray(x)) return `[\\dots]`;
  return `\\text{${String(x ?? "–").replace(/[\\{}$&#^_%~]/g, " ").slice(0, 40)}}`;
};

/** Values put into the formula: the given symbols replaced by their numbers with units. Null when nothing was put in. */
export function substitute(formula: string, given: Record<string, [unknown, string]>): string | null {
  const keys = Object.entries(given ?? {}).map(([k, [v, u]]) => ({ seq: keyOf(k), tex: valTex(v, u), neg: typeof v === "number" && v < 0 }))
    .filter((k) => k.seq.length).sort((a, b) => b.seq.length - a.seq.length);
  if (!keys.length) return null;
  let hits = 0;
  const operandEnd = (x: Item | undefined, wasVal: boolean) => wasVal || (!!x && (x.t === "sym" || x.t === "grp" || (x.t === "tok" && (/^[\dA-Za-z.)\]|!']$/.test(x.v) || (/^\\[a-zA-Z]+$/.test(x.v) && !OPS.has(x.v) && GREEK.has(x.v))))));
  const operandStart = (x: Item | undefined) => !!x && (x.t === "sym" || (x.t === "tok" && (/^[\dA-Za-z(.[]$/.test(x.v) || (/^\\[a-zA-Z]+$/.test(x.v) && !OPS.has(x.v)))));
  const rw = (items: Item[], sub = false): string => {
    let out = "", prev: Item | undefined, prevVal = false;
    for (let i = 0; i < items.length; i++) {
      const x = items[i];
      if (SPACE(x)) { out += x.t === "tok" ? (/^\\[a-zA-Z]+$/.test(x.v) ? x.v + " " : x.v) : ""; continue; }
      if (x.t === "tok" && (x.v === "_" || x.v === "^") && items[i + 1]) {
        const nx = items[++i];
        out += x.v + (nx.t === "grp" ? `{${x.v === "^" ? rw(nx.items, true) : toTex(nx.items)}}` : toTex([nx]));
        prev = nx; prevVal = false; continue;
      }
      if (x.t === "tok" && TEXTY.has(x.v)) { out += x.v + " "; if (items[i + 1]?.t === "grp") out += `{${toTex((items[++i] as { items: Item[] }).items)}}`; prev = { t: "grp", items: [] }; prevVal = false; continue; }
      // a given symbol (or a run of symbols forming one key)
      let hit: (typeof keys)[number] | null = null, span = 0;
      if (x.t === "sym") {
        for (const k of keys) {
          let j = i, n = 0, ok = true;
          for (const want of k.seq) {
            while (j < items.length && SPACE(items[j])) j++;
            const y = items[j];
            if (!y || (y.t === "sym" ? y.key : canon(y).replace(/\s+/g, "")) !== want) { ok = false; break; }
            j++; n = j - i;
          }
          if (ok) { hit = k; span = n; break; }
        }
      }
      if (hit) {
        let nextI = i + span; while (nextI < items.length && SPACE(items[nextI])) nextI++;
        const nx = items[nextI];
        const pow = nx?.t === "tok" && nx.v === "^";
        let v = hit.tex;
        if (pow || (hit.neg && operandEnd(prev, prevVal)) || (hit.neg && prev?.t === "tok" && /^[-+]$/.test(prev.v)) || (pow && /\\mathrm/.test(v))) v = `\\left(${v}\\right)`;
        else if (hit.neg && prev && !(prev.t === "tok" && /^[=({[]$/.test(prev.v))) v = `\\left(${v}\\right)`;
        out += (operandEnd(prev, prevVal) ? "\\cdot " : "") + v + " ";
        hits++; i += span - 1; prev = x; prevVal = true; continue;
      }
      if (prevVal && operandStart(x)) out += "\\cdot ";
      out += x.t === "grp" ? `{${rw(x.items, sub)}}` : x.t === "sym" ? toTex(x.src) : (/^\\[a-zA-Z]+$/.test(x.v) ? x.v + " " : x.v);
      prev = x; prevVal = false;
    }
    return out;
  };
  const res = rw(symbols(parse(tokenize(formula))[0]));
  return hits ? res : null;
}
/** Top-level "lhs = rhs" of a formula (no = inside groups); null when there is none. */
function splitEq(f: string): [string, string] | null {
  let d = 0;
  for (let i = 0; i < f.length; i++) {
    const c = f[i];
    if (c === "{") d++; else if (c === "}") d--;
    else if (c === "=" && d === 0 && f[i - 1] !== "\\" && f[i - 1] !== "<" && f[i - 1] !== ">" && f[i + 1] !== "=") return [f.slice(0, i), f.slice(i + 1)];
  }
  return null;
}
const resVal = (v: unknown) => (typeof v === "number" ? fmt(v, Math.abs(v) >= 100 ? 1 : Math.abs(v) >= 1 ? 3 : 4) : Array.isArray(v) ? `${v.length} values` : String(v ?? "–"));
export type StepLines = { formula: string; values: string | null; result: string; implicit: boolean; where: boolean };
const LINES = new WeakMap<object, StepLines>();
/** KaTeX HTML of a step: the formula, the substitution line (formula with the numbers put in) and the result with its unit.
 *  Kept per step of the results (the printout is laid out again on every change of its options). */
export function stepLines(s: Json): StepLines {
  if (!s || typeof s !== "object") return lines(s);
  let L = LINES.get(s);
  if (!L) { L = lines(s); LINES.set(s, L); }
  return L;
}
/** Render the calculation steps of the results ahead of the printout, a slice at a time, while the views are collected. */
export async function warmCalc(r: Json, stop: () => boolean) {
  const steps: Json[] = allTraces(r).flatMap((t) => (t.trace.steps ?? []) as Json[]);
  let t = performance.now();
  for (const s of steps) {
    if (stop()) return;
    stepLines(s);
    if (s?.symbol) tex(String(s.symbol));
    if (performance.now() - t > 12) { await sleep(0); t = performance.now(); }
  }
}
function lines(s: Json): StepLines {
  const f = String(s.formula ?? "");
  const formula = tex(f) ?? `<code>${esc(f)}</code>`;
  const eq = splitEq(f);
  const sym = String(s.symbol ?? "").replace(/\s+/g, "");
  const lhsIsSym = !!eq && (!sym || eq[0].replace(/\s+/g, "") === sym || keyOf(eq[0]).join("") === keyOf(sym).join(""));
  const resTxt = `${resVal(s.result)}${s.unit ? ` ${s.unit}` : ""}`;
  let values: string | null = null;
  if (eq && lhsIsSym) {
    const sub = substitute(eq[1], s.given);
    values = sub ? tex(`${eq[0]}=${sub}`) : null;
  } else {
    const sub = substitute(f, s.given);
    values = sub ? tex(sub) : null;
  }
  const g = Object.entries((s.given ?? {}) as Record<string, [unknown, string]>);
  if (!values && g.length) {
    // the given values sit where they cannot be put in (integral limits, subscripts): list them
    values = tex(g.map(([k, [v, u]]) => `${k}=${valTex(v, u)}`).join(",\\quad "));
    if (values) return { formula, values, result: esc(resTxt), implicit: true, where: true };
  }
  return { formula, values, result: esc(resTxt), implicit: !(eq && lhsIsSym), where: false };
}

// ------------------------------------------------------------------ harvest: the view's results as on screen
export type Harvest = { view: string; blocks: string[]; inputs: [string, string, string, string][]; dark: boolean };
const SKIP = ".kin, [data-testid=inputs], .kcbar, .kcpop, .modal-bg, .kxmenu, .ktip, .xread, .xhair, .xdot, .peditor, .steps, .where, nav, .pbar, .tb .tools, .kempty, .kskbox, .stagefoot, .ptabs, [role=tablist], .kseg, .seg, .ptitle, .banner, .error, .kusw, .ferr, .tour, .help";
const STYLE_PROPS = ["fill", "stroke", "stroke-width", "stroke-dasharray", "stroke-linecap", "stroke-linejoin", "opacity", "fill-opacity", "stroke-opacity", "font-size", "font-family",
  "font-weight", "font-style", "text-anchor", "dominant-baseline"];
/** Whether the window is drawn dark now (its page colour). */
export const isDark = () => {
  const h = getComputedStyle(document.documentElement).getPropertyValue("--bg2").trim().replace("#", "");
  if (h.length < 6) return false;
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b < 110;
};
const visible = (el: Element) => { const r = el.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
const nearestTitle = (el: Element, root: Element): string => {
  // the title bar of the panel it sits in, else the nearest heading before it
  const panel = el.closest(".kpanel, .card, section, .panel");
  const pt = panel && root.contains(panel) ? panel.querySelector(":scope > .tb h3, :scope > h3, :scope > h4, :scope > header h3, :scope > h2") : null;
  if (pt?.textContent?.trim()) return pt.textContent.trim();
  const all = [...root.querySelectorAll("h2, h3, h4")];
  let best = "";
  for (const h of all) { if (h.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) best = h.textContent?.trim() ?? best; else break; }
  return best;
};
function cleanTable(t: HTMLTableElement, kit: boolean): string {
  const c = t.cloneNode(true) as HTMLTableElement;
  c.querySelectorAll("button, .kbtn, svg.ic, .chip, details > summary ~ *").forEach((x) => x.remove());
  c.querySelectorAll("input, select, textarea").forEach((x) => {
    const e = x as HTMLInputElement;
    const v = e.tagName === "SELECT" ? (e as unknown as HTMLSelectElement).selectedOptions?.[0]?.textContent ?? "" : e.type === "checkbox" || e.type === "radio" ? (e.checked ? "●" : "○") : e.value;
    const s = document.createElement("span"); s.textContent = v; x.replaceWith(s);
  });
  c.querySelectorAll("th .sym").forEach((x) => { x.textContent = ` ${x.textContent ?? ""}`; });
  c.querySelectorAll("*").forEach((x) => { x.removeAttribute("style"); x.removeAttribute("title"); x.removeAttribute("onclick"); x.removeAttribute("role"); x.removeAttribute("tabindex"); });
  c.removeAttribute("style");
  if (kit) c.querySelectorAll("td, th").forEach((x) => { if (!x.classList.contains("l") && !x.classList.contains("mk")) x.classList.add("n"); });
  c.className = `pt ${kit ? "kit" : ""}`;
  return c.outerHTML;
}
function cloneSvg(svg: SVGSVGElement, mpl: boolean): string {
  const c = svg.cloneNode(true) as SVGSVGElement;
  const r = svg.getBoundingClientRect();
  if (!c.getAttribute("viewBox")) {
    const w = Number(svg.getAttribute("width")) || r.width, h = Number(svg.getAttribute("height")) || r.height;
    if (w && h) c.setAttribute("viewBox", `0 0 ${w} ${h}`);
  }
  if (!mpl) {
    // inline the computed paint (CSS variables, currentColor and classes do not travel with the clone)
    const src = [svg, ...svg.querySelectorAll("*")], dst = [c, ...c.querySelectorAll("*")];
    src.forEach((el, i) => {
      const d = dst[i] as SVGElement; if (!d) return;
      const cs = getComputedStyle(el);
      d.setAttribute("style", STYLE_PROPS.map((p) => `${p}:${cs.getPropertyValue(p)}`).join(";"));
    });
  }
  c.removeAttribute("width"); c.removeAttribute("height"); c.removeAttribute("class"); c.removeAttribute("id");
  c.setAttribute("preserveAspectRatio", "xMidYMid meet");
  const ar = r.width && r.height ? r.height / r.width : 0.62;
  return `<svg data-ar="${ar.toFixed(4)}"${c.outerHTML.slice(4)}`;
}
/** A chart or drawing; `dark` when it was drawn in the dark theme (inline SVG with the window's colours). */
/** At most its size on screen, so that the text in it keeps its size ("Charts at full width" lifts that). */
const fig = (title: string, sub: string, legend: string, svg: string, dark: boolean, el: Element) =>
  `<div class="pblk patom pfig" data-k="atom">${title ? `<div class="pcap">${esc(title)}${sub ? ` <small>${esc(sub)}</small>` : ""}</div>` : ""}${legend ? `<div class="plg">${legend}</div>` : ""}<div class="psvg ${dark ? "darksrc" : "lightsrc"}" style="max-width:min(${Math.max(240, Math.round(el.getBoundingClientRect().width))}px, ${el.closest(".plot") ? 100 : 62}%)">${svg}</div></div>`;
const tableBlock = (title: string, html: string) => `<div class="pblk ptab" data-k="tab">${title ? `<div class="pcap">${esc(title)}</div>` : ""}${html}</div>`;

/** The results of a mounted page as printable blocks (document order): KPI strips, tables, charts, drawings. */
export function harvestDom(root: HTMLElement, view: string): Harvest {
  // A chart's SVG (matplotlib) carries a style rule for the whole document (*{stroke-linejoin: round; …}). While the views
  // are collected side by side, the charts of the other views must not change how the drawings of this one are read.
  const foreign = [...document.querySelectorAll<SVGStyleElement>(".plot .svg svg style")].filter((st) => !root.contains(st))
    .map((st) => st.sheet).filter((sh): sh is CSSStyleSheet => !!sh && !sh.disabled);
  foreign.forEach((sh) => { sh.disabled = true; });
  try { return readDom(root, view); } finally { foreign.forEach((sh) => { sh.disabled = false; }); }
}
function readDom(root: HTMLElement, view: string): Harvest {
  const dark = isDark();
  const blocks: string[] = [];
  const taken = new Set<Element>();
  const inSkip = (el: Element) => !!el.closest(SKIP) && root.contains(el.closest(SKIP));
  const els = root.querySelectorAll(".kst, .kpis, section.ktw, figure.kcfr, .pchart, table, svg, canvas");
  els.forEach((el) => {
    if ([...taken].some((t) => t.contains(el))) return;
    if (inSkip(el) || !visible(el)) return;
    if (el.matches(".kst")) {
      const cells = [...el.children].map((d) => [d.querySelector(".l")?.textContent ?? "", d.querySelector(".v")?.cloneNode(true) as HTMLElement | null, d.querySelector(".s")?.textContent ?? ""] as const);
      const html = cells.map(([l, v, s]) => { const u = v?.querySelector("small")?.textContent ?? ""; v?.querySelector("small")?.remove();
        return `<div><span class="l">${esc(l)}</span><b>${esc(v?.textContent ?? "")}</b>${u ? ` <small>${esc(u)}</small>` : ""}${s ? `<em>${esc(s)}</em>` : ""}</div>`; }).join("");
      blocks.push(`<div class="pblk patom pkpi" data-k="atom">${html}</div>`); taken.add(el); return;
    }
    if (el.matches(".kpis")) {
      const html = [...el.querySelectorAll(":scope > .kpi")].map((d) => { const v = d.querySelector(".v")?.cloneNode(true) as HTMLElement | null; const u = v?.querySelector(".u")?.textContent ?? "";
        v?.querySelectorAll(".u, .st").forEach((x) => x.remove());
        return `<div><span class="l">${esc(d.querySelector(".l")?.textContent ?? "")}</span><b>${esc(v?.textContent ?? "")}</b>${u ? ` <small>${esc(u)}</small>` : ""}${d.querySelector(".s") ? `<em>${esc(d.querySelector(".s")?.textContent)}</em>` : ""}</div>`; }).join("");
      if (html) blocks.push(`<div class="pblk patom pkpi" data-k="atom">${html}</div>`);
      taken.add(el); return;
    }
    if (el.matches("section.ktw")) {
      const t = el.querySelector("table"); if (!t || !t.querySelector("tbody tr")) return;
      const sub = el.querySelector(".tb small")?.textContent ?? "";
      blocks.push(tableBlock(`${el.querySelector(".tb h3")?.textContent?.trim() ?? ""}${sub ? ` · ${sub}` : ""}`, cleanTable(t as HTMLTableElement, true))); taken.add(el); return;
    }
    if (el.matches("figure.kcfr")) {
      const svg = el.querySelector(".plot .svg svg") as SVGSVGElement | null; if (!svg) return;
      const lg = el.querySelector(".klgd")?.cloneNode(true) as HTMLElement | undefined;
      lg?.querySelectorAll("*").forEach((x) => { const c = (x as HTMLElement).style?.getPropertyValue("--c"); if (c) (x as HTMLElement).setAttribute("style", `--c:${c}`); });
      blocks.push(fig(el.querySelector(".ttl b")?.textContent ?? "", el.querySelector(".ttl small")?.textContent ?? "", lg?.innerHTML ?? "", cloneSvg(svg, true), false, svg));
      taken.add(el); return;
    }
    if (el.matches(".pchart")) {
      const svg = el.querySelector(".plot .svg svg") as SVGSVGElement | null; if (!svg) return;
      blocks.push(fig(nearestTitle(el, root), "", "", cloneSvg(svg, true), false, svg)); taken.add(el); return;
    }
    if (el.matches("table")) {
      const t = el as HTMLTableElement;
      if (!t.querySelector("tbody tr, tr")) return;
      const head = t.tHead?.textContent ?? "";
      if (/Reference/.test(head) && /Result|Status/.test(head) && /Limit|Criterion/.test(head)) return;     // the page's own check list: printed in the summary
      if (t.closest(".katex")) return;
      blocks.push(tableBlock(nearestTitle(t, root), cleanTable(t, false))); taken.add(el); return;
    }
    if (el.matches("svg")) {
      const s = el as SVGSVGElement, r = s.getBoundingClientRect();
      if (s.closest(".plot, .katex, button, .kmg, .ic") || r.width < 220 || r.height < 110) return;
      blocks.push(fig(nearestTitle(s, root), "", "", cloneSvg(s, false), dark, s)); taken.add(el); return;
    }
    if (el.matches("canvas")) {
      const cv = el as HTMLCanvasElement, r = cv.getBoundingClientRect();
      if (r.width < 220 || r.height < 110) return;
      try {
        const ctx2d = cv.getContext("2d");
        if (!ctx2d) return;            // 3D (WebGL) views are not printed
        const url = cv.toDataURL("image/png");
        if (url.length < 3000) return;
        blocks.push(`<div class="pblk patom pfig" data-k="atom"><div class="pcap">${esc(nearestTitle(cv, root))}</div><div class="psvg ${dark ? "darksrc" : "lightsrc"}"><img src="${url}" alt="" style="width:100%" /></div></div>`);
        taken.add(el);
      } catch { /* tainted or 3D: skipped */ }
    }
  });
  return { view, blocks, inputs: harvestInputs(root), dark };
}

/** Inputs of the page: [group, label, value, unit]. */
export function harvestInputs(root: HTMLElement): [string, string, string, string][] {
  const rows: [string, string, string, string][] = [];
  const seen = new Set<string>();
  root.querySelectorAll(".kfld").forEach((f) => {
    if (f.closest(".modal-bg")) return;
    const label = f.querySelector(":scope > label")?.textContent?.trim() ?? "";
    const box = f.querySelector(":scope > .v, :scope > input, :scope > select") as HTMLInputElement | HTMLSelectElement | HTMLElement | null;
    if (!label || !box) return;
    const v = box instanceof HTMLSelectElement ? box.selectedOptions?.[0]?.textContent ?? "" : box instanceof HTMLInputElement ? (box.type === "checkbox" ? (box.checked ? "yes" : "no") : box.value || box.placeholder) : box.textContent ?? "";
    const grp = f.closest(".kfold")?.querySelector("summary")?.childNodes[0]?.textContent?.trim() ?? "";
    const k = `${grp}|${label}`; if (seen.has(k)) return; seen.add(k);
    rows.push([grp, label, v, f.querySelector(":scope > .u")?.textContent?.trim() ?? ""]);
  });
  if (!rows.length) {
    root.querySelectorAll("label").forEach((l) => {
      if (l.closest(".modal-bg, table, .kcbar")) return;
      const e = l.querySelector("input, select") as HTMLInputElement | HTMLSelectElement | null;
      if (!e) return;
      const label = [...l.childNodes].filter((n) => n.nodeType === 3 || (n as Element).tagName === "SPAN" || (n as Element).tagName === "B").map((n) => n.textContent).join(" ").trim();
      if (!label) return;
      const v = e instanceof HTMLSelectElement ? e.selectedOptions?.[0]?.textContent ?? "" : e.type === "checkbox" ? (e.checked ? "yes" : "no") : e.value;
      const k = `|${label}`; if (seen.has(k)) return; seen.add(k);
      const grp = l.closest("fieldset")?.querySelector("legend")?.textContent?.trim() ?? l.closest("details")?.querySelector("summary")?.textContent?.trim() ?? "";
      rows.push([grp, label.slice(0, 80), v, ""]);
    });
  }
  return rows.slice(0, 300);
}

const BUSY = ".ploading, .kskbox, [aria-busy=true]";
const busyIn = (el: HTMLElement) => !!el.querySelector(BUSY) || /Loading module|Drawing chart/.test(el.textContent ?? "");
/** Wait until a mounted page has drawn its results: something rendered, no loading placeholder left (a chart being drawn,
 *  a calculation of the page still running on the server, a module loading) and nothing added, removed or resized over
 *  three checks in a row (a frame apart). Animations inside drawings do not hold it up. At most `max` ms. */
async function settle(el: HTMLElement, max = 120000) {
  const t0 = performance.now();
  let changed = true;
  // elements added or removed, or a box resized (a size set from a ResizeObserver); not the inside of a drawing (animations)
  const counts = (r: MutationRecord) => r.type === "childList" || !(r.target as Element).closest?.("svg") || (r.target as Element).matches?.("svg:not(svg svg)");
  const mo = new MutationObserver((recs) => { if (recs.some(counts)) changed = true; });
  mo.observe(el, { childList: true, subtree: true, attributes: true, attributeFilter: ["style", "width", "height", "viewBox", "class"] });
  try {
    await sleep(250);
    let quiet = 0;
    while (performance.now() - t0 < max) {
      const ready = el.childElementCount > 0 && !changed && !busyIn(el);
      changed = false;
      quiet = ready ? quiet + 1 : 0;
      if (quiet >= 3) return;
      await new Promise((r) => requestAnimationFrame(r));   // a frame: resize observers and layout effects have run
      await sleep(60);
    }
  } finally { mo.disconnect(); }
}
/** Harvest a view that is not on screen: mount its page off screen, wait for its charts, read it, unmount it. */
export async function harvestOffscreen(v: View): Promise<Harvest> {
  await loadKatex();
  const host = document.createElement("div");
  host.className = "prharvest";
  host.setAttribute("aria-hidden", "true");
  host.style.cssText = "position:fixed;left:-40000px;top:0;width:1240px;height:4000px;overflow:hidden;pointer-events:none;";
  host.innerHTML = `<main class="pgscroll"><div class="pgrow"><div class="content"><div class="island"></div></div></div></main>`;
  (document.querySelector(".cfw") ?? document.body).appendChild(host);
  const isl = host.querySelector(".island") as HTMLElement;
  const un = mountIsland(isl, `view:${v.id}:${v.page}:print`, v.tab);
  try { await settle(isl); return harvestDom(isl, v.id); }
  finally { un(); setTimeout(() => host.remove(), 50); }
}
/** Harvest several views off screen side by side (`n` at a time): their server calculations and charts are fetched
 *  together instead of one view after the other. The harvests come back in the order of `list`; a view that fails to
 *  open is null. `done` reports progress. */
export async function harvestMany(list: View[], n: number, done: (k: number) => void, stop: () => boolean): Promise<(Harvest | null)[]> {
  const out: (Harvest | null)[] = list.map(() => null);
  let next = 0, k = 0;
  const worker = async () => {
    while (next < list.length && !stop()) {
      const i = next++;
      try { out[i] = await harvestOffscreen(list[i]); } catch { out[i] = null; }
      done(++k);
    }
  };
  await Promise.all(Array.from({ length: Math.min(n, list.length) }, worker));
  return out;
}
/** The current view: read from the window when it is on screen (as the user left it), else off screen. */
export async function harvestView(id: string): Promise<Harvest> {
  await loadKatex();
  const v = viewOf(id === "setup" ? "project" : id);
  const live = document.querySelector(`main.pgscroll [data-island^="view:${v.id}:"]`) as HTMLElement | null;
  if (live && live.childElementCount) { await settle(live); return harvestDom(live, v.id); }
  return harvestOffscreen(v);
}
/** Views that the whole-project printout takes, in view-bar order. */
export const PROJECT_VIEWS = () => VIEWS.filter((v) => !["setup", "import", "reports", "model3d", "verify"].includes(v.id));

// ------------------------------------------------------------------ the document: blocks
export type TitleData = { project: string; docNo: string; rev: string; title: string; client: string; company: string; prepared: string; checked: string;
  approved: string; date: string; version: string };
export function titleData(p: Json, version: string): TitleData {
  const r = p?.report ?? {}, d = p?.drawings ?? {}, t = p?.test_doc ?? {};
  return { project: String(p?.name ?? ""), docNo: r.document_no || t.number || d.project_no || "", rev: r.doc_revision || "A", title: r.title || "",
    client: r.client || d.client || t.client || "", company: r.company || d.company || "", prepared: r.prepared_by || d.drawn_by || "",
    checked: r.checked_by || d.checked_by || "", approved: r.approved_by || d.approved_by || "", date: r.date || today(), version };
}
const BADGE: Record<string, string> = { pass: "✓ PASS", fail: "✗ FAIL", attention: "! ATTENTION", review: "? REVIEW" };
const badge = (s: string) => `<span class="badge ${esc(s)}">${BADGE[s] ?? esc(s).toUpperCase()}</span>`;
const ROW_WORD: [string, string][] = [["impeller", "Impeller"], ["structural.disk", "Impeller"], ["seals", "Stage"], ["compression", "Stage"], ["aero.performance", "Case"], ["bearings", "Bearing"]];
const MOD_TITLE: [string, string][] = [["compression", "Compression"], ["aero.sizing", "Sizing and selection"], ["aero.performance", "Performance map"], ["aero", "Aerodynamics"],
  ["materials.assessment", "Material assessment"], ["materials", "Materials"], ["impeller", "Impeller design"], ["structural.disk", "Impeller disc stress"], ["structural.impeller_fea", "Impeller FEA"],
  ["structural", "Structural"], ["mechanical.rotor", "Rotor model"], ["mechanical.shaft", "Shaft"], ["mechanical.thrust", "Thrust balance"], ["mechanical", "Mechanical"], ["bearings", "Bearings"],
  ["seals", "Seals"], ["rotordynamics.lateral", "Lateral rotordynamics"], ["rotordynamics", "Rotordynamics"], ["torsional", "Torsional analysis"], ["auxiliary.lube", "Lube oil system"],
  ["auxiliary", "Auxiliaries"], ["piping", "Nozzle loads and piping"], ["geometry", "Geometry model"]];
const modTitle = (m: string) => MOD_TITLE.find(([k]) => m === k || m.startsWith(k + "."))?.[1] ?? m;

export type Flow = { blocks: string[]; views: { id: string; title: string }[] };
type Ctx = { p: Json; r: Json; o: PrintOpts; names: string[] };

function summaryBlocks(n: string, items: Json[]): string[] {
  const c = counts(items);
  const lead = !items.length ? "No checks in this view." : c.fail ? `${c.fail} of ${c.total} check${c.total === 1 ? "" : "s"} fail${c.fail === 1 ? "s" : ""}.`
    : c.attention ? `All ${c.total} checks pass; ${c.attention} need${c.attention === 1 ? "s" : ""} attention.` : `All ${c.total} check${c.total === 1 ? "" : "s"} pass.`;
  const pills = `<span class="pc ok">${c.pass} pass</span>${c.attention ? `<span class="pc att">${c.attention} attention</span>` : ""}${c.fail ? `<span class="pc fail">${c.fail} fail</span>` : ""}${c.review ? `<span class="pc rev">${c.review} review</span>` : ""}`;
  const out = [`<div class="pblk patom psumh" data-k="h"><h4>${n}  Summary of checks</h4><p class="psumv ${c.fail ? "fail" : c.attention ? "att" : "ok"}">${lead}</p>${items.length ? `<div class="pcs">${pills}</div>` : ""}</div>`];
  if (!items.length) return out;
  const order: Record<string, number> = { fail: 0, attention: 1, review: 2, pass: 3 };
  const rows = [...items].sort((a, b) => (order[a.status] ?? 9) - (order[b.status] ?? 9)).map((it, i) => {
    const u = utilisation(it);
    const bar = u === null ? `<td class="ub"></td>` : `<td class="ub"><span class="ubar ${esc(it.status)}"><i style="width:${Math.min(100, (u / 1.5) * 100).toFixed(1)}%"></i><b style="left:${(100 / 1.5).toFixed(2)}%"></b></span><span class="uv">${u.toFixed(2)}</span></td>`;
    return `<tr class="${esc(it.status)}"><td class="nn">${i + 1}</td><td>${esc(tidy(it.check))}${it.note ? `<div class="pnote">${esc(tidy(it.note))}</div>` : ""}</td><td class="n">${esc(tidy(it.value))}</td><td class="n">${esc(tidy(it.criterion))}</td>${bar}<td>${badge(it.status)}</td><td class="ref">${esc(it.reference ?? "")}</td></tr>`;
  }).join("");
  out.push(`<div class="pblk ptab psum" data-k="tab"><table class="pt pck"><thead><tr><th class="nn">#</th><th>Check</th><th class="n">Value</th><th class="n">Limit</th><th class="ub">Utilisation</th><th>Status</th><th>Reference</th></tr></thead><tbody>${rows}</tbody></table></div>`);
  return out;
}

function calcBlocks(n: string, traces: Trace[], ctx: Ctx): string[] {
  const out: string[] = [];
  const list = traces.filter((t) => t.caseIdx === null || !ctx.o.cases || ctx.o.cases.includes(t.caseIdx));
  if (!list.length) return out;
  out.push(`<div class="pblk ph3" data-k="h"><h3>${n}  How it is calculated</h3><p class="prtext">Each step: the formula, the same formula with the numbers put in, and the result with its unit, from the calculation records of the last run.</p></div>`);
  list.forEach((t, k) => {
    const tr = t.trace, caseName = t.caseIdx !== null ? ctx.names[t.caseIdx] ?? `Case ${t.caseIdx + 1}` : "";
    out.push(`<div class="pblk ph4" data-k="h"><h4>${n}.${k + 1}  ${esc(modTitle(tr.module))}${caseName ? ` – ${esc(caseName)}` : ""}</h4><p class="pmeth">${esc(tr.method ?? "")}</p></div>`);
    const steps: Json[] = tr.steps ?? [];
    const rows = [...new Set(steps.map((s) => s.row))];
    const word = ROW_WORD.find(([m]) => tr.module === m || tr.module.startsWith(m + "."))?.[1] ?? "Row";
    let i = 0;
    for (const row of rows) {
      if (rows.length > 1) out.push(`<div class="pblk prow" data-k="h"><b>${row == null ? "General" : `${word} ${Number(row) + 1}`}</b></div>`);
      for (const s of steps.filter((x) => x.row === row)) {
        i++;
        const L = stepLines(s);
        out.push(`<div class="pblk patom pstep" data-k="atom"><div class="psn"><span class="sn">${n}.${k + 1}.${i}</span>${esc(s.name)}</div>`
          + `<div class="mline"><span class="lbl">Formula</span><span class="mx">${L.formula}</span></div>`
          + (L.values ? `<div class="mline subst"><span class="lbl">${L.where ? "With" : "Values"}</span><span class="mx">${L.values} <span class="res">${L.implicit ? "⇒ " : "= "}${L.result}</span></span></div>`
            : `<div class="mline subst"><span class="lbl">Result</span><span class="mx">${s.symbol ? tex(String(s.symbol)) ?? esc(s.symbol) : esc(s.name)} <span class="res">= ${L.result}</span></span></div>`)
          + (s.note ? `<p class="pref">${esc(s.note)}</p>` : "") + `</div>`);
      }
    }
    if (tr.references?.length) out.push(`<div class="pblk patom" data-k="atom"><p class="pref">Ref. ${esc((tr.references as string[]).join("; "))}</p></div>`);
  });
  return out;
}

function inputsBlocks(n: string, rows: [string, string, string, string][]): string[] {
  if (!rows.length) return [];
  const body = rows.map(([g, l, v, u]) => `<tr><td class="g">${esc(g)}</td><td>${esc(l)}</td><td class="n">${esc(v || "–")}</td><td>${esc(u)}</td></tr>`).join("");
  return [`<div class="pblk ph3" data-k="h"><h3>${n}  Inputs</h3></div>`,
    `<div class="pblk ptab" data-k="tab"><table class="pt pin"><thead><tr><th>Group</th><th>Input</th><th class="n">Value</th><th>Unit</th></tr></thead><tbody>${body}</tbody></table></div>`];
}

/** One view's sections. `num` is the view's number in a whole-project printout ("" for one view). */
export function viewBlocks(h: Harvest, ctx: Ctx, num: string, brk: boolean): string[] {
  const id = h.view, o = ctx.o;
  const pre = num ? `${num}.` : "";
  let k = 0;
  const sec = () => `${pre}${++k}`;
  const title = viewTitle(id);
  const out: string[] = [];
  const checks = caseFilter(viewChecks(ctx.r, id), ctx.names, o.cases);
  out.push(`<div class="pblk pvh${brk ? " brk" : ""}" data-k="h" data-anchor="${esc(id)}"><h2>${num ? `${num}  ` : ""}${esc(title)}</h2></div>`);
  if (!ctx.r) out.push(`<div class="pblk patom" data-k="atom"><p class="prtext">Not run yet: run the analysis (F9) to print results, checks and calculations.</p></div>`);
  if (o.summary && ctx.r) out.push(...summaryBlocks(sec(), checks));
  if (o.inputs) out.push(...inputsBlocks(sec(), h.inputs));
  if (o.results && h.blocks.length) {
    out.push(`<div class="pblk ph3" data-k="h"><h3>${sec()}  Results</h3></div>`);
    out.push(...h.blocks);
  }
  if (o.calc && ctx.r) out.push(...calcBlocks(sec(), viewTraces(ctx.r, id), ctx));
  return out.map((b) => b.replace('class="pblk', `data-view="${esc(id)}" class="pblk`));
}
/** Whether a harvested view has anything to print (whole project: the views with results). */
export const hasContent = (h: Harvest, r: Json) => !!r && (h.blocks.length > 0 || viewChecks(r, h.view).length > 0 || viewTraces(r, h.view).length > 0);

export function buildFlow(hs: Harvest[], p: Json, r: Json, o: PrintOpts): Flow {
  const ctx: Ctx = { p, r, o, names: caseNames(r, p) };
  const blocks: string[] = [];
  const views = hs.map((h) => ({ id: h.view, title: viewTitle(h.view) }));
  if (o.scope === "project") {
    const rows = views.map((v, i) => `<tr><td class="nn">${i + 1}</td><td>${esc(v.title)}</td><td class="n" data-toc="${esc(v.id)}">–</td></tr>`).join("");
    blocks.push(`<div data-view="" class="pblk pvh" data-k="h"><h2>Contents</h2></div>`,
      `<div data-view="" class="pblk ptab ptoc" data-k="tab"><table class="pt toc"><thead><tr><th class="nn">#</th><th>View</th><th class="n">Page</th></tr></thead><tbody>${rows}</tbody></table></div>`);
  }
  hs.forEach((h, i) => blocks.push(...viewBlocks(h, ctx, o.scope === "project" ? String(i + 1) : "", o.scope === "project")));
  return { blocks, views };
}

// ------------------------------------------------------------------ the document: CSS, title block, sheets
export const LOGO = `<svg viewBox="0 0 256 256" xmlns="http://www.w3.org/2000/svg" aria-label="CentriForge"><defs><linearGradient id="cfpl" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#E6F0FC"/></linearGradient></defs><rect x="8" y="8" width="240" height="240" rx="56" fill="url(#cfpl)" stroke="#C7D9F2" stroke-width="4"/><circle cx="128" cy="128" r="92" fill="#9CC2F7" stroke="#2F6FCF" stroke-width="11"/><path d="M128.0 94.0Q108.8 66.7 50.0 79.2M154.6 106.8Q164.0 74.7 117.5 36.6M161.1 135.6Q192.1 122.9 192.9 62.8M142.8 158.6Q171.9 174.9 219.4 138.1M113.2 158.6Q118.7 191.6 177.1 205.8M94.9 135.6Q72.5 160.4 97.8 214.9M101.4 106.8Q68.1 104.8 41.2 158.6" fill="none" stroke="#2F6FCF" stroke-width="11" stroke-linecap="round"/><circle cx="128" cy="128" r="34" fill="#FFFFFF" stroke="#2F6FCF" stroke-width="11"/><path d="M128 113l15 15-15 15-15-15z" fill="#F2B233"/></svg>`;

function titleBlock(t: TitleData, title: string) {
  const f = (lbl: string, v: string, cls = "", span = 1) => `<div class="ptbf ${cls}"${span > 1 ? ` style="grid-column:span ${span}"` : ""}><small>${lbl}</small><span>${esc(v || "–")}</span></div>`;
  return `<div class="ptb"><div class="ptblogo">${LOGO}<b>${esc(t.company || "CentriForge")}</b></div>`
    + f("Project", t.project, "", 3) + f("Document no.", t.docNo, "end")
    + `<div class="ptbf" style="grid-column:span 3"><small>Title</small><span>${esc(title)}</span></div>` + f("Rev", t.rev, "end")
    + f("Prepared", t.prepared) + f("Checked", t.checked) + f("Approved", t.approved) + f("Date", t.date, "end")
    + f("Client", t.client, "last", 2) + f("Software", `CentriForge ${t.version}`, "last") + `<div class="ptbf last end"><small>Sheet</small><span class="pgn">1 of 1</span></div></div>`;
}

export function printCss(o: PrintOpts) {
  const [w, h] = sheetMM(o);
  return `@page { size: ${o.paper} ${o.orient}; margin: 0 }
:root { --pw: ${w}mm; --ph: ${h}mm; --bw: ${w - 33}mm; --pg: #fff; --ink: #1B2733; --ink2: #33404F; --ink3: #3B4859; --mut: #5B6878; --rule: #C9CFD8; --grid: #E6E9EE; --head: #F2F4F7;
  --okbg: #DDF2E5; --okfg: #1F7A4D; --okln: #9FD4B5; --erbg: #FBE3E0; --erfg: #9B2C2C; --erln: #EDA9A1; --wabg: #FFF1D6; --wafg: #8A5A00; --waln: #E9C98A; --blue: #0B5CAD;
  --sans: "IBM Plex Sans", "Segoe UI", Arial, sans-serif; --mono: "IBM Plex Mono", Consolas, monospace; --math: "KaTeX_Main", "Cambria Math", "Times New Roman", serif; }
:root.dark { --pg: #101823; --ink: #E6EDF5; --ink2: #C9D3DF; --ink3: #B8C4D2; --mut: #8D9AAB; --rule: #2F4157; --grid: #223041; --head: #16212E;
  --okbg: #133624; --okfg: #7FD6A6; --okln: #2B6B47; --erbg: #3A1A1A; --erfg: #F2A097; --erln: #7A3330; --wabg: #3A2B10; --wafg: #F0B450; --waln: #6B5020; --blue: #4C9BEA; }
html, body { margin: 0; padding: 0; }
body { background: #8C96A3; font-family: var(--sans); -webkit-print-color-adjust: exact; print-color-adjust: exact; }
:root.dark body, body.sdark { background: #2A3442; }
#pages { display: flex; flex-direction: column; align-items: center; gap: 14px; padding: 14px 10px 30px; }
#flow { position: absolute; left: -20000px; top: 0; width: var(--bw); visibility: hidden; }
.ppage { position: relative; width: var(--pw); height: var(--ph); background: var(--pg); color: var(--ink); overflow: hidden; box-shadow: 0 2px 10px rgba(0,0,0,.35); flex: none; }
@media print { body { background: none !important; zoom: 1 !important; } #pages { display: block; padding: 0; } .ppage { box-shadow: none; break-after: page; page-break-after: always; } .ppage:last-child { break-after: auto; page-break-after: auto; } #flow { display: none; } }
.pin { position: absolute; left: 18mm; top: 15mm; right: 15mm; bottom: 10mm; display: flex; flex-direction: column; }
.ptb { display: grid; grid-template-columns: 1.3fr repeat(4, 1fr); grid-template-rows: repeat(4, 1fr); border: 1px solid var(--ink); font-size: 10.5px; height: 31mm; flex: none; }
.ptblogo { grid-row: span 4; display: flex; align-items: center; justify-content: center; gap: 5px; border-right: 1px solid var(--ink); padding: 4px; text-align: center; flex-direction: column; min-width: 0; }
.ptblogo svg { width: 13mm; height: 13mm; }
.ptblogo b { font-size: 10.5px; letter-spacing: .04em; text-transform: uppercase; max-width: 100%; overflow: hidden; text-overflow: ellipsis; }
.ptbf { border-right: 1px solid var(--ink); border-bottom: 1px solid var(--ink); padding: 1px 6px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; min-width: 0; }
.ptbf span { display: block; overflow: hidden; text-overflow: ellipsis; }
.ptbf small { display: block; font: 600 8px var(--mono); letter-spacing: .08em; text-transform: uppercase; color: var(--mut); }
.ptbf.last { border-bottom: 0; } .ptbf.end { border-right: 0; }
.ppage .pbody { flex: 1 1 auto; min-height: 0; overflow: hidden; margin-top: 3mm; }
@media screen { .ppage .pbody { overflow: visible; } }   /* the preview zoom rounds row heights up by a pixel or two; on paper they fit */
.pcfoot { display: flex; justify-content: space-between; border-top: 1px solid var(--rule); padding-top: 4px; font-size: 9px; color: var(--mut); height: 6mm; flex: none; box-sizing: border-box; }
.pbody { font-size: 10.5px; color: var(--ink); line-height: 1.35; }
.pblk { display: flow-root; padding-top: 5px; }
.pblk h2 { margin: 0; font-size: 16px; font-weight: 700; color: var(--ink); padding: 2px 0 4px; border-bottom: 2px solid var(--blue); }
.pblk h3 { margin: 4px 0 0; font-size: 13px; font-weight: 700; border-bottom: 1.5px solid var(--ink); padding-bottom: 3px; }
.pblk h4 { margin: 0; font: 600 10px var(--mono); letter-spacing: .1em; text-transform: uppercase; color: var(--ink2); }
.ph4 { padding-top: 9px; } .ph4 h4 { text-transform: none; letter-spacing: .02em; font-size: 11px; }
.pmeth { margin: 1px 0 0; font-size: 9.5px; color: var(--mut); }
.prow b { font: 600 9px var(--mono); letter-spacing: .08em; text-transform: uppercase; color: var(--blue); }
.prtext { font-size: 10.5px; line-height: 1.45; color: var(--ink); margin: 3px 0 0; }
.psumh { border: 1px solid var(--rule); border-bottom: 0; padding: 6px 8px 2px; margin-top: 5px; display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 12px; }
.psumh h4 { flex: 1 0 100%; }
.psumv { margin: 0; font-weight: 600; font-size: 11.5px; } .psumv.fail { color: var(--erfg); } .psumv.att { color: var(--wafg); } .psumv.ok { color: var(--okfg); }
.pcs { display: flex; gap: 6px; margin-left: auto; } .pc { font: 600 8.5px var(--mono); letter-spacing: .06em; text-transform: uppercase; padding: 0 5px; border: 1px solid var(--rule); border-radius: 3px; color: var(--ink3); }
.pc.ok { color: var(--okfg); border-color: var(--okln); } .pc.fail { color: var(--erfg); border-color: var(--erln); } .pc.att { color: var(--wafg); border-color: var(--waln); }
.psum { padding-top: 0; } .psum table { border: 1px solid var(--rule); border-top: 0; }
.pcap { font: 600 9.5px var(--mono); letter-spacing: .06em; text-transform: uppercase; color: var(--ink2); padding: 2px 0 3px; }
.pcap small { font: 400 9.5px var(--sans); letter-spacing: 0; text-transform: none; color: var(--mut); }
table.pt { width: 100%; border-collapse: collapse; font-size: 9.5px; font-variant-numeric: tabular-nums; }
table.pt th { font: 600 8.5px var(--sans); color: var(--ink2); text-align: left; padding: 2px 4px; border-bottom: 1px solid var(--ink3); background: var(--head); vertical-align: bottom; }
table.pt td { padding: 1.5px 4px; border-top: 1px solid var(--grid); vertical-align: top; color: var(--ink); }
table.pt tr { break-inside: avoid; }
table.pt .n, table.pt td.r, table.pt th.r { text-align: right; } table.pt td.n { font-family: var(--mono); font-size: 9px; white-space: nowrap; }
table.pt.kit thead tr.un th { font: 400 8px var(--mono); color: var(--mut); background: var(--head); border-bottom: 1px solid var(--ink3); }
table.pt.kit thead tr:first-child th { border-bottom: 0; }
table.pt td.nn, table.pt th.nn { font-family: var(--mono); color: var(--mut); width: 20px; }
table.pt td.g { color: var(--mut); width: 22%; }
table.pt td.ref { color: var(--mut); font-size: 8.5px; width: 22%; }
table.pt tr.fail td, table.pt tr.bad td { background: color-mix(in srgb, var(--erbg) 55%, transparent); }
table.pt tr.attention td, table.pt tr.att td { background: color-mix(in srgb, var(--wabg) 55%, transparent); }
table.pt tr.sel td { background: none; }
table.pt .kmg, table.pt .status { font: 600 8.5px var(--mono); }
table.pt .kmg.ok { color: var(--okfg); } table.pt .kmg.fail { color: var(--erfg); } table.pt .kmg.att { color: var(--wafg); }
table.pt .muted, table.pt .small { color: var(--mut); font-size: 8.5px; }
table.pck th.ub, table.pck td.ub { width: 80px; white-space: nowrap; }
table.pck td:nth-child(2) { width: 34%; } table.pck td.n { white-space: normal; } table.pck td.n:nth-child(3) { white-space: nowrap; } table.pck td.ref { width: 17%; }
.ubar { display: inline-block; position: relative; width: 50px; height: 7px; background: var(--grid); vertical-align: middle; border-radius: 1px; }
.ubar i { position: absolute; left: 0; top: 0; bottom: 0; background: var(--okfg); border-radius: 1px; }
.ubar.attention i { background: var(--wafg); } .ubar.fail i { background: var(--erfg); } .ubar.review i { background: var(--mut); }
.ubar b { position: absolute; top: -2px; bottom: -2px; width: 1px; background: var(--ink); }
.uv { font: 500 9px var(--mono); margin-left: 4px; color: var(--ink2); }
.badge { font: 600 8.5px var(--mono); letter-spacing: .05em; padding: 0 4px; border-radius: 3px; white-space: nowrap; border: 1px solid var(--rule); }
.badge.pass { background: var(--okbg); color: var(--okfg); border-color: var(--okln); } .badge.fail { background: var(--erbg); color: var(--erfg); border-color: var(--erln); }
.badge.attention { background: var(--wabg); color: var(--wafg); border-color: var(--waln); } .badge.review { color: var(--mut); }
.pnote { color: var(--mut); font-size: 8.5px; }
.pkpi { display: grid; grid-template-columns: repeat(auto-fill, minmax(30mm, 1fr)); border: 1px solid var(--rule); margin-top: 5px; padding: 0; }
.pkpi > div { padding: 3px 6px; border-right: 1px solid var(--grid); border-bottom: 1px solid var(--grid); }
.pkpi .l { display: block; font: 500 8px var(--mono); letter-spacing: .06em; text-transform: uppercase; color: var(--mut); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pkpi b { font: 600 12px var(--sans); font-variant-numeric: tabular-nums; } .pkpi small { color: var(--mut); font-size: 9px; } .pkpi em { display: block; font-style: normal; font-size: 8.5px; color: var(--mut); }
.pfig .psvg { width: 100%; margin: 0 auto; } body.fullcharts .pfig .psvg { max-width: none !important; }
.pfig .psvg svg { display: block; width: 100%; height: auto; max-height: 150mm; }
:root:not(.dark) .pfig .psvg.darksrc > * { filter: invert(.93) hue-rotate(180deg); }
:root.dark .pfig .psvg.lightsrc > * { filter: invert(.9) hue-rotate(180deg); }
.plg { display: flex; flex-wrap: wrap; gap: 2px 12px; font-size: 9px; color: var(--ink3); padding: 0 0 3px; }
.plg .li { display: inline-flex; align-items: center; gap: 4px; }
.plg i { display: inline-block; width: 14px; height: 0; border-top: 2px solid var(--c, var(--ink)); }
.plg i.da { border-top-style: dashed; } .plg i.do { border-top-style: dotted; } .plg i.bd { height: 6px; border: 0; background: var(--c); opacity: .3; }
.plg i.dm, .plg i.dot, .plg i.tg { width: 6px; height: 6px; border: 1.5px solid var(--c); border-radius: 50%; } .plg i.dm { transform: rotate(45deg); border-radius: 0; background: var(--c); }
.pstep { padding-top: 6px; }
.psn { font-size: 10.5px; font-weight: 600; color: var(--ink); padding: 0 0 1px; } .psn .sn { font: 500 9px var(--mono); color: var(--mut); margin-right: 8px; }
.mline { display: flex; align-items: baseline; gap: 4px 10px; min-height: 18px; padding: 1px 4px; flex-wrap: wrap; }
.mline .lbl { font: 500 8.5px var(--mono); letter-spacing: .08em; text-transform: uppercase; color: var(--mut); width: 64px; flex: none; }
.mline .mx { min-width: 0; max-width: calc(100% - 74px); overflow: hidden; } .mline .katex { font-size: 1.12em; color: var(--ink); }
.mline.subst .katex { color: var(--ink3); }
.mline .res { font-weight: 700; color: var(--ink); white-space: nowrap; font-size: 11px; margin-left: 8px; }
.pref { font-size: 9px; color: var(--mut); margin: 1px 0 0 78px; }
table.toc td { font-size: 11px; padding: 3px 4px; } table.toc td.n { font-size: 11px; }
.pt .katex { font-size: 1em; }
`;
}

const docHtml = (o: PrintOpts, css: string, fonts: string, body: string, dark: boolean) =>
  `<!doctype html><html lang="en" class="${dark ? "dark" : ""}"><head><meta charset="utf-8"><title>CentriForge print</title><style>${fonts}</style><style>${css}</style></head>`
  + `<body class="${o.fullCharts ? "fullcharts" : ""}${isDark() ? " sdark" : ""}">${body}</body></html>`;

/** @font-face rules and the KaTeX styles of the window, with their font URLs made absolute (path from the server root). */
export function fontCss(): string {
  const out: string[] = [];
  for (const sh of [...document.styleSheets]) {
    let rules: CSSRuleList;
    try { rules = sh.cssRules; } catch { continue; }
    const base = sh.href ?? location.href;
    for (const r of [...rules]) {
      const t = r.cssText;
      if (r instanceof CSSFontFaceRule || (r instanceof CSSStyleRule && r.selectorText.includes("katex"))) {
        out.push(t.replace(/url\((["']?)([^"')]+)\1\)/g, (_m, _q, u: string) => (u.startsWith("data:") ? `url("${u}")` : `url("${new URL(u, base).pathname}")`)));
      }
    }
  }
  return out.join("\n");
}

// ------------------------------------------------------------------ pagination
type Piece = { el: HTMLElement; rows?: [number, number]; cont?: boolean; h: number; head: boolean };
/** Lay the flow into sheets in the iframe document `d`; returns the number of sheets. */
export function paginate(d: Document, _flow: Flow, t: TitleData, docTitle: string): number {
  const flowEl = d.getElementById("flow")!, pages = d.getElementById("pages")!;
  pages.innerHTML = "";
  const sheet = (title: string) => {
    const pg = d.createElement("div");
    pg.className = "ppage";
    pg.innerHTML = `<div class="pin">${titleBlock(t, title)}<div class="pbody"></div><div class="pcfoot"><span>${esc(t.docNo || t.project)} · Rev ${esc(t.rev)}</span><span>Page <span class="pgn">1 of 1</span></span><span>CentriForge ${esc(t.version)}</span></div></div>`;
    return pg;
  };
  // capacity of a sheet body
  const probe = sheet(""); pages.appendChild(probe);
  const H0 = (probe.querySelector(".pbody") as HTMLElement).clientHeight - 2;
  probe.remove();
  // fix the column widths of tables so that their parts line up on every sheet (all widths read first, then all set:
  // one layout of the flow instead of one per table), then measure every block
  const els = [...flowEl.children] as HTMLElement[];
  const fixed = els.map((el) => {
    if ((el.dataset.k ?? "atom") !== "tab") return null;
    const ref = el.querySelector("table")?.tBodies[0]?.rows[0];
    return ref && ![...ref.cells].some((c) => c.colSpan > 1) ? [...ref.cells].map((c) => c.getBoundingClientRect().width) : null;
  });
  els.forEach((el, i) => {
    const ws = fixed[i]; if (!ws) return;
    const tb = el.querySelector("table") as HTMLTableElement;
    const cg = d.createElement("colgroup"); cg.innerHTML = ws.map((w) => `<col style="width:${w.toFixed(2)}px">`).join("");
    tb.insertBefore(cg, tb.firstChild); tb.style.tableLayout = "fixed";
  });
  type M = { el: HTMLElement; k: string; h: number; cap?: number; thead?: number; rows?: number[]; brk: boolean };
  const outer = (el: HTMLElement) => { const cs = getComputedStyle(el); return el.offsetHeight + (parseFloat(cs.marginTop) || 0) + (parseFloat(cs.marginBottom) || 0); };
  const ms: M[] = els.map((el) => {
    const k = el.dataset.k ?? "atom", brk = el.classList.contains("brk");
    if (k !== "tab") return { el, k, h: outer(el), brk };
    const tb = el.querySelector("table") as HTMLTableElement;
    const rows = [...(tb.tBodies[0]?.rows ?? [])].map((r) => r.getBoundingClientRect().height);
    const th = tb.tHead?.getBoundingClientRect().height ?? 0;
    const cap = outer(el) - tb.getBoundingClientRect().height;
    return { el, k, h: outer(el), cap, thead: th, rows, brk };
  });
  // pack and build; a sheet that still runs over (rounding of table rows) is laid out again with a little less room
  const layout = (H: number) => {
  pages.innerHTML = "";
    const plan: Piece[][] = [[]];
    let used = 0;
    const cur = () => plan[plan.length - 1];
    const newSheet = () => {
      // headings go with what follows them (unless the sheet holds nothing else)
      const c = cur();
      let j = c.length;
      while (j > 0 && c[j - 1].head) j--;
      const move = j > 0 ? c.splice(j) : [];
      plan.push(move); used = move.reduce((a, p) => a + p.h, 0);
    };
    for (const m of ms) {
      if (m.brk && (cur().length)) { plan.push([]); used = 0; }
      if (m.k === "h" || m.k === "atom") {
        if (used + m.h > H && cur().some((p) => !p.head)) newSheet();
        if (m.h > H) m.el.querySelectorAll<SVGElement>(".psvg svg").forEach((s) => { s.style.maxHeight = `${Math.max(60, H - (m.h - s.getBoundingClientRect().height) - 6)}px`; });
        cur().push({ el: m.el, h: Math.min(m.h, H), head: m.k === "h" }); used += Math.min(m.h, H); continue;
      }
      const rows = m.rows!, n = rows.length, cap = m.cap ?? 0, th = m.thead ?? 0;
      let r = 0;
      while (r < n) {
        if (used + cap + th + rows[r] + 2 > H && cur().some((p) => !p.head)) newSheet();
        let k = 0, hsum = cap + th + 2;
        while (r + k < n && (used + hsum + rows[r + k] <= H || k === 0)) { hsum += rows[r + k]; k++; }
        cur().push({ el: m.el, rows: [r, r + k], cont: r > 0, h: hsum, head: false });
        used += hsum; r += k;
        if (r < n) { plan.push([]); used = 0; }
      }
    }
    if (!cur().length && plan.length > 1) plan.pop();
    // build the sheets
    const anchors: Record<string, number> = {};
    plan.forEach((pieces, i) => {
      const v = pieces.find((p) => p.el.dataset.view !== undefined)?.el.dataset.view ?? "";
      const pg = sheet(t.title || (v ? `${viewTitle(v)} – ${docTitle}` : docTitle));
      const body = pg.querySelector(".pbody")!;
      for (const p of pieces) {
        const c = p.el.cloneNode(true) as HTMLElement;
        if (p.rows) {
          const tb = c.querySelector("table")!;
          [...tb.tBodies[0].rows].forEach((row, j) => { if (j < p.rows![0] || j >= p.rows![1]) row.remove(); });
          if (p.cont) { const cap = c.querySelector(".pcap"); if (cap) cap.textContent += " (continued)"; c.classList.add("cont"); }
        }
        const a = c.dataset.anchor; if (a && anchors[a] === undefined) anchors[a] = i + 1;
        body.appendChild(c);
      }
      pages.appendChild(pg);
    });
    return { plan, anchors, over: Math.max(0, ...[...pages.querySelectorAll<HTMLElement>(".pbody")].map((b) => b.scrollHeight - b.clientHeight)) };
  };
  let L = layout(H0);
  for (let k = 0; k < 3 && L.over > 1; k++) L = layout(H0 - 4 - 6 * (k + 1) - L.over);
  const { plan, anchors } = L;
  const N = plan.length;
  [...pages.querySelectorAll(".ppage")].forEach((pg, i) => pg.querySelectorAll(".pgn").forEach((s) => { s.textContent = `${i + 1} of ${N}`; }));
  pages.querySelectorAll<HTMLElement>("[data-toc]").forEach((td) => { td.textContent = anchors[td.dataset.toc!] ? String(anchors[td.dataset.toc!]) : "–"; });
  flowEl.style.display = "none";   // laid out into the sheets: no longer laid out itself (the preview zoom lays out the sheets alone)
  return N;
}

/** The document (flow only) to load into the preview iframe; paginate() then lays it into sheets. */
export function flowDoc(flow: Flow, o: PrintOpts, dark: boolean) {
  return docHtml(o, printCss(o), fontCss(), `<div id="pages"></div><div id="flow" class="pbody">${flow.blocks.join("")}</div>`, dark);
}
/** The paginated document for the PDF: the sheets alone (no flow, no preview zoom). */
export function sheetsDoc(d: Document): string {
  const c = d.documentElement.cloneNode(true) as HTMLElement;
  c.querySelector("#flow")?.remove();
  (c.querySelector("body") as HTMLElement | null)?.style.removeProperty("zoom");
  return "<!doctype html>" + c.outerHTML;
}
