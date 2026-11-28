"""
pdf_extract_validate.py

Unlocks a PDF, extracts text using two independent engines, cross-validates
the results page by page, OCRs any image-only pages, and flags anything
that looks unreliable instead of silently returning bad text.

GUI-callable module (no CLI). The app calls process_pdf() directly, or
unlock_pdf() alone when it just needs a renderable copy of a locked file.

REQUIREMENTS:
    pip install pikepdf pymupdf pytesseract pillow
    poppler-utils (pdftotext) must be on PATH, or installed at one of the
        common locations checked in _PDFTOTEXT_FALLBACKS below, or set
        POPPLER_PDFTOTEXT_PATH explicitly. (PATH alone isn't reliable here -
        a shortcut or file-association launch doesn't always inherit the
        same PATH a dev terminal does, even on the same machine.)
    Tesseract OCR engine installed separately:
        https://github.com/UB-Mannheim/tesseract/wiki
    If tesseract.exe isn't on PATH, set TESSERACT_PATH below.
"""

import atexit
import glob
import os
import re
import shutil
import subprocess
import tempfile

import pikepdf
import fitz  # PyMuPDF

TESSERACT_PATH = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
POPPLER_PDFTOTEXT_PATH = None  # e.g. r"C:\poppler\Library\bin\pdftotext.exe"
WORD_COUNT_MISMATCH_THRESHOLD = 0.20
MIN_CHARS_FOR_NATIVE_TEXT = 30
OCR_DPI = 300

# Common install locations to fall back to if `pdftotext` isn't resolvable
# via PATH - a launcher's environment (a shortcut, "Open with", or a
# service) often doesn't inherit the same PATH a dev terminal does, even
# when a terminal on the same machine can find it fine. Built lazily (see
# _resolve_pdftotext) rather than at import time, so a normal run - where
# PATH or POPPLER_PDFTOTEXT_PATH already resolves it - never pays for the
# glob() filesystem scans below at all.
_PDFTOTEXT_FALLBACK_LITERALS = [
    r"C:\Program Files\Git\mingw64\bin\pdftotext.exe",
    r"C:\Program Files\poppler\Library\bin\pdftotext.exe",
    r"C:\poppler\Library\bin\pdftotext.exe",
]
_PDFTOTEXT_FALLBACK_GLOBS = [
    r"C:\Program Files\poppler*\bin\pdftotext.exe",
    r"C:\poppler*\Library\bin\pdftotext.exe",
]

_pdftotext_exe_cache = None


def _resolve_pdftotext():
    global _pdftotext_exe_cache
    if _pdftotext_exe_cache:
        return _pdftotext_exe_cache

    if POPPLER_PDFTOTEXT_PATH and os.path.exists(POPPLER_PDFTOTEXT_PATH):
        _pdftotext_exe_cache = POPPLER_PDFTOTEXT_PATH
        return _pdftotext_exe_cache

    found = shutil.which("pdftotext")
    if found:
        _pdftotext_exe_cache = found
        return _pdftotext_exe_cache

    for candidate in _PDFTOTEXT_FALLBACK_LITERALS:
        if os.path.exists(candidate):
            _pdftotext_exe_cache = candidate
            return _pdftotext_exe_cache

    for pattern in _PDFTOTEXT_FALLBACK_GLOBS:
        matches = glob.glob(pattern)
        if matches:
            _pdftotext_exe_cache = matches[0]
            return _pdftotext_exe_cache

    return None

if TESSERACT_PATH:
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH
else:
    try:
        import pytesseract
    except ImportError:
        pytesseract = None


# Owner-lock is removed into a throwaway copy in a per-session temp dir,
# never next to the user's source file. The dir is created lazily (a run
# with no locked files never makes one) and wiped on interpreter exit;
# callers can also drop a copy early via cleanup_unlocked_copy().
_UNLOCK_TEMP_DIR = None
_unlocked_copies = set()


def _ensure_unlock_temp_dir():
    global _UNLOCK_TEMP_DIR
    if _UNLOCK_TEMP_DIR is None:
        _UNLOCK_TEMP_DIR = tempfile.mkdtemp(prefix="pdftoolkit_unlocked_")
        atexit.register(_purge_unlock_temp_dir)
    return _UNLOCK_TEMP_DIR


