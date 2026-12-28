"""Tkinter interface for the Steam Library Setup Tool."""

import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from steam_libraries import LIBRARY_LIST, SteamLibraries, find_library_files


class LibraryFileDialog(simpledialog.Dialog):

    def __init__(self, parent, files):
        self.files = files
        super().__init__(parent, title="Select a Steam installation")

    def body(self, master):
        self.selection = tk.IntVar(master, value=0)
        choices = [str(file) for file in self.files] + [f"Browse for another {LIBRARY_LIST}…"]
        for index, label in enumerate(choices):
            tk.Radiobutton(
                master, text=label, variable=self.selection, value=index,
                anchor="w", justify="left", wraplength=650,
            ).pack(fill="x")

    def apply(self):
        self.result = self.selection.get()


def choose_library_file(parent):
    files = find_library_files()
    if len(files) == 1:
        return files[0]
    if files:
        choice = LibraryFileDialog(parent, files).result
        if choice is None:
            return None
        if choice < len(files):
            return files[choice]
    path = filedialog.askopenfilename(
        parent=parent, title=f"Select Steam's {LIBRARY_LIST}",
        filetypes=(("Steam library list", LIBRARY_LIST),),
    )
    return Path(path) if path else None


class LibraryRow(ttk.Frame):
    def __init__(self, parent, path, selection, index, *, primary=False):
        super().__init__(parent)
        self.number = ttk.Radiobutton(self, variable=selection, width=4)
        self.set_index(index)
        self.number.pack(side="left")
        self.path = tk.StringVar(self, value=path)
        self.entry = ttk.Entry(self, textvariable=self.path, width=75)
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<FocusIn>", lambda event: selection.set(self.number.cget("value")))

        if primary:
            self.entry.state(["readonly"])

    def set_index(self, index):
        self.number.configure(text=str(index), value=index)


class SteamLibrarySetupTool(ttk.Frame):
    def __init__(self, master, library_config):
        super().__init__(master, padding=12)
        self.library_config = library_config
        self.rows = []
        self.selection = tk.IntVar(self, value=0)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        header = ttk.Frame(self)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        ttk.Label(header, text="Entry", width=6).pack(side="left")
        ttk.Label(header, text="Library path").pack(side="left")
        self.row_list = ttk.Frame(self)
        self.row_list.grid(row=1, column=0, sticky="new")

        library_actions = ttk.Frame(self)
        library_actions.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        ttk.Button(library_actions, text="Add Library", command=self.add_library).pack(side="left")
        self.remove_button = ttk.Button(library_actions, text="Remove Library", command=self.delete_row)
        self.remove_button.pack(side="left", padx=(6, 0))
        self.browse_button = ttk.Button(library_actions, text="Browse…", command=self.browse)
        self.browse_button.pack(side="right")

        self.validation = ttk.Label(self)
        self.validation.grid(row=3, column=0, sticky="ew", pady=(4, 0))
        ttk.Separator(self).grid(row=4, column=0, sticky="ew", pady=(4, 8))

        buttons = ttk.Frame(self)
        buttons.grid(row=5, column=0, sticky="ew")
        self.apply_button = ttk.Button(buttons, text="Apply", command=self.accept)
        self.apply_button.pack(side="right")
        ttk.Button(buttons, text="Cancel", command=self.cancel).pack(side="right", padx=(0, 6))
        for index, path in enumerate(library_config.paths):
            self.add_row(path, primary=index == 0)
        self.selection.trace_add("write", self.update_library_actions)
        self.selection.set(1 if len(self.rows) > 1 else 0)
        self.validate_rows()

    def add_row(self, path="", *, primary=False):
        row = LibraryRow(self.row_list, path, self.selection, len(self.rows), primary=primary)
        if not primary:
            row.path.trace_add("write", self.validate_rows)
        row.pack(fill="x", pady=(0, 3))
        self.rows.append(row)
        return row

    def add_library(self):
        row = self.add_row()
        self.selection.set(len(self.rows) - 1)
        row.entry.focus_set()
        self.validate_rows()

    def update_library_actions(self, *_):
        state = "!disabled" if self.selection.get() > 0 else "disabled"
        self.remove_button.state([state])
        self.browse_button.state([state])

    def delete_row(self):
        index = self.selection.get()
        if index == 0:
            return
        self.rows.pop(index).destroy()
        for number, remaining in enumerate(self.rows[index:], start=index):
            remaining.set_index(number)
        index = min(index, len(self.rows) - 1)
        self.selection.set(index)
        self.rows[index].entry.focus_set()
        self.validate_rows()

    def browse(self):
        index = self.selection.get()
        if index == 0:
            return
        row = self.rows[index]
        selection = filedialog.askdirectory(parent=self)
        if selection:
            path = Path(selection)
            if os.path.normcase(path.name) == "steamapps":
                path = path.parent
            row.path.set(str(path))

    def entered_paths(self):
        return [row.path.get() for row in self.rows[1:]]

    def validate_rows(self, *_):
        try:
            self.library_config.validate_paths(self.entered_paths())
        except (OSError, ValueError) as error:
            self.validation.configure(text=str(error))
            self.apply_button.state(["disabled"])
        else:
            self.validation.configure(text="")
            self.apply_button.state(["!disabled"])

    def accept(self):
        try:
            saved = self.library_config.save(
                self.entered_paths(),
                confirm_create_folder=self.confirm_create_folder,
                confirm_without_backup=self.confirm_without_backup,
            )
        except (OSError, ValueError) as error:
            messagebox.showerror("Save failed", f"Could not save {LIBRARY_LIST}.\n\n{error}", parent=self)
            return
        if saved:
            messagebox.showinfo("Complete", "Steam libraries saved. Restart Steam to apply the changes.", parent=self)
            self.master.destroy()

    def confirm_create_folder(self, folder):
        return messagebox.askyesno("Create folder?", f'Create the directory "{folder}"?', parent=self)

    def confirm_without_backup(self, error):
        return messagebox.askyesno(
            "Backup failed", f"{error}\n\nSave without a complete backup?", parent=self,
        )

    def cancel(self):
        if messagebox.askyesno("Cancel", "Discard changes and quit?", parent=self):
            self.master.destroy()


def main():
    root = tk.Tk()
    root.withdraw()
    root.title("Steam Library Setup Tool")
    root.resizable(False, False)
    icon = tk.PhotoImage(master=root, file=Path(__file__).with_name("logo.png"))
    root.iconphoto(True, icon)
    try:
        library_file = choose_library_file(root)
        if library_file is None:
            root.destroy()
            return 0
        library_config = SteamLibraries(library_file)
    except (OSError, ValueError) as error:
        messagebox.showerror("Could not open Steam libraries", str(error), parent=root)
        root.destroy()
        return 1

    editor = SteamLibrarySetupTool(root, library_config)
    editor.pack(fill="both", expand=True)
    root.protocol("WM_DELETE_WINDOW", editor.cancel)
    root.deiconify()
    root.mainloop()
    return 0
