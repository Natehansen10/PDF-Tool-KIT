"""
extract_panel.py

Qt panel wrapping pdf_extract_validate.py. Lets the user pick files/folders,
runs the extract-and-validate pipeline off the main thread, and reports
per-file progress plus a final summary.
"""

import os

from PySide6.QtCore import QThread, Signal, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

import app_settings
from pdf_extract_validate import process_pdfs

CLAUDE_NEW_CHAT_URL = "https://claude.ai/new"
# Above this many characters a paste is likely to be rejected or silently
# turned into an attachment by claude.ai - warn and point at the file.
CLAUDE_PASTE_SOFT_LIMIT = 200_000


class ExtractWorker(QThread):
    progress = Signal(str, str)
    finished_processing = Signal(dict)

    def __init__(self, paths, parent=None):
        super().__init__(parent)
        self.paths = paths

    def run(self):
        summary = process_pdfs(self.paths, progress_callback=self._on_progress)
        self.finished_processing.emit(summary)

    def _on_progress(self, path, message):
        self.progress.emit(path, message)


class ExtractPanel(QDialog):
    def __init__(self, parent=None, initial_files=None):
        super().__init__(parent)
        self.setWindowTitle("Extract & Validate Text")
        self.resize(640, 560)
        self.files = []
        self.worker = None
        self.last_output_folder = None
        self.txt_paths = []  # extracted .txt outputs from the last run

        self._build_ui()

        if initial_files:
            self._add_paths(initial_files)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 20)
        layout.setSpacing(12)

        title = QLabel("Extract & Validate Text")
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        layout.addWidget(title)

        picker_row = QHBoxLayout()
        picker_row.setSpacing(8)
        self.add_files_btn = QPushButton("Add Files...")
        self.add_files_btn.clicked.connect(self._add_files)
        self.add_folder_btn = QPushButton("Add Folder...")
        self.add_folder_btn.clicked.connect(self._add_folder)
        self.remove_btn = QPushButton("Remove Selected")
        self.remove_btn.clicked.connect(self._remove_selected)
        picker_row.addWidget(self.add_files_btn)
        picker_row.addWidget(self.add_folder_btn)
        picker_row.addWidget(self.remove_btn)
        picker_row.addStretch()
        layout.addLayout(picker_row)

        self.file_list = QListWidget()
        self.file_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        layout.addWidget(self.file_list)

        self.start_btn = QPushButton("Start Extraction")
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

        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)
        self.open_folder_btn = QPushButton("Open Output Folder")
        self.open_folder_btn.setEnabled(False)
        self.open_folder_btn.clicked.connect(self._open_output_folder)
        self.open_in_claude_btn = QPushButton("Open .txt in Claude")
        self.open_in_claude_btn.setEnabled(False)
        self.open_in_claude_btn.clicked.connect(self._open_in_claude)
        actions_row.addWidget(self.open_folder_btn)
        actions_row.addWidget(self.open_in_claude_btn)
        actions_row.addStretch()
        layout.addLayout(actions_row)

    def _is_running(self):
        return self.worker is not None and self.worker.isRunning()

    def closeEvent(self, event):
        if self._is_running():
            QMessageBox.warning(
                self,
                "Extraction in Progress",
                "Extraction is still running. Wait for it to finish before closing this window.",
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
                self.file_list.addItem(path)

    def _remove_selected(self):
        for item in self.file_list.selectedItems():
            row = self.file_list.row(item)
            self.file_list.takeItem(row)
            self.files.remove(item.text())

    def _set_controls_enabled(self, enabled):
        self.add_files_btn.setEnabled(enabled)
        self.add_folder_btn.setEnabled(enabled)
        self.remove_btn.setEnabled(enabled)
        self.file_list.setEnabled(enabled)
        self.start_btn.setEnabled(enabled)

    def _start(self):
        if not self.files:
            self.log.append("No files selected.")
            return

        self._set_controls_enabled(False)
        self.open_folder_btn.setEnabled(False)
        self.open_in_claude_btn.setEnabled(False)
        self.txt_paths = []
        self.summary_label.setText("")
        self.log.clear()
        self.log.append(f"Starting extraction on {len(self.files)} file(s)...")

        self.worker = ExtractWorker(list(self.files))
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_processing.connect(self._on_finished)
        self.worker.start()

    def _on_progress(self, path, message):
        self.log.append(f"{os.path.basename(path)}: {message}")

    def _on_finished(self, summary):
        processed = summary["processed"]
        skipped = summary["skipped"]

        total_flagged = sum(flagged for _, _, _, _, flagged in processed)
        searchable_count = sum(1 for _, _, _, searchable, _ in processed if searchable)
        self.log.append("")
        self.log.append(f"Done. {len(processed)} processed, {len(skipped)} skipped.")
        for _, _, _, searchable_path, _ in processed:
            if searchable_path:
                self.log.append(f"  Wrote searchable PDF: {os.path.basename(searchable_path)}")
        for path, reason in skipped:
            self.log.append(f"  SKIPPED {os.path.basename(path)}: {reason}")

        self.summary_label.setText(
            f"Processed {len(processed)} file(s), skipped {len(skipped)}. "
            f"{total_flagged} page(s) flagged for manual review across all files. "
            f"{searchable_count} file(s) needed OCR and got a searchable/copy-pasteable PDF."
        )

        if processed:
            self.last_output_folder = os.path.dirname(processed[-1][1])
            self.open_folder_btn.setEnabled(True)

        self.txt_paths = [
            text_path
            for _, text_path, _, _, _ in processed
            if text_path and os.path.exists(text_path)
        ]
        self.open_in_claude_btn.setEnabled(bool(self.txt_paths))

        self._set_controls_enabled(True)

    def _open_output_folder(self):
        if self.last_output_folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.last_output_folder))

    def _open_in_claude(self):
        """Copy the extracted text to the clipboard and open a new Claude
        chat in the browser to paste it into. (There's no supported way to
        hand a local file straight to a Claude conversation, and the text
        is usually far too long to pass in the URL.)"""
        if not self.txt_paths:
            return

        chunks = []
        unreadable = []
        multi = len(self.txt_paths) > 1
        for path in self.txt_paths:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    content = f.read()
            except OSError as exc:
                unreadable.append(f"{os.path.basename(path)} ({exc})")
                continue
            if multi:
                chunks.append(f"===== {os.path.basename(path)} =====\n{content}")
            else:
                chunks.append(content)

        if not chunks:
            self.summary_label.setText(
                "Couldn't read the extracted .txt file(s): " + ", ".join(unreadable)
            )
            return

        label = (
            f"{len(chunks)} PDF text extractions"
            if multi
            else os.path.basename(self.txt_paths[0])
        )
        payload = (
            f"The following is text extracted from {label} with PDF Toolkit.\n\n"
            + "\n\n".join(chunks)
        )

        QApplication.clipboard().setText(payload)
        QDesktopServices.openUrl(QUrl(CLAUDE_NEW_CHAT_URL))

        if len(payload) > CLAUDE_PASTE_SOFT_LIMIT:
            msg = (
                f"Extracted text copied to the clipboard, but it's long "
                f"(~{len(payload):,} characters) and Claude may not accept it as a "
                f"single pasted message. If so, attach the file instead: "
                f"{self.txt_paths[0]}"
            )
        else:
            msg = (
                "Extracted text copied to the clipboard. Opening Claude - "
                "press Ctrl+V in a new chat to paste it."
            )
        if unreadable:
            msg += "  (Skipped unreadable: " + ", ".join(unreadable) + ")"
        self.summary_label.setText(msg)
