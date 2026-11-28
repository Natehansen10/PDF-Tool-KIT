# pdf_toolkit.spec
#
# PyInstaller build recipe. From the project root, with the venv active:
#
#     pip install pyinstaller
#     pyinstaller pdf_toolkit.spec
#
# Produces dist/PDF Toolkit/PDF Toolkit.exe - a one-folder, windowed
# (no console) build. Ship the whole "dist/PDF Toolkit" folder.
#
# Why a .spec and not `pyinstaller main.py`: PySide6 needs its Qt plugin
# directories (platforms, styles, imageformats, ...) bundled explicitly,
# and pikepdf ships a compiled extension plus its own runtime libs. The
# collect_all() calls below pull all of that in; a bare invocation would
# build something that fails to launch or render. See README "Packaging".
#
# Poppler's pdftotext.exe and the Tesseract engine are external programs,
# NOT Python packages - they are intentionally not bundled. The frozen app
# resolves them at runtime exactly as the source app does (PATH, the
# fallback locations in pdf_extract_validate.py, or POPPLER_PDFTOTEXT_PATH
# / TESSERACT_PATH). Without them, extraction degrades the same way it
# does when running from source.

from PyInstaller.utils.hooks import collect_all

datas = [("app_icon.ico", ".")]
binaries = []
hiddenimports = []

for pkg in ("PySide6", "pikepdf"):
    pkg_datas, pkg_binaries, pkg_hiddenimports = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hiddenimports

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PDF Toolkit",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    icon="app_icon.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="PDF Toolkit",
)
