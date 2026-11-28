# PDF Toolkit

A lightweight, personal PDF utility app built with PySide6 (Qt). A real PDF
viewer (continuous scroll, zoom) with a sidebar of tools. Currently ships
with two tools: **Extract & Validate Text** and **Combine PDFs**.

## File structure

- `main.py` - entry point
- `main_window.py` - Qt shell: sidebar (built from a tool-definition list) + viewer pane
- `viewer.py` - PDF rendering widget (PyMuPDF-backed), isolated/reusable
- `pdf_extract_validate.py` - unlock/extract/cross-validate/OCR pipeline (GUI-callable, no CLI)
- `pdf_combine.py` - merge logic: sorting helpers, unlock-on-merge, per-file error handling, bookmarks
- `extract_panel.py` - Qt panel wrapping `pdf_extract_validate.py`
- `combine_panel.py` - Qt panel wrapping `pdf_combine.py`
- `app_settings.py` - tiny persisted-settings helper (currently: remembers the last folder used across all file/folder pickers)
- `theme.py` - the app's shared visual theme (colors, fonts, Qt stylesheet), applied once at startup
- `app_icon.ico` / `generate_icon.py` - the app icon and the script that generated it
- `create_shortcut.ps1` - creates the "PDF Toolkit" double-click shortcut on your Desktop
- `register_file_association.py` - registers PDF Toolkit as an "Open with" option for `.pdf` files
- `pdf_toolkit.spec` - PyInstaller build recipe (see **Packaging** below)
- `web/` - the browser demo (see **Browser demo** below)

Adding a new tool (rotate, split, watermark, compress, ...) means adding one
entry to the `self.tools` list in `main_window.py` and a handler method -
no sidebar/layout restructuring.

## Browser demo

`web/` holds a small browser version of the app, so it can be tried without
installing anything. It is a separate JavaScript build that mirrors the
desktop app's layout and theme; it is not the Python app running in a browser.

What works in the demo:

- **Viewer**: open or drop a PDF, continuous scroll, zoom, Fit Width, jump to a page.
- **Extract & Validate Text**: reads each page's text, marks pages OK or FLAGGED,
  and gives a `.txt` and a report to download.
- **Combine PDFs**: add, reorder, sort by number or alphabetically, merge, with
  one bookmark per source file.

What stays desktop-only: the `pdftotext` cross-check, OCR of scanned pages
(they are flagged instead), unlocking owner-locked files, and the Windows
shortcut and "Open with" integration.

Everything runs in the browser tab. No file is uploaded.

To run it, serve the folder with any static file server, for example:

```bash
cd web
python -m http.server 8000
```

Then open `http://localhost:8000`. The demo uses pdf.js for rendering and text,
and pdf-lib for merging; both are vendored in `web/vendor/` with their licenses.

## Setup

