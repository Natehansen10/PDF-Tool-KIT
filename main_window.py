"""
main_window.py

Qt application shell: a sidebar of tools (driven by a data-defined list,
so adding a tool later means adding one entry) and a central PDF viewer.
"""

import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QSpinBox,
    QStatusBar,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

import app_settings
from combine_panel import CombinePanel
from extract_panel import ExtractPanel
from pdf_extract_validate import cleanup_unlocked_copy, unlock_pdf
from viewer import DEFAULT_ZOOM, PdfViewer

SIDEBAR_WIDTH = 220
# When frozen by PyInstaller, bundled data (the icon) lives under
# sys._MEIPASS, not next to this source file.
if getattr(sys, "frozen", False):
    APP_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
ICON_PATH = os.path.join(APP_DIR, "app_icon.ico")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PDF Toolkit")
        self.resize(1200, 850)
        if os.path.exists(ICON_PATH):
            self.setWindowIcon(QIcon(ICON_PATH))

        # Tool definitions drive the sidebar. Add an entry here (and a
        # matching handler method) to add a new tool - no layout changes.
        self.tools = [
            {"id": "open", "icon": "📂", "label": "Open PDF", "handler": self.action_open_pdf},
            {
                "id": "extract",
                "icon": "🔎",
                "label": "Extract & Validate Text",
                "handler": self.action_extract,
            },
            {"id": "combine", "icon": "📑", "label": "Combine PDFs", "handler": self.action_combine},
        ]
        self._open_panels = []
        self._unlocked_copy = None  # temp unlock of the file in the viewer, if any

        self._build_ui()
        self._build_shortcuts()
        self.setAcceptDrops(True)

    def _build_ui(self):
        central = QWidget()
        root_layout = QHBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        root_layout.addWidget(self._build_sidebar())

        viewer_container = QWidget()
        viewer_layout = QVBoxLayout(viewer_container)
        viewer_layout.setContentsMargins(0, 0, 0, 0)
        viewer_layout.setSpacing(0)
        viewer_layout.addWidget(self._build_toolbar())

        self.viewer = PdfViewer()
        self.viewer.document_loaded.connect(self._on_document_loaded)
        self.viewer.zoom_changed.connect(self._on_zoom_changed)
        self.viewer.page_changed.connect(self._on_page_changed)
        viewer_layout.addWidget(self.viewer)

        root_layout.addWidget(viewer_container, stretch=1)

        self.setCentralWidget(central)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Ready")

    def _build_sidebar(self):
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(SIDEBAR_WIDTH)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 16, 0, 12)
        layout.setSpacing(6)

        heading = QLabel("TOOLS")
        heading.setObjectName("sidebarHeading")
        layout.addWidget(heading)

        self.tool_list = QListWidget()
        self.tool_list.setObjectName("sidebarList")
        for tool in self.tools:
            item = QListWidgetItem(f"{tool['icon']}   {tool['label']}")
            item.setData(Qt.UserRole, tool["id"])
            self.tool_list.addItem(item)
        self.tool_list.itemClicked.connect(self._on_tool_clicked)
        layout.addWidget(self.tool_list)
        layout.addStretch()

        return sidebar

    def _build_toolbar(self):
        toolbar = QToolBar()
        toolbar.setMovable(False)

        zoom_out_action = QAction("Zoom Out", self)
        zoom_out_action.setShortcut(QKeySequence.ZoomOut)
        zoom_out_action.triggered.connect(lambda: self.viewer.zoom_out())
        toolbar.addAction(zoom_out_action)

        zoom_in_action = QAction("Zoom In", self)
        zoom_in_action.setShortcut(QKeySequence.ZoomIn)
        zoom_in_action.triggered.connect(lambda: self.viewer.zoom_in())
        toolbar.addAction(zoom_in_action)

        reset_zoom_action = QAction("Reset Zoom", self)
        reset_zoom_action.setShortcut("Ctrl+0")
        reset_zoom_action.triggered.connect(lambda: self.viewer.reset_zoom())
        toolbar.addAction(reset_zoom_action)

        fit_width_action = QAction("Fit Width", self)
        fit_width_action.triggered.connect(lambda: self.viewer.fit_width())
        toolbar.addAction(fit_width_action)

        toolbar.addSeparator()

        self.zoom_label = QLabel("")
        toolbar.addWidget(self.zoom_label)
        self._update_zoom_label(DEFAULT_ZOOM)

        toolbar.addSeparator()

        toolbar.addWidget(QLabel("Page: "))
        self.page_spinbox = QSpinBox()
        self.page_spinbox.setMinimum(1)
        self.page_spinbox.setMaximum(1)
        self.page_spinbox.setEnabled(False)
        self.page_spinbox.editingFinished.connect(
            lambda: self.viewer.go_to_page(self.page_spinbox.value())
        )
        toolbar.addWidget(self.page_spinbox)

        self.page_count_label = QLabel(" / 0")
        toolbar.addWidget(self.page_count_label)

        return toolbar

    def _build_shortcuts(self):
        open_action = QAction("Open PDF", self)
        open_action.setShortcut(QKeySequence.Open)  # Ctrl+O
        open_action.triggered.connect(self.action_open_pdf)
        self.addAction(open_action)

    def closeEvent(self, event):
        busy = [p for p in self._open_panels if p._is_running()]
        if busy:
            QMessageBox.warning(
                self,
                "Job in Progress",
                "A tool is still running (Extract or Combine). Wait for it to "
                "finish before closing PDF Toolkit.",
            )
            event.ignore()
            return
        self.viewer.close_document()
        cleanup_unlocked_copy(self._unlocked_copy)
        self._unlocked_copy = None
        event.accept()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(
            url.toLocalFile().lower().endswith(".pdf") for url in event.mimeData().urls()
        ):
            event.acceptProposedAction()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(".pdf"):
                self._load_pdf(path)
                break

    def _on_tool_clicked(self, item):
        tool_id = item.data(Qt.UserRole)
        for tool in self.tools:
            if tool["id"] == tool_id:
                tool["handler"]()
                return

    def _on_document_loaded(self, path, page_count):
        self.setWindowTitle(f"PDF Toolkit - {os.path.basename(path)}")
        self.status_bar.showMessage(f"Loaded {os.path.basename(path)} ({page_count} pages)")
        self.page_spinbox.setEnabled(page_count > 0)
        self.page_spinbox.setMaximum(max(1, page_count))
        self.page_spinbox.blockSignals(True)
        self.page_spinbox.setValue(1)
        self.page_spinbox.blockSignals(False)
        self.page_count_label.setText(f" / {page_count}")

    def _on_zoom_changed(self, zoom):
        self._update_zoom_label(zoom)

    def _update_zoom_label(self, zoom):
        if hasattr(self, "zoom_label"):
            self.zoom_label.setText(f"{int(zoom * 100)}%")

    def _on_page_changed(self, current_page, total_pages):
        self.page_spinbox.blockSignals(True)
        self.page_spinbox.setValue(current_page)
        self.page_spinbox.blockSignals(False)

    # --- Tool handlers -----------------------------------------------

    def action_open_pdf(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open PDF", app_settings.get_last_dir(), "PDF Files (*.pdf)"
        )
        if not path:
            return
        app_settings.set_last_dir_from_file(path)
        self._load_pdf(path)

    def open_file(self, path):
        """Public entry point for opening a PDF passed in from outside the
        UI - e.g. a command-line argument when launched via a file
        association or shortcut."""
        self._load_pdf(path)

    def _load_pdf(self, path):
        try:
            usable_path = unlock_pdf(path)
        except RuntimeError as exc:
            QMessageBox.critical(self, "Cannot Open PDF", str(exc))
            return
        previous_copy = self._unlocked_copy
        try:
            self.viewer.open_pdf(usable_path, source_path=path)
        except Exception as exc:
            if usable_path != path:
                cleanup_unlocked_copy(usable_path)
            QMessageBox.critical(self, "Cannot Open PDF", f"Failed to open '{path}':\n{exc}")
            return
        self._unlocked_copy = usable_path if usable_path != path else None
        if previous_copy and previous_copy != self._unlocked_copy:
            cleanup_unlocked_copy(previous_copy)

    def action_extract(self):
        initial_files = [self.viewer.source_path] if self.viewer.has_document() else None
        panel = ExtractPanel(self, initial_files=initial_files)
        panel.finished.connect(lambda: self._forget_panel(panel))
        panel.show()
        self._open_panels.append(panel)

    def action_combine(self):
        initial_files = [self.viewer.source_path] if self.viewer.has_document() else None
        panel = CombinePanel(self, initial_files=initial_files)
        panel.finished.connect(lambda: self._forget_panel(panel))
        panel.show()
        self._open_panels.append(panel)

    def _forget_panel(self, panel):
        if panel in self._open_panels:
            self._open_panels.remove(panel)
