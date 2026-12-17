import type { Json } from "../api";

// Field names carry their units as suffixes (e.g. max_tip_speed_m_s).
const UNITS: [string, string][] = [
  ["_m2_per_l_s", "m²/(L/s)"], ["_m2k_kw", "m²K/kW"], ["_w_cm2", "W/cm²"], ["_cst", "cSt"],
  ["_l_mmscfd", "L/MMSCFD"], ["_ng_nm3", "ng/Nm³"], ["_nm_rad", "N·m/rad"], ["_nm3_h", "Nm³/h"], ["_w_m2k", "W/m²K"], ["_kg_m3", "kg/m³"],
  ["_n_s_m", "N·s/m"], ["_pa_s", "Pa·s"], ["_mm_y", "mm/y"], ["_rad_s", "rad/s"], ["_kgm2", "kg·m²"], ["_l_min", "L/min"],
  ["_m3_h", "m³/h"], ["_m_s", "m/s"], ["_n_m", "N/m"], ["_1_s", "1/s"], ["_bara", "bara"], ["_barg", "barg"], ["_psig", "psig"], ["_bar", "bar"],
  ["_gpa", "GPa"], ["_mpa", "MPa"], ["_pa", "Pa"], ["_knm", "kN·m"], ["_kn", "kN"], ["_mm", "mm"], ["_um", "µm"], ["_kg", "kg"], ["_rpm", "rpm"],
  ["_kw", "kW"], ["_hz", "Hz"], ["_pct", "%"], ["_ppm", "ppm"], ["_hrc", "HRC"], ["_deg", "°"], ["_rad", "rad"], ["_min", "min"],
  ["_hours", "h"], ["_s", "s"], ["_c", "°C"], ["_m", "m"],
];

/** Plain names for fields whose key does not read well. Keys are matched before the unit is split off. */
const NAMES: Record<string, string> = {
  D2_mm: "Impeller tip diameter D2", E_gpa: "Young's modulus E", P_bara: "Pressure", T_c: "Temperature", b2_mm: "Tip width b2",
  d1_d2: "Eye to tip ratio D1/D2", d2_d3: "Tip to diffuser ratio D2/D3", ip_kgm2: "Polar inertia Ip", it_kgm2: "Transverse inertia It",
  added_ip_kgm2: "Added polar inertia", id_mm: "Inner diameter", od_mm: "Outer diameter", id_mass_mm: "Inner diameter for mass",
  cxx: "Damping cxx", cxy: "Damping cxy", cyx: "Damping cyx", cyy: "Damping cyy", kxx: "Stiffness kxx", kxy: "Stiffness kxy", kyx: "Stiffness kyx", kyy: "Stiffness kyy",
  amplitude_limit_um_cap: "Upper cap on the vibration limit", unbalance_ua_over_ur: "Unbalance multiple Ua/Ur", unbalance_multiplier: "Unbalance multiple",
  speed_rpm_override: "Speed (blank = calculated)", impeller_diameter_mm_override: "Impeller diameter (blank = calculated)",
  stages_override: "Stages (blank = calculated)", sections_override: "Sections (blank = calculated)", masses_override: "Masses (blank = calculated)",
  bearing_positions_mm_override: "Bearing positions (blank = calculated)", gas_viscosity_pa_s: "Gas viscosity", support_damping_n_s_m: "Support damping",
  ph2s_bar: "H₂S partial pressure", max_dry_ph2s_bar: "Max H₂S partial pressure, dry", max_wet_ph2s_bar: "Max H₂S partial pressure, wet",
  max_pco2_bar: "Max CO₂ partial pressure", ph: "pH", min_ph: "Minimum pH", max_cr_mm_y: "Max corrosion rate", rho_v2_limit_pa: "ρv² limit",
  max_machine_mach: "Max machine Mach number", vfd_acceleration_time_s: "VFD acceleration time", mk_knm: "Short-circuit torque peak",
  mk_pu: "Short-circuit torque peak (per unit)", short_circuit_2ph: "Two-phase short circuit", short_circuit_3ph: "Three-phase short circuit",
  omega_rad_s: "Excitation frequency ω", phase_rad: "Phase", alpha_1_s: "Decay rate α", o2_rate_multiplier: "O₂ rate multiplier",
  n2_purity_pct: "N₂ purity", sop_temperature_c: "Settle-out temperature", dgs_reference_pressure_bara: "Dry gas seal reference pressure",
  recycle_valve_fl: "Recycle valve FL", recycle_valve_xt: "Recycle valve xT", lateral_logdec_min: "Minimum log decrement",
  max_hardness_hrc: "Max hardness", measured_hardness_hrc: "Measured hardness", measured_fe_dilution_pct: "Measured Fe dilution",
  shaft_mdmt_c: "Shaft minimum design metal temperature", uts_mpa: "Tensile strength", yield_mpa: "Yield strength", poisson: "Poisson's ratio",
  driveline_shaft_uts_mpa: "Drive-line shaft tensile strength", load_between_pads: "Load between pads", length_to_diameter: "Length to diameter L/D",
  depressurise_to_psig: "Depressurise to", is_design: "Design case", flow_unit: "Flow unit", flow_value: "Flow",
};
const WORDS: Record<string, string> = { dgs: "dry gas seal", vfd: "VFD", api: "API", mcs: "MCS", fea: "FEA", ip: "Ip", id: "ID", od: "OD",
  logdec: "log decrement", mmscfd: "MMSCFD", ph2s: "pH₂S", pco2: "pCO₂", co2: "CO₂", h2s: "H₂S", n2: "N₂", o2: "O₂", uts: "UTS", hrc: "HRC", u: "U" };

