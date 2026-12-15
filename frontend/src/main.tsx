// 0.7.0: the window is a SolidJS shell (src/shell); the module pages are React islands inside it (src/islands.tsx)
// until they are ported in later 0.7.x.
import { createComponent } from "solid-js";
import { render } from "solid-js/web";
import "@fontsource/ibm-plex-sans/latin-400.css";
import "@fontsource/ibm-plex-sans/latin-500.css";
import "@fontsource/ibm-plex-sans/latin-600.css";
import "@fontsource/ibm-plex-sans/latin-700.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "@fontsource/ibm-plex-mono/latin-600.css";
import "./styles.css";
import "./shell/shell.css";
import { Shell } from "./shell/Shell";

render(() => createComponent(Shell, {}), document.getElementById("root")!);
