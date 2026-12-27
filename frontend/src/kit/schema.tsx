// Kit fields for a part of the project schema (the 0.6 SchemaForm, field by field): label and unit from the field name,
// valid range from the schema's minimum / maximum, "auto" for blank-able fields, selects for choices, the description as tip.
import type { Json } from "../api";
import { label } from "../components/SchemaForm";
import { Field } from "./kit";

function resolve(schema: Json, prop: Json): Json {
  if (prop?.$ref) return schema.$defs[prop.$ref.split("/").pop()];
  return prop;
}
function kindOf(prop: Json): { type: string; nullable: boolean; enum?: string[]; min?: number; max?: number } {
  const lim = (p: Json) => ({ min: p.minimum ?? (p.exclusiveMinimum !== undefined ? p.exclusiveMinimum : undefined), max: p.maximum ?? p.exclusiveMaximum });
  if (prop.enum) return { type: "enum", nullable: false, enum: prop.enum };
  if (prop.anyOf) {
    const t = prop.anyOf.filter((p: Json) => p.type !== "null")[0] ?? {};
    return { type: t.enum ? "enum" : t.type ?? (t.$ref ? "object" : "string"), nullable: true, enum: t.enum, ...lim(t) };
  }
  return { type: prop.type ?? (prop.$ref ? "object" : "string"), nullable: false, ...lim(prop) };
}
const word = (o: string) => o.replace(/_/g, " ").replace(/^./, (x) => x.toUpperCase());

/** Kit fields for schema def `def` (scalar fields only), skipping `skip`; `only` keeps those keys, in that order. */
export function SchemaFields({ schema, def, value, onChange, skip = [], only }: {
  schema: Json; def: string; value: Json; onChange: (v: Json) => void; skip?: string[]; only?: string[] }) {
  const d = schema?.$defs?.[def];
  if (!d || !value) return null;
  const props = d.properties ?? {};
  const keys = (only ?? Object.keys(props)).filter((k) => props[k] && !skip.includes(k));
  return <>{keys.map((k) => {
    const p = resolve(schema, props[k]);
    const kd = kindOf(p);
    if (kd.type === "object" || kd.type === "array") return null;
    const { text, unit } = label(k);
    const title = props[k].description ?? p.description ?? "";
    const set = (nv: unknown) => onChange({ ...value, [k]: nv });
    const v = value[k];
    if (kd.type === "boolean") return <Field key={k} label={text} title={title} value={!!v} kind="bool" onChange={set} />;
    if (kd.type === "enum") return <Field key={k} label={text} title={title} value={v ?? ""} options={kd.enum!.map((o) => [o, word(o)])} onChange={set} />;
    if (kd.type === "number" || kd.type === "integer") {
      // 0.7.13 (audit CF-013): a one-sided limit is enforced too (the other side open)
      const range: [number, number] | undefined = kd.min !== undefined || kd.max !== undefined ? [kd.min ?? -Infinity, kd.max ?? Infinity] : undefined;
      const nd = kd.type === "integer" ? 0 : typeof v === "number" ? (Math.abs(v) >= 1000 || Number.isInteger(v) && Math.abs(v) >= 10 ? 0 : Math.abs(v) >= 1 ? 2 : 3) : 2;
      return <Field key={k} label={text} title={title} value={v ?? null} unit={unit || "-"} nd={nd} kind={kd.type === "integer" ? "int" : "num"} range={range}
        nullable={kd.nullable} hint={title ? <span title={title}>{title.length > 52 ? `${title.slice(0, 50)}…` : title}</span> : undefined} onChange={set} />;
    }
    return <Field key={k} label={text} title={title} value={v ?? ""} kind="text" wide onChange={set} />;
  })}</>;
}
