#!/usr/bin/env python3
"""
Baten Kaitos I & II HD Remaster - Magnus evolution save editor (GUI).

Point-and-click version of evolve_save.py. Auto-detects the active save
file relative to wherever this program is placed - it's meant to be
extracted into the game's install root (the same folder as Batenkaitos.exe),
so it can find Batenkaitos_Data/sd/py/ next to itself.

See evolve_save.py's module docstring, or magnus_core.py, for the technical
background (big-endian save format, record layout, why quest-Magnus wait
times aren't shown, etc.).
"""

from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from magnus_core import FoundRecord, find_active_save, find_evolvable_records, find_recipes_path, load_recipes, make_backup, patch_offset

APP_TITLE = "Baten Kaitos Magnus Evolver"


def app_root_dir() -> Path:
    """Directory this program lives in - the exe's folder when frozen by
    PyInstaller, this script's folder otherwise."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent


def bundled_data_dir() -> Path:
    """Where bundled data files (evolution_recipes.json) live - PyInstaller
    unpacks --add-data files into a temp dir exposed as sys._MEIPASS."""
    meipass = getattr(sys, "_MEIPASS", None)
    return Path(meipass) if meipass else Path(__file__).parent


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("640x600")
        self.minsize(480, 400)
        self._set_icon()

        self.save_path: Path | None = None
        self.recipes = {}
        self.records: list[FoundRecord] = []
        self.check_vars: dict[int, tk.BooleanVar] = {}
        self.show_unconfirmed = tk.BooleanVar(value=False)

        self._build_ui()
        self._load_recipes()
        self._auto_detect_save()

    def _set_icon(self) -> None:
        icon_path = bundled_data_dir() / "icon.ico"
        if icon_path.exists():
            try:
                self.iconbitmap(str(icon_path))
            except tk.TclError:
                pass

    # ---- UI construction -------------------------------------------------

    def _build_ui(self) -> None:
        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")

        ttk.Label(top, text="Save file:").pack(side="left")
        self.save_label = ttk.Label(top, text="(none)", foreground="#555")
        self.save_label.pack(side="left", padx=(4, 10), fill="x", expand=True)
        ttk.Button(top, text="Change...", command=self._browse_save).pack(side="right")

        options = ttk.Frame(self, padding=(10, 0))
        options.pack(fill="x")
        ttk.Checkbutton(
            options, text="Show unconfirmed matches too (noisier)",
            variable=self.show_unconfirmed, command=self._rescan,
        ).pack(side="left")

        # Scrollable checklist area
        list_frame = ttk.Frame(self, padding=10)
        list_frame.pack(fill="both", expand=True)

        canvas = tk.Canvas(list_frame, borderwidth=0, highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=canvas.yview)
        self.checklist_frame = ttk.Frame(canvas)
        self.checklist_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.checklist_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self._bind_mousewheel(canvas)

        # Action buttons
        actions = ttk.Frame(self, padding=10)
        actions.pack(fill="x")
        ttk.Button(actions, text="Select All", command=lambda: self._set_all(True)).pack(side="left")
        ttk.Button(actions, text="Select None", command=lambda: self._set_all(False)).pack(side="left", padx=(6, 0))
        ttk.Button(actions, text="Evolve Selected", command=self._evolve_selected).pack(side="right")

        # Status/log area
        status_frame = ttk.Frame(self, padding=(10, 0, 10, 10))
        status_frame.pack(fill="both")
        self.status_text = tk.Text(status_frame, height=6, state="disabled", wrap="word")
        self.status_text.pack(fill="both", expand=True)

    def _bind_mousewheel(self, canvas: tk.Canvas) -> None:
        canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-e.delta / 120), "units"))

    # ---- Data loading ------------------------------------------------------

    def _load_recipes(self) -> None:
        recipes_path = find_recipes_path(bundled_data_dir())
        if recipes_path is None:
            messagebox.showerror(APP_TITLE, "Could not find evolution_recipes.json next to this program.")
            self.recipes = {}
            return
        self.recipes = load_recipes(recipes_path)

    def _auto_detect_save(self) -> None:
        save = find_active_save(app_root_dir())
        if save is None:
            self._log("Could not auto-detect a save file. Click 'Change...' to pick one manually.")
            return
        self._set_save_file(save)

    def _browse_save(self) -> None:
        start_dir = app_root_dir()
        chosen = filedialog.askopenfilename(
            title="Select save data file",
            initialdir=str(start_dir),
            filetypes=[("Save data files", "data*"), ("All files", "*.*")],
        )
        if chosen:
            self._set_save_file(Path(chosen))

    def _set_save_file(self, path: Path) -> None:
        self.save_path = path
        self.save_label.config(text=str(path))
        self._rescan()

    # ---- Scanning and display ----------------------------------------------

    def _rescan(self) -> None:
        for child in self.checklist_frame.winfo_children():
            child.destroy()
        self.check_vars.clear()

        if self.save_path is None or not self.save_path.exists() or not self.recipes:
            return

        data = self.save_path.read_bytes()
        all_found = find_evolvable_records(data, self.recipes)

        # Quest Magnus with no known evolution (e.g. permanent keepsakes like
        # "Family Tree") are shown for visibility only - we have no
        # game-verified target id to patch them to, so they're never
        # selectable.
        info_only = [r for r in all_found if r.recipe.is_quest and not r.recipe.has_known_evolution]
        all_records = [r for r in all_found if r.recipe.has_known_evolution]

        hidden_count = sum(1 for r in all_records if not r.high_confidence)
        self.records = all_records if self.show_unconfirmed.get() else [r for r in all_records if r.high_confidence]

        if not self.records and not info_only:
            ttk.Label(self.checklist_frame, text="No evolvable Magnus found.").pack(anchor="w")
            if hidden_count:
                ttk.Label(
                    self.checklist_frame,
                    text=f"({hidden_count} unconfirmed match(es) hidden - check the box above to see them)",
                    foreground="#888",
                ).pack(anchor="w")
            return

        quest_records = [r for r in self.records if r.recipe.is_quest]
        combat_records = [r for r in self.records if not r.recipe.is_quest]

        if quest_records:
            self._add_section_header("Quest Magnus (world map items - real wait time unknown)")
            for rec in quest_records:
                self._add_checkrow(rec, show_hours=False)

        if combat_records:
            self._add_section_header("Combat Magnus (battle deck)")
            for rec in combat_records:
                self._add_checkrow(rec, show_hours=True)

        if info_only:
            self._add_section_header("Detected, but not evolvable (no known evolution)")
            for rec in info_only:
                ttk.Label(self.checklist_frame, text=rec.recipe.name, foreground="#888").pack(anchor="w")

        if hidden_count and not self.show_unconfirmed.get():
            ttk.Label(
                self.checklist_frame,
                text=f"({hidden_count} additional unconfirmed match(es) hidden)",
                foreground="#888",
            ).pack(anchor="w", pady=(8, 0))

    def _add_section_header(self, text: str) -> None:
        ttk.Label(self.checklist_frame, text=text, font=("", 10, "bold")).pack(anchor="w", pady=(8, 2))

    def _add_checkrow(self, rec: FoundRecord, show_hours: bool) -> None:
        var = tk.BooleanVar(value=False)
        self.check_vars[rec.offset] = var

        label = f"{rec.recipe.name}  ->  {rec.recipe.target_name}"
        if show_hours:
            hours = rec.recipe.threshold_seconds / 3600
            label += f"   ({hours:.1f}h threshold)"
        if not rec.high_confidence:
            label += "   [unconfirmed]"

        ttk.Checkbutton(self.checklist_frame, text=label, variable=var).pack(anchor="w")

    def _set_all(self, value: bool) -> None:
        for var in self.check_vars.values():
            var.set(value)

    # ---- Evolving -----------------------------------------------------------

    def _evolve_selected(self) -> None:
        if self.save_path is None:
            messagebox.showwarning(APP_TITLE, "No save file selected.")
            return

        selected = [r for r in self.records if self.check_vars.get(r.offset, tk.BooleanVar()).get()]
        if not selected:
            messagebox.showinfo(APP_TITLE, "Nothing selected.")
            return

        if not messagebox.askyesno(
            APP_TITLE,
            f"Evolve {len(selected)} Magnus now? A backup of your save will be made first.",
        ):
            return

        try:
            backup_path = make_backup(self.save_path)
            self._log(f"Backed up to {backup_path}")
            for rec in selected:
                patch_offset(self.save_path, rec.offset, rec.id, rec.recipe.target_id, id_width=rec.id_width)
                self._log(f"Evolved {rec.recipe.name} -> {rec.recipe.target_name}")
            self._log("Done. Load this save in-game to see the change.")
        except Exception as ex:
            self._log(f"Error: {ex}")
            messagebox.showerror(APP_TITLE, f"Something went wrong:\n{ex}")
            return

        self._rescan()

    def _log(self, message: str) -> None:
        self.status_text.config(state="normal")
        self.status_text.insert("end", message + "\n")
        self.status_text.see("end")
        self.status_text.config(state="disabled")


if __name__ == "__main__":
    App().mainloop()
