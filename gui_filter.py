#!/usr/bin/env python3
"""
Simple GUI for the configurable PDF page filter / text replacer.

By default it keeps pages 1, 6, 11, 16, ... (1 mod 5) — or, in exclude
mode, removes those pages and keeps everything else. Mod, residue,
filename prefix/suffix, output folder and the replaced-text label are
all editable settings (sensible defaults pre-filled). The GUI can also
replace text (Find -> Replace with) either on its own or before the
page filter.

Run:  python gui_filter.py     (or double-click run_gui.bat)

You can add PDFs with the buttons, or drag-and-drop files from File
Explorer onto the list (drag & drop needs the optional ``tkinterdnd2``
package, which is listed in requirements.txt; the buttons work without it).
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from filter_pdf import (
    DEFAULT_MOD,
    DEFAULT_PREFIX,
    DEFAULT_REPLACED_LABEL,
    DEFAULT_REMAINDER,
    DEFAULT_RESULT_FOLDER,
    RESULT_TRAILING_SUFFIX,
    default_output,
    default_replace_output,
    filter_pdf,
    looks_like_output,
    replace_text,
)


def _replace_and_log(pdf: Path, dest: Path, find_text: str, replacement: str,
                     ignore_case: bool, log, last_only_per_page: bool = True) -> int:
    count = replace_text(pdf, dest, find_text, replacement, ignore_case=ignore_case,
                         last_only_per_page=last_only_per_page)
    log(f"{pdf.name}: replaced {count} occurrence(s) of {find_text!r} with {replacement!r}")
    if count == 0:
        log("  (no matching text found - output is an unchanged copy; "
            "scanned/image-only PDFs have no text layer to replace)")
    return count


def process_files_sync(files: list[Path], log, exclude: bool = False,
                       find_text: str | None = None, replacement: str = "",
                       ignore_case: bool = False,
                       suffix: str = RESULT_TRAILING_SUFFIX,
                       prefix: str = DEFAULT_PREFIX,
                       folder_name: str = DEFAULT_RESULT_FOLDER,
                       mod: int = DEFAULT_MOD, residue: int = DEFAULT_REMAINDER,
                       last_only_per_page: bool = True) -> tuple[int, int, int]:
    """Filter every file, logging per-file results. Returns (ok, total, replacements).

    exclude=False keeps only pages where page % mod == residue;
    exclude=True removes those pages and keeps everything else.
    If find_text is given, that text is replaced first, then pages filter.
    """
    ok = 0
    replacements = 0
    for pdf in files:
        out = default_output(pdf, mod, residue, exclude=exclude, suffix=suffix,
                             prefix=prefix, folder_name=folder_name)
        source = pdf
        intermediate: Path | None = None
        try:
            if find_text:
                intermediate = out.with_name(out.stem + ".replacing.pdf")
                replacements += _replace_and_log(pdf, intermediate, find_text, replacement, ignore_case, log, last_only_per_page=last_only_per_page)
                source = intermediate
            total, kept_count, kept = filter_pdf(source, out, mod, residue, exclude=exclude, log=log)
        except Exception as exc:
            log(f"Error processing {pdf.name}: {exc}")
            continue
        finally:
            if intermediate is not None:
                try:
                    intermediate.unlink(missing_ok=True)
                except OSError:
                    pass
        kept_str = ", ".join(str(n) for n in kept)
        if len(kept_str) > 120:
            kept_str = kept_str[:117] + "..."
        log(f"{pdf.name}: {total} pages -> kept {kept_count} [{kept_str}] (removed {total - kept_count})")
        log(f"  -> {out}")
        ok += 1
    return ok, len(files), replacements


def process_replace_sync(files: list[Path], log, find_text: str, replacement: str,
                         ignore_case: bool = False,
                         suffix: str = RESULT_TRAILING_SUFFIX,
                         folder_name: str = DEFAULT_RESULT_FOLDER,
                         replaced_label: str = DEFAULT_REPLACED_LABEL,
                         last_only_per_page: bool = True) -> tuple[int, int, int]:
    """Replace text in every file (no page filtering).
    Returns (ok, total, replacements)."""
    ok = 0
    replacements = 0
    for pdf in files:
        out = default_replace_output(pdf, suffix=suffix, folder_name=folder_name,
                                     replaced_label=replaced_label)
        try:
            replacements += _replace_and_log(pdf, out, find_text, replacement, ignore_case, log, last_only_per_page=last_only_per_page)
        except Exception as exc:
            log(f"Error processing {pdf.name}: {exc}")
            continue
        log(f"  -> {out}")
        ok += 1
    return ok, len(files), replacements


class FilterApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title(f"PDF Filter — keep {DEFAULT_REMAINDER} mod {DEFAULT_MOD} pages")
        root.geometry("680x640")
        root.minsize(560, 520)

        # Generalised settings (all editable; defaults pre-filled)
        self.mod_var = tk.StringVar(value=str(DEFAULT_MOD))
        self.residue_var = tk.StringVar(value=str(DEFAULT_REMAINDER))
        self.folder_var = tk.StringVar(value=DEFAULT_RESULT_FOLDER)
        self.header_var = tk.StringVar()

        tk.Label(root, textvariable=self.header_var, pady=6).pack()

        # --- File list ---------------------------------------------------
        frame = tk.Frame(root)
        frame.pack(fill="both", expand=True, padx=10)
        self.listbox = tk.Listbox(frame, selectmode="extended")
        scrollbar = tk.Scrollbar(frame, orient="vertical", command=self.listbox.yview)
        self.listbox.config(yscrollcommand=scrollbar.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.listbox.bind("<Double-Button-1>", lambda _e: self.remove_selected())

        self.files: list[Path] = []
        self._enable_drag_drop()

        # --- Mode ---------------------------------------------------------
        mode_frame = tk.Frame(root)
        mode_frame.pack(fill="x", padx=10, pady=(6, 0))
        tk.Label(mode_frame, text="Mode:").pack(side="left")
        self.mode_var = tk.StringVar(value="keep")
        self.keep_radio = tk.Radiobutton(
            mode_frame, text="Keep only", variable=self.mode_var, value="keep"
        )
        self.keep_radio.pack(side="left", padx=(6, 12))
        self.exclude_radio = tk.Radiobutton(
            mode_frame, text="Exclude", variable=self.mode_var, value="exclude"
        )
        self.exclude_radio.pack(side="left")

        # --- Settings: mod / residue / folder ----------------------------
        settings1 = tk.Frame(root)
        settings1.pack(fill="x", padx=10, pady=(6, 0))
        tk.Label(settings1, text="Mod:").pack(side="left")
        tk.Spinbox(settings1, textvariable=self.mod_var, from_=1, to=999, width=5).pack(side="left", padx=(4, 14))
        tk.Label(settings1, text="Residue:").pack(side="left")
        tk.Spinbox(settings1, textvariable=self.residue_var, from_=0, to=999, width=5).pack(side="left", padx=(4, 14))
        tk.Label(settings1, text="Folder:").pack(side="left")
        tk.Entry(settings1, textvariable=self.folder_var, width=14).pack(side="left", padx=(4, 0))

        settings2 = tk.Frame(root)
        settings2.pack(fill="x", padx=10, pady=(4, 0))
        self.prefix_var = tk.StringVar(value=DEFAULT_PREFIX)
        self.suffix_text_var = tk.StringVar(value=RESULT_TRAILING_SUFFIX)
        self.replaced_label_var = tk.StringVar(value=DEFAULT_REPLACED_LABEL)
        tk.Label(settings2, text="Prefix:").pack(side="left")
        tk.Entry(settings2, textvariable=self.prefix_var, width=13).pack(side="left", padx=(4, 12))
        tk.Label(settings2, text="Suffix:").pack(side="left")
        tk.Entry(settings2, textvariable=self.suffix_text_var, width=16).pack(side="left", padx=(4, 12))
        tk.Label(settings2, text="Replaced label:").pack(side="left")
        tk.Entry(settings2, textvariable=self.replaced_label_var, width=12).pack(side="left", padx=(4, 0))

        # --- Replace text -------------------------------------------------
        replace_frame = tk.Frame(root)
        replace_frame.pack(fill="x", padx=10, pady=(6, 0))
        tk.Label(replace_frame, text="Find:").pack(side="left")
        self.find_entry = tk.Entry(replace_frame, width=18)
        self.find_entry.pack(side="left", padx=(4, 8))
        tk.Label(replace_frame, text="Replace with:").pack(side="left")
        self.replace_entry = tk.Entry(replace_frame, width=18)
        self.replace_entry.pack(side="left", padx=(4, 8))
        self.ignore_case_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            replace_frame, text="Ignore case", variable=self.ignore_case_var
        ).pack(side="left")

        replace_row2 = tk.Frame(root)
        replace_row2.pack(fill="x", padx=10, pady=(2, 0))
        tk.Label(
            replace_row2,
            text="Tip: if Find is filled, Filter Pages replaces text first.",
            fg="#777777",
        ).pack(side="left")
        self.last_only_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            replace_row2,
            text="Only last match per page",
            variable=self.last_only_var,
        ).pack(side="left", padx=(12, 0))

        # (The old suffix on/off checkbox is superseded by the Suffix entry
        # above: clear it for no suffix.)

        # --- Buttons -----------------------------------------------------
        buttons = tk.Frame(root)
        buttons.pack(fill="x", padx=10, pady=6)
        tk.Button(buttons, text="Add Files...", command=self.add_files).pack(side="left", padx=(0, 6))
        tk.Button(buttons, text="Add Folder...", command=self.add_folder).pack(side="left", padx=(0, 6))
        tk.Button(buttons, text="Remove Selected", command=self.remove_selected).pack(side="left", padx=(0, 6))
        tk.Button(buttons, text="Clear", command=self.clear).pack(side="left")

        self.filter_btn = tk.Button(
            buttons, text="Filter Pages", command=self.start_filtering, width=16
        )
        self.filter_btn.pack(side="right")
        self.replace_btn = tk.Button(
            buttons, text="Replace Text Only", command=self.start_replace_only, width=16
        )
        self.replace_btn.pack(side="right", padx=(0, 6))

        self.status = tk.Label(root, text="No files selected", anchor="w")
        self.status.pack(fill="x", padx=10)

        # --- Log ----------------------------------------------------------
        log_frame = tk.Frame(root)
        log_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.log_text = tk.Text(log_frame, height=8, state="disabled", wrap="word")
        log_scroll = tk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.config(yscrollcommand=log_scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

        for var in (self.mod_var, self.residue_var, self.folder_var):
            var.trace_add("write", self._update_mode_labels)
        self._update_mode_labels()

        self._queue: queue.Queue = queue.Queue()
        self.root.after(100, self._poll_queue)

    # --- drag & drop (optional) ------------------------------------------
    def _enable_drag_drop(self) -> None:
        try:
            self.listbox.drop_target_register("DND_Files")  # type: ignore[attr-defined]
            self.listbox.dnd_bind("<<Drop>>", self._on_drop)  # type: ignore[attr-defined]
        except Exception:
            pass  # tkinterdnd2 not installed: buttons still work

    def _on_drop(self, event) -> None:
        try:
            paths = list(self.root.tk.splitlist(event.data))
        except Exception:
            return
        self.add_paths([Path(p) for p in paths])

    # --- file list management --------------------------------------------
    def add_paths(self, paths: list[Path]) -> None:
        added = 0
        for p in paths:
            if p.is_dir():
                candidates = sorted(
                    f for f in p.glob("*.pdf")
                    if not looks_like_output(
                        f.name, prefix=self.prefix_var.get(), suffix=self.suffix_text_var.get()
                    )
                )
            elif p.suffix.lower() == ".pdf" and p.is_file():
                candidates = [p]
            else:
                continue
            for f in candidates:
                if f not in self.files:
                    self.files.append(f)
                    self.listbox.insert("end", str(f))
                    added += 1
        self._update_status()
        if added:
            self._log(f"Added {added} file(s).")

    def add_files(self) -> None:
        chosen = filedialog.askopenfilenames(
            title="Select PDF files",
            filetypes=[("PDF files", "*.pdf")],
        )
        if chosen:
            self.add_paths([Path(p) for p in chosen])

    def add_folder(self) -> None:
        chosen = filedialog.askdirectory(title="Select a folder containing PDFs")
        if chosen:
            self.add_paths([Path(chosen)])

    def remove_selected(self) -> None:
        for idx in reversed(self.listbox.curselection()):
            del self.files[idx]
            self.listbox.delete(idx)
        self._update_status()

    def clear(self) -> None:
        self.files.clear()
        self.listbox.delete(0, "end")
        self._update_status()

    def _update_status(self) -> None:
        n = len(self.files)
        self.status.config(text=f"{n} file(s) selected" if n else "No files selected")

    def _update_mode_labels(self, *_args) -> None:
        try:
            mod = int(self.mod_var.get())
            residue = int(self.residue_var.get())
        except (ValueError, tk.TclError):
            return
        if mod <= 0:
            return
        first = (residue % mod) or mod
        examples = ", ".join(str(first + i * mod) for i in range(4))
        self.keep_radio.config(text=f"Keep only {residue} mod {mod} ({examples}...)")
        self.exclude_radio.config(text=f"Exclude {residue} mod {mod} ({examples}...)")
        folder = self.folder_var.get().strip()
        if folder:
            self.header_var.set(
                f"Pages where page % {mod} == {residue}  •  "
                f"Results go to a '{folder}' folder next to each file"
            )
        else:
            self.header_var.set(
                f"Pages where page % {mod} == {residue}  •  Results go next to each original file"
            )
        self.root.title(f"PDF Filter — {residue} mod {mod} pages ({examples}...)")

    def _page_params(self) -> tuple[int, int] | None:
        try:
            mod = int(self.mod_var.get())
            residue = int(self.residue_var.get())
        except (ValueError, tk.TclError):
            messagebox.showwarning(
                "Invalid mod/residue", "Mod and Residue must be whole numbers."
            )
            return None
        if mod < 1 or not (0 <= residue < mod):
            messagebox.showwarning(
                "Invalid mod/residue",
                f"Mod must be at least 1 and Residue must be between 0 and {mod - 1} (for mod {mod}).",
            )
            return None
        return mod, residue

    # --- filtering ---------------------------------------------------------
    def _log(self, message: str) -> None:
        self.log_text.config(state="normal")
        self.log_text.insert("end", message + "\n")
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    def start_filtering(self) -> None:
        if not self.files:
            messagebox.showwarning("No files", "Add at least one PDF first.")
            return
        # A filled Find box always applies replacement before filtering --
        # no separate checkbox to forget.
        find_text = self.find_entry.get() or None
        params = self._page_params()
        if params is None:
            return
        mod, residue = params
        self.filter_btn.config(state="disabled")
        self.replace_btn.config(state="disabled")
        exclude = self.mode_var.get() == "exclude"
        mode_label = (
            f"exclude {residue} mod {mod}" if exclude else f"keep only {residue} mod {mod}"
        )
        if find_text:
            mode_label += f", replacing {find_text!r} with {self.replace_entry.get()!r}"
        if not self.suffix_text_var.get():
            mode_label += "; no suffix"
        self._log(f"\nFiltering {len(self.files)} file(s) [{mode_label}]...")
        files = list(self.files)
        threading.Thread(
            target=self._worker,
            args=(files, exclude, find_text, self.replace_entry.get(),
                  self.ignore_case_var.get(), self.suffix_text_var.get(),
                  self.last_only_var.get(), mod, residue,
                  self.prefix_var.get(), self.folder_var.get()),
            daemon=True,
        ).start()

    def _worker(self, files: list[Path], exclude: bool = False,
                find_text: str | None = None, replacement: str = "",
                ignore_case: bool = False, suffix: str = RESULT_TRAILING_SUFFIX,
                last_only_per_page: bool = True, mod: int = DEFAULT_MOD,
                residue: int = DEFAULT_REMAINDER, prefix: str = DEFAULT_PREFIX,
                folder_name: str = DEFAULT_RESULT_FOLDER) -> None:
        def log(msg: str) -> None:
            self._queue.put(("log", msg))

        try:
            ok, total, replacements = process_files_sync(
                files, log, exclude=exclude, find_text=find_text,
                replacement=replacement, ignore_case=ignore_case,
                suffix=suffix, prefix=prefix, folder_name=folder_name,
                mod=mod, residue=residue, last_only_per_page=last_only_per_page,
            )
        except Exception as exc:  # e.g. pypdf missing
            self._queue.put(("done", f"Error: {exc}", 0, len(files), -1))
            return
        # replacements=-1 means "no text replacement was requested"
        self._queue.put(("done", None, ok, total, replacements if find_text else -1))

    def start_replace_only(self) -> None:
        if not self.files:
            messagebox.showwarning("No files", "Add at least one PDF first.")
            return
        find_text = self.find_entry.get()
        if not find_text:
            messagebox.showwarning(
                "No text to find",
                "Type the text you want to replace in the Find box first.",
            )
            return
        replacement = self.replace_entry.get()
        ignore_case = self.ignore_case_var.get()
        self.filter_btn.config(state="disabled")
        self.replace_btn.config(state="disabled")
        self._log(
            f"\nReplacing {find_text!r} with {replacement!r} in {len(self.files)} file(s)..."
        )
        files = list(self.files)
        threading.Thread(
            target=self._replace_worker,
            args=(files, find_text, replacement, ignore_case,
                  self.suffix_text_var.get(), self.last_only_var.get(),
                  self.folder_var.get(), self.replaced_label_var.get()),
            daemon=True,
        ).start()

    def _replace_worker(self, files: list[Path], find_text: str,
                        replacement: str, ignore_case: bool,
                        suffix: str = RESULT_TRAILING_SUFFIX,
                        last_only_per_page: bool = True,
                        folder_name: str = DEFAULT_RESULT_FOLDER,
                        replaced_label: str = DEFAULT_REPLACED_LABEL) -> None:
        def log(msg: str) -> None:
            self._queue.put(("log", msg))

        try:
            ok, total, replacements = process_replace_sync(
                files, log, find_text, replacement, ignore_case=ignore_case,
                suffix=suffix, folder_name=folder_name,
                replaced_label=replaced_label, last_only_per_page=last_only_per_page,
            )
        except Exception as exc:  # e.g. PyMuPDF missing
            self._queue.put(("done", f"Error: {exc}", 0, len(files), -1))
            return
        self._queue.put(("done", None, ok, total, replacements))

    def _poll_queue(self) -> None:
        try:
            while True:
                item = self._queue.get_nowait()
                if item[0] == "log":
                    self._log(item[1])
                elif item[0] == "done":
                    _, error, ok, total, replacements = item
                    self.filter_btn.config(state="normal")
                    self.replace_btn.config(state="normal")
                    if error:
                        self._log(error)
                        messagebox.showerror("Error", error)
                    elif ok == 0:
                        self._log("Failed: no files could be processed. See the errors above.")
                        messagebox.showerror(
                            "Failed",
                            f"No files could be processed (0/{total}).\n"
                            "See the error details in the log window above.",
                        )
                    elif replacements == 0:
                        self._log("No text was replaced: the Find text was not found in any file.")
                        messagebox.showwarning(
                            "No text replaced",
                            f"Processed {ok}/{total} file(s), but 0 replacements were made — "
                            f"the Find text {self.find_entry.get()!r} was not found.\n"
                            "Check the exact spelling/case, or the PDF may be "
                            "scanned images with no text layer.",
                        )
                    elif ok < total:
                        self._log(f"Partially done: {ok}/{total} file(s) processed. See errors above.")
                        messagebox.showwarning(
                            "Partially done",
                            f"Processed {ok}/{total} file(s).\n"
                            "The failed file(s) are listed in the log window above.",
                        )
                    else:
                        self._log(f"Done: {ok}/{total} file(s) processed. Results are in each file's 'result' folder.")
                        messagebox.showinfo(
                            "Done",
                            f"Processed {ok}/{total} file(s).\n"
                            "Results are in the 'result' folder next to each original file.",
                        )
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)


def main() -> None:
    # Use drag-and-drop capable root when available, plain Tk otherwise.
    try:
        from tkinterdnd2 import TkinterDnD

        root = TkinterDnD.Tk()
    except Exception:
        root = tk.Tk()
    FilterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
