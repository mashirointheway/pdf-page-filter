# AGENTS.md — pdf-page-filter

Configurable PDF page filter (mod/residue, keep or exclude) + text
find-and-replace. GUI + CLI, Windows-oriented. Py ≥3.10.

## Layout & entrypoints

- Flat two-module app, no package/build step: `filter_pdf.py` is both
  the engine **and** the CLI; `gui_filter.py` (Tk) imports from it.
  Changing a `filter_pdf.py` signature means updating every call site
  in `gui_filter.py` (`process_files_sync`, `process_replace_sync`,
  `_replace_and_log`).
- `run_gui.bat` / `run_filter.bat` do `cd /d "%~dp0"` (rename-safe);
  the CLI bat pauses at the end, the GUI bat doesn't.
- Local folder is `pdf-1mod5-filter/` but the GitHub repo is
  `pdf-page-filter` (remote `origin`, branch `main`) — intentional.

## Setup / run / verify

```bat
pip install -r requirements.txt
python gui_filter.py            :: GUI (or double-click run_gui.bat)
python filter_pdf.py --help     :: CLI
```

- Deps by role: pikepdf = primary page engine, pypdf = fallback
  engines, PyMuPDF = text replacement only, tkinterdnd2 = optional
  drag-and-drop (GUI falls back to buttons without it).
- **No test suite, lint, typecheck or CI exists.** Minimum check:
  `python -m py_compile filter_pdf.py gui_filter.py`.
- Behavioural verification has historically been throwaway `test_*.py`
  scripts generating PDFs with reportlab/Pillow. Those are **dev-env
  only, not in requirements.txt** — install separately (`pip install
  reportlab pillow`) and delete scripts/artifacts before committing.
- Test GUI button paths headlessly: withdraw the root, monkeypatch
  `gui_filter.messagebox.*` to capture dialogs, call `start_*`, then
  pump `root.update()` until a dialog is captured.
- Launch smoke test: `Start-Process python gui_filter.py`, wait a few
  seconds, confirm it hasn't exited, then kill it.

## Gotchas — read before touching the engines

- **Page filtering tries 3 engines in order** (pikepdf → pypdf clone →
  pypdf page-copy), verifies the output page count after each, and
  deletes partial output on total failure. Don't collapse to one
  engine; real-world PDFs broke each single method at some point.
- **Text search is two-layer:** primary character-stream scan
  (`_page_tokens`/`_char_occurrences`: synthetic spaces from glyph gaps
  > 0.18em, line-end hyphen dropped, ligatures expanded) with a
  `search_for` + `_group_rects` fallback. PyMuPDF `search_for` is
  **always case-insensitive**, so exact-case mode re-checks glyph text.
- **Replacement size is exact, width is natural.** Fontsize comes from
  the span, corrected via `bbox_height / (ascender − descender)` when
  that differs >15% (text-matrix-scaled text reports a geometric-mean
  size). Do **not** reintroduce shrink-to-fit or horizontal morph
  compression — the user explicitly rejected both.
- Bold/italic/underlines: `_builtin_font_name` maps to Base-14 fonts
  (helv/hebo/tiro/…). Graphic underlines are redrawn under the
  replacement; Underline *annotations* must be deleted and recreated
  sized to the new text (`set_rect` fails on them — no Rect property).
- **`last_only_per_page=True` is the default** (only the last match on
  each page is replaced). Opt out with `--all-occurrences` / the GUI
  checkbox. The done-queue carries a replacements count (`-1` = no
  replacement requested) that drives the “0 replacements” warning.
- **All naming is parameterized** — `default_output` /
  `default_replace_output` take mod, residue, prefix, suffix,
  `folder_name`, `replaced_label`; the `DEFAULT_*` constants are
  defaults only. Empty suffix/folder = omit / alongside source.
  Combined replace+filter writes an intermediate
  `<stem>.replacing.pdf` next to the output, deleted in `finally`.
- Folder scans skip this program's outputs via `looks_like_output`
  (current prefix/suffix + generic `_\d+mod\d+|_replaced|_filtered`
  regex). Explicitly picked files are never skipped.
- **GUI threading:** workers only enqueue log/done tuples; widgets and
  dialogs are touched only in the main thread via `_poll_queue`
  (100 ms). Mod/residue/folder vars trace into `_update_mode_labels`
  (radio/header text); `_page_params` validates `residue < mod`
  before filtering (replace-only intentionally skips that check).

## Git

- Commit style: `feat:`/`fix:`/`docs:` + concise why.
- `.gitignore` covers `__pycache__/`, the default `result/` folder and
  `*.replacing.pdf` — custom output folders are **not** ignored, so
  check `git status` before committing generated PDFs.
