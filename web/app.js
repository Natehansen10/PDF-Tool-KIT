// PDF Toolkit, browser demo.
// Mirrors the desktop app's viewer and its two tools with browser libraries:
// pdf.js renders pages and reads text, pdf-lib merges files. Everything runs
// on this device; no file is uploaded anywhere.

import * as pdfjs from "./vendor/pdf.min.mjs";
import { PDFDocument, PDFName, PDFHexString, StandardFonts, rgb } from "./vendor/pdf-lib.esm.min.js";

pdfjs.GlobalWorkerOptions.workerSrc = new URL("./vendor/pdf.worker.min.mjs", import.meta.url).href;

// Same numbers as viewer.py and pdf_extract_validate.py.
const MIN_ZOOM = 0.25;
const MAX_ZOOM = 5.0;
const ZOOM_STEP = 1.25;
const DEFAULT_ZOOM = 1.25;
const PAGE_MARGIN = 12;
const MIN_CHARS_FOR_NATIVE_TEXT = 30;
const GARBAGE_PATTERNS = [/[a-z]{2,}[<>~][a-z]{1,}/g, /\b[a-zA-Z]{1,3}\d[a-zA-Z]{1,3}\b(?!\d)/g, /[^\x00-\x7F]{3,}/g, /(\w)\1{4,}/g];

const $ = (id) => document.getElementById(id);
const setStatus = (msg) => ($("status").textContent = msg);

// ---------- shared helpers ----------

/** A file the tools work on: a name plus its bytes. */
const fromFile = async (file) => ({ name: file.name, bytes: new Uint8Array(await file.arrayBuffer()) });

const isPdf = (file) => file.type === "application/pdf" || /\.pdf$/i.test(file.name);

