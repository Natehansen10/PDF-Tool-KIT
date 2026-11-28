"""
viewer.py

Reusable PDF viewer widget. Renders pages via PyMuPDF (fitz) into a
continuously-scrollable, zoomable area. Isolated from the rest of the
app - it only knows how to display a PDF, not what tool triggered it.

Pages are virtualized: only pages near the viewport are actually rendered
to pixmaps (with a small buffer above/below), and pages that scroll far
out of view are released again. This is what keeps opening and scrolling
a large PDF fast and light on memory instead of rendering every page
up front.
"""

import fitz  # PyMuPDF
from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

MIN_ZOOM = 0.25
MAX_ZOOM = 5.0
ZOOM_STEP = 1.25
DEFAULT_ZOOM = 1.25

PAGE_MARGIN = 12
PAGE_SPACING = 12
RENDER_BUFFER_VIEWPORTS = 1  # render this many extra viewport-heights above/below
KEEP_BUFFER_VIEWPORTS = 3  # only release pages once they're this far out of view


def _page_shadow():
    """A fresh drop-shadow effect instance - each widget needs its own,
    Qt doesn't allow sharing one QGraphicsEffect across widgets."""
    effect = QGraphicsDropShadowEffect()
    effect.setBlurRadius(20)
    effect.setOffset(0, 3)
    effect.setColor(QColor(0, 0, 0, 55))
    return effect


