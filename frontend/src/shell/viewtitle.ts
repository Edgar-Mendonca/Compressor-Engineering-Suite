// The full title of each view (Tell Me, the page crumb, help links).
export function viewTitle(id: string) { return ({ project: "Design basis", import: "Datasheet import", gas: "Gas & operating cases", cases: "Case book", compressor: "Selection & maps", allcases: "All cases",
  thermo: "Thermodynamics", datasheet: "Performance datasheet", materials: "Material assessment", impellers: "Impeller design", impfea: "Impeller FEA validation", cfd: "CFD-lite flow",
  rotor: "Rotor, shaft & thrust", bearings: "Bearings & seals", shoptest: "Shop tests: balancing & overspeed", lateral: "Lateral & stability (Campbell)", torsional: "Torsional train",
  dynamics: "Transients & anti-surge", aux: "Lube oil & piping", drawings: "Drawings", model3d: "3D model", verify: "Verification", reports: "Reports & projects",
  mrt: "Mechanical running test", perftest: "Performance test (PTC 10)", optimize: "Optimisation", setup: "Setup", dashboard: "Project dashboard" } as Record<string, string>)[id] ?? id; }