def _purge_unlock_temp_dir():
    global _UNLOCK_TEMP_DIR
    if _UNLOCK_TEMP_DIR and os.path.isdir(_UNLOCK_TEMP_DIR):
        shutil.rmtree(_UNLOCK_TEMP_DIR, ignore_errors=True)
    _UNLOCK_TEMP_DIR = None
    _unlocked_copies.clear()


def cleanup_unlocked_copy(path):
    """Delete a temp copy previously returned by unlock_pdf. No-op for
    None or for any path that unlock_pdf didn't create (e.g. an
    unencrypted original that was returned unchanged)."""
    if path and path in _unlocked_copies:
        try:
            os.remove(path)
        except OSError:
            pass
        _unlocked_copies.discard(path)


def unlock_pdf(input_path):
    """Removes owner-password restrictions. Returns a path to a usable
    PDF: the original path if it wasn't locked, or a temp copy (see
    cleanup_unlocked_copy) if it was."""
    name_only = os.path.splitext(os.path.basename(input_path))[0]
    try:
        with pikepdf.open(input_path) as pdf:
            if not pdf.is_encrypted:
                return input_path
            fd, unlocked_path = tempfile.mkstemp(
                prefix=f"{name_only} Unlocked ", suffix=".pdf",
                dir=_ensure_unlock_temp_dir(),
            )
            os.close(fd)
            pdf.save(unlocked_path)
            _unlocked_copies.add(unlocked_path)
            return unlocked_path
    except pikepdf.PasswordError:
        raise RuntimeError(
            f"'{input_path}' requires a USER password (not just an owner-lock). "
            "Can't unlock without it."
        )


def extract_fitz(pdf_path):
    doc = fitz.open(pdf_path)
    pages = [page.get_text("text") for page in doc]
    doc.close()
    return pages


