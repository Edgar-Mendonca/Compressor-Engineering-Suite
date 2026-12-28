// Thin client for the CentriForge FastAPI backend.

export type Json = any; // eslint-disable-line @typescript-eslint/no-explicit-any

async function req(method: string, url: string, body?: unknown, signal?: AbortSignal): Promise<Json> {
  const res = await fetch(url, {
    method, signal,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const j = await res.json();
      detail = typeof j.detail === "string" ? j.detail
        : Array.isArray(j.detail) ? j.detail.map((d: { loc?: unknown[]; msg?: string }) => `${(d.loc ?? []).slice(1).join(" › ")}: ${(d.msg ?? "").replace(/^Value error, /, "")}`).join("\n")
          : JSON.stringify(j.detail ?? j);
    } catch {
      /* keep status text */
    }
    throw new Error(detail);
  }
  return res.json();
}

export const api = {
  health: () => req("GET", "/api/health"),
  appInfo: () => req("GET", "/api/app/info"),
  theory: () => req("GET", "/api/app/theory"),
  theoryPage: (id: string) => fetch(`/api/app/theory/${id}`).then((r) => (r.ok ? r.text() : Promise.reject(new Error(`${r.status}`)))),
  examples: () => req("GET", "/api/examples"),
  example: (key: string) => req("GET", `/api/examples/${key}`),
  updateCheck: (force = false) => req("GET", `/api/app/update${force ? "?force=true" : ""}`),
  updateApply: () => req("POST", "/api/app/update"),
  updateStatus: () => req("GET", "/api/app/update/status"),
  defaults: () => req("GET", "/api/defaults"),
  schema: () => req("GET", "/api/schema"),
  components: () => req("GET", "/api/components"),
  materials: () => req("GET", "/api/materials"),
  run: (project: Json, level: "full" | "fast" = "full", signal?: AbortSignal, job_id?: string) => req("POST", "/api/run", { project, level, job_id }, signal),
  runCancel: (job_id: string) => req("POST", "/api/run/cancel", { job_id }),
  inputsHash: (project: Json) => req("POST", "/api/inputs/hash", { project }),
  runStatus: (job_id: string) => req("GET", `/api/run/status/${encodeURIComponent(job_id)}`),
  thermoChart: (body: Json) => req("POST", "/api/thermo/chart", body),
  envelope: (body: Json) => req("POST", "/api/thermo/envelope", body),
  projects: () => req("GET", "/api/projects"),
  createProject: (project: Json, note: string) => req("POST", "/api/projects", { project, note }),
  updateProject: (id: number, project: Json, note: string) => req("PUT", `/api/projects/${id}`, { project, note }),
  getProject: (id: number, revision?: number) =>
    req("GET", `/api/projects/${id}${revision === undefined ? "" : `?revision=${revision}`}`),
  revisions: (id: number) => req("GET", `/api/projects/${id}/revisions`),
  runSaved: (id: number) => req("POST", `/api/projects/${id}/run?level=full`),
  history: (id: number) => req("GET", `/api/projects/${id}/history`),
  metrics: () => req("GET", "/api/studies/metrics"),
  parametric: (body: Json) => req("POST", "/api/studies/parametric", body),
  sensitivity: (body: Json) => req("POST", "/api/studies/sensitivity", body),
  optimize: (body: Json) => req("POST", "/api/studies/optimize", body),
  // datasheet import and case book (0.6.0)
  casebookImport: (body: { filename: string; data_b64?: string; import_id?: string; client?: string }) => req("POST", "/api/casebook/import", body),
  casebookLearn: (client: string, key: string, field: string) => req("POST", "/api/casebook/learn", { client, key, field }),
  casebookClients: () => req("GET", "/api/casebook/clients"),
  casebookFields: () => req("GET", "/api/casebook/fields"),
  casebookApply: (project: Json, bundle?: number, section?: number) => req("POST", "/api/casebook/apply", { project, bundle, section }),
  casebookConstruction: (project: Json, bundle: number) => req("POST", "/api/casebook/construction", { project, bundle }),
  casebookPageUrl: (importId: string, page: number) => `/api/casebook/page/${importId}/${page}.png`,
  // all cases and the performance datasheet (0.6.1)
  casebookRunAll: (project: Json, maps = true, signal?: AbortSignal) => req("POST", "/api/casebook/runall", { project, maps }, signal),
  casebookDatasheet: (project: Json, run: Json, bundle: number, section: number, kase?: string | null) =>
    req("POST", "/api/casebook/datasheet", { project, run, bundle, section, case: kase ?? undefined }),
  // drawing set (0.6.4); the drawings need the geometry only, so the quick run level is enough
  drawingSheets: (project: Json, signal?: AbortSignal) => req("POST", "/api/drawings/sheets", { project, level: "fast" }, signal),
  drawingPreview: (project: Json, kind: string, signal?: AbortSignal, page = 0) => req("POST", "/api/drawings/preview", { project, level: "fast", kind, page }, signal),
  drawingTemplates: () => req("GET", "/api/drawings/templates"),
  drawingTemplateAdd: (name: string, data_b64: string) => req("POST", "/api/drawings/templates", { name, data_b64 }),
  drawingTemplatePatch: (id: string, patch: { name?: string; mapping?: Record<string, string>; reserved?: number[] }) =>
    req("PATCH", `/api/drawings/templates/${encodeURIComponent(id)}`, patch),
  drawingTemplateDelete: (id: string) => req("DELETE", `/api/drawings/templates/${encodeURIComponent(id)}`),
  dwgStatus: () => req("GET", "/api/drawings/dwg"),
  dwgSetPath: (path: string) => req("POST", "/api/drawings/dwg", { path }),
  meshStatus: () => req("GET", "/api/datum/mesh"),
  meshSetPath: (path: string) => req("POST", "/api/datum/mesh", { path }),
  // 3D model of the machine (0.6.7): parts and a triangle mesh for the viewer
  model3d: (project: Json, signal?: AbortSignal) => req("POST", "/api/model3d", { project, level: "fast" }, signal),
};

