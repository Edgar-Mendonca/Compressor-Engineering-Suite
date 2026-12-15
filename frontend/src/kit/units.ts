// 0.7.2 page kit: SI / US units. Values are stored in SI; the kit converts what it shows. The unit system is the project's
// existing one (project.datasheet.units, also used by the Performance datasheet and shown in the status bar).
import type { Json } from "../api";

export type System = "SI" | "US";

/** SI unit -> [US unit, factor, offset]: us = si * factor + offset. Units not listed stay as they are in both systems. */
const US: Record<string, [string, number, number]> = {
  "bar(a)": ["psia", 14.5038, 0], bara: ["psia", 14.5038, 0], "bar(g)": ["psig", 14.5038, 0], barg: ["psig", 14.5038, 0], bar: ["psi", 14.5038, 0],
  "°C": ["°F", 1.8, 32], K: ["°R", 1.8, 0], "Δ°C": ["Δ°F", 1.8, 0],
  "kg/kmol": ["lb/lbmol", 1, 0], "m³/h": ["ACFM", 0.588578, 0], "Am³/h": ["ACFM", 0.588578, 0], "m³/s": ["ACFM", 2118.88, 0],
  "kg/s": ["lb/min", 132.277, 0], "kg/h": ["lb/h", 2.20462, 0], "g/s": ["lb/h", 7.93664, 0],
  "kJ/kg": ["ft·lbf/lb", 334.553, 0], kW: ["hp", 1.34102, 0], MW: ["hp", 1341.02, 0],
  mm: ["in", 1 / 25.4, 0], m: ["ft", 3.28084, 0], "µm": ["mil", 1 / 25.4, 0], "m/s": ["ft/s", 3.28084, 0],
  kg: ["lb", 2.20462, 0], "kg·m²": ["lb·in²", 3417.17, 0], MPa: ["ksi", 0.145038, 0], GPa: ["Msi", 0.145038, 0],
  "kg/m³": ["lb/ft³", 0.062428, 0], kN: ["lbf", 224.809, 0], N: ["lbf", 0.224809, 0], "N/m": ["lbf/in", 0.00571015, 0],
  "MN/m": ["lbf/in", 5710.15, 0], "Nm³/h": ["SCFM", 0.6219, 0], "NL/min": ["SCFM", 0.0373, 0],
};

/** Digits to add when a unit converts to a smaller number (mm -> in). */
const EXTRA: Record<string, number> = { mm: 2, "µm": 1, MPa: 1, m: 0, "kg/kmol": 0 };

export const systemOf = (project: Json): System => (project?.datasheet?.units === "US" ? "US" : "SI");

/** The unit shown for an SI unit. */
export const unitIn = (unit: string, sys: System) => (sys === "US" && US[unit] ? US[unit][0] : unit);
/** An SI value in the unit shown. */
export const toShown = (v: number, unit: string, sys: System) => (sys === "US" && US[unit] ? v * US[unit][1] + US[unit][2] : v);
/** A shown value back to SI. */
export const toSI = (v: number, unit: string, sys: System) => (sys === "US" && US[unit] ? (v - US[unit][2]) / US[unit][1] : v);
/** Decimals in the unit shown. */
export const digitsIn = (nd: number, unit: string, sys: System) => (sys === "US" && US[unit] ? Math.max(0, nd + (EXTRA[unit] ?? 0)) : nd);

/** Number with fixed decimals, thin-space thousands and a true minus. "–" for nothing. */
export function kfmt(v: unknown, nd = 1): string {
  if (typeof v !== "number" || !Number.isFinite(v)) return v == null || v === "" ? "–" : String(v);
  const s = Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: nd, maximumFractionDigits: nd }).replace(/,/g, " ");
  return (v < 0 && Number(s.replace(/ /g, "")) !== 0 ? "−" : "") + s;
}
/** Parse what was typed: thin spaces, commas as thousands, a true minus. */
export function kparse(t: string): number | null {
  const x = String(t ?? "").replace(/[ \s,]/g, "").replace(/−/g, "-");
  return /^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(x) ? parseFloat(x) : null;
}
/** Value and unit as shown: [text, unit]. */
export const show = (v: unknown, unit: string, sys: System, nd = 1): [string, string] =>
  [typeof v === "number" ? kfmt(toShown(v, unit, sys), digitsIn(nd, unit, sys)) : kfmt(v, nd), unitIn(unit, sys)];