function download(name, data, type) {
  const url = URL.createObjectURL(new Blob([data], { type }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** pdf.js takes ownership of the buffer it is given, so every open gets a copy. */
const openWithPdfjs = (bytes) => pdfjs.getDocument({ data: bytes.slice() }).promise;
/** Frees the document and its worker memory. */
const closeDoc = (doc) => doc?.loadingTask?.destroy();

/** A small text-only PDF made on the spot, so the demo works without a file of your own. */
async function makeSample(name, title, pages) {
  const doc = await PDFDocument.create();
  const font = await doc.embedFont(StandardFonts.Helvetica);
  const bold = await doc.embedFont(StandardFonts.HelveticaBold);
  pages.forEach((lines, i) => {
    const page = doc.addPage([612, 792]);
    page.drawText(title, { x: 72, y: 700, size: 22, font: bold, color: rgb(0.11, 0.11, 0.12) });
    page.drawText(`Page ${i + 1} of ${pages.length}`, { x: 72, y: 676, size: 11, font, color: rgb(0.43, 0.43, 0.45) });
    lines.forEach((line, j) => page.drawText(line, { x: 72, y: 630 - j * 20, size: 12, font, color: rgb(0.11, 0.11, 0.12) }));
  });
  return { name, bytes: await doc.save() };
}

const SAMPLE_REPORT = () =>
  makeSample("Sample report.pdf", "Sample report", [
    ["This is a sample document made by the PDF Toolkit browser demo.", "It has three pages of plain text so every tool has something to work on.", "", "Try Zoom In, Fit Width, or type a page number in the toolbar."],
    ["Extract & Validate Text reads the text on each page and checks it.", "A page with real text is marked OK. A scanned page with no text is flagged.", "", "Open the tool from the sidebar and press Start Extraction."],
    ["Combine PDFs merges several files into one, in the order you choose.", "The merged file gets one bookmark per source file.", "", "Open the tool from the sidebar and press Add Samples to try it."],
  ]);

const SAMPLE_SET = () =>
  Promise.all([
    makeSample("03 Appendix.pdf", "Appendix", [["Sample file three of three.", "Supporting notes would go here."]]),
    makeSample("01 Cover.pdf", "Cover", [["Sample file one of three.", "Sort by Number puts this file first."]]),
    makeSample("02 Summary.pdf", "Summary", [["Sample file two of three.", "First page of the summary."], ["Second page of the summary."]]),
  ]);

// ---------- viewer ----------

const viewer = {
  doc: null,
  current: null, // { name, bytes } of the file on screen
  zoom: DEFAULT_ZOOM,
  sizes: [], // page sizes in PDF points
  observer: null,
  renderTasks: new Map(),

  async open(file) {
    let doc;
    try {
      doc = await openWithPdfjs(file.bytes);
    } catch (err) {
      const locked = err?.name === "PasswordException";
      alert(locked ? `"${file.name}" needs a password to open.` : `Failed to open "${file.name}":\n${err?.message ?? err}`);
      return false;
    }
    this.close();
    this.doc = doc;
    this.current = file;
    this.sizes = [];
    for (let i = 1; i <= doc.numPages; i++) {
      const vp = (await doc.getPage(i)).getViewport({ scale: 1 });
      this.sizes.push({ w: vp.width, h: vp.height });
    }
    $("placeholder").hidden = true;
    $("page-box").disabled = false;
    $("page-box").max = String(doc.numPages);
    $("page-box").value = "1";
    $("page-count").textContent = `/ ${doc.numPages}`;
    document.title = `PDF Toolkit - ${file.name}`;
    setStatus(`Loaded ${file.name} (${doc.numPages} pages)`);
    this.layout();
    $("viewer").scrollTop = 0;
    return true;
  },

  close() {
    this.observer?.disconnect();
    for (const task of this.renderTasks.values()) task.cancel();
    this.renderTasks.clear();
    $("pages").replaceChildren();
    closeDoc(this.doc);
    this.doc = null;
  },

  /** One box per page at the current zoom. Pages draw only when they come near the viewport. */
  layout(keepPage) {
    if (!this.doc) return;
    this.observer?.disconnect();
    for (const task of this.renderTasks.values()) task.cancel();
    this.renderTasks.clear();
    const boxes = this.sizes.map((s, i) => {
      const box = document.createElement("div");
      box.className = "page";
      box.dataset.page = String(i + 1);
      box.style.width = `${Math.round(s.w * this.zoom)}px`;
      box.style.height = `${Math.round(s.h * this.zoom)}px`;
      return box;
    });
    $("pages").replaceChildren(...boxes);
    this.observer = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          if (e.isIntersecting) this.render(e.target);
          else this.release(e.target);
        }
      },
      // One extra viewport above and below, like RENDER_BUFFER_VIEWPORTS in viewer.py.
      { root: $("viewer"), rootMargin: "100% 0px" },
    );
    boxes.forEach((b) => this.observer.observe(b));
    if (keepPage) this.goTo(keepPage);
  },

  async render(box) {
    if (box.firstChild || this.renderTasks.has(box)) return;
    const doc = this.doc;
    const page = await doc.getPage(Number(box.dataset.page));
    if (doc !== this.doc || !box.isConnected || box.firstChild) return;
    const ratio = window.devicePixelRatio || 1;
    const viewport = page.getViewport({ scale: this.zoom * ratio });
    const canvas = document.createElement("canvas");
    canvas.width = Math.floor(viewport.width);
    canvas.height = Math.floor(viewport.height);
    const task = page.render({ canvas, canvasContext: canvas.getContext("2d"), viewport });
    this.renderTasks.set(box, task);
    try {
      await task.promise;
      if (box.isConnected && !box.firstChild) box.append(canvas);
    } catch {
      // Cancelled by a zoom change or a new file.
    } finally {
      this.renderTasks.delete(box);
    }
  },

  release(box) {
    this.renderTasks.get(box)?.cancel();
    box.replaceChildren();
  },

  currentPage() {
    const top = $("viewer").scrollTop + $("viewer").clientHeight / 3;
    let page = 1;
    for (const box of $("pages").children) {
      if (box.offsetTop <= top) page = Number(box.dataset.page);
      else break;
    }
    return page;
  },

  goTo(page) {
    const box = $("pages").children[Math.min(Math.max(page, 1), this.sizes.length) - 1];
    if (box) $("viewer").scrollTop = box.offsetTop - PAGE_MARGIN;
  },

  /** Zooming keeps the page you were looking at in view. */
  setZoom(zoom) {
    const next = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, zoom));
    $("zoom-label").textContent = `${Math.round(next * 100)}%`;
    if (next === this.zoom) return;
    const keep = this.doc ? this.currentPage() : undefined;
    this.zoom = next;
    this.layout(keep);
  },

  fitWidth() {
    if (!this.doc) return;
    const widest = Math.max(...this.sizes.map((s) => s.w));
    this.setZoom(($("viewer").clientWidth - PAGE_MARGIN * 2 - 2) / widest);
  },
};

