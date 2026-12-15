// Page components, grouped by domain; this module re-exports them for the app shell.
export type { Ctx } from "./common";
export * from "./design";
export * from "./impeller";
export * from "./mechanical";
export * from "./rotordynamics";
export * from "./systems";
export { MaterialsPage } from "./Materials";
export { ImportPage, CaseBookPage } from "./kcasebook";
export { AllCasesPage, DatasheetPage } from "./kallcases";
export { ProjectPage, GasCasesPage } from "./kbasis";
export { OptimizePage, VerificationPage } from "./koptverify";
export { AuxPage } from "./kaux";
export { ReportsPage } from "./kreports";
