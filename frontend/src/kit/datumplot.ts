// CentriForge 0.7.7: "Datum Plot" on every chart. The chart as the window draws it (the chart spec and the user's own chart
// edits, the same request the chart engine draws from) goes to the backend, which writes a Datum Plot document (.dplot,
// backend/compsuite/datum/plot.py) and opens it in Datum Plot. A one-way copy: nothing comes back.
import type { Json } from "../api";
import { toast } from "../files";
import { store } from "../store";

/** What the chart draws: {spec: {data, layout}, opts} (see components/Plot). */
export type ChartCopy = { spec: Json; opts: Json };

const text = (n: Element | null | undefined) => (n?.firstChild?.textContent ?? n?.textContent ?? "").replace(/\s+/g, " ").trim();

/** The page a chart is on, as the window names it: the page title and the open in-page tab ("Lateral › Stability"). */
export function pageOf(el: Element | null): string {
  const pg = el?.closest(".kpg");
  const title = text(pg?.querySelector(".kphd h1"));
  const tab = text(pg?.querySelector(".kptabs [aria-selected='true']"));
  return [title, tab].filter(Boolean).join(" › ") || store.get().page || "";
}

/** Send the chart to Datum Plot; the reply ({app, path, opened}) is shown as a note. */
export async function toDatumPlot(chart: ChartCopy, title: string, sub: string, el: Element | null): Promise<void> {
  const body = { chart: { ...chart, title, sub, page: pageOf(el), project: store.get().project?.name ?? "" } };
  try {
    const r = await fetch("/api/datum/plot", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : r.statusText);
    toast(j.opened ? { text: `Opened in ${j.app}: ${title || "chart"}`, path: j.path }
      : { text: `Saved for ${j.app}: open the file in ${j.app}`, path: j.path });
  } catch (e) {
    toast({ text: `Datum Plot: ${(e as Error).message}`, error: true });
  }
}