$("zoom-in").onclick = () => viewer.setZoom(viewer.zoom * ZOOM_STEP);
$("zoom-out").onclick = () => viewer.setZoom(viewer.zoom / ZOOM_STEP);
$("zoom-reset").onclick = () => viewer.setZoom(DEFAULT_ZOOM);
$("fit-width").onclick = () => viewer.fitWidth();
$("page-box").onchange = () => viewer.goTo(Number($("page-box").value) || 1);
$("viewer").addEventListener("scroll", () => {
  if (viewer.doc && document.activeElement !== $("page-box")) $("page-box").value = String(viewer.currentPage());
});
$("viewer").addEventListener(
  "wheel",
  (e) => {
    if (!e.ctrlKey) return;
    e.preventDefault();
    viewer.setZoom(e.deltaY < 0 ? viewer.zoom * ZOOM_STEP : viewer.zoom / ZOOM_STEP);
  },
  { passive: false },
);
document.addEventListener("keydown", (e) => {
  if (!(e.ctrlKey || e.metaKey)) return;
  const act = { o: () => $("file-open").click(), "=": () => $("zoom-in").click(), "+": () => $("zoom-in").click(), "-": () => $("zoom-out").click(), 0: () => $("zoom-reset").click() }[e.key];
  if (!act) return;
  e.preventDefault();
  act();
});

// Open: the sidebar tool, the placeholder button, Ctrl+O, or a file dropped on the window.
$("tool-open").onclick = $("open-here").onclick = () => $("file-open").click();
$("file-open").onchange = async (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (file) viewer.open(await fromFile(file));
};
$("load-sample").onclick = async () => viewer.open(await SAMPLE_REPORT());
window.addEventListener("dragover", (e) => {
  e.preventDefault();
  $("viewer").classList.add("dragging");
});
window.addEventListener("dragleave", () => $("viewer").classList.remove("dragging"));
window.addEventListener("drop", async (e) => {
  e.preventDefault();
  $("viewer").classList.remove("dragging");
  const file = [...(e.dataTransfer?.files ?? [])].find(isPdf);
  if (file) viewer.open(await fromFile(file));
});

// ---------- file lists in the tool panels ----------

/** A selectable list of files. Returns the list state and a redraw function. */
function fileList(listId, onChange) {
  const state = { files: [], selected: -1 };
  const draw = () => {
    const el = $(listId);
    if (state.files.length === 0) {
      const empty = Object.assign(document.createElement("li"), { className: "empty", textContent: "No files yet. Add files, or add a sample." });
      el.replaceChildren(empty);
    } else {
      el.replaceChildren(
        ...state.files.map((f, i) => {
          const li = Object.assign(document.createElement("li"), { textContent: f.name, tabIndex: 0 });
          li.setAttribute("role", "option");
          li.setAttribute("aria-selected", String(i === state.selected));
          const pick = () => {
            state.selected = i;
            draw();
          };
          li.onclick = pick;
          li.onkeydown = (e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), pick());
          return li;
        }),
      );
    }
    onChange(state);
  };
  const add = (files) => {
    const have = new Set(state.files.map((f) => f.name));
    for (const f of files) if (!have.has(f.name)) state.files.push(f);
    draw();
  };
  return { state, draw, add };
}

const wirePicker = (buttonId, inputId, list) => {
  $(buttonId).onclick = () => $(inputId).click();
  $(inputId).onchange = async (e) => {
    const files = await Promise.all([...e.target.files].filter(isPdf).map(fromFile));
    e.target.value = "";
    list.add(files);
  };
};