export function label(key: string): { text: string; unit: string } {
  for (const [suf, unit] of UNITS) {
    if (suf === "_min" && !/retention|time|duration/.test(key)) continue;   // "_min" usually means minimum, not minutes
    if (key.endsWith(suf) && key.length > suf.length) {
      return { text: NAMES[key] ?? humanise(key.slice(0, -suf.length)), unit };
    }
  }
  return { text: NAMES[key] ?? humanise(key), unit: "" };
}

export const humanise = (s: string) => {
  const t = s.split("_").filter(Boolean).map((w) => WORDS[w.toLowerCase()] ?? w).join(" ").replace(/\bmin\b/, "minimum").replace(/\bmax\b/, "maximum");
  return t.charAt(0).toUpperCase() + t.slice(1);
};

function resolve(schema: Json, prop: Json): Json {
  if (prop?.$ref) return schema.$defs[prop.$ref.split("/").pop()];
  return prop;
}

function kind(prop: Json): { type: string; nullable: boolean; enum?: string[] } {
  if (prop.enum) return { type: "enum", nullable: false, enum: prop.enum };
  if (prop.anyOf) {
    const nonNull = prop.anyOf.filter((p: Json) => p.type !== "null");
    const t = nonNull[0] ?? {};
    return { type: t.enum ? "enum" : t.type ?? (t.$ref ? "object" : "string"), nullable: true, enum: t.enum };
  }
  return { type: prop.type ?? (prop.$ref ? "object" : "string"), nullable: false };
}

export function SchemaForm({ schema, def, value, onChange, skip = [] }: {
  schema: Json; def: string; value: Json; onChange: (v: Json) => void; skip?: string[];
}) {
  const d = schema?.$defs?.[def] ?? (def === "Project" ? schema : null);
  if (!d || !value) return null;
  const props = d.properties ?? {};
  return (
    <div className="form">
      {Object.keys(props).filter((k) => !skip.includes(k)).map((k) => {
        const p = resolve(schema, props[k]);
        const kd = kind(p);
        if (kd.type === "object" || kd.type === "array") return null;
        const { text, unit } = label(k);
        const title = props[k].description ?? p.description ?? "";
        const v = value[k];
        const set = (nv: unknown) => onChange({ ...value, [k]: nv });
        if (kd.type === "boolean") {
          return (
            <label key={k} className="check" title={title}>
              <input type="checkbox" checked={!!v} onChange={(e) => set(e.target.checked)} /> {text}
            </label>
          );
        }
        if (kd.type === "enum") {
          return (
            <label key={k} title={title}>
              {text}
              <select value={v ?? ""} onChange={(e) => set(e.target.value)}>
                {kd.enum!.map((o) => <option key={o} value={o}>{o.replace(/_/g, " ")}</option>)}
              </select>
            </label>
          );
        }
        const numeric = kd.type === "number" || kd.type === "integer";
        return (
          <label key={k} title={title}>
            <span>{text}{unit ? ` (${unit})` : ""}</span>
            <input
              type={numeric ? "number" : "text"}
              step="any"
              value={v ?? ""}
              placeholder={kd.nullable ? "auto" : ""}
              onChange={(e) => {
                const raw = e.target.value;
                if (raw === "" && kd.nullable) return set(null);
                set(numeric ? (raw === "" ? 0 : kd.type === "integer" ? parseInt(raw, 10) : parseFloat(raw)) : raw);
              }}
            />
          </label>
        );
      })}
    </div>
  );
}
