"""
main.py

Entry point for the PDF Toolkit desktop app. Optionally accepts a PDF
path as its first argument (e.g. when launched via a file association or
"Open with") and loads it into the viewer on startup.
"""

import os
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from main_window import ICON_PATH, MainWindow
from theme import apply_theme


def main():
    app = QApplication(sys.argv)
    apply_theme(app)
    if os.path.exists(ICON_PATH):
        app.setWindowIcon(QIcon(ICON_PATH))

    window = MainWindow()
    window.show()

    if len(sys.argv) > 1 and sys.argv[1].lower().endswith(".pdf") and os.path.exists(sys.argv[1]):
        window.open_file(sys.argv[1])

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