def extract_pdftotext(pdf_path):
    exe = _resolve_pdftotext()
    if exe is None:
        raise RuntimeError(
            "pdftotext (poppler) not found. Install poppler and add its bin folder "
            "to PATH, or set POPPLER_PDFTOTEXT_PATH at the top of pdf_extract_validate.py."
        )
    result = subprocess.run(
        [exe, "-layout", pdf_path, "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if result.returncode != 0:
        raise RuntimeError(f"pdftotext failed: {result.stderr}")
    raw = result.stdout
    pages = raw.split("\x0c")
    if pages and pages[-1].strip() == "":
        pages = pages[:-1]
    return pages


def _render_page_image(doc, page_index):
    """doc is an already-open fitz.Document - the caller owns opening and
    closing it. Rendering many pages against one open document (instead of
    re-opening the whole PDF from disk for every page) is what actually
    matters for OCR-heavy files: opening/parsing a PDF isn't free, and a
    fully-scanned document needs this for every single page."""
    from PIL import Image
    import io

    page = doc[page_index]
    zoom = OCR_DPI / 72
    mat = fitz.Matrix(zoom, zoom)
    pix = page.get_pixmap(matrix=mat)
    img_bytes = pix.tobytes("png")
    return Image.open(io.BytesIO(img_bytes))


def _ocr_page(doc, page_index):
    """Runs Tesseract exactly once per page (image_to_data), returning
    both the plain text (for the .txt/report output) and the raw
    (image, word-box data) needed to build the searchable-PDF text layer.

    Previously this ran Tesseract twice per page - once via
    image_to_string for the plain text, once via image_to_data for the
    sandwich PDF - each on a freshly re-rendered image. Since
    image_to_data already contains everything image_to_string does (plus
    positions), reconstructing the plain text from it directly cuts OCR
    time for scanned pages roughly in half."""
    if pytesseract is None:
        return "[OCR SKIPPED - pytesseract/Tesseract not installed]", None

    img = _render_page_image(doc, page_index)
    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)

    lines = {}
    for i in range(len(data["text"])):
        word = data["text"][i]
        if not word or not word.strip():
            continue
        try:
            conf = float(data["conf"][i])
        except (ValueError, TypeError):
            conf = -1
        if conf < 0:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append((data["word_num"][i], word))

    text_lines = [" ".join(w for _, w in sorted(lines[key])) for key in sorted(lines)]
    plain_text = "\n".join(text_lines)

    return plain_text, (img, data)


def _build_sandwich_pdf_bytes(img, data):
    """Returns single-page PDF bytes: the page image with an invisible,
    correctly-positioned OCR text layer under it - a "sandwich PDF", the
    same technique Acrobat's "Recognize Text" uses. This is what actually
    makes a scanned page's text drag-selectable and copyable, which plain
    OCR-to-string does not do on its own.

    Builds the text layer itself word-by-word from Tesseract's own word
    boxes, placed in guaranteed reading order via PyMuPDF - rather than
    using Tesseract's built-in PDF renderer (image_to_pdf_or_hocr). In
    testing, that built-in renderer positioned words correctly (so smart
    extractors like PyMuPDF read it fine) but wrote the underlying
    text-drawing commands in a different order than visual reading order,
    so a plain drag-select-and-copy (e.g. in Acrobat) came out with words
    scrambled even though the words themselves, and the .txt output,
    were correct."""
    zoom = OCR_DPI / 72

    doc = fitz.open()
    page = doc.new_page(width=img.width / zoom, height=img.height / zoom)

    import io
    img_buffer = io.BytesIO()
    img.save(img_buffer, format="PNG")
    page.insert_image(page.rect, stream=img_buffer.getvalue())

    for i in range(len(data["text"])):
        word = data["text"][i].strip()
        if not word:
            continue
        try:
            conf = float(data["conf"][i])
        except (ValueError, TypeError):
            conf = -1
        if conf < 0:
            continue
        x = data["left"][i] / zoom
        top = data["top"][i] / zoom
        h = data["height"][i] / zoom
        fontsize = max(1, h * 0.85)
        baseline_y = top + h * 0.85  # insert_text's point is the baseline, not the box top
        page.insert_text((x, baseline_y), word, fontsize=fontsize, render_mode=3)

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


GARBAGE_PATTERNS = [
    r"[a-z]{2,}[<>~][a-z]{1,}",
    r"\b[a-zA-Z]{1,3}\d[a-zA-Z]{1,3}\b(?!\d)",
    r"[^\x00-\x7F]{3,}",
    r"(\w)\1{4,}",
]

def garbage_score(text):
    hits = 0
    for pattern in GARBAGE_PATTERNS:
        hits += len(re.findall(pattern, text))
    return hits


def word_count(text):
    return len(re.findall(r"\b\w+\b", text))


def process_pdf(input_path, progress_callback=None):
    """Runs the full unlock -> extract -> cross-validate -> OCR pipeline.

    progress_callback, if given, is called as progress_callback(message)
    after each page is processed, so a GUI can show live status.
    """
    folder = os.path.dirname(input_path)
    name_only = os.path.splitext(os.path.basename(input_path))[0]

    pdf_path = unlock_pdf(input_path)

    doc = fitz.open(pdf_path)  # opened once, reused for every page below -
    try:                        # re-opening per page is real, avoidable
                                 # cost on a large or fully-scanned PDF
        fitz_pages = [page.get_text("text") for page in doc]
        pdftotext_pages = extract_pdftotext(pdf_path)

        n_pages = max(len(fitz_pages), len(pdftotext_pages))
        final_text_parts = []
        report_lines = [f"VALIDATION REPORT: {name_only}", "=" * 60, ""]
        flagged_pages = 0
        sandwich_pages = {}  # page index -> single-page searchable-PDF bytes

        for i in range(n_pages):
            fz_text = fitz_pages[i] if i < len(fitz_pages) else ""
            pt_text = pdftotext_pages[i] if i < len(pdftotext_pages) else ""
            fz_chars = len(fz_text.strip())
            wc_fz = word_count(fz_text)
            wc_pt = word_count(pt_text)
            page_num = i + 1
            status_flags = []

            if fz_chars < MIN_CHARS_FOR_NATIVE_TEXT and len(pt_text.strip()) < MIN_CHARS_FOR_NATIVE_TEXT:
                ocr_text, ocr_data = _ocr_page(doc, i)
                chosen_text = ocr_text
                status_flags.append("IMAGE-ONLY PAGE - used OCR (verify manually)")
                flagged_pages += 1
                if ocr_data is not None:
                    img, data = ocr_data
                    sandwich_pages[i] = _build_sandwich_pdf_bytes(img, data)
            else:
                chosen_text = fz_text if wc_fz >= wc_pt else pt_text
                mismatch = abs(wc_fz - wc_pt) / max(wc_fz, wc_pt) if max(wc_fz, wc_pt) > 0 else 0
                if mismatch > WORD_COUNT_MISMATCH_THRESHOLD:
                    status_flags.append(
                        f"WORD COUNT MISMATCH: fitz={wc_fz} vs pdftotext={wc_pt} "
                        f"({mismatch:.0%} diff) - engines disagree, check this page"
                    )
                    flagged_pages += 1
                g_score = garbage_score(chosen_text)
                if g_score > 0:
                    status_flags.append(f"POSSIBLE OCR ARTIFACTS: {g_score} suspicious pattern(s) found")
                    flagged_pages += 1

            final_text_parts.append(f"\n--- Page {page_num} ---\n{chosen_text}")
            if status_flags:
                report_lines.append(f"Page {page_num}: FLAGGED")
                for f in status_flags:
                    report_lines.append(f"    - {f}")
            else:
                report_lines.append(f"Page {page_num}: OK ({wc_fz} words, both engines agree)")

            if progress_callback:
                status = "FLAGGED" if status_flags else "OK"
                progress_callback(f"Page {page_num}/{n_pages}: {status}")
    finally:
        doc.close()

    text_path = os.path.join(folder, f"{name_only}.txt")
    report_path = os.path.join(folder, f"{name_only}_report.txt")

    with open(text_path, "w", encoding="utf-8") as f:
        f.write("".join(final_text_parts))

    report_lines.insert(2, f"Total pages: {n_pages}")
    report_lines.insert(3, f"Flagged pages: {flagged_pages}")
    report_lines.insert(4, "")
    report_lines.insert(5, "RESULT: Clean extraction. No manual review needed." if flagged_pages == 0
                         else f"RESULT: {flagged_pages} page(s) need a quick manual check. See flags above.")

    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(report_lines))

    searchable_path = _build_searchable_pdf(pdf_path, sandwich_pages, folder, name_only)

    if pdf_path != input_path:
        cleanup_unlocked_copy(pdf_path)

    return text_path, report_path, searchable_path, flagged_pages


