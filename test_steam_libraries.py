import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import vdf

import steam_libraries as backend
import steam_library_ui as ui


class SteamLibrariesTest(unittest.TestCase):

    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.root = Path(temp).resolve() / "Steam"
        self.config = self.root / "config" / "libraryfolders.vdf"
        self.mirror = self.root / "steamapps" / "libraryfolders.vdf"
        self.config.parent.mkdir(parents=True)
        self.mirror.parent.mkdir()
        self.original = self.library_data()
        self.config.write_bytes(self.original)
        self.mirror.write_bytes(self.original)

    def library_data(self, **fields):
        return self.encode({"libraryfolders": {"0": {"path": str(self.root), "contentid": "1"} | fields}})

    @staticmethod
    def encode(document):
        return vdf.dumps(document, pretty=True).encode("utf-8")

    def save(self, model, *paths, create=None, without_backup=None):
        return model.save(
            [str(path) for path in paths],
            confirm_create_folder=create or (lambda _: True),
            confirm_without_backup=without_backup or (lambda _: False),
        )

    def read_libraries(self):
        return vdf.loads(self.config.read_text(encoding="utf-8"))["libraryfolders"]

    def test_distinct_windows_directories_keep_separate_libraries(self):
        upper, lower = str(self.root / "Games"), str(self.root / "games")
        self.config.write_bytes(self.encode({"libraryfolders": {
            "0": str(self.root),
            "1": {"path": upper, "apps": {"100": "10"}},
            "2": {"path": lower, "apps": {"200": "20"}},
            "3": {"path": lower, "apps": {"300": "30"}, "totalsize": "42"},
        }}))
        inodes = {str(self.root): 1, upper: 2, lower: 3}
        stat = os.stat

        def distinguish_directories(path, *args, **kwargs):
            if (inode := inodes.get(os.fspath(path))) is not None:
                return SimpleNamespace(st_dev=1, st_ino=inode)
            return stat(path, *args, **kwargs)

        with patch.object(backend.os, "stat", side_effect=distinguish_directories):
            model = backend.SteamLibraries(self.config)
            self.assertTrue(self.save(model, upper, lower, create=lambda _: False))
        libraries = self.read_libraries()
        self.assertEqual(libraries["1"]["apps"], {"100": "10"})
        self.assertEqual(libraries["2"]["apps"], {"200": "20", "300": "30"})
        self.assertEqual(libraries["2"]["totalsize"], "42")
        self.assertEqual(set(libraries), {"0", "1", "2"})

    def test_legacy_list_keeps_metadata_and_adds_missing_primary_library(self):
        old_library = self.root.parent / "Existing Library"
        self.config.write_bytes(self.encode({
            "LibraryFolders": {"1": str(old_library), "ContentStatsID": "900"},
            "other": {"setting": "enabled"},
        }))
        model = backend.SteamLibraries(self.config)
        self.assertEqual(model.paths, [str(self.root), str(old_library)])
        self.assertTrue(self.save(model, old_library))
        document = vdf.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(document["LibraryFolders"]["0"]["path"], str(self.root))
        self.assertEqual(document["LibraryFolders"]["1"]["path"], str(old_library))
        self.assertEqual(document["LibraryFolders"]["ContentStatsID"], "900")
        self.assertEqual(document["other"], {"setting": "enabled"})

    def test_local_library_metadata_takes_priority_over_generated_ids(self):
        first = self.root / "First"
        second = self.root / "Second"
        second.mkdir()
        (second / "libraryfolder.vdf").write_bytes(
            self.encode({"libraryfolder": {"contentid": "2", "label": "Existing"}}),
        )
        model = backend.SteamLibraries(self.config)
        with patch.object(backend.random, "randint", side_effect=[2, 3]):
            self.assertTrue(self.save(model, first, second))
        libraries = self.read_libraries()
        self.assertEqual(libraries["1"]["contentid"], "3")
        self.assertEqual(libraries["2"]["contentid"], "2")
        self.assertEqual(libraries["2"]["label"], "Existing")
        self.assertTrue((first / "steamapps").is_dir())

    def test_duplicate_and_relative_paths_do_not_write(self):
        model = backend.SteamLibraries(self.config)
        with self.assertRaisesRegex(ValueError, "Entries 0 and 1"):
            self.save(model, self.root)
        with self.assertRaisesRegex(ValueError, "absolute library path"):
            self.save(model, "relative/library")
        self.assertEqual(self.config.read_bytes(), self.original)

    def test_external_edits_are_preserved_in_either_copy(self):
        updated = self.library_data(apps={"100": "10"})
        for changed in (self.config, self.mirror):
            with self.subTest(copy=changed.parent.name):
                model = backend.SteamLibraries(self.config)
                changed.write_bytes(updated)
                with self.assertRaisesRegex(OSError, "changed while the tool was open"):
                    self.save(model)
                self.assertEqual(changed.read_bytes(), updated)
                other = self.mirror if changed == self.config else self.config
                self.assertEqual(other.read_bytes(), self.original)
                self.assertFalse(self.config.with_suffix(".vdf.bak").exists())
                self.assertFalse(self.mirror.with_suffix(".vdf.bak").exists())
                changed.write_bytes(self.original)

    def test_a_mirror_created_after_opening_is_preserved(self):
        self.mirror.unlink()
        model = backend.SteamLibraries(self.config)
        updated = self.library_data(apps={"100": "10"})
        self.mirror.write_bytes(updated)
        with self.assertRaisesRegex(OSError, "changed while the tool was open"):
            self.save(model)
        self.assertEqual(self.mirror.read_bytes(), updated)
        self.assertEqual(self.config.read_bytes(), self.original)

    def test_edit_during_backup_confirmation_is_preserved(self):
        model = backend.SteamLibraries(self.config)
        updated = self.library_data(apps={"100": "10"})

        def confirm(_):
            self.mirror.write_bytes(updated)
            return True

        with patch.object(backend, "_replace_file", side_effect=PermissionError("backup failed")):
            with self.assertRaisesRegex(OSError, "changed while the tool was open"):
                self.save(model, without_backup=confirm)
        self.assertEqual(self.mirror.read_bytes(), updated)
        self.assertEqual(self.config.read_bytes(), self.original)

    def test_normal_save_updates_both_copies_and_backs_up_each_original(self):
        older = self.library_data(label="Old mirror")
        self.mirror.write_bytes(older)
        new_library = self.root.parent / "Games"
        model = backend.SteamLibraries(self.config)
        self.assertTrue(self.save(model, new_library))
        self.assertEqual(self.read_libraries()["1"]["path"], str(new_library))
        self.assertEqual(self.config.read_bytes(), self.mirror.read_bytes())
        self.assertEqual(self.config.with_suffix(".vdf.bak").read_bytes(), self.original)
        self.assertEqual(self.mirror.with_suffix(".vdf.bak").read_bytes(), older)

    def test_save_creates_missing_mirror_when_its_directory_exists(self):
        self.mirror.unlink()
        model = backend.SteamLibraries(self.config)
        self.assertTrue(self.save(model))
        self.assertEqual(self.mirror.read_bytes(), self.config.read_bytes())
        self.assertFalse(self.mirror.with_suffix(".vdf.bak").exists())

    def test_declining_to_save_without_backup_leaves_both_copies_untouched(self):
        model = backend.SteamLibraries(self.config)
        with patch.object(backend, "_replace_file", side_effect=PermissionError("backup locked")) as replace:
            self.assertFalse(self.save(model))
        self.assertEqual(replace.call_args.args[0], self.config.with_suffix(".vdf.bak"))
        self.assertEqual(self.config.read_bytes(), self.original)
        self.assertEqual(self.mirror.read_bytes(), self.original)

    def test_failure_on_second_write_restores_first_copy(self):
        model = backend.SteamLibraries(self.config)
        replace = backend._replace_file

        def fail_on_mirror(file, contents, **kwargs):
            if file == self.mirror:
                raise PermissionError("mirror locked")
            replace(file, contents, **kwargs)

        with patch.object(backend, "_replace_file", side_effect=fail_on_mirror):
            with self.assertRaisesRegex(PermissionError, "mirror locked"):
                self.save(model, self.root / "Games")
        self.assertEqual(self.config.read_bytes(), self.original)
        self.assertEqual(self.mirror.read_bytes(), self.original)

    def test_edit_while_staging_mirror_is_preserved_and_first_copy_is_restored(self):
        model = backend.SteamLibraries(self.config)
        updated = self.library_data(apps={"100": "10"})
        replace = backend._replace_file
        fsync = os.fsync

        def change_mirror_after_staging(file, contents, **kwargs):
            if file != self.mirror:
                return replace(file, contents, **kwargs)

            def update(fd):
                fsync(fd)
                self.mirror.write_bytes(updated)

            with patch.object(backend.os, "fsync", side_effect=update):
                return replace(file, contents, **kwargs)

        with patch.object(backend, "_replace_file", side_effect=change_mirror_after_staging):
            with self.assertRaisesRegex(OSError, "changed while the tool was open"):
                self.save(model, self.root / "Games")
        self.assertEqual(self.config.read_bytes(), self.original)
        self.assertEqual(self.mirror.read_bytes(), updated)

    def test_malformed_main_vdf_is_reported_at_startup(self):
        self.config.write_text('"libraryfolders"\n{\n', encoding="utf-8")
        with (patch.object(ui.tk, "Tk") as root,
              patch.object(ui, "choose_library_file", return_value=self.config),
              patch.object(ui.messagebox, "showerror") as dialog):
            self.assertEqual(ui.main(), 1)
        self.assertIn(f"Invalid VDF in {self.config}", dialog.call_args.args[1])
        root.return_value.destroy.assert_called_once()

    def test_malformed_library_metadata_is_reported_on_save(self):
        library = self.root / "Games"
        library.mkdir()
        metadata = library / "libraryfolder.vdf"
        metadata.write_text('"libraryfolder"\n{\n', encoding="utf-8")
        app = SimpleNamespace(
            library_config=backend.SteamLibraries(self.config),
            entered_paths=lambda: [str(library)],
            confirm_create_folder=Mock(),
            confirm_without_backup=Mock(),
        )
        with patch.object(ui.messagebox, "showerror") as dialog:
            ui.SteamLibrarySetupTool.accept(app)
        self.assertIn(f"Invalid VDF in {metadata}", dialog.call_args.args[1])
        self.assertEqual(self.config.read_bytes(), self.original)
        app.confirm_create_folder.assert_not_called()

    def test_discovery_offers_each_installation_once(self):
        flatpak_root = self.root.parent / "Flatpak"
        flatpak_file = flatpak_root / "steamapps" / "libraryfolders.vdf"
        flatpak_file.parent.mkdir(parents=True)
        flatpak_file.write_bytes(self.original)
        alias = self.config.parent / ".."
        with patch.object(backend, "steam_roots", return_value=[self.root, alias, flatpak_root]):
            self.assertEqual(backend.find_library_files(), [self.config, flatpak_file])
            with patch.object(ui, "LibraryFileDialog", return_value=SimpleNamespace(result=1)) as chooser:
                self.assertEqual(ui.choose_library_file(None), flatpak_file)
                chooser.assert_called_once_with(None, [self.config, flatpak_file])
            with (patch.object(ui, "LibraryFileDialog", return_value=SimpleNamespace(result=2)),
                  patch.object(ui.filedialog, "askopenfilename", return_value="manual/libraryfolders.vdf")):
                self.assertEqual(ui.choose_library_file(None), Path("manual/libraryfolders.vdf"))


if __name__ == "__main__":
    unittest.main()
