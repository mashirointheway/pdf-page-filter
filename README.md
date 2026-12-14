# PDF Page Filter + Text Replacement

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![License](https://img.shields.io/badge/License-MIT-green)

A small Windows-friendly tool (GUI + command line) that filters PDF pages
by modular arithmetic and can find-and-replace text — with **every**
setting (mod, residue, filename prefix/suffix, output folder, replaced
label) configurable. Nothing is hardcoded; sensible defaults are
pre-filled.

By default it keeps pages **1, 6, 11, 16, …** (`page % 5 == 1`) and
removes the rest — or, in exclude mode, removes those pages and keeps
everything else. It can also replace text (exact-case by default,
optionally case-insensitive), preserving the original font size, style
(bold/italic), underline and position.

## Features

- **Page filtering** by `page % mod == residue` — keep matching pages or
  exclude them ([GUI radios / `--exclude-matched`](#settings))
- **Text replacement** — find a query string and rewrite every match
  (last match per page by default, or all with one untick/flag);
  original font size preserved exactly, at natural width
- **Configurable output naming** — prefix, trailing suffix, output
  folder and replaced-text label are all editable, with live previews
  of page numbers in the GUI
- **Multi-file workflows** — multi-select picker, **Add Folder**, and
  drag-and-drop from File Explorer (GUI) or dropping several files onto
  `run_filter.bat`
- **Robust page engine** — pikepdf → pypdf clone → pypdf page-copy with
  output verification, so unusual PDFs (outlined, linked,
  empty-password encrypted, other tools' output) still filter
- **Clear feedback** — per-file counts in the log; failed files and
  “0 replacements” cases fail loudly instead of silently

## Quick start

### Requirements

- Python 3.10+
- Dependencies (installed below): `pikepdf`, `pypdf`, `PyMuPDF`,
  `tkinterdnd2` (drag-and-drop; the GUI works without it)

```bat
git clone https://github.com/mashiroiNtheW/pdf-page-filter.git
cd pdf-page-filter
pip install -r requirements.txt
```

### GUI (easiest)

Double-click **`run_gui.bat`**:

1. **Add Files...** (Ctrl-click for several) or **Add Folder...**, or
   drag-and-drop PDFs from File Explorer onto the list.
2. Set **Mod** / **Residue**, choose **Keep only …** or **Exclude …**,
   and adjust **Folder / Prefix / Suffix / Replaced label** as wanted
   (clear a field to omit that part of the name/path).
3. Optionally fill **Find** / **Replace with:** — **Filter Pages** then
   replaces text first automatically and filters pages in one run
   (**Only last match per page** is ticked by default); or click
   **Replace Text Only** to just replace text. If no replacement is
   made, a warning dialog says so explicitly.
4. Click **Filter Pages** (or Replace Text Only). Results appear in the
   configured folder next to each original (default: `result\`).

### Command line

```bat
python filter_pdf.py input.pdf
python filter_pdf.py a.pdf b.pdf c.pdf
python filter_pdf.py input.pdf --exclude-matched
python filter_pdf.py input.pdf --mod 3 --remainder 2
python filter_pdf.py input.pdf --prefix "skip-" --suffix "_v2" --folder-name out
python filter_pdf.py input.pdf --no-suffix
python filter_pdf.py input.pdf -o output.pdf
python filter_pdf.py ./my_pdfs/
python filter_pdf.py a.pdf b.pdf --out-dir out\
```

Text replacement:

```bat
python filter_pdf.py a.pdf --find "Hello" --replace "Hi"
python filter_pdf.py a.pdf --find "Hello" --replace "Hi" --replace-only
python filter_pdf.py a.pdf --find "hello" --replace "Hi" --ignore-case
python filter_pdf.py a.pdf --find "hello" --replace "Hi" --all-occurrences
python filter_pdf.py a.pdf --find "Hello"          (deletes "Hello")
```

With no arguments the script opens a multi-select file picker. You can
also select several PDFs in File Explorer and drag-and-drop them all
onto **`run_filter.bat`**.

## Settings

| Setting | GUI | CLI | Default |
|---|---|---|---|
| Mod | Mod spinbox | `--mod` | `5` |
| Residue | Residue spinbox | `--remainder` | `1` |
| Exclude prefix | Prefix entry | `--prefix` | `no-cover_` |
| Trailing suffix | Suffix entry (clear = none) | `--suffix` / `--no-suffix` | `_gelartanggal` |
| Output folder | Folder entry (clear = alongside source) | `--folder-name` / `--out-dir` | `result` |
| Replaced label | Replaced label entry | `--replaced-label` | `_replaced` |

Result names (defaults shown):

| Mode | Result name |
|---|---|
| Keep matching pages | `<folder>\<name>_<residue>mod<mod><suffix>.pdf` |
| Exclude matching pages | `<folder>\<prefix><name><suffix>.pdf` |
| Replace text only | `<folder>\<name><replaced-label><suffix>.pdf` |

## Limitations

- Text replacement needs a **text layer**: scanned/image-only PDFs
  report 0 replacements (the file is copied unchanged).
- Replacement text uses the closest built-in font (Helvetica / Times /
  Courier, bold/italic preserved), so glyph shapes can differ slightly
  from embedded fonts such as Calibri — size, weight and underline are
  preserved. Longer replacements are drawn at natural width and may
  extend past the original text.
- Password-protected PDFs must have their password removed first
  (open and re-save without one).

## How it works

- **Page filtering** tries pikepdf → pypdf clone → pypdf page-copy and
  verifies the output page count after each attempt.
- **Text replacement** scans the page's character stream (handling
  phrases wrapped or hyphenated across lines, ligatures, and text split
  into fragments), covers each match with a white redaction box, and
  inserts the replacement at the original baseline with the original
  size/style/underline — falling back to MuPDF search for exotic
  spacing. A fresh install of the GUI validates residue < mod.

## Project structure

```
pdf-page-filter/
├── gui_filter.py     GUI (multi-select, drag-and-drop, all settings editable)
├── run_gui.bat       Double-click launcher for the GUI
├── filter_pdf.py     CLI script (also the engine used by the GUI)
├── run_filter.bat    Drag-and-drop / double-click launcher (CLI)
├── requirements.txt  Dependencies
└── README.md
```

## License

MIT — see [LICENSE](LICENSE).
