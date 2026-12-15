/** @jsxImportSource solid-js */
// Help cards and the Help tab's pages: Shortcuts, What Is This Tool?; Getting started and the Glossary open the Help panel.
import { For, Show } from "solid-js";
import { HELP, SHORTCUTS } from "./help";
import { openHelpPanel } from "./helppanel";
import { Dialog, closeDialog, openDialog } from "./ui";

export const helpCard = (k: string) => openDialog(() => {
  const h = HELP[k];
  return (
    <Dialog title={h?.t ?? "Help"} testid="helpcard" foot={<span class="hclinks">
      <button class="lnk" data-testid="hc-gs" onClick={() => { closeDialog(); openHelpPanel("gs"); }}>Getting started</button>
      <button class="lnk" data-testid="hc-gl" onClick={() => { closeDialog(); openHelpPanel("gl"); }}>Glossary</button></span>}>
      <div class="helpcard"><p>{h?.what ?? "No help for this yet."}</p>
        <Show when={h?.how?.length}><h4>How to use it</h4><ul><For each={h!.how}>{(x) => <li>{x}</li>}</For></ul></Show>
        <Show when={h?.tip}><p class="muted">{h!.tip}</p></Show></div>
    </Dialog>
  );
});

const table = (rows: [string, string][], cls: string) => (
  <dl class={`hdl ${cls}`}><For each={rows}>{([k, v]) => <><dt>{k}</dt><dd>{v}</dd></>}</For></dl>
);
/** Getting started and the glossary live in the Help panel (helppanel.tsx). */
export const gettingStarted = () => openHelpPanel("gs");
export const glossary = (q = "") => openHelpPanel("gl", typeof q === "string" ? q : "");
export const shortcuts = () => openDialog(() => <Dialog title="Keyboard shortcuts" testid="helpcard">{table(SHORTCUTS, "sc")}</Dialog>);
export const whatIs = () => helpCard("whatis");
