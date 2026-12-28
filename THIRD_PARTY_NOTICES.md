# Third-party notices

CentriForge itself is under the MIT licence (see [LICENSE](LICENSE)). It uses the open-source
components below, each under its own licence; their copyright notices and licence texts
are included in the installed program next to each component (Python packages: their
`*.dist-info` folder; web libraries: the built page's licence comments). All of them are
compatible with distributing CentriForge under MIT.

## Desktop application (bundled in the Windows installer)

| Component | Use | Licence |
|---|---|---|
| Python | Runtime | PSF License |
| NumPy | Numerics | BSD-3-Clause (with 0BSD, MIT, Zlib, CC0 parts) |
| SciPy | Numerics, eigen-solvers, optimisation | BSD-3-Clause |
| pandas | Tables, Excel export | BSD-3-Clause |
| Matplotlib | Report figures | Matplotlib License (PSF-based) |
| Pydantic, pydantic-core | Data model | MIT |
| FastAPI | Local API | MIT |
| Starlette | Local API | BSD-3-Clause |
| Uvicorn | Local server | BSD-3-Clause |
| AnyIO | Local server | MIT |
| Jinja2 | Report templates | BSD-3-Clause |
| openpyxl | Excel files | MIT |
| pdfplumber, pdfminer.six | Datasheet import | MIT |
| pypdfium2 (and PDFium) | Datasheet import | BSD-3-Clause / Apache-2.0 |
| python-docx, lxml | Word datasheets | MIT / BSD-3-Clause |
| ezdxf | DXF drawings | MIT |
| Shapely (and GEOS) | Drawing geometry | BSD-3-Clause (GEOS: LGPL-2.1, dynamically linked) |
| CoolProp | Reference gas properties | MIT |
| pywebview | Desktop window | BSD-3-Clause |
| PyInstaller bootloader | Program packaging | GPL-2.0 with the bootloader exception (does not extend to the packaged program) |
| React, React DOM | Window (module pages) | MIT |
| SolidJS | Window shell | MIT |
| three.js | 3D views | MIT |
| KaTeX | Formulas | MIT |
| IBM Plex Sans, IBM Plex Mono | Fonts | SIL Open Font License 1.1 |

## Optional engines (used only when installed separately, not bundled)

ROSS (Apache-2.0), fluids (MIT), CadQuery and OpenCASCADE (Apache-2.0; LGPL-2.1 with
exception), CalculiX (GPL-2.0, run as a separate program, not linked).

## Explorer web page

three.js (MIT, loaded from a public CDN) and the IBM Plex fonts (SIL OFL 1.1).
