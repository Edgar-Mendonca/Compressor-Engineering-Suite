/** @jsxImportSource solid-js */
// The page host: a React root in a div (islands.tsx) inside the Solid shell. Created per page id, so the
// React page unmounts when the view changes.
import { onCleanup, onMount } from "solid-js";
import { mountIsland } from "../islands";

export const ReactPage = (p: { id: string; tab?: string; class?: string }) => {
  let el!: HTMLDivElement;
  onMount(() => { const un = mountIsland(el, p.id, p.tab); onCleanup(un); });
  return <div ref={el} class={p.class ?? "island"} data-island={p.id} />;
};
