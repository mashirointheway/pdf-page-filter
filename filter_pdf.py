#!/usr/bin/env python3
"""
Keep only pages where page_number % mod == residue (defaults: 1 mod 5,
i.e. pages 1, 6, 11, 16, ... kept and all others removed). Every setting
-- mod, residue, exclude prefix, trailing suffix, output folder name and
the replaced-text label -- is configurable (GUI entries / CLI flags);
the values above are only the defaults.

Examples:
    python filter_pdf.py input.pdf
    python filter_pdf.py a.pdf b.pdf c.pdf            # several files at once
    python filter_pdf.py input.pdf -o output.pdf
    python filter_pdf.py ./folder_with_pdfs/          # batch mode
    python filter_pdf.py a.pdf b.pdf --out-dir out/   # custom output folder
    python filter_pdf.py a.pdf --exclude-matched     # remove matched pages instead
    python filter_pdf.py a.pdf --mod 3 --remainder 2 --prefix "skip-" --suffix "_v2" --folder-name out
    python filter_pdf.py a.pdf --find "Hello" --replace "Hi"             # replace text, then filter
    python filter_pdf.py a.pdf --find "Hello" --replace "Hi" --replace-only

With the defaults, every result goes into a ``result`` folder next to its
source file, e.g. ``book.pdf`` -> ``result\\book_1mod5_gelartanggal.pdf``.
With ``--exclude-matched`` the matched pages are removed and the result
is named ``result\\no-cover_book_gelartanggal.pdf``. Folder name, prefix
and trailing suffix are all configurable (``--folder-name``, ``--prefix``,
``--suffix`` / ``--no-suffix``).

With no arguments it opens a file picker (multiple selection allowed).
For a graphical interface instead, run ``gui_filter.py`` / ``run_gui.bat``.

Filtering tries three engines in order (pikepdf, pypdf clone, pypdf
page-copy) and verifies the output page count, so unusual PDFs
(encrypted, outlined, linked, produced by other tools) still filter
instead of failing silently.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Callable

DEFAULT_MOD = 5
DEFAULT_REMAINDER = 1

try:
    import pikepdf
except ImportError:
    pikepdf = None  # type: ignore[assignment]

try:
    import pymupdf
except ImportError:
    try:
        import fitz as pymupdf  # older PyMuPDF alias
    except ImportError:
        pymupdf = None  # type: ignore[assignment]

#: Default trailing suffix appended to result filenames (before ``.pdf``).
#: Configurable via GUI entry / CLI ``--suffix``; "" means no suffix.
RESULT_TRAILING_SUFFIX = "_gelartanggal"

#: Default filename prefix for exclude-mode results. Configurable via
#: GUI entry / CLI ``--prefix``.
DEFAULT_PREFIX = "no-cover_"

#: Default subfolder (next to each source file) that receives results.
#: Configurable via GUI entry / CLI ``--folder-name``; "" = alongside source.
DEFAULT_RESULT_FOLDER = "result"

#: Default filename segment identifying text-replaced results.
#: Configurable via GUI entry / CLI ``--replaced-label``.
DEFAULT_REPLACED_LABEL = "_replaced"

try:
    from pypdf import PdfReader, PdfWriter
except ImportError:  # fallback for older installs
    try:
        from PyPDF2 import PdfReader, PdfWriter  # type: ignore
    except ImportError:
        PdfReader = None  # type: ignore[assignment]
        PdfWriter = None  # type: ignore[assignment]


def pick_files() -> list[str]:
    """Ask for files via GUI picker if available, else terminal prompt."""
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        paths = filedialog.askopenfilenames(
            title="Select PDF files",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")],
        )
        root.destroy()
        return list(paths)
    except Exception:
        try:
            answer = input(
                "Type PDF path(s), separated by spaces, then press Enter: "
            ).strip()
        except EOFError:
            return []
        return answer.strip('"').split() if answer else []


def _should_keep(page_number: int, mod: int, remainder: int, exclude: bool = False) -> bool:
    is_match = page_number % mod == remainder
    return (not is_match) if exclude else is_match


def _kept_numbers(total: int, mod: int, remainder: int, exclude: bool = False) -> list[int]:
    return [n for n in range(1, total + 1) if _should_keep(n, mod, remainder, exclude)]


def _count_pages(path: Path) -> int:
    """Page count of an existing PDF, via pikepdf if available else pypdf."""
    if pikepdf is not None:
        with pikepdf.open(str(path)) as pdf:
            return len(pdf.pages)
    if PdfReader is None:
        raise RuntimeError("Neither pikepdf nor pypdf is installed.")
    reader = PdfReader(str(path))
    if reader.is_encrypted:
        reader.decrypt("")
    return len(reader.pages)


def _filter_pikepdf(input_path: Path, output_path: Path, mod: int, remainder: int, exclude: bool = False) -> int:
    with pikepdf.open(str(input_path)) as pdf:
        total = len(pdf.pages)
        if not _kept_numbers(total, mod, remainder, exclude):
            raise ValueError("filtering would remove every page of this PDF")
        for idx in range(total - 1, -1, -1):
            if not _should_keep(idx + 1, mod, remainder, exclude):
                del pdf.pages[idx]
        pdf.save(str(output_path))
    return total


def _filter_pypdf_clone(input_path: Path, output_path: Path, mod: int, remainder: int, exclude: bool = False) -> int:
    if PdfReader is None or PdfWriter is None:
        raise RuntimeError("'pypdf' is not installed (pip install -r requirements.txt)")
    reader = PdfReader(str(input_path))
    if reader.is_encrypted:
        reader.decrypt("")
    writer = PdfWriter(clone_from=reader)
    total = len(writer.pages)
    if not _kept_numbers(total, mod, remainder, exclude):
        raise ValueError("filtering would remove every page of this PDF")
    for idx in range(total - 1, -1, -1):
        if not _should_keep(idx + 1, mod, remainder, exclude):
            writer.remove_page(idx)
    with open(output_path, "wb") as fh:
        writer.write(fh)
    return total


def _filter_pypdf_copy(input_path: Path, output_path: Path, mod: int, remainder: int, exclude: bool = False) -> int:
    if PdfReader is None or PdfWriter is None:
        raise RuntimeError("'pypdf' is not installed (pip install -r requirements.txt)")
    reader = PdfReader(str(input_path))
    if reader.is_encrypted:
        reader.decrypt("")
    total = len(reader.pages)
    if not _kept_numbers(total, mod, remainder, exclude):
        raise ValueError("filtering would remove every page of this PDF")
    writer = PdfWriter()
    for page_number, page in enumerate(reader.pages, start=1):
        if _should_keep(page_number, mod, remainder, exclude):
            writer.add_page(page)
    if reader.metadata:
        try:
            writer.add_metadata({k: str(v) for k, v in reader.metadata.items() if v})
        except Exception:
            pass
    with open(output_path, "wb") as fh:
        writer.write(fh)
    return total


def filter_pdf(
    input_path: Path,
    output_path: Path,
    mod: int,
    remainder: int,
    exclude: bool = False,
    log: Callable[[str], None] | None = None,
) -> tuple[int, int, list[int]]:
    """Keep only pages where page_number % mod == remainder.

    Tries pikepdf, then pypdf clone, then pypdf page-copy, verifying the
    output page count after each attempt. Returns
    (total_pages, kept_count, kept_page_numbers). Raises RuntimeError
    listing every engine's error if all fail.
    """
    def note(msg: str) -> None:
        if log:
            log(msg)

    engines: list[tuple[str, Callable]] = []
    if pikepdf is not None:
        engines.append(("pikepdf", _filter_pikepdf))
    engines.append(("pypdf clone", _filter_pypdf_clone))
    engines.append(("pypdf copy", _filter_pypdf_copy))

    errors: list[str] = []
    for name, engine in engines:
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            total = engine(input_path, output_path, mod, remainder, exclude)
            kept = _kept_numbers(total, mod, remainder, exclude)
            actual = _count_pages(output_path)
            if actual != len(kept):
                raise RuntimeError(
                    f"output has {actual} pages, expected {len(kept)}"
                )
            if name != engines[0][0]:
                note(f"  (used fallback engine: {name})")
            return total, len(kept), kept
        except Exception as exc:
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
            note(f"  engine {name} failed ({type(exc).__name__}: {exc}); trying next...")

    try:
        output_path.unlink(missing_ok=True)
    except OSError:
        pass
    raise RuntimeError(
        "Could not filter this PDF with any engine.\n" + "\n".join(errors)
        + "\nHint: if the PDF is password-protected, remove the password first "
          "(open it and re-save without a password), then try again."
    )


def _result_folder(input_path: Path, out_dir: Path | None, folder_name: str) -> Path:
    if out_dir is not None:
        return out_dir
    return input_path.parent / folder_name if folder_name else input_path.parent


def default_output(
    input_path: Path,
    mod: int,
    remainder: int,
    out_dir: Path | None = None,
    exclude: bool = False,
    suffix: str = RESULT_TRAILING_SUFFIX,
    prefix: str = DEFAULT_PREFIX,
    folder_name: str = DEFAULT_RESULT_FOLDER,
) -> Path:
    """Keep mode: `<stem>_<residue>mod<mod><suffix>.pdf`.
    Exclude mode: `<prefix><stem><suffix>.pdf`.
    Folder: `out_dir`, else `<folder_name>/` next to the source
    (or alongside the source when folder_name is "")."""
    folder = _result_folder(input_path, out_dir, folder_name)
    trailing = suffix or ""
    if exclude:
        return folder / f"{prefix or ''}{input_path.stem}{trailing}{input_path.suffix}"
    mode_suffix = f"_{remainder}mod{mod}"
    return folder / f"{input_path.stem}{mode_suffix}{trailing}{input_path.suffix}"


def default_replace_output(
    input_path: Path,
    out_dir: Path | None = None,
    suffix: str = RESULT_TRAILING_SUFFIX,
    folder_name: str = DEFAULT_RESULT_FOLDER,
    replaced_label: str = DEFAULT_REPLACED_LABEL,
) -> Path:
    """`<stem><replaced_label><suffix>.pdf` in `out_dir`, else in
    `<folder_name>/` next to the source (or alongside it when "")."""
    folder = _result_folder(input_path, out_dir, folder_name)
    return folder / f"{input_path.stem}{replaced_label or ''}{suffix or ''}{input_path.suffix}"


def process_replace_file(
    input_path: Path,
    output_path: Path | None,
    find_text: str,
    replacement: str,
    ignore_case: bool = False,
    suffix: str = RESULT_TRAILING_SUFFIX,
    folder_name: str = DEFAULT_RESULT_FOLDER,
    replaced_label: str = DEFAULT_REPLACED_LABEL,
    last_only_per_page: bool = True,
    log=print,
) -> bool:
    if not input_path.is_file():
        log(f"Error: file not found: {input_path}")
        return False
    if input_path.suffix.lower() != ".pdf":
        log(f"Error: not a PDF file: {input_path}")
        return False
    if not find_text:
        log("Error: no text to find (--find is empty).")
        return False

    out = output_path or default_replace_output(
        input_path, suffix=suffix, folder_name=folder_name, replaced_label=replaced_label
    )
    if out.resolve() == input_path.resolve():
        log("Error: output would overwrite the input. Pick a different output path.")
        return False

    try:
        count = replace_text(input_path, out, find_text, replacement, ignore_case=ignore_case, last_only_per_page=last_only_per_page)
    except Exception as exc:
        log(f"Error processing {input_path.name}: {exc}")
        return False

    log(f"{input_path.name}: replaced {count} occurrence(s) of {find_text!r} with {replacement!r}")
    if count == 0:
        log("  (no matching text found - output is an unchanged copy; "
            "scanned/image-only PDFs have no text layer to replace)")
    log(f"  -> {out}")
    return True


def process_file(
    input_path: Path,
    output_path: Path | None,
    mod: int,
    remainder: int,
    exclude: bool = False,
    suffix: str = RESULT_TRAILING_SUFFIX,
    prefix: str = DEFAULT_PREFIX,
    folder_name: str = DEFAULT_RESULT_FOLDER,
    log=print,
) -> bool:
    if not input_path.is_file():
        log(f"Error: file not found: {input_path}")
        return False
    if input_path.suffix.lower() != ".pdf":
        log(f"Error: not a PDF file: {input_path}")
        return False

    out = output_path or default_output(
        input_path, mod, remainder, exclude=exclude, suffix=suffix,
        prefix=prefix, folder_name=folder_name,
    )
    if out.resolve() == input_path.resolve():
        log("Error: output would overwrite the input. Pick a different output path.")
        return False

    try:
        total, kept_count, kept = filter_pdf(input_path, out, mod, remainder, exclude=exclude, log=log)
    except Exception as exc:
        log(f"Error processing {input_path.name}: {exc}")
        return False

    kept_str = ", ".join(str(n) for n in kept)
    if len(kept_str) > 160:
        kept_str = kept_str[:157] + "..."
    log(f"{input_path.name}: {total} pages -> kept {kept_count} [{kept_str}] (removed {total - kept_count})")
    log(f"  -> {out}")
    return True


def _normalize_ws(text: str) -> str:
    return " ".join(text.split())


def _builtin_font_name(span_font: str) -> str:
    f = (span_font or "").lower()
    bold = "bold" in f
    italic = "italic" in f or "oblique" in f
    if "times" in f or "roman" in f:
        return "tibi" if bold and italic else "tibo" if bold else "tiit" if italic else "tiro"
    if "courier" in f:
        return "cobi" if bold and italic else "cobo" if bold else "coit" if italic else "cour"
    return "hebi" if bold and italic else "hebo" if bold else "heit" if italic else "helv"


def _text_width(text: str, fontname: str, fontsize: float) -> float:
    try:
        return pymupdf.Font(fontname).text_length(text, fontsize)
    except Exception:
        pass
    try:
        return pymupdf.get_text_length(text, fontname=fontname, fontsize=fontsize)
    except Exception:
        return len(text) * fontsize * 0.5


def _first_char_span(raw: dict, rect) -> tuple[dict | None, dict | None]:
    """First span/char whose glyph bbox overlaps `rect` (reading order)."""
    for block in raw.get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                for char in span.get("chars", []):
                    x0, y0, x1, y1 = char.get("bbox", (0, 0, 0, 0))
                    if min(x1, rect.x1) > max(x0, rect.x0) and min(y1, rect.y1) > max(y0, rect.y0):
                        return span, char
    return None, None


_LIGATURES = {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"}


def _expand_ligatures(text: str) -> str:
    return "".join(_LIGATURES.get(ch, ch) for ch in text)


def _nospace(text: str) -> str:
    """Text with ligatures expanded and all whitespace removed (for matching)."""
    return "".join(ch for ch in _expand_ligatures(text) if not ch.isspace())


def _page_chars(raw: dict) -> list[dict]:
    chars: list[dict] = []
    for block in raw.get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                for char in span.get("chars", []):
                    chars.append({
                        "c": char.get("c", ""),
                        "bbox": char.get("bbox", (0, 0, 0, 0)),
                        "origin": char.get("origin"),
                        "span": span,
                    })
    return chars


def _rect_frag_text(chars: list[dict], rect) -> str:
    """Space-free text of glyphs intersecting `rect` (from rawdict chars,
    which unlike clipped textbox extraction does not drop edge glyphs)."""
    parts = []
    for ch in chars:
        x0, y0, x1, y1 = ch["bbox"]
        if min(x1, rect.x1) > max(x0, rect.x0) and min(y1, rect.y1) > max(y0, rect.y0):
            parts.append(ch["c"])
    return _nospace("".join(parts))


def _page_tokens(raw: dict) -> list[dict]:
    """Reading-order character tokens from rawdict.

    Ligatures are expanded (sharing the glyph bbox), a synthetic space is
    inserted where the gap between glyphs implies one (words drawn as
    separate strings / positioning-only spacing), lines are separated by
    a newline token, and a hyphen at a line end is dropped (so a word
    split as "exam-" + "ple" reads as "example").
    """
    tokens: list[dict] = []
    line_id = 0
    for block in raw.get("blocks", []):
        for line in block.get("lines", []):
            line_tokens: list[dict] = []
            prev_bbox = None
            prev_ch = ""
            for span in line.get("spans", []):
                size = float(span.get("size") or 0)
                for char in span.get("chars", []):
                    c = char.get("c", "")
                    if not c:
                        continue
                    bbox = tuple(char.get("bbox", (0, 0, 0, 0)))
                    if (
                        prev_bbox is not None
                        and not c.isspace()
                        and not prev_ch.isspace()
                        and bbox[0] - prev_bbox[2] > max(1.5, size * 0.18)
                    ):
                        line_tokens.append({
                            "ch": " ", "bbox": None, "origin": None,
                            "span": span, "line": line_id,
                        })
                    for ech in _expand_ligatures(c):
                        line_tokens.append({
                            "ch": ech, "bbox": bbox,
                            "origin": char.get("origin"),
                            "span": span, "line": line_id,
                        })
                    prev_bbox, prev_ch = bbox, c
            skip_sep = False
            for i in range(len(line_tokens) - 1, -1, -1):
                if not line_tokens[i]["ch"].isspace():
                    if line_tokens[i]["ch"] == "-":
                        del line_tokens[i]
                        skip_sep = True
                    break
            tokens.extend(line_tokens)
            if not skip_sep:
                tokens.append({
                    "ch": "\n", "bbox": None, "origin": None,
                    "span": None, "line": line_id,
                })
            line_id += 1
    return tokens


def _char_occurrences(tokens: list[dict], find_text: str,
                      ignore_case: bool) -> list[list[int]]:
    """Token-index occurrences of find_text in the token stream.
    Whitespace (incl. line breaks) is normalized to single separators."""
    needle = "\n".join(_expand_ligatures(find_text).split())
    if ignore_case:
        needle = needle.lower()
    if not needle.strip():
        return []
    norm: list[str] = []
    norm_tok: list[int] = []
    for i, tok in enumerate(tokens):
        ch = tok["ch"]
        if ch.isspace():
            if norm and norm[-1] != "\n":
                norm.append("\n")
                norm_tok.append(-1)
        else:
            norm.append(ch.lower() if ignore_case else ch)
            norm_tok.append(i)
    haystack = "".join(norm)
    occurrences: list[list[int]] = []
    start = 0
    while True:
        idx = haystack.find(needle, start)
        if idx < 0:
            break
        occurrences.append(
            [norm_tok[k] for k in range(idx, idx + len(needle)) if norm_tok[k] >= 0]
        )
        start = idx + len(needle)
    return occurrences


def _occurrence_rects(tokens: list[dict], tok_idxs: list[int]) -> list:
    """One union rect per line fragment of an occurrence."""
    rects: list = []
    cur: list | None = None
    cur_line = None
    for ti in tok_idxs:
        tok = tokens[ti]
        if tok["bbox"] is None:
            continue
        x0, y0, x1, y1 = tok["bbox"]
        if cur is None or tok["line"] != cur_line:
            if cur is not None:
                rects.append(pymupdf.Rect(*cur))
            cur = [x0, y0, x1, y1]
            cur_line = tok["line"]
        else:
            cur[0] = min(cur[0], x0)
            cur[1] = min(cur[1], y0)
            cur[2] = max(cur[2], x1)
            cur[3] = max(cur[3], y1)
    if cur is not None:
        rects.append(pymupdf.Rect(*cur))
    return rects


def _group_rects(rects, frag_texts, needle_nospace: str, ignore_case: bool) -> list[list]:
    """Group search rects into occurrences (all comparisons space-free).

    search_for() is always case-insensitive and returns one rect per line
    fragment, so fragments are re-checked against the needle (exact case
    unless ignore_case) and consecutive fragments are joined until they
    make the full needle (handles phrases wrapped across lines and words
    hyphenated at a line break, e.g. "exam-" + "ple").
    """
    def eq(a: str, b: str) -> bool:
        return a.lower() == b.lower() if ignore_case else a == b

    def is_prefix(a: str, b: str) -> bool:
        return b.lower().startswith(a.lower()) if ignore_case else b.startswith(a)

    groups: list[list] = []
    current: list = []
    acc = ""
    for rect, frag in zip(rects, frag_texts):
        if not frag:
            continue
        if current:
            cand = (acc[:-1] + frag) if acc.endswith("-") else (acc + frag)
        else:
            cand = frag
        if eq(cand, needle_nospace):
            groups.append(current + [rect])
            current, acc = [], ""
        elif cand and is_prefix(cand, needle_nospace):
            current.append(rect)
            acc = cand
        else:
            current, acc = [], ""
            if eq(frag, needle_nospace):
                groups.append([rect])
            elif frag and is_prefix(frag, needle_nospace):
                current, acc = [rect], frag
    return groups


def _detect_underline(page, rect, baseline_y: float) -> dict | None:
    """Detect an underline under `rect`: an Underline annotation, or a thin
    horizontal graphic line just below the baseline. Returns info dict
    with kind/offset/width_pt/color, or None."""
    try:
        annots = list(page.annots() or [])
    except Exception:
        annots = []
    for annot in annots:
        try:
            if annot.type[1] != "Underline":
                continue
            ar = annot.rect
            overlap_x = min(ar.x1, rect.x1) - max(ar.x0, rect.x0)
            if overlap_x > rect.width * 0.5 and ar.width > 0:
                stroke = (annot.colors or {}).get("stroke")
                return {
                    "kind": "annot", "rect": ar,
                    "offset": max(1.0, ar.y1 - 2 - baseline_y),
                    "width_pt": 1.0,
                    "color": tuple(stroke) if stroke else None,
                }
        except Exception:
            continue
    try:
        drawings = page.get_drawings()
    except Exception:
        drawings = []
    for d in drawings:
        dr = d.get("rect")
        if dr is None or dr.height > 3 or dr.width < rect.width * 0.4:
            continue
        overlap_x = min(dr.x1, rect.x1) - max(dr.x0, rect.x0)
        if overlap_x < rect.width * 0.5:
            continue
        if not (baseline_y - 2 <= dr.y0 <= baseline_y + 8):
            continue
        color = d.get("color")
        return {
            "kind": "drawing", "rect": dr,
            "offset": (dr.y0 + dr.y1) / 2 - baseline_y,
            "width_pt": float(d.get("width") or 1.0),
            "color": tuple(color) if color else None,
        }
    return None


def _finish_underline(page, first, underline: dict, point, repl_width: float,
                      span_color) -> None:
    """Make the replacement underlined: resize a surviving Underline
    annotation that belonged to this match, otherwise draw the line
    (redaction removes graphic underlines; leave surviving ones alone)."""
    if underline["kind"] == "annot":
        try:
            annots = list(page.annots() or [])
        except Exception:
            annots = []
        for annot in annots:
            try:
                if annot.type[1] != "Underline":
                    continue
                ar = annot.rect
                overlap_x = min(ar.x1, first.x1) - max(ar.x0, first.x0)
                if overlap_x > first.width * 0.5:
                    # Annotation spans this match: replace it with an equally
                    # styled underline sized to the replacement text
                    # (Underline annots have no settable Rect; they use quads).
                    if abs(ar.width - first.width) <= first.width * 0.3:
                        stroke = (annot.colors or {}).get("stroke")
                        new_rect = pymupdf.Rect(ar.x0, ar.y0, ar.x0 + repl_width, ar.y1)
                        new_annot = page.add_underline_annot(new_rect)
                        if stroke:
                            new_annot.set_colors(stroke=tuple(stroke))
                        new_annot.update()
                        page.delete_annot(annot)
                    return  # annotation still present: it provides the underline
            except Exception:
                continue
        # annotation was removed by redaction: fall through and draw the line
    else:
        # Graphic underlines are usually clipped away by the redaction
        # fill even when the path still exists in the file, so always
        # (re)draw the line under the replacement. Over a surviving
        # segment this draws the same line again in the same place.
        pass
    y = point[1] + underline["offset"]
    col = underline.get("color") or span_color
    shape = page.new_shape()
    shape.draw_line(pymupdf.Point(point[0], y), pymupdf.Point(point[0] + repl_width, y))
    shape.finish(color=col, width=underline.get("width_pt") or 1.0)
    shape.commit()


def replace_text(
    input_path: Path,
    output_path: Path,
    find_text: str,
    replacement: str,
    ignore_case: bool = False,
    last_only_per_page: bool = True,
) -> int:
    """Replace occurrences of `find_text` with `replacement`.

    By default (`last_only_per_page=True`), if a page contains multiple
    matches, only the last match on that page is replaced; pass False to
    replace every occurrence.

    The original text is covered with a white redaction box and the
    replacement is drawn at the same position, approximating the original
    font size/family/colour. The original font size is preserved exactly
    and the replacement is drawn at its natural width (no shrinking and
    no horizontal compression). Bold/italic are preserved from
    the original font, and underlines (graphic lines or Underline
    annotations) are redrawn/resized under the replacement.
    An empty replacement simply deletes the found text. Returns the number
    of occurrences replaced. Needs a text layer (scanned/image-only PDFs
    will return 0).
    """
    if pymupdf is None:
        raise RuntimeError(
            "'PyMuPDF' is not installed. Install it with:\n"
            "  pip install -r requirements.txt"
        )
    needle_nospace = _nospace(find_text or "")
    if not needle_nospace:
        raise ValueError("no text to find (the Find text is empty)")

    doc = pymupdf.open(str(input_path))
    total = 0
    try:
        if doc.needs_pass and not doc.authenticate(""):
            raise RuntimeError(
                "this PDF is password-protected; remove the password "
                "(open it and re-save without one), then try again"
            )
        for page in doc:
            raw = page.get_text("rawdict")
            tokens = _page_tokens(raw)
            occurrences = _char_occurrences(tokens, find_text, ignore_case)
            groups = [
                r for r in (_occurrence_rects(tokens, occ) for occ in occurrences) if r
            ]
            if not groups:
                # Fallback: MuPDF search (handles exotic spacing/tracking
                # where the character stream above cannot be normalized).
                rects = page.search_for(find_text)
                if rects:
                    chars = _page_chars(raw)
                    frag_texts = [_rect_frag_text(chars, r) for r in rects]
                    groups = _group_rects(rects, frag_texts, needle_nospace, ignore_case)
            if last_only_per_page and len(groups) > 1:
                groups = groups[-1:]  # only the last match on this page
            if not groups:
                continue
            jobs: list[tuple] = []
            for group in groups:
                total += 1
                first = group[0]
                for r in group:
                    page.add_redact_annot(r, fill=(1, 1, 1))
                if replacement:
                    span, char = _first_char_span(raw, first)
                    baseline_y = char["origin"][1] if char and char.get("origin") else first.y1
                    underline = _detect_underline(page, first, baseline_y)
                    jobs.append((first, span, char, underline))
            page.apply_redactions()
            for first, span, char, underline in jobs:
                fontsize = float(span.get("size", 11)) if span else 11.0
                # Effective vertical size: for text scaled via the text
                # matrix (e.g. condensed text), span["size"] is the
                # geometric mean of the x/y scales, while the span bbox
                # height reflects the true vertical size. Use it when it
                # disagrees with "size" by a lot.
                if span and span.get("ascender") is not None and span.get("descender") is not None:
                    asc_d = float(span["ascender"]) - float(span["descender"])
                    sb = span.get("bbox")
                    if asc_d > 0.1 and sb:
                        candidate = (sb[3] - sb[1]) / asc_d
                        if candidate > 0 and not (fontsize * 0.85 <= candidate <= fontsize * 1.18):
                            fontsize = candidate
                fontname = _builtin_font_name(span.get("font", "") if span else "")
                color_int = int(span.get("color", 0)) if span else 0
                color = (
                    ((color_int >> 16) & 255) / 255,
                    ((color_int >> 8) & 255) / 255,
                    (color_int & 255) / 255,
                )
                if char and char.get("origin"):
                    point = tuple(char["origin"])
                else:
                    point = (first.x0, first.y1)
                # Preserve the font size exactly and draw at natural width:
                # no vertical shrinking and no horizontal compression. A
                # longer replacement simply extends past the original text.
                repl_width = _text_width(replacement, fontname, fontsize)
                page.insert_text(
                    point, replacement,
                    fontsize=fontsize, fontname=fontname, color=color,
                )
                if underline:
                    try:
                        _finish_underline(page, first, underline, point, repl_width, color)
                    except Exception:
                        pass  # underline is cosmetic; never fail the replacement for it
        output_path.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(output_path))
        return total
    finally:
        doc.close()


#: Generic pattern of this program's own outputs (any mod/residue/suffix):
#: "..._<residue>mod<mod>[<anything>].pdf", "..._replaced[...].pdf", "..._filtered.pdf".
_OUTPUT_NAME_RE = re.compile(r"(_\d+mod\d+|_replaced|_filtered)(_.*)?\.pdf$", re.IGNORECASE)


def looks_like_output(name: str, prefix: str = DEFAULT_PREFIX,
                      suffix: str = RESULT_TRAILING_SUFFIX) -> bool:
    """True if `name` looks like a result produced by this program under
    the given prefix/suffix settings (used to skip outputs in folder scans)."""
    if prefix and name.startswith(prefix):
        return True
    if name.startswith(DEFAULT_PREFIX):
        return True
    if suffix and name.endswith(f"{suffix}.pdf"):
        return True
    if suffix and name.endswith(suffix) and name.lower().endswith(".pdf"):
        return True
    return bool(_OUTPUT_NAME_RE.search(name))


def expand_inputs(paths: list[Path], prefix: str = DEFAULT_PREFIX,
                  suffix: str = RESULT_TRAILING_SUFFIX) -> list[Path]:
    """Expand files/folders into a de-duplicated list of PDF files,
    skipping this program's own outputs in folders."""
    result: list[Path] = []
    seen: set[Path] = set()
    for p in paths:
        if p.is_dir():
            candidates = sorted(
                f for f in p.glob("*.pdf") if not looks_like_output(f.name, prefix, suffix)
            )
        else:
            candidates = [p]
        for f in candidates:
            key = f.resolve() if f.exists() else f.absolute()
            if key not in seen:
                seen.add(key)
                result.append(f)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=f"Keep only pages where page number % mod == residue "
        f"(defaults: {DEFAULT_REMAINDER} mod {DEFAULT_MOD}, i.e. 1, 6, 11, 16, ...) "
        "and remove the rest. With --exclude-matched the matching pages are removed "
        "instead. Mod, residue, prefix, suffix and output folder are all configurable."
    )
    parser.add_argument(
        "input",
        nargs="*",
        help="One or more PDF files, or folder(s) of PDFs. Omit to open a file picker.",
    )
    parser.add_argument("-o", "--output", help="Output PDF path (single-file mode only)")
    parser.add_argument(
        "--out-dir",
        help="Folder for all results (overrides --folder-name)",
    )
    parser.add_argument(
        "--folder-name",
        default=DEFAULT_RESULT_FOLDER,
        help=f"Subfolder next to each source file that receives results "
        f"(default: {DEFAULT_RESULT_FOLDER!r}; pass '' to save alongside the source).",
    )
    parser.add_argument(
        "--suffix",
        default=RESULT_TRAILING_SUFFIX,
        help=f"Trailing suffix for result filenames (default: {RESULT_TRAILING_SUFFIX!r}; "
        "pass '' for no suffix).",
    )
    parser.add_argument(
        "--no-suffix",
        action="store_true",
        help="Do not add the trailing suffix (shortcut for --suffix '').",
    )
    parser.add_argument(
        "--prefix",
        default=DEFAULT_PREFIX,
        help=f"Filename prefix for exclude-mode results (default: {DEFAULT_PREFIX!r}).",
    )
    parser.add_argument(
        "--replaced-label",
        default=DEFAULT_REPLACED_LABEL,
        help=f"Filename segment for text-replacement results (default: {DEFAULT_REPLACED_LABEL!r}).",
    )
    parser.add_argument(
        "--exclude-matched",
        "--exclude-1mod5",
        dest="exclude_matched",
        action="store_true",
        help="Remove the matching pages (page % mod == residue) and keep all others. "
        "Output uses --prefix. (--exclude-1mod5 is kept as an alias.)",
    )
    parser.add_argument(
        "--mod", type=int, default=DEFAULT_MOD, help=f"Modulo divisor (default: {DEFAULT_MOD})"
    )
    parser.add_argument(
        "--remainder",
        type=int,
        default=DEFAULT_REMAINDER,
        help=f"Residue (remainder) to keep/remove (default: {DEFAULT_REMAINDER}).",
    )
    parser.add_argument(
        "--find",
        help="Text to search for and replace everywhere it occurs "
        "(applied before the page filter unless --replace-only is given).",
    )
    parser.add_argument(
        "--replace",
        default=None,
        help="Replacement text (default: empty, i.e. delete the found text).",
    )
    parser.add_argument(
        "--ignore-case",
        action="store_true",
        help="Match --find case-insensitively (default: exact case).",
    )
    parser.add_argument(
        "--all-occurrences",
        action="store_true",
        help="Replace every occurrence. By default only the last match "
        "on each page is replaced.",
    )
    parser.add_argument(
        "--replace-only",
        action="store_true",
        help="Only replace text; do not filter pages. "
        "Output: <folder>/<name><replaced-label><suffix>.pdf.",
    )
    args = parser.parse_args(argv)

    if args.mod <= 0:
        print("Error: --mod must be a positive integer.", file=sys.stderr)
        return 2
    remainder = args.remainder % args.mod
    out_dir = Path(args.out_dir) if args.out_dir else None

    if args.replace_only and not args.find:
        print("Error: --replace-only requires --find TEXT.", file=sys.stderr)
        return 2
    if args.replace is not None and not args.find:
        print("Error: --replace requires --find TEXT.", file=sys.stderr)
        return 2
    replacement = args.replace if args.replace is not None else ""
    result_suffix = "" if args.no_suffix else args.suffix
    last_only = not args.all_occurrences

    input_strs = args.input or pick_files()
    if not input_strs:
        print("No input file selected. Usage: python filter_pdf.py <file.pdf> [more.pdf ...] [-o output.pdf]")
        return 2

    files = expand_inputs(
        [Path(s.strip().strip('"')).expanduser() for s in input_strs],
        prefix=args.prefix, suffix=result_suffix,
    )
    if not files:
        print("No PDF files found in the selected folder(s).")
        return 1

    if args.output and len(files) != 1:
        print("Error: -o/--output can only be used with a single input file.", file=sys.stderr)
        return 2
    if args.output and out_dir is not None:
        print("Error: use either -o or --out-dir, not both.", file=sys.stderr)
        return 2

    if len(files) > 1:
        print(f"Processing {len(files)} file(s)...\n")

    ok = 0
    for pdf in files:
        if args.replace_only:
            if args.output:
                rout = Path(args.output)
            elif out_dir is not None:
                rout = default_replace_output(pdf, out_dir, suffix=result_suffix, folder_name=args.folder_name, replaced_label=args.replaced_label)
            else:
                rout = None
            if process_replace_file(pdf, rout, args.find, replacement, ignore_case=args.ignore_case, suffix=result_suffix, folder_name=args.folder_name, replaced_label=args.replaced_label, last_only_per_page=last_only):
                ok += 1
            print()
            continue

        if args.output:
            out = Path(args.output)
        elif out_dir is not None:
            out = default_output(pdf, args.mod, remainder, out_dir, exclude=args.exclude_matched, suffix=result_suffix, prefix=args.prefix, folder_name=args.folder_name)
        else:
            out = default_output(pdf, args.mod, remainder, exclude=args.exclude_matched, suffix=result_suffix, prefix=args.prefix, folder_name=args.folder_name)

        source = pdf
        intermediate: Path | None = None
        try:
            if args.find:
                intermediate = out.with_name(out.stem + ".replacing.pdf")
                count = replace_text(
                    pdf, intermediate, args.find, replacement, ignore_case=args.ignore_case,
                    last_only_per_page=last_only,
                )
                print(f"{pdf.name}: replaced {count} occurrence(s) of {args.find!r} with {replacement!r}")
                source = intermediate
            if process_file(source, out, args.mod, remainder, exclude=args.exclude_matched, suffix=result_suffix, prefix=args.prefix, folder_name=args.folder_name):
                ok += 1
        except Exception as exc:
            print(f"Error processing {pdf.name}: {exc}")
        finally:
            if intermediate is not None:
                try:
                    intermediate.unlink(missing_ok=True)
                except OSError:
                    pass
        print()

    print(f"Done: {ok}/{len(files)} file(s) processed.")
    if ok != len(files):
        print("Some files failed - see the errors above for each one.")
    return 0 if ok == len(files) else 1


if __name__ == "__main__":
    raise SystemExit(main())