const logTo = (id) => ({
  clear: () => ($(id).textContent = ""),
  line: (msg) => {
    $(id).textContent += `${msg}\n`;
    $(id).scrollTop = $(id).scrollHeight;
  },
});

for (const btn of document.querySelectorAll("[data-close]")) btn.onclick = () => btn.closest("dialog").close();

function openPanel(dialogId, toolId, list) {
  // Like the desktop app: the tool offers the file already in the viewer.
  if (list.state.files.length === 0 && viewer.current) list.add([viewer.current]);
  else list.draw();
  $(toolId).classList.add("active");
  $(dialogId).addEventListener("close", () => $(toolId).classList.remove("active"), { once: true });
  $(dialogId).showModal();
}

// ---------- Extract & Validate Text ----------

const wordCount = (text) => (text.match(/\b\w+\b/g) ?? []).length;
const garbageScore = (text) => GARBAGE_PATTERNS.reduce((hits, re) => hits + (text.match(re) ?? []).length, 0);

/** Page text in reading order: pdf.js gives text runs, and a run that ends a line says so. */
async function pageText(page) {
  const content = await page.getTextContent();
  return content.items.map((item) => (item.str ?? "") + (item.hasEOL ? "\n" : "")).join("");
}

/** The browser half of process_pdf in pdf_extract_validate.py: one engine, no OCR. */
async function extractOne(file, progress) {
  const doc = await openWithPdfjs(file.bytes);
  const nameOnly = file.name.replace(/\.pdf$/i, "");
  const parts = [];
  const report = [];
  let flagged = 0;
  try {
    for (let n = 1; n <= doc.numPages; n++) {
      const text = await pageText(await doc.getPage(n));
      const flags = [];
      if (text.trim().length < MIN_CHARS_FOR_NATIVE_TEXT) {
        flags.push("IMAGE-ONLY PAGE - no text layer. The desktop app reads this page with OCR");
      } else {
        const g = garbageScore(text);
        if (g > 0) flags.push(`POSSIBLE OCR ARTIFACTS: ${g} suspicious pattern(s) found`);
      }
      if (flags.length) flagged++;
      parts.push(`\n--- Page ${n} ---\n${text}`);
      if (flags.length) {
        report.push(`Page ${n}: FLAGGED`);
        for (const f of flags) report.push(`    - ${f}`);
      } else {
        report.push(`Page ${n}: OK (${wordCount(text)} words)`);
      }
      progress(`Page ${n}/${doc.numPages}: ${flags.length ? "FLAGGED" : "OK"}`);
    }
    const head = [
      `VALIDATION REPORT: ${nameOnly}`,
      "=".repeat(60),
      `Total pages: ${doc.numPages}`,
      `Flagged pages: ${flagged}`,
      "",
      flagged === 0 ? "RESULT: Clean extraction. No manual review needed." : `RESULT: ${flagged} page(s) need a quick manual check. See flags below.`,
      "Browser demo: one text engine. The desktop app also cross-checks pdftotext and runs OCR.",
      "",
    ];
    return { nameOnly, text: parts.join(""), report: [...head, ...report].join("\n"), flagged, pages: doc.numPages };
  } finally {
    closeDoc(doc);
  }
}

let extractResults = [];
const exLog = logTo("ex-log");
const exList = fileList("ex-files", (s) => ($("ex-start").disabled = s.files.length === 0));
wirePicker("ex-add", "file-extract", exList);
$("ex-sample").onclick = async () => exList.add([await SAMPLE_REPORT()]);
$("ex-remove").onclick = () => {
  if (exList.state.selected < 0) return;
  exList.state.files.splice(exList.state.selected, 1);
  exList.state.selected = -1;
  exList.draw();
};
$("tool-extract").onclick = () => openPanel("extract-dialog", "tool-extract", exList);

const setExtractOutputs = (on) => {
  for (const id of ["ex-dl-text", "ex-dl-report", "ex-copy"]) $(id).disabled = !on;
};
/** More than one file: everything in one text, under a header per file, like the desktop app's clipboard copy. */
const joined = (key) => (extractResults.length === 1 ? extractResults[0][key] : extractResults.map((r) => `===== ${r.nameOnly} =====\n${r[key]}`).join("\n\n"));
const outName = (suffix) => (extractResults.length === 1 ? `${extractResults[0].nameOnly}${suffix}` : `Extracted${suffix}`);

