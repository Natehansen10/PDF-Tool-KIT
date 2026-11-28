"""
combine_panel.py

Qt panel wrapping pdf_combine.py. Lets the user build an ordered list of
PDFs (manually reordered or sorted on-demand), then merges them off the
main thread with a live progress log and a final summary.
"""

import os

from PySide6.QtCore import QThread, Signal, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

import app_settings
from pdf_combine import merge_pdfs, sort_alphabetically, sort_by_number

DEFAULT_OUTPUT_NAME = "Combined.pdf"


class CombineWorker(QThread):
    progress = Signal(str, str)
    finished_merging = Signal(dict)

    def __init__(self, paths, output_path, parent=None):
        super().__init__(parent)
        self.paths = paths
        self.output_path = output_path

    def run(self):
        try:
            summary = merge_pdfs(self.paths, self.output_path, progress_callback=self._on_progress)
        except Exception as exc:
            summary = {"error": str(exc)}
        self.finished_merging.emit(summary)

    def _on_progress(self, path, message):
        self.progress.emit(path, message)


class CombinePanel(QDialog):
    def __init__(self, parent=None, initial_files=None):
        super().__init__(parent)
        self.setWindowTitle("Combine PDFs")
        self.resize(680, 620)
        self.files = []
        self.worker = None
        self.output_path = None

        self._build_ui()

        if initial_files:
            self._add_paths(initial_files)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 20)
        layout.setSpacing(12)

        title = QLabel("Combine PDFs")
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        layout.addWidget(title)

        picker_row = QHBoxLayout()
        picker_row.setSpacing(8)
        self.add_files_btn = QPushButton("Add Files...")
        self.add_files_btn.clicked.connect(self._add_files)
        self.add_folder_btn = QPushButton("Add Folder...")
        self.add_folder_btn.clicked.connect(self._add_folder)
        picker_row.addWidget(self.add_files_btn)
        picker_row.addWidget(self.add_folder_btn)
        picker_row.addStretch()
        layout.addLayout(picker_row)

        body_row = QHBoxLayout()
        body_row.setSpacing(10)
        self.file_list = QListWidget()
        body_row.addWidget(self.file_list, stretch=1)

        controls_col = QVBoxLayout()
        controls_col.setSpacing(6)
        self.remove_btn = QPushButton("Remove")
        self.remove_btn.clicked.connect(self._remove_selected)
        self.up_btn = QPushButton("Move Up")
        self.up_btn.clicked.connect(self._move_up)
        self.down_btn = QPushButton("Move Down")
        self.down_btn.clicked.connect(self._move_down)
        self.sort_num_btn = QPushButton("Sort by Number")
        self.sort_num_btn.clicked.connect(self._sort_by_number)
        self.sort_alpha_btn = QPushButton("Sort Alphabetically")
        self.sort_alpha_btn.clicked.connect(self._sort_alphabetically)
        self.reorder_buttons = (
            self.remove_btn,
            self.up_btn,
            self.down_btn,
            self.sort_num_btn,
            self.sort_alpha_btn,
        )
        for btn in self.reorder_buttons:
            controls_col.addWidget(btn)
        controls_col.addStretch()
        body_row.addLayout(controls_col)

        layout.addLayout(body_row)

        output_row = QHBoxLayout()
        output_row.setSpacing(8)
        output_row.addWidget(QLabel("Output filename:"))
        self.output_name_edit = QLineEdit(DEFAULT_OUTPUT_NAME)
        output_row.addWidget(self.output_name_edit)
        layout.addLayout(output_row)

        self.start_btn = QPushButton("Combine PDFs")
        self.start_btn.setObjectName("primaryButton")
        self.start_btn.clicked.connect(self._start)
        layout.addWidget(self.start_btn)

        progress_heading = QLabel("PROGRESS")
        progress_heading.setObjectName("sidebarHeading")
        progress_heading.setStyleSheet("padding: 4px 0;")
        layout.addWidget(progress_heading)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        layout.addWidget(self.log)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("summaryLabel")
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)

        self.open_folder_btn = QPushButton("Open Output Folder")
        self.open_folder_btn.setEnabled(False)
        self.open_folder_btn.clicked.connect(self._open_output_folder)
        layout.addWidget(self.open_folder_btn)

    def _is_running(self):
        return self.worker is not None and self.worker.isRunning()

    def closeEvent(self, event):
        if self._is_running():
            QMessageBox.warning(
                self,
                "Combine in Progress",
                "Combining PDFs is still running. Wait for it to finish before closing this window.",
            )
            event.ignore()
            return
        event.accept()

    def _add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Select PDF Files", app_settings.get_last_dir(), "PDF Files (*.pdf)"
        )
        if paths:
            app_settings.set_last_dir_from_file(paths[0])
        self._add_paths(paths)

    def _add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Folder", app_settings.get_last_dir())
        if not folder:
            return
        app_settings.set_last_dir(folder)
        pdfs = [
            os.path.join(folder, f)
            for f in sorted(os.listdir(folder))
            if f.lower().endswith(".pdf")
        ]
        self._add_paths(pdfs)

    def _add_paths(self, paths):
        for path in paths:
            if path not in self.files:
                self.files.append(path)
        self._refresh_list()

    def _refresh_list(self):
        self.file_list.clear()
        for path in self.files:
            self.file_list.addItem(path)

    def _selected_index(self):
        row = self.file_list.currentRow()
        return row if row >= 0 else None

    def _remove_selected(self):
        for item in self.file_list.selectedItems():
            path = item.text()
            if path in self.files:
                self.files.remove(path)
        self._refresh_list()

    def _swap_rows(self, i, j):
        """Swaps two adjacent rows' text in place, instead of clearing and
        rebuilding the whole list widget just to move one item - matters
        once a merge list has more than a handful of files, since Move
        Up/Down is the kind of thing people click repeatedly."""
        self.files[i], self.files[j] = self.files[j], self.files[i]
        item_i, item_j = self.file_list.item(i), self.file_list.item(j)
        item_i.setText(self.files[i])
        item_j.setText(self.files[j])
        self.file_list.setCurrentRow(j)

    def _move_up(self):
        i = self._selected_index()
        if i is None or i == 0:
            return
        self._swap_rows(i - 1, i)

    def _move_down(self):
        i = self._selected_index()
        if i is None or i == len(self.files) - 1:
            return
        self._swap_rows(i, i + 1)

    def _sort_by_number(self):
        self.files = sort_by_number(self.files)
        self._refresh_list()

    def _sort_alphabetically(self):
        self.files = sort_alphabetically(self.files)
        self._refresh_list()

    def _set_controls_enabled(self, enabled):
        self.add_files_btn.setEnabled(enabled)
        self.add_folder_btn.setEnabled(enabled)
        self.file_list.setEnabled(enabled)
        self.output_name_edit.setEnabled(enabled)
        self.start_btn.setEnabled(enabled)
        for btn in self.reorder_buttons:
            btn.setEnabled(enabled)

    def _start(self):
        if not self.files:
            self.log.append("No files selected.")
            return

        filename = self.output_name_edit.text().strip() or DEFAULT_OUTPUT_NAME
        if not filename.lower().endswith(".pdf"):
            filename += ".pdf"
        folder = os.path.dirname(self.files[0])
        output_path = os.path.join(folder, filename)

        # Refuse to merge into a name that collides with one of the source
        # files - open(output_path, "wb") would truncate it mid-merge.
        if any(os.path.normcase(output_path) == os.path.normcase(p) for p in self.files):
            QMessageBox.critical(
                self,
                "Invalid Output Filename",
                f"'{filename}' is one of the files being merged. Choose a different output filename.",
            )
            return

        if os.path.exists(output_path):
            reply = QMessageBox.question(
                self,
                "Overwrite File?",
                f"'{filename}' already exists in that folder. Overwrite it?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return

        self._set_controls_enabled(False)
        self.open_folder_btn.setEnabled(False)
        self.summary_label.setText("")
        self.log.clear()
        self.log.append(f"Combining {len(self.files)} file(s) into {output_path} ...")

        self.worker = CombineWorker(list(self.files), output_path)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_merging.connect(self._on_finished)
        self.worker.start()

    def _on_progress(self, path, message):
        self.log.append(f"{os.path.basename(path)}: {message}")

    def _on_finished(self, summary):
        self._set_controls_enabled(True)

        if "error" in summary:
            self.log.append(f"FAILED: {summary['error']}")
            self.summary_label.setText(f"Combine failed: {summary['error']}")
            return

        merged = summary["merged"]
        skipped = summary["skipped"]
        self.log.append("")
        self.log.append(
            f"Done. {len(merged)} file(s) merged, {len(skipped)} skipped, "
            f"{summary['total_pages']} total pages."
        )
        for path, reason in skipped:
            self.log.append(f"  SKIPPED {os.path.basename(path)}: {reason}")

        self.summary_label.setText(
            f"Merged {len(merged)} file(s) ({summary['total_pages']} pages) into "
            f"{os.path.basename(summary['output_path'])}. {len(skipped)} file(s) skipped."
        )

        self.output_path = summary["output_path"]
        self.open_folder_btn.setEnabled(True)

    def _open_output_folder(self):
        if self.output_path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(self.output_path)))