/** POST a project and save the file the server sends under the name it gives (Content-Disposition); throws with the server's message. */
async function downloadNamed(url: string, body: Json, fallback: string): Promise<string> {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) {
    const d = await r.json().catch(() => ({}));
    throw new Error(typeof d.detail === "string" ? d.detail : `${r.status} ${r.statusText}`);
  }
  const cd = r.headers.get("Content-Disposition") ?? "";
  const m = /filename\*=UTF-8''([^;]+)/i.exec(cd) ?? /filename="?([^";]+)"?/i.exec(cd);
  const name = m ? decodeURIComponent(m[1]) : fallback;
  const { saveBlob } = await import("./files");
  await saveBlob(await r.blob(), name);
  return name;
}

/** Drawing files (dxf, dwg or pdf) of the given drawings (default: the whole set), saved under the name the server gives.
 *  Throws with the server's message (e.g. no DWG converter). */
export async function downloadDrawings(fmt: "dxf" | "dwg" | "pdf", project: Json, kinds?: string[]): Promise<string | null> {
  return downloadNamed(`/api/drawings/export/${fmt}`, { project, level: "fast", kinds }, `drawings.${fmt}`);
}

/** The 3D model as STEP (AP214 assembly of named solids) or STL (mesh), saved under the name the server gives. */
export async function download3d(fmt: "step" | "stl", project: Json): Promise<string> {
  return downloadNamed(`/api/model3d/export/${fmt}`, { project, level: "fast" }, `model.${fmt}`);
}

/** Performance report of every case (docx, pdf or xlsx); the server runs all cases again. */
export async function downloadCasebookReport(kind: "docx" | "pdf" | "xlsx", project: Json) {
  const { saveFrom, safeName } = await import("./files");
  return saveFrom(`/api/casebook/report/${kind}`, { project }, `${safeName(project.name)}_performance_all_cases.${kind}`);
}

export async function download(kind: string, project: Json) {
  const { saveFrom, safeName } = await import("./files");
  return saveFrom(`/api/export/${kind}`, { project, level: "full" }, `${safeName(project.name)}_rev${project.revision}_${kind}`);
}

export const fmt = (v: unknown, nd = 1): string => {
  if (v === null || v === undefined) return "–";
  if (typeof v === "number") {
    if (!Number.isFinite(v)) return "–";
    return v.toLocaleString(undefined, { maximumFractionDigits: nd, minimumFractionDigits: nd });
  }
  if (typeof v === "boolean") return v ? "yes" : "no";
  return String(v);
};