class PdfViewer(QWidget):
    """Continuous-scroll, zoomable, virtualized PDF page viewer."""

    document_loaded = Signal(str, int)  # path, page_count
    zoom_changed = Signal(float)
    page_changed = Signal(int, int)  # current page (1-based), total pages

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc = None
        self.current_path = None  # what's actually being rendered
        self.source_path = None  # original user-facing file it stands in for
        self.zoom = DEFAULT_ZOOM
        self._zoom_in_progress = False

        self.page_point_sizes = []  # [(width_pt, height_pt), ...] per page
        self.page_widgets = []
        self.page_heights = []  # rendered pixel height per page (current zoom)
        self.page_offsets = []  # top-y of each page within the container
        self.rendered = set()
        self.current_page_index = -1

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("viewerScrollArea")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setAlignment(Qt.AlignHCenter)
        self.scroll_area.verticalScrollBar().valueChanged.connect(self._update_visible_pages)
        self.scroll_area.viewport().installEventFilter(self)

        self.page_container = QWidget()
        self.page_container.setObjectName("pageContainer")
        self.page_layout = QVBoxLayout(self.page_container)
        self.page_layout.setSpacing(PAGE_SPACING)
        self.page_layout.setContentsMargins(PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN)
        self.page_layout.setAlignment(Qt.AlignHCenter | Qt.AlignTop)

        self.scroll_area.setWidget(self.page_container)
        layout.addWidget(self.scroll_area)

        self._show_placeholder()

    # --- Qt overrides --------------------------------------------------

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_visible_pages()

    def eventFilter(self, obj, event):
        if obj is self.scroll_area.viewport() and event.type() == QEvent.Wheel:
            if event.modifiers() & Qt.ControlModifier:
                if event.angleDelta().y() > 0:
                    self.zoom_in()
                else:
                    self.zoom_out()
                return True
        return super().eventFilter(obj, event)

    # --- Placeholder / teardown -----------------------------------------

    def _show_placeholder(self):
        self._clear_container()
        placeholder = QLabel("Open a PDF to get started")
        placeholder.setObjectName("placeholderLabel")
        placeholder.setAlignment(Qt.AlignCenter)
        self.page_layout.addWidget(placeholder)

    def _clear_container(self):
        while self.page_layout.count():
            item = self.page_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.page_widgets = []
        self.page_heights = []
        self.page_offsets = []
        self.rendered = set()
        self.current_page_index = -1

    # --- Loading ---------------------------------------------------------

    def open_pdf(self, path, source_path=None):
        """Open a PDF file. Caller is responsible for unlocking it first
        if it's owner-locked.

        `path` is what gets rendered; `source_path`, if given, is the
        original user-facing file it stands in for (e.g. when `path` is an
        unlocked temp copy). Tools should read `self.source_path`, which
        falls back to `path` when no source is supplied."""
        doc = fitz.open(path)
        if self.doc is not None:
            self.doc.close()
        self.doc = doc
        self.current_path = path
        self.source_path = source_path or path
        self.zoom = DEFAULT_ZOOM
        self.page_point_sizes = [(p.rect.width, p.rect.height) for p in doc]
        self._rebuild_layout()
        self.document_loaded.emit(path, len(doc))

    def has_document(self):
        return self.doc is not None

    def page_count(self):
        return len(self.page_widgets)

    def close_document(self):
        if self.doc is not None:
            self.doc.close()
            self.doc = None
        self.current_path = None
        self.source_path = None
        self.page_point_sizes = []
        self._show_placeholder()

    # --- Layout / virtualized rendering -----------------------------------

    def _rebuild_layout(self):
        """Creates one correctly-sized placeholder widget per page (cheap -
        no rendering happens here), then renders whatever ends up visible.
        Used only when opening a document - see _rezoom_layout for zoom
        changes, which resizes these same widgets in place instead of
        tearing down and recreating the whole document's widgets just to
        change size."""
        self._clear_container()
        if self.doc is None:
            return

        for w_pt, h_pt in self.page_point_sizes:
            w_px = max(1, round(w_pt * self.zoom))
            h_px = max(1, round(h_pt * self.zoom))
            label = QLabel()
            label.setObjectName("pageLabel")
            label.setFixedSize(w_px, h_px)
            label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            label.setGraphicsEffect(_page_shadow())
            self.page_layout.addWidget(label)
            self.page_widgets.append(label)
            self.page_heights.append(h_px)

        self._compute_offsets()
        self._flush_layout_and_show(keep_page_index=None)

    def _rezoom_layout(self, keep_page_index=None):
        """Used on every zoom change. Resizes the existing page widgets in
        place instead of destroying and recreating all of them (and their
        drop-shadow effects) just to change size - for a large document,
        _rebuild_layout's approach meant every zoom click was O(total
        pages) of widget churn instead of O(pages actually on screen)."""
        if self.doc is None or not self.page_widgets:
            return

        for i, (w_pt, h_pt) in enumerate(self.page_point_sizes):
            w_px = max(1, round(w_pt * self.zoom))
            h_px = max(1, round(h_pt * self.zoom))
            label = self.page_widgets[i]
            label.setFixedSize(w_px, h_px)
            label.clear()  # old pixmap is the wrong size/resolution now
            self.page_heights[i] = h_px
        self.rendered = set()

        self._compute_offsets()
        self._flush_layout_and_show(keep_page_index=keep_page_index)

    def _flush_layout_and_show(self, keep_page_index):
        # Adding/resizing widgets only *posts* a layout request - Qt doesn't
        # recompute the container's geometry (and thus the scrollbar's
        # range) until the event loop processes it. Flush that now, or the
        # setValue() below gets silently clamped to the stale range and we
        # land on the wrong page after a zoom change.
        QApplication.processEvents()

        if keep_page_index is not None and 0 <= keep_page_index < len(self.page_offsets):
            self.scroll_area.verticalScrollBar().setValue(self.page_offsets[keep_page_index])
        else:
            self.scroll_area.verticalScrollBar().setValue(0)

        self._update_visible_pages()

    def _compute_offsets(self):
        offsets = []
        y = PAGE_MARGIN
        for h in self.page_heights:
            offsets.append(y)
            y += h + PAGE_SPACING
        self.page_offsets = offsets

    def _update_visible_pages(self):
        if not self.page_widgets:
            return

        vp_height = max(1, self.scroll_area.viewport().height())
        scroll_val = self.scroll_area.verticalScrollBar().value()

        render_top = scroll_val - vp_height * RENDER_BUFFER_VIEWPORTS
        render_bottom = scroll_val + vp_height * (1 + RENDER_BUFFER_VIEWPORTS)
        keep_top = scroll_val - vp_height * KEEP_BUFFER_VIEWPORTS
        keep_bottom = scroll_val + vp_height * (1 + KEEP_BUFFER_VIEWPORTS)

        first_visible = None
        for i, top in enumerate(self.page_offsets):
            bottom = top + self.page_heights[i]
            if bottom >= render_top and top <= render_bottom:
                if i not in self.rendered:
                    self._render_page(i)
                if first_visible is None and bottom >= scroll_val:
                    first_visible = i
            elif i in self.rendered and (bottom < keep_top or top > keep_bottom):
                self._unrender_page(i)

        if first_visible is not None and first_visible != self.current_page_index:
            self.current_page_index = first_visible
            self.page_changed.emit(first_visible + 1, len(self.page_widgets))

    def _render_page(self, index):
        matrix = fitz.Matrix(self.zoom, self.zoom)
        pix = self.doc[index].get_pixmap(matrix=matrix)
        image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
        label = self.page_widgets[index]
        label.setPixmap(QPixmap.fromImage(image))
        if label.width() != pix.width or label.height() != pix.height:
            # PyMuPDF's rounding can be a pixel off from our point-based
            # estimate - true up the size and downstream offsets.
            label.setFixedSize(pix.width, pix.height)
            self.page_heights[index] = pix.height
            self._compute_offsets()
        self.rendered.add(index)

    def _unrender_page(self, index):
        self.page_widgets[index].clear()
        self.rendered.discard(index)

    # --- Zoom -------------------------------------------------------------

    def set_zoom(self, zoom):
        zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        # _rezoom_layout pumps the event loop (see _flush_layout_and_show);
        # a wheel-zoom that arrives during that pump would otherwise re-enter
        # here and recurse. Coalesce instead: drop re-entrant calls.
        if zoom == self.zoom or self._zoom_in_progress:
            return
        self._zoom_in_progress = True
        try:
            keep_index = self.current_page_index if self.doc is not None else None
            self.zoom = zoom
            if self.doc is not None:
                self._rezoom_layout(keep_page_index=keep_index)
            self.zoom_changed.emit(self.zoom)
        finally:
            self._zoom_in_progress = False

    def zoom_in(self):
        self.set_zoom(self.zoom * ZOOM_STEP)

    def zoom_out(self):
        self.set_zoom(self.zoom / ZOOM_STEP)

    def reset_zoom(self):
        self.set_zoom(DEFAULT_ZOOM)

    def fit_width(self):
        if self.doc is None or not self.page_point_sizes:
            return
        viewport_width = self.scroll_area.viewport().width() - 2 * PAGE_MARGIN - 2
        # Fit the page currently in view, not page 0 - documents can mix
        # page sizes (e.g. a landscape exhibit among portrait pages).
        idx = self.current_page_index
        if not 0 <= idx < len(self.page_point_sizes):
            idx = 0
        w_pt = self.page_point_sizes[idx][0]
        if w_pt <= 0 or viewport_width <= 0:
            return
        self.set_zoom(viewport_width / w_pt)

    # --- Navigation ---------------------------------------------------------

    def go_to_page(self, page_number):
        """page_number is 1-based."""
        if not self.page_offsets:
            return
        index = max(0, min(len(self.page_offsets) - 1, page_number - 1))
        self.scroll_area.verticalScrollBar().setValue(self.page_offsets[index])
        self._update_visible_pages()
