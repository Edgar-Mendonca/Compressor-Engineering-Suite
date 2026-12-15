/** @jsxImportSource solid-js */
// Small building blocks of the shell (after Datum Plan's ui.tsx): icons from the sprite, a drop-down menu,
// a dialog layer, the ? help button and the toasts.
import { For, Show, createSignal, onCleanup, onMount, type JSX } from "solid-js";
import { bridge } from "../files";
import { store } from "../store";
import { S } from "./state";

export const Icon = (p: { n: string; size?: number; class?: string }) => (
  <svg class={p.class ?? "ic"} style={p.size ? { width: `${p.size}px`, height: `${p.size}px` } : undefined} aria-hidden="true"><use href={`#i-${p.n}`} /></svg>
);

// ---- drop-down menu
export type Item = "-" | { label: string; run?: () => void; icon?: string; keys?: string; on?: boolean; off?: boolean; title?: string };
const [menu, setMenu] = createSignal<{ x: number; y: number; items: Item[] } | null>(null);
export const openMenu = (e: MouseEvent, items: Item[]) => {
  const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
  setMenu({ x: r.left, y: r.bottom + 2, items });
};
export const Menu = () => {
  const down = (e: MouseEvent) => { if (!(e.target as HTMLElement).closest?.(".menu")) setMenu(null); };
  const key = (e: KeyboardEvent) => { if (e.key === "Escape" && menu()) { e.stopPropagation(); setMenu(null); } };
  onMount(() => { document.addEventListener("mousedown", down); document.addEventListener("keydown", key, true); });
  onCleanup(() => { document.removeEventListener("mousedown", down); document.removeEventListener("keydown", key, true); });
  return (
    <Show when={menu()}>{(m) => {
      let el!: HTMLDivElement;
      onMount(() => { const r = el.getBoundingClientRect(); if (r.right > innerWidth - 4) el.style.left = `${Math.max(4, innerWidth - r.width - 4)}px`; });
      return (
        <div class="menu" ref={el} role="menu" style={{ left: `${m().x}px`, top: `${m().y}px` }}>
          <For each={m().items}>{(it) => it === "-" ? <hr /> : (
            <button role="menuitem" disabled={it.off} classList={{ on: it.on }} title={it.title ?? ""} onClick={() => { setMenu(null); it.run?.(); }}>
              <i class="tick">{it.icon ? <Icon n={it.icon} /> : it.on ? "✓" : ""}</i><span>{it.label}</span>{it.keys && <kbd>{it.keys}</kbd>}
            </button>)}</For>
        </div>
      );
    }}</Show>
  );
};

// ---- dialogs (one at a time, like Plan's openDialog)
const [dialog, setDialog] = createSignal<(() => JSX.Element) | null>(null);
export const openDialog = (f: () => JSX.Element) => setDialog(() => f);
export const closeDialog = () => setDialog(null);
export const dialogOpen = () => !!dialog();
export const DialogHost = () => <Show when={dialog()} keyed>{(f) => f()}</Show>;

/** A modal dialog with a title bar. */
export const Dialog = (p: { title: string; wide?: boolean; children: JSX.Element; foot?: JSX.Element; testid?: string }) => {
  const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); closeDialog(); } };
  onMount(() => document.addEventListener("keydown", key, true));
  onCleanup(() => document.removeEventListener("keydown", key, true));
  return (
    <div class="ov" onMouseDown={(e) => e.target === e.currentTarget && closeDialog()}>
      <div class="dlg" classList={{ wide: p.wide }} role="dialog" aria-label={p.title} data-testid={p.testid}>
        <header><span>{p.title}</span><button class="x" aria-label="Close" onClick={closeDialog}>×</button></header>
        <div class="bd">{p.children}</div>
        <footer>{p.foot}<span class="grow" /><button class="fb pri" onClick={closeDialog}>Close</button></footer>
      </div>
    </div>
  );
};

/** The small ? beside a ribbon group, a page title or a panel: opens its help card. */
export const Help = (p: { k: string; open: (k: string) => void; title?: string }) => (
  <button class="help" title={p.title ?? "What is this?"} onClick={(e) => { e.stopPropagation(); p.open(p.k); }}>?</button>
);

// ---- toasts (the messages of files.ts: saved, downloaded, errors)
export const Toasts = () => (
  <div class="toasts"><For each={S().toasts}>{(t) => (
    <div class="toast" classList={{ err: !!t.error }} onClick={() => store.set({ toasts: store.get().toasts.filter((q) => q.id !== t.id) })}>
      <div><b>{t.text}</b><Show when={t.path}><div class="mono small">{t.path}</div></Show></div>
      <Show when={t.path && bridge()}>
        <button class="fb sm" onClick={(e) => { e.stopPropagation(); bridge()!.open_path(t.path!); }}>Open file</button>
        <button class="fb sm" onClick={(e) => { e.stopPropagation(); bridge()!.reveal(t.path!); }}>Show in folder</button>
      </Show>
    </div>)}</For></div>
);
