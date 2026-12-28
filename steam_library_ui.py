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

    def __init__(self, parent, editor, path, *, primary=False):
        super().__init__(parent)
        self.number = ttk.Label(self, width=6)
        self.number.pack(side="left")
        self.path = tk.StringVar(self, value=path)
        entry = ttk.Entry(self, textvariable=self.path, width=75)
        entry.pack(side="left", fill="x", expand=True)

        if primary:
            entry.state(["readonly"])
        else:
            self.path.trace_add("write", editor.validate_rows)
            ttk.Button(self, text="Browse…", command=lambda: editor.browse(self)).pack(side="left")
            ttk.Button(self, text="Delete Row", command=lambda: editor.delete_row(self)).pack(side="left")


class SteamLibrarySetupTool(ttk.Frame):

    def __init__(self, master, library_config):
        super().__init__(master, padding=8)
        self.library_config = library_config
        self.rows = []

        header = ttk.Frame(self)
        header.pack(fill="x")
        ttk.Label(header, text="Entry", width=6).pack(side="left")
        ttk.Label(header, text="Path").pack(side="left")
        self.row_list = ttk.Frame(self)
        self.row_list.pack(fill="x")

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", pady=(8, 0))
        self.accept_button = ttk.Button(buttons, text="Accept", command=self.accept)
        self.accept_button.pack(side="left")
        ttk.Button(buttons, text="Cancel", command=self.cancel).pack(side="left")
        ttk.Button(buttons, text="Add Row", command=self.add_row).pack(side="right")
        self.validation = ttk.Label(self)
        self.validation.pack(fill="x")
        for index, path in enumerate(library_config.paths):
            self.add_row(path, primary=index == 0)
        self.validate_rows()

    def add_row(self, path="", *, primary=False):
        row = LibraryRow(self.row_list, self, path, primary=primary)
        row.number.configure(text=str(len(self.rows)))
        row.pack(fill="x")
        self.rows.append(row)

    def delete_row(self, row):
        index = self.rows.index(row)
        self.rows.pop(index)
        row.destroy()
        for number, remaining in enumerate(self.rows[index:], start=index):
            remaining.number.configure(text=str(number))
        self.validate_rows()

    def browse(self, row):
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
            self.accept_button.state(["disabled"])
        else:
            self.validation.configure(text="")
            self.accept_button.state(["!disabled"])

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