1. Create and activate a virtual environment (recommended):
   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   ```
2. Install Python dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. External tools:
   - **Poppler (`pdftotext`)** must be on PATH - required by the Extract &
     Validate Text tool (it cross-checks PyMuPDF's extraction against
     `pdftotext -layout`). On Windows, install poppler and add its `bin`
     folder to PATH, or use a bundle that ships `pdftotext.exe`. (If you
     have Git for Windows installed, `pdftotext.exe` may already be on
     PATH via its mingw64 bin folder.)
   - **Tesseract OCR** is optional but needed to extract text from
     image-only (scanned) pages. Install from
     https://github.com/UB-Mannheim/tesseract/wiki. If `tesseract.exe`
     isn't on PATH, set `TESSERACT_PATH` at the top of
     `pdf_extract_validate.py`. Without Tesseract, image-only pages are
     flagged and skipped instead of OCR'd - the rest of the pipeline
     still works.
4. Run the app:
   ```bash
   python main.py
   ```
5. (Optional, one-time) Set up double-click launching and PDF integration:
   ```bash
   powershell -ExecutionPolicy Bypass -File create_shortcut.ps1
   python register_file_association.py
   ```
   See **Desktop shortcut** and **"Open with" integration** below for what
   each of these does and how to undo them.

## Look & feel

The whole app shares one light, flat theme defined in `theme.py` (colors,
type, spacing) - the goal is something that feels closer to a modern macOS
app than a default Qt/Windows dialog: soft neutral grays, a single blue
accent, rounded controls, generous padding, and pages in the viewer that
sit on the canvas like floating cards with a soft drop shadow. The sidebar
uses a plain-language icon (📂 🔎 📑) per tool instead of a bare label list.
To restyle, edit the color constants at the top of `theme.py` - everything
else in the app pulls from there rather than hardcoding colors.

## Desktop shortcut

Run `create_shortcut.ps1` once to add a **PDF Toolkit** shortcut (with the
app's icon) to your Desktop:
```bash
powershell -ExecutionPolicy Bypass -File create_shortcut.ps1
```
It launches the app via the venv's `pythonw.exe` (no console window pops
up). The shortcut embeds absolute paths, so re-run the script if you ever
move this project folder. To remove it, just delete the shortcut file from
your Desktop like any other shortcut.

## "Open with" integration

Run `register_file_association.py` once to add PDF Toolkit to the list of
apps Windows offers when you right-click a `.pdf` file:
```bash
.venv\Scripts\python.exe register_file_association.py
```
This only touches your own user profile's registry (`HKEY_CURRENT_USER`) -
no admin rights, nothing machine-wide or visible to other accounts. It
does **not** make PDF Toolkit your default PDF app; it just makes it show
up under *Open with -> Choose another app*, where you can optionally check
"Always use this app" yourself if you want that. Double-clicking a PDF
through this path (or via the shortcut with a file dragged onto it) opens
that specific file straight into the viewer.

To undo the registration:
```bash
.venv\Scripts\python.exe register_file_association.py --unregister
```

## Features

### Viewer
Continuous scroll + zoom, rendered via PyMuPDF. Pages are virtualized -
only pages near the viewport are actually rendered to pixmaps, with a
buffer above/below, and pages that scroll far out of view are released
again. This is what keeps opening and scrolling a large PDF fast and
memory-light instead of rendering the whole document up front.

- **Open**: `Ctrl+O`, or just drag a `.pdf` file onto the window.
- **Zoom**: toolbar buttons, `Ctrl+=` / `Ctrl+-` / `Ctrl+0` (reset), or
  `Ctrl+scroll wheel`. "Fit Width" scales the page to the viewport.
- **Navigate**: keep scrolling, or type a page number into the toolbar's
  page box and press Enter. Zooming keeps whatever page you were looking
  at in view instead of jumping back to page 1.
- File pickers (here and in both tool panels below) remember the last
  folder you used.

If the PDF is owner-locked, it's silently unlocked before rendering into a
throwaway copy in a per-session temp folder (never written next to your
original). That copy is deleted when you open another file and when the
app exits; the same temp-folder approach is used by the Extract and
Combine tools.

### Extract & Validate Text
Select files/folders (or just open a PDF first - Extract will offer the
one already in the viewer), then run extraction. For each PDF: unlocks it
if needed, extracts text with two independent engines (PyMuPDF and
`pdftotext`), cross-checks word counts, OCRs any image-only pages, and
flags pages where the engines disagree or where OCR artifacts are
detected - because a single extraction method can silently produce
subtly wrong text.

Outputs, next to each source file:
- `<name>.txt` - the extracted text
- `<name>_report.txt` - per-page OK/FLAGGED status and why
- `<name> Searchable.pdf` - **only produced if at least one page needed
  OCR.** Unlocking a PDF (removing an owner-password restriction) doesn't
  make a scanned page's text selectable - if a page is a picture of text
  with no embedded text layer, there's nothing there to unlock or copy,
  no matter what permissions say. This file is what actually fixes that:
  pages that already had real text are carried over unchanged, and OCR'd
  pages get an invisible, precisely-positioned text layer stitched under
  the image (the same "sandwich PDF" technique Acrobat's "Recognize Text"
  uses) - so you can drag-select and copy-paste from every page, not just
  the ones with a genuine text layer to begin with. The text layer is
  built word-by-word in guaranteed reading order (not via Tesseract's own
  PDF renderer, which - in testing - positioned words correctly but wrote
  them in a different order than visual reading order, so copy-paste came
  out scrambled even though the words themselves were right).

Runs on a background `QThread` so the UI never freezes; a bad file is
skipped (with a reason) rather than aborting the batch. The file list
locks while a job is running (editing it wouldn't affect the in-flight
job anyway), and both the tool window and the main app window refuse to
close mid-job so you don't lose track of an unfinished batch.

When a run finishes, two buttons light up: **Open Output Folder**, and
**Open .txt in Claude** - which copies the extracted text to your
clipboard (all files concatenated with `===== name =====` headers if you
processed more than one) and opens a new chat at `claude.ai/new` for you
to paste into with `Ctrl+V`. There's no supported way to hand a local
file straight to a Claude conversation, and an extraction is usually far
too long to pass in the URL, so it goes via the clipboard. A very large
extraction is still copied, but the panel warns that Claude may need it
attached as the file instead and shows you the path.

### Combine PDFs
Select files/folders (same currently-open-PDF shortcut as above), reorder
manually (Move Up/Down) or sort on-demand (by leading number in filename,
or alphabetically - sorting is never applied automatically, so manual
reordering is never overwritten), pick an output filename, and merge.
Owner-locked files are unlocked automatically; corrupted or
password-protected files are skipped (with a reason) instead of failing
the whole batch. The merged PDF gets one bookmark per source file,
pointing at the page it starts on. Runs on a background `QThread`, with
the same lock-while-running / no-close-mid-job behavior as Extract.
Guards against two ways this could otherwise silently go wrong: it warns
before overwriting an existing file with the same output name, and it
refuses to run if the output name matches one of the files being merged
(which would corrupt that source file mid-merge).

## Packaging

Build a standalone Windows app with PyInstaller using the included
`pdf_toolkit.spec`:

```bash
.venv\Scripts\activate
pip install pyinstaller
pyinstaller pdf_toolkit.spec
```

This produces `dist/PDF Toolkit/PDF Toolkit.exe` - a one-folder, windowed
(no console) build. Distribute the entire `dist/PDF Toolkit` folder.

The spec does the parts a bare `pyinstaller main.py` gets wrong:
**PySide6's Qt plugin directories** (platforms, styles, imageformats,
etc. - without them the app won't launch or render) and **pikepdf's
compiled extension and runtime libraries** are both pulled in via
`collect_all`. The app icon is bundled and resolved through
`sys._MEIPASS` when frozen (see `main_window.py`).

**External tools are not bundled** - by design. Poppler's `pdftotext.exe`
and the Tesseract OCR engine are separate programs, not Python packages.
The frozen app looks for them exactly as the source app does (PATH, the
fallback locations in `pdf_extract_validate.py`, or the
`POPPLER_PDFTOTEXT_PATH` / `TESSERACT_PATH` overrides). Without them,
text extraction degrades the same way it does when running from source
(image-only pages flagged/skipped; the `pdftotext` cross-check
unavailable).
