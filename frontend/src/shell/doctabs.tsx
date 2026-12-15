/** @jsxImportSource solid-js */
// 0.7.2: document tabs under the ribbon (several projects open at once), the ask-to-save on close and the
// "Restore unsaved projects" prompt after a window that did not close cleanly.
import { For, Show, createSignal } from "solid-js";
import { closeDoc, discardRecovered, docList, fileSave, moveDoc, newDoc, restoreRecovered, switchDoc, type Doc } from "../store";
import { S } from "./state";
import { Icon, closeDialog, openDialog } from "./ui";

const title = (d: Doc) => (d.project ? d.project.name || "Untitled" : "New tab");
const tip = (d: Doc) => (d.project ? `${d.project.name} · rev ${d.project.revision ?? 0}${d.filePath ? ` · ${d.filePath}` : d.savedId ? ` · saved #${d.savedId}` : " · not saved yet"}${d.dirty ? " · unsaved changes" : ""}` : "Empty tab: start or open a project on the File page");

/** A small modal with its own buttons (the shell's Dialog always ends in Close). */
const Ask = (p: { title: string; text: string; buttons: [string, () => void, boolean?][]; testid?: string }) => (
  <div class="ov" onMouseDown={(e) => e.target === e.currentTarget && closeDialog()}>
    <div class="dlg ask" role="alertdialog" aria-label={p.title} data-testid={p.testid}>
      <header><span>{p.title}</span><button class="x" aria-label="Close" onClick={closeDialog}>×</button></header>
      <div class="bd"><p>{p.text}</p></div>
      <footer><span class="grow" /><For each={p.buttons}>{([l, f, pri]) => <button class="fb" classList={{ pri: !!pri }} onClick={() => { closeDialog(); f(); }}>{l}</button>}</For></footer>
    </div>
  </div>
);

/** Close a tab; a document with unsaved changes asks first (Save / Don't save / Cancel). */
export const askClose = (id: string) => {
  const d = docList().find((x) => x.id === id);
  if (!d) return;
  if (!d.project || !d.dirty) { closeDoc(id); return; }
  openDialog(() => <Ask title="Save changes?" testid="ask-close" text={`“${title(d)}” has changes that are not saved. Save them before closing the tab?`}
    buttons={[["Cancel", () => undefined], ["Don't save", () => closeDoc(id)], ["Save", async () => { if (await fileSave(false, id)) closeDoc(id); }, true]]} />);
};

export const DocTabs = () => {
  const [drag, setDrag] = createSignal<string | null>(null);
  const docs = () => docList(S());
  return (
    <div class="plantabs" data-testid="doctabs" role="tablist" aria-label="Open documents">
      <For each={docs()}>{(d, i) => (
        <div class="plantab" classList={{ on: d.id === S().active, empty: !d.project, drag: drag() === d.id }} role="tab" aria-selected={d.id === S().active}
          data-doc={d.id} title={tip(d)} draggable={true}
          onClick={() => switchDoc(d.id)} onAuxClick={(e) => { if (e.button === 1) { e.preventDefault(); askClose(d.id); } }}
          onDragStart={(e) => { setDrag(d.id); e.dataTransfer?.setData("text/plain", d.id); }} onDragEnd={() => setDrag(null)}
          onDragOver={(e) => { if (drag()) e.preventDefault(); }} onDrop={(e) => { e.preventDefault(); const id = drag(); if (id && id !== d.id) moveDoc(id, i()); setDrag(null); }}>
          <Icon n={d.project ? "v-map" : "new"} /><span class="nm">{title(d)}</span>
          <Show when={d.dirty}><i class="dot" title="Unsaved changes">●</i></Show>
          <Show when={d.running}><i class="spin" title="Running" /></Show>
          <button class="x" aria-label={`Close ${title(d)}`} title="Close (middle-click)" onClick={(e) => { e.stopPropagation(); askClose(d.id); }}>×</button>
        </div>)}</For>
      <button class="padd" title="New tab: start or open another project" data-testid="newtab" onClick={() => newDoc()}>+</button>
    </div>
  );
};

/** Offered once at start-up when a window closed without saving (api/recovery.py). */
export const RecoveryPrompt = () => (
  <Show when={S().recovery?.length}>
    <div class="ov">
      <div class="dlg recov" role="alertdialog" aria-label="Restore unsaved projects" data-testid="recovery">
        <header><span>Restore {S().recovery!.length} unsaved project{S().recovery!.length === 1 ? "" : "s"}?</span></header>
        <div class="bd">
          <p>CentriForge did not close normally last time. These projects had changes that were not saved:</p>
          <ul class="rlist"><For each={S().recovery!}>{(x) => (
            <li><Icon n="v-map" /><b>{x.name || "Untitled"}</b><span class="muted">{x.path ? x.path.split(/[\\/]/).pop() : "never saved"}</span>
              <span class="grow" /><span class="mono small muted">{x.saved ? new Date(x.saved * 1000).toLocaleString() : ""}</span></li>)}</For></ul>
          <p class="muted small">Restore opens each one in its own tab with its unsaved changes; save them to keep them. Discard deletes the copies.</p>
        </div>
        <footer><span class="grow" /><button class="fb" data-testid="recovery-discard" onClick={() => discardRecovered()}>Discard</button>
          <button class="fb pri" data-testid="recovery-restore" onClick={() => restoreRecovered()}>Restore</button></footer>
      </div>
    </div>
  </Show>
);
