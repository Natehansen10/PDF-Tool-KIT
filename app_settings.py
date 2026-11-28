"""
app_settings.py

Tiny persisted-settings helper shared by the main window and both tool
panels, so every file/folder picker remembers where you were last -
instead of dumping you back at some default folder every single time.
"""

import os

from PySide6.QtCore import QSettings

_settings = QSettings("PDFToolkit", "PDFToolkit")


def get_last_dir():
    path = _settings.value("last_dir", "")
    if path and os.path.isdir(path):
        return path
    return ""


def set_last_dir_from_file(file_path):
    if file_path:
        _settings.setValue("last_dir", os.path.dirname(file_path))


def set_last_dir(dir_path):
    if dir_path:
        _settings.setValue("last_dir", dir_path)
