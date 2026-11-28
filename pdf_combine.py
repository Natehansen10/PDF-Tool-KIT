"""
pdf_combine.py

Merges a list of PDFs into one output file, with bookmarks marking where
each source file starts. Sorting is manual/on-demand (sort_by_number,
sort_alphabetically) rather than automatic, so a user's manual reordering
in the GUI is never silently overwritten. Unlocks owner-locked files via
pdf_extract_validate.unlock_pdf, and never lets one bad file kill the batch.
"""

import os
import re

import pypdf.filters
from pypdf import PdfReader, PdfWriter

from pdf_extract_validate import cleanup_unlocked_copy, unlock_pdf


def sort_by_number(paths):
    """Sort by the first number found in each filename. Files with no
    number sort to the end, in their original relative order."""

    def key(path):
        match = re.search(r"\d+", os.path.basename(path))
        return (0, int(match.group())) if match else (1, 0)

    return sorted(paths, key=key)


def sort_alphabetically(paths):
    return sorted(paths, key=lambda p: os.path.basename(p).lower())


def merge_pdfs(paths, output_path, progress_callback=None):
    """Merges paths (in the given order) into output_path.

    progress_callback, if given, is called as progress_callback(path, message)
    after each file is handled (merged or skipped).

    Returns a summary dict: merged (list of paths), skipped (list of
    (path, reason) tuples), total_pages (int), output_path (str).
    """
    writer = PdfWriter()
    merged = []
    skipped = []
    page_count = 0
    unlocked_copies = []  # cleaned only after writer.write() - pypdf reads
                          # page content lazily, so the files must outlive it

    for path in paths:
        try:
            usable_path = unlock_pdf(path)
            if usable_path != path:
                unlocked_copies.append(usable_path)

            # pypdf refuses to parse any stream object declaring a length
            # over 75MB (a guard against malicious/corrupt files). Large
            # scanned drawing sets legitimately embed bigger raster streams
            # than that, so raise the cap for this trusted local file.
            pypdf.filters.MAX_DECLARED_STREAM_LENGTH = max(
                pypdf.filters.MAX_DECLARED_STREAM_LENGTH,
                os.path.getsize(usable_path) + 1_000_000,
            )

            reader = PdfReader(usable_path)
            if reader.is_encrypted:
                raise RuntimeError("requires a password - cannot merge")

            start_page = page_count
            for page in reader.pages:
                writer.add_page(page)
                page_count += 1

            title = os.path.splitext(os.path.basename(path))[0]
            writer.add_outline_item(title, start_page)

            merged.append(path)
            if progress_callback:
                progress_callback(path, "merged")
        except Exception as exc:
            skipped.append((path, str(exc)))
            if progress_callback:
                progress_callback(path, f"SKIPPED - {exc}")

    with open(output_path, "wb") as f:
        writer.write(f)

    for copy in unlocked_copies:
        cleanup_unlocked_copy(copy)

    return {
        "merged": merged,
        "skipped": skipped,
        "total_pages": page_count,
        "output_path": output_path,
    }