$("ex-start").onclick = async () => {
  const files = [...exList.state.files];
  extractResults = [];
  exLog.clear();
  setExtractOutputs(false);
  $("ex-summary").className = "summary";
  $("ex-summary").textContent = "";
  $("ex-start").disabled = true;
  let skipped = 0;
  for (const file of files) {
    exLog.line(`Processing: ${file.name}`);
    try {
      const result = await extractOne(file, (msg) => exLog.line(`  ${msg}`));
      extractResults.push(result);
      exLog.line(`  Done: ${result.pages} page(s), ${result.flagged} flagged`);
    } catch (err) {
      skipped++;
      const why = err?.name === "PasswordException" ? "needs a password" : (err?.message ?? String(err));
      exLog.line(`  SKIPPED: ${why}`);
    }
  }
  $("ex-start").disabled = exList.state.files.length === 0;
  const flagged = extractResults.reduce((n, r) => n + r.flagged, 0);
  $("ex-summary").className = `summary ${extractResults.length && !flagged ? "ok" : flagged || skipped ? "bad" : ""}`;
  $("ex-summary").textContent = `Finished: ${extractResults.length} file(s) extracted, ${flagged} page(s) flagged, ${skipped} skipped.`;
  setExtractOutputs(extractResults.length > 0);
  setStatus(`Extraction finished: ${extractResults.length} file(s)`);
};
$("ex-dl-text").onclick = () => download(outName(".txt"), joined("text"), "text/plain");
$("ex-dl-report").onclick = () => download(outName("_report.txt"), joined("report"), "text/plain");
$("ex-copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(joined("text"));
    $("ex-summary").textContent = "Extracted text copied to the clipboard.";
  } catch {
    $("ex-summary").textContent = "The browser blocked the clipboard. Use Download .txt instead.";
  }
};

// ---------- Combine PDFs ----------

/** Same rule as sort_by_number in pdf_combine.py: first number in the name; names without one go last, in place. */
function sortByNumber(files) {
  const key = (f) => {
    const m = f.name.match(/\d+/);
    return m ? [0, parseInt(m[0], 10)] : [1, 0];
  };
  return files
    .map((f, i) => ({ f, i, k: key(f) }))
    .sort((a, b) => a.k[0] - b.k[0] || a.k[1] - b.k[1] || a.i - b.i)
    .map((x) => x.f);
}
const sortAlphabetically = (files) => [...files].sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()));

/** One bookmark per source file, each pointing at the page that file starts on. */
function addBookmarks(doc, marks) {
  if (marks.length === 0) return;
  const ctx = doc.context;
  const outlineRef = ctx.nextRef();
  const refs = marks.map(() => ctx.nextRef());
  marks.forEach((mark, i) => {
    const item = ctx.obj({ Title: PDFHexString.fromText(mark.title), Parent: outlineRef, Dest: [mark.pageRef, PDFName.of("Fit")] });
    if (i > 0) item.set(PDFName.of("Prev"), refs[i - 1]);
    if (i < marks.length - 1) item.set(PDFName.of("Next"), refs[i + 1]);
    ctx.assign(refs[i], item);
  });
  ctx.assign(outlineRef, ctx.obj({ Type: PDFName.of("Outlines"), First: refs[0], Last: refs[refs.length - 1], Count: marks.length }));
  doc.catalog.set(PDFName.of("Outlines"), outlineRef);
  doc.catalog.set(PDFName.of("PageMode"), PDFName.of("UseOutlines"));
}

