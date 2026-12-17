// 0.7.7: "Open in Datum Schema" - writes the compressor train as a Datum Schema process flow diagram (.dschema, the
// server's datum/schema.py) and opens it in Datum Schema; when the app is not there, the file is saved in the hand-off folder.
import { useState } from "react";
import type { Json } from "../api";
import { toast } from "../files";
import { caseLabelOf } from "../pages/casebook";

/** The case names the server knows the project's cases by (case book labels, else the operating cases). */
export function schemaCases(project: Json): string[] {
  const bundles: Json[] = project?.case_book?.bundles ?? [];
  const names = bundles.length ? bundles.flatMap((b) => (b.cases ?? []).map(caseLabelOf)) : (project?.cases ?? []).map((c: Json) => String(c.name));
  return [...new Set(names.filter(Boolean) as string[])];
}

export async function openInSchema(project: Json, kase?: string): Promise<Json> {
  const res = await fetch("/api/datum/schema", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ project, case: kase || null, all: !kase }),
  });
  const j = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof j.detail === "string" ? j.detail : `${res.status} ${res.statusText}`);
  return j;
}

/** The control: an optional case choice (all cases, the design case active, or one case) and the button. */
export function OpenInSchema({ project, pick = false }: { project: Json; pick?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [kase, setKase] = useState("");
  const cases = pick ? schemaCases(project) : [];
  const go = async () => {
    setBusy(true);
    try {
      const r = await openInSchema(project, kase || undefined);
      const file = String(r.path ?? "").split(/[\\/]/).pop();
      toast(r.opened ? { text: "Opened in Datum Schema", path: r.path } : { text: `Saved ${file} – open it in Datum Schema`, path: r.path });
    } catch (e) {
      toast({ text: `Datum Schema: ${(e as Error).message}`, error: true });
    } finally { setBusy(false); }
  };
  return (
    <span className="kschema" style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
      {cases.length > 1 && <select aria-label="Cases to send to Datum Schema" value={kase} onChange={(e) => setKase(e.target.value)} disabled={busy}
        title="All cases (the design case active) or one case">
        <option value="">All cases</option>{cases.map((c) => <option key={c} value={c}>{c}</option>)}</select>}
      <button className="kbtn" data-testid="open-schema" disabled={busy || !project}
        title="The compressor train as a process flow diagram in Datum Schema: scrubbers, sections, coolers, anti-surge loops, driver; stream and equipment data per case"
        onClick={go}>{busy ? "WRITING…" : "OPEN IN DATUM SCHEMA"}</button>
    </span>
  );
}
