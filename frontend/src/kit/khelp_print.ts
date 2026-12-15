// Help cards of File › Print (0.7.3), in the style of khelp.ts: what it is, how to use it. Added to the one help table (HELP)
// when the print page loads, so its ? buttons and Tell Me read them the same way.
import { HELP, type Topic } from "../shell/help";

export const PRINT_HELP: Record<string, Topic> = {
  print: { t: "Print", what: "A print preview of the view in front of you (or of the whole project) in the calc-sheet style: our title block on every sheet, the summary of the checks first, then the results as on screen, then how each result is calculated.",
    how: ["Pick what to print, the sections and the sheet; the preview on the right follows at once.", "Save as PDF writes the PDF directly (no print dialog); Print opens the system print dialog with the same sheets.",
      "Ctrl+P opens this page from anywhere."],
    tip: "The preview, the PDF and the paper print are the same sheets: what you see is what you get." },
  "pr-what": { t: "What to print", what: "This view prints the view that was open when you pressed Ctrl+P, as it is on screen (its tab, its selected case). Whole project prints every view with results, in the order of the view bar, with one table of contents.",
    how: ["The whole project takes a little while: each view is opened in the background to collect its tables and charts.", "Cases: leave out the checks and calculation steps of the operating cases you do not need."] },
  "pr-sections": { t: "Sections", what: "The parts of each view's printout, in this order: Summary of checks (counts, then every check with its value, limit, utilisation and reference), Inputs (the view's input fields), Results (the tables and charts of the page) and How it is calculated (every calculation step).",
    how: ["Utilisation is value ÷ limit (or limit ÷ value for a minimum): the bar's tick is 1.0, the limit.", "How it is calculated prints the formula, the same formula with the numbers put in and the result with its unit, from the calculation records of the last run."] },
  "pr-page": { t: "Sheet", what: "Paper size (A4 or A3) and orientation. The title block and the margins are fixed; tables and charts reflow to the sheet width.",
    how: ["A table that runs over a sheet continues on the next one with its header repeated; a table row or a chart is never split.",
      "Charts at full width prints charts across the sheet instead of three quarters of it.",
      "Light print colours keeps the sheets white with dark ink even when the window is dark; switch it off to print the window's dark colours."] },
  "pr-title": { t: "Title block", what: "The title block on every sheet: project, document number, title, revision, prepared / checked / approved by, date, client, the software version and the sheet number.",
    how: ["The fields are project data (Setup, title block): they are saved with the project and do not change any result.",
      "Blank fields take the drawing title block (company, client, names); a blank date prints today's date; a blank title prints the view's name."] },
  "pr-pdf": { t: "Save as PDF", what: "Writes the printout as a PDF file without the print dialog. CentriForge hands the sheets to Microsoft Edge (or Chrome) in the background, so the PDF has the same layout and vector charts as the preview.",
    how: ["If neither Edge nor Chrome is on the computer, use Print and choose a PDF printer (Microsoft Print to PDF)."] },
};

let done = false;
export function registerPrintHelp() {
  if (done) return;
  done = true;
  Object.assign(HELP, PRINT_HELP);
}
