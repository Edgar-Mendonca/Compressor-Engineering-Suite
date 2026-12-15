/** @jsxImportSource solid-js */
// Tell Me (Ctrl+K, Alt+Q): one palette over the command registry, the views, the cases and the inputs.
import { For, Show, createMemo, createSignal, onMount } from "solid-js";
import { allCommands, setTellMe, tellMe, type Cmd } from "./cmds";
import { Icon } from "./ui";

/** The label with the typed text marked. */
const Mark = (p: { s: string; q: string }) => {
  const i = () => (p.q ? p.s.toLowerCase().indexOf(p.q.toLowerCase()) : -1);
  return <Show when={i() >= 0} fallback={<>{p.s}</>}>{p.s.slice(0, i())}<u>{p.s.slice(i(), i() + p.q.length)}</u>{p.s.slice(i() + p.q.length)}</Show>;
};

const Palette = () => {
  const [q, setQ] = createSignal("");
  const [k, setK] = createSignal(0);
  const all = allCommands();
  const found = createMemo(() => { const s = q().trim().toLowerCase(); return s ? all.filter((c) => (c.label + " " + c.where).toLowerCase().includes(s)) : all; });
  const list = createMemo(() => found().slice(0, 14));
  const go = (c?: Cmd) => { if (!c) return; setTellMe(false); setTimeout(() => c.run()); };
  let input!: HTMLInputElement;
  onMount(() => input.focus());
  return (
    <div class="ov high" onMouseDown={(e) => e.target === e.currentTarget && setTellMe(false)}>
      <div class="pal" role="dialog" aria-label="Tell me what you want to do" data-testid="tellme">
        <div class="pin"><Icon n="search" />
          <input ref={input} placeholder="Tell me what you want to do" value={q()} aria-label="Tell me what you want to do"
            onInput={(e) => { setQ(e.currentTarget.value); setK(0); }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setK(Math.min(list().length - 1, k() + 1)); }
              else if (e.key === "ArrowUp") { e.preventDefault(); setK(Math.max(0, k() - 1)); }
              else if (e.key === "Enter") { e.preventDefault(); go(list()[k()]); }
              else if (e.key === "Escape") { e.preventDefault(); setTellMe(false); }
            }} /><kbd>Esc</kbd></div>
        <div class="pl">
          <For each={list()} fallback={<p class="muted pnone">Nothing found for “{q()}”.</p>}>{(c, i) => (
            <button class="it" classList={{ on: i() === k() }} onMouseEnter={() => setK(i())} onClick={() => go(c)}>
              <Icon n={c.icon} /><span><Mark s={c.label} q={q().trim()} /><small>{c.where}</small></span><Show when={c.keys}><kbd>{c.keys}</kbd></Show>
            </button>)}</For>
        </div>
        <div class="pfoot"><span>↑↓ to move</span><span>Enter to run</span><span>Ctrl+K or Alt+Q to open</span><span class="grow" />
          <span>{found().length > 14 ? `14 of ${found().length} results` : `${found().length} result${found().length === 1 ? "" : "s"}`}</span></div>
      </div>
    </div>
  );
};
export const TellMe = () => <Show when={tellMe()}><Palette /></Show>;