def _build_searchable_pdf(pdf_path, sandwich_pages, folder, name_only):
    """Assembles the final drag-select/copy-pasteable PDF: pages that
    already had a real text layer are copied through unchanged; pages that
    needed OCR are replaced with their sandwich-PDF page (image + invisible
    positioned text layer). Returns None if nothing needed OCR (the source
    is already fully text-based) or pypdf/pytesseract aren't available."""
    if not sandwich_pages:
        return None
    try:
        from pypdf import PdfReader, PdfWriter
        import pypdf.filters
        import io
    except ImportError:
        return None

    # pypdf refuses to parse any stream object declaring a length over 75MB
    # (a guard against malicious/corrupt files). Large scanned drawing sets
    # legitimately embed bigger raster streams than that, so raise the cap
    # for this trusted, already-unlocked local file.
    pypdf.filters.MAX_DECLARED_STREAM_LENGTH = max(
        pypdf.filters.MAX_DECLARED_STREAM_LENGTH,
        os.path.getsize(pdf_path) + 1_000_000,
    )

    reader = PdfReader(pdf_path)
    writer = PdfWriter()
    for i, page in enumerate(reader.pages):
        sandwich = sandwich_pages.get(i)
        if sandwich:
            sandwich_reader = PdfReader(io.BytesIO(sandwich))
            writer.add_page(sandwich_reader.pages[0])
        else:
            writer.add_page(page)

    searchable_path = os.path.join(folder, f"{name_only} Searchable.pdf")
    with open(searchable_path, "wb") as f:
        writer.write(f)
    return searchable_path


def process_pdfs(input_paths, progress_callback=None):
    """Batch wrapper around process_pdf(). Never lets one bad file kill
    the run - failures are recorded and processing continues.

    Returns a summary dict: processed (list of (path, text_path, report_path,
    searchable_path, flagged_pages) - searchable_path is None if no page
    needed OCR), skipped (list of (path, reason)).
    """
    processed = []
    skipped = []
    for path in input_paths:
        try:
            text_path, report_path, searchable_path, flagged_pages = process_pdf(
                path,
                progress_callback=(
                    (lambda msg, p=path: progress_callback(p, msg))
                    if progress_callback
                    else None
                ),
            )
            processed.append((path, text_path, report_path, searchable_path, flagged_pages))
        except Exception as exc:
            skipped.append((path, str(exc)))
            if progress_callback:
                progress_callback(path, f"SKIPPED - {exc}")
    return {"processed": processed, "skipped": skipped}
