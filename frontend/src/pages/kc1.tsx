// 0.7.3 (group c1): small helpers shared by the pages moved to the kit in this group: Import, Case book, All cases, Thermo,
// Datasheet, CFD-lite, Optimise, Verify. Styles in kc1.css (all scoped under .kpg).
import type { ReactNode } from "react";
import type { Json } from "../api";
import "./kc1.css";

/** A one-line note in the results column: info (blue), att (amber), err (red). */
export const KNote = ({ kind = "info", children, testid }: { kind?: "info" | "att" | "err" | "ok"; children: ReactNode; testid?: string }) =>
  <div className={`kc1-note ${kind}`} data-testid={testid} role={kind === "err" ? "alert" : undefined}>{children}</div>;

/** A small busy line (spinner and text). */
export const KBusy = ({ text }: { text: ReactNode }) => <span className="kc1-busy"><i className="kspin" />{text}</span>;

/** Buttons in a row. */
export const KActs = ({ children }: { children: ReactNode }) => <div className="kc1-acts">{children}</div>;

/** Checks that are sentences ({status, text, where?, case?}) as check-bar items: where / case as the check, the sentence as the value. */
export function textChecks(items: { status: string; text: string; where?: string; case?: string }[], criterion: string, reference: string): Json[] {
  return items.map((i) => ({ status: i.status, check: [i.where, i.case].filter(Boolean).join(" · ") || "Case book", value: i.text, criterion, reference }));
}

/** A table title bar in the kit style around any content (for editable grids that ResultTable cannot hold). */
export function KBox({ title, sub, tools, children, foot, testid, id }: { title: ReactNode; sub?: ReactNode; tools?: ReactNode; children: ReactNode; foot?: ReactNode; testid?: string; id?: string }) {
  return (
    <section className="ktw kc1-box" data-testid={testid} id={id}>
      <div className="tb"><h3>{title}</h3>{sub && <small>{sub}</small>}<span className="grow" />{tools}</div>
      <div className="ktsc">{children}</div>
      {foot && <div className="tf">{foot}</div>}
    </section>
  );
}
