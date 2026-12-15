/** @jsxImportSource solid-js */
// Help cards and the Help tab's pages: Getting Started, Glossary, Shortcuts, What Is This Tool?
import { For, Show } from "solid-js";
import { GETTING_STARTED, GLOSSARY, HELP, SHORTCUTS } from "./help";
import { Dialog, openDialog } from "./ui";

export const helpCard = (k: string) => openDialog(() => {
  const h = HELP[k];
  return (
    <Dialog title={h?.t ?? "Help"} testid="helpcard">
      <div class="helpcard"><p>{h?.what ?? "No help for this yet."}</p>
        <Show when={h?.how?.length}><h4>How to use it</h4><ul><For each={h!.how}>{(x) => <li>{x}</li>}</For></ul></Show>
        <Show when={h?.tip}><p class="muted">{h!.tip}</p></Show></div>
    </Dialog>
  );
});

const table = (rows: [string, string][], cls: string) => (
  <dl class={`hdl ${cls}`}><For each={rows}>{([k, v]) => <><dt>{k}</dt><dd>{v}</dd></>}</For></dl>
);
export const gettingStarted = () => openDialog(() => <Dialog title="Getting started" wide testid="helpcard">{table(GETTING_STARTED, "gs")}</Dialog>);
export const glossary = () => openDialog(() => <Dialog title="Glossary: compressor terms" wide testid="helpcard">{table(GLOSSARY, "gl")}</Dialog>);
export const shortcuts = () => openDialog(() => <Dialog title="Keyboard shortcuts" testid="helpcard">{table(SHORTCUTS, "sc")}</Dialog>);
export const whatIs = () => helpCard("whatis");
