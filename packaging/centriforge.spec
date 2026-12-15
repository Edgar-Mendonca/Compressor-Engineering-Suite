# PyInstaller build of the CentriForge desktop app (one folder, windowed).
#   cd packaging && pyinstaller --noconfirm centriforge.spec
import os
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
hidden = collect_submodules("compsuite") + collect_submodules("uvicorn")
hidden += ["matplotlib.backends.backend_agg", "matplotlib.backends.backend_svg", "matplotlib.backends.backend_pdf"]
datas = [(os.path.join(ROOT, "frontend", "dist"), os.path.join("frontend", "dist"))]
datas += collect_data_files("compsuite")
# datasheet import: PDF text (pdfplumber / pdfminer) and page pictures (pdfium)
hidden += collect_submodules("pdfplumber") + collect_submodules("pdfminer") + collect_submodules("pypdfium2")
datas += collect_data_files("pdfminer") + collect_data_files("pypdfium2") + collect_data_files("pypdfium2_raw")
# Word reports: python-docx ships its default template as package data
hidden += collect_submodules("docx")
datas += collect_data_files("docx")
# Drawings: ezdxf (DXF writer, drawing add-on, bundled fonts)
hidden += collect_submodules("ezdxf", filter=lambda n: not any(k in n.lower() for k in ("qt", "viewer", "browser", "pymupdf")))
datas += collect_data_files("ezdxf")
binaries = collect_dynamic_libs("pypdfium2_raw") + collect_dynamic_libs("pypdfium2")
# Machine parts (0.7.1): shapely 2 (GEOS); its compiled modules are imported lazily, GEOS libraries ship in the wheel
hidden += collect_submodules("shapely")
binaries += collect_dynamic_libs("shapely")
try:
    import CoolProp  # noqa: F401  optional property engine
    hidden += collect_submodules("CoolProp")
    datas += collect_data_files("CoolProp")
except ImportError:
    pass

a = Analysis([os.path.join(SPECPATH, "launch.py")], pathex=[os.path.join(ROOT, "backend")], datas=datas, binaries=binaries, hiddenimports=hidden,
             excludes=["tkinter", "cadquery", "ross", "IPython", "pytest", "PyQt5", "PyQt6", "PySide2", "PySide6",
                       "numba", "llvmlite", "pyarrow", "plotly", "narwhals", "torch", "sympy", "sklearn", "notebook", "jupyter"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="CentriForge", console=False,
          icon=os.path.join(SPECPATH, "centriforge.ico"))
coll = COLLECT(exe, a.binaries, a.datas, name="CentriForge")