/** The browser half of merge_pdfs: a bad file is skipped with a reason, never fatal. */
async function mergePdfs(files, progress) {
  const out = await PDFDocument.create();
  const marks = [];
  const skipped = [];
  let merged = 0;
  for (const file of files) {
    try {
      const src = await PDFDocument.load(file.bytes);
      const pages = await out.copyPages(src, src.getPageIndices());
      if (pages.length === 0) throw new Error("no pages");
      pages.forEach((p) => out.addPage(p));
      marks.push({ title: file.name.replace(/\.pdf$/i, ""), pageRef: pages[0].ref });
      merged++;
      progress(`Added: ${file.name} (${pages.length} page(s))`);
    } catch (err) {
      const locked = /encrypted/i.test(err?.message ?? "");
      const why = locked ? "locked file. The desktop app unlocks these" : "could not be read (corrupted or not a PDF)";
      skipped.push(file.name);
      progress(`SKIPPED: ${file.name} - ${why}`);
    }
  }
  if (merged === 0) throw new Error("No file could be merged.");
  addBookmarks(out, marks);
  out.setTitle("Combined PDF");
  out.setProducer("PDF Toolkit browser demo");
  return { bytes: await out.save(), merged, skipped, pages: out.getPageCount() };
}

let combined = null;
const coLog = logTo("co-log");
const coList = fileList("co-files", (s) => ($("co-start").disabled = s.files.length === 0));
wirePicker("co-add", "file-combine", coList);
$("co-sample").onclick = async () => coList.add(await SAMPLE_SET());
$("tool-combine").onclick = () => openPanel("combine-dialog", "tool-combine", coList);
$("co-remove").onclick = () => {
  const s = coList.state;
  if (s.selected < 0) return;
  s.files.splice(s.selected, 1);
  s.selected = Math.min(s.selected, s.files.length - 1);
  coList.draw();
};
const move = (by) => () => {
  const s = coList.state;
  const to = s.selected + by;
  if (s.selected < 0 || to < 0 || to >= s.files.length) return;
  [s.files[s.selected], s.files[to]] = [s.files[to], s.files[s.selected]];
  s.selected = to;
  coList.draw();
};
$("co-up").onclick = move(-1);
$("co-down").onclick = move(1);
// Sorting only ever happens on a button press, so a manual order is never overwritten.
const resort = (fn) => () => {
  coList.state.files = fn(coList.state.files);
  coList.state.selected = -1;
  coList.draw();
};
$("co-sort-num").onclick = resort(sortByNumber);
$("co-sort-alpha").onclick = resort(sortAlphabetically);

const outputName = () => {
  const raw = $("co-name").value.trim() || "Combined.pdf";
  return /\.pdf$/i.test(raw) ? raw : `${raw}.pdf`;
};

$("co-start").onclick = async () => {
  const files = [...coList.state.files];
  const name = outputName();
  coLog.clear();
  combined = null;
  $("co-download").disabled = $("co-view").disabled = true;
  $("co-summary").className = "summary";
  $("co-summary").textContent = "";
  // The desktop app refuses this because it would overwrite a source file mid-merge.
  if (files.some((f) => f.name.toLowerCase() === name.toLowerCase())) {
    $("co-summary").className = "summary bad";
    $("co-summary").textContent = `The output name "${name}" matches one of the files being merged. Pick another name.`;
    return;
  }
  $("co-start").disabled = true;
  try {
    const result = await mergePdfs(files, (msg) => coLog.line(msg));
    combined = { name, bytes: result.bytes };
    $("co-summary").className = `summary ${result.skipped.length ? "bad" : "ok"}`;
    $("co-summary").textContent = `Combined ${result.merged} file(s) into ${name} (${result.pages} pages), ${result.skipped.length} skipped.`;
    $("co-download").disabled = $("co-view").disabled = false;
    setStatus(`Combined ${result.merged} file(s) into ${name}`);
  } catch (err) {
    $("co-summary").className = "summary bad";
    $("co-summary").textContent = `Combine failed: ${err?.message ?? err}`;
  }
  $("co-start").disabled = coList.state.files.length === 0;
};
$("co-download").onclick = () => combined && download(combined.name, combined.bytes, "application/pdf");
$("co-view").onclick = async () => {
  if (!combined) return;
  $("combine-dialog").close();
  viewer.open(combined);
};

// Everything is wired up: let the page take clicks.
document.querySelector(".app").inert = false;
setStatus("Ready");

// ?sample opens the sample at once, for a quick look.
if (new URLSearchParams(location.search).has("sample")) $("load-sample").click();
