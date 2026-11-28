"""
register_file_association.py

Registers PDF Toolkit as an "Open with" option for .pdf files, using
Windows' standard per-user application-registration pattern. Everything
lives under HKEY_CURRENT_USER - no admin rights needed, and nothing
system-wide or machine-visible to other accounts is touched.

What this does NOT do: make PDF Toolkit the default PDF app. It just adds
it to the list you get from right-click a PDF -> Open with -> Choose
another app (and to Settings -> Default apps, if you want to set it as
default yourself from there).

Run once:
    .venv\\Scripts\\python.exe register_file_association.py

To undo, run:
    .venv\\Scripts\\python.exe register_file_association.py --unregister

Paths are captured at registration time. If you move this project folder,
re-run this script (and create_shortcut.ps1) from the new location.
"""

import os
import sys
import winreg

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PYTHONW_EXE = os.path.join(APP_DIR, ".venv", "Scripts", "pythonw.exe")
MAIN_SCRIPT = os.path.join(APP_DIR, "main.py")
ICON_PATH = os.path.join(APP_DIR, "app_icon.ico")

APP_KEY_NAME = "PDFToolkit.exe"  # under HKCU\Software\Classes\Applications
PROGID = "PDFToolkit.pdf"
CAPABILITIES_KEY = r"Software\PDFToolkit\Capabilities"
FRIENDLY_NAME = "PDF Toolkit"

COMMAND = f'"{PYTHONW_EXE}" "{MAIN_SCRIPT}" "%1"'


def _set(key, name, value):
    winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)


def register():
    if not os.path.exists(PYTHONW_EXE):
        print(f"ERROR: {PYTHONW_EXE} not found - set up the venv first (see README.md).")
        sys.exit(1)

    # 1. Applications\PDFToolkit.exe - makes it show up immediately under
    #    right-click a .pdf -> Open with -> Choose another app.
    with winreg.CreateKey(
        winreg.HKEY_CURRENT_USER, rf"Software\Classes\Applications\{APP_KEY_NAME}"
    ) as k:
        _set(k, "FriendlyAppName", FRIENDLY_NAME)
    with winreg.CreateKey(
        winreg.HKEY_CURRENT_USER,
        rf"Software\Classes\Applications\{APP_KEY_NAME}\shell\open\command",
    ) as k:
        _set(k, "", COMMAND)
    with winreg.CreateKey(
        winreg.HKEY_CURRENT_USER,
        rf"Software\Classes\Applications\{APP_KEY_NAME}\DefaultIcon",
    ) as k:
        _set(k, "", f"{ICON_PATH},0")

    # 2. A ProgID + Capabilities + RegisteredApplications entry - the
    #    formal pattern Windows Settings -> Default apps looks for.
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{PROGID}") as k:
        _set(k, "", "PDF Toolkit Document")
    with winreg.CreateKey(
        winreg.HKEY_CURRENT_USER, rf"Software\Classes\{PROGID}\DefaultIcon"
    ) as k:
        _set(k, "", f"{ICON_PATH},0")
    with winreg.CreateKey(
        winreg.HKEY_CURRENT_USER, rf"Software\Classes\{PROGID}\shell\open\command"
    ) as k:
        _set(k, "", COMMAND)

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CAPABILITIES_KEY) as k:
        _set(k, "ApplicationName", FRIENDLY_NAME)
        _set(k, "ApplicationDescription", "A lightweight PDF viewer and utility toolkit.")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CAPABILITIES_KEY + r"\FileAssociations") as k:
        _set(k, ".pdf", PROGID)

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\RegisteredApplications") as k:
        _set(k, FRIENDLY_NAME, CAPABILITIES_KEY)

    print("Registered PDF Toolkit as an 'Open with' option for .pdf files.")
    print("Right-click any PDF -> Open with -> Choose another app to find it")
    print('(check "Always use this app" there if you want it to stick).')


def _delete_tree(root, path):
    try:
        with winreg.OpenKey(root, path) as key:
            while True:
                try:
                    subkey_name = winreg.EnumKey(key, 0)
                except OSError:
                    break
                _delete_tree(root, f"{path}\\{subkey_name}")
        winreg.DeleteKey(root, path)
    except FileNotFoundError:
        pass


def unregister():
    _delete_tree(winreg.HKEY_CURRENT_USER, rf"Software\Classes\Applications\{APP_KEY_NAME}")
    _delete_tree(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{PROGID}")
    _delete_tree(winreg.HKEY_CURRENT_USER, r"Software\PDFToolkit")
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\RegisteredApplications", 0, winreg.KEY_SET_VALUE
        ) as k:
            winreg.DeleteValue(k, FRIENDLY_NAME)
    except FileNotFoundError:
        pass
    print("Removed PDF Toolkit's file-association registration.")


if __name__ == "__main__":
    if "--unregister" in sys.argv:
        unregister()
    else:
        register()
