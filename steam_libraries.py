"""Read and update Steam library lists."""

import os
import random
import sys
import tempfile
from pathlib import Path

import vdf


LIBRARY_LIST = "libraryfolders.vdf"
LIBRARY_DIRECTORIES = ("config", "steamapps")
_UNCHECKED = object()


def steam_roots():
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                for name in ("SteamPath", "SteamExe"):
                    try:
                        value, _ = winreg.QueryValueEx(key, name)
                    except OSError:
                        continue
                    if isinstance(value, str) and Path(value).is_absolute():
                        path = Path(value)
                        yield path if name == "SteamPath" else path.parent
        except OSError:
            pass

        for name in ("ProgramFiles(x86)", "ProgramFiles"):
            if directory := os.environ.get(name):
                yield Path(directory) / "Steam"
    elif sys.platform == "darwin":
        yield Path.home() / "Library" / "Application Support" / "Steam"
    elif sys.platform.startswith("linux"):
        home = Path.home()
        data_home = Path(os.environ.get("XDG_DATA_HOME", ""))
        if data_home.is_absolute():
            yield data_home / "Steam"
        yield home / ".local/share/Steam"
        yield home / ".steam/steam"
        yield home / ".steam/root"
        yield home / ".var/app/com.valvesoftware.Steam/.local/share/Steam"
        yield home / "snap/steam/common/.local/share/Steam"


def find_library_files():
    files = {}
    for root in steam_roots():
        identity = path_key(root)
        if identity in files:
            continue
        for directory in LIBRARY_DIRECTORIES:
            candidate = root / directory / LIBRARY_LIST
            if candidate.is_file():
                files[identity] = candidate
                break
    return list(files.values())


def path_key(path):
    try:
        stat = os.stat(path)
    except OSError:
        pass
    else:
        if stat.st_ino:
            return stat.st_dev, stat.st_ino
    # Preserve case for missing paths. Their parent may be case-sensitive.
    return os.path.realpath(path)


def _read_optional(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _parse_vdf(contents, path):
    try:
        return vdf.loads(contents.decode("utf-8-sig"))
    except SyntaxError as error:
        raise ValueError(f"Invalid VDF in {path} at line {error.lineno}: {error.msg}") from error
    except UnicodeDecodeError as error:
        raise ValueError(f"Invalid UTF-8 in {path}: {error}") from error


def _section(document, name, path):
    sections = [key for key in document if key.lower() == name]
    if len(sections) != 1 or not isinstance(document[sections[0]], dict):
        raise ValueError(f"Expected one {name} section in {path}.")
    return sections[0]


def _require_contents(path, expected):
    if _read_optional(path) != expected:
        raise OSError(f"{path} changed while the tool was open. Exit Steam and reopen the tool before saving.")


def _replace_file(path, contents, *, expected=_UNCHECKED):
    pending = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as destination:
            pending = Path(destination.name)
            destination.write(contents)
            destination.flush()
            os.fsync(destination.fileno())

        try:
            mode = path.stat().st_mode
        except FileNotFoundError:
            pass
        else:
            pending.chmod(mode)

        if expected is not _UNCHECKED:
            _require_contents(path, expected)
        pending.replace(path)
        pending = None
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def _next_index(used, start=1):
    while str(start) in used:
        start += 1
    return str(start)


def _load_libraries(folders):
    libraries = {}
    metadata = {}
    for key, value in folders.items():
        if not key.isascii() or not key.isdecimal():
            metadata[key] = value
            continue

        # Legacy lists store the path directly under the numeric key.
        library = {"path": value} if isinstance(value, str) else value.copy()
        path = library.get("path")
        if not isinstance(path, str) or not path or "\0" in path:
            raise ValueError(f"Invalid path for library {key}.")
        if not isinstance(library.get("apps", {}), dict):
            raise ValueError(f"Invalid app list for library {key}.")
        if not all(isinstance(library.get(field, ""), str) for field in ("contentid", "label")):
            raise ValueError(f"Invalid content ID or label for library {key}.")

        identity = path_key(path)
        if identity not in libraries:
            libraries[identity] = key, library
            continue

        _, first = libraries[identity]
        first["apps"] = library.get("apps", {}) | first.get("apps", {})
        for field, value in library.items():
            if field not in first or (field in ("contentid", "label") and not first[field]):
                first[field] = value

    return libraries, metadata


def _library_record(path):
    return {"path": path, "label": "", "contentid": "", "totalsize": "0", "mounted": "1", "apps": {}}


def _fill_content_ids(libraries, metadata):
    used = {library["contentid"] for library in libraries.values() if library["contentid"]}
    used.update(value for key, value in metadata.items()
                if key.lower() == "contentstatsid" and isinstance(value, str))

    for library in libraries.values():
        if library["contentid"]:
            continue
        path = Path(library["path"]) / "libraryfolder.vdf"
        contents = _read_optional(path)
        if contents is None:
            continue
        document = _parse_vdf(contents, path)
        info = document[_section(document, "libraryfolder", path)]
        content_id = info.get("contentid", "")
        label = info.get("label", library["label"])
        if not isinstance(content_id, str) or not isinstance(label, str):
            raise ValueError(f"Invalid content ID or label in {path}.")
        library["label"] = label
        if content_id and content_id not in used:
            library["contentid"] = content_id
            used.add(content_id)

    for library in libraries.values():
        while not library["contentid"]:
            candidate = str(random.randint(1, 10_000_000_000))
            if candidate not in used:
                library["contentid"] = candidate
                used.add(candidate)


class SteamLibraries:

    def __init__(self, library_file):
        source = Path(library_file).absolute()
        if source.name.lower() != LIBRARY_LIST or source.parent.name.lower() not in LIBRARY_DIRECTORIES:
            raise ValueError("Select libraryfolders.vdf inside Steam's config or steamapps folder.")

        root = source.parent.parent
        # Keep the selected spelling for the source directory and filename.
        sibling = "steamapps" if source.parent.name.lower() == "config" else "config"
        self._paths = (source, root / sibling / LIBRARY_LIST)
        self._targets = self._resolve_targets()
        self._originals = {path: _read_optional(path) for path in dict.fromkeys(self._targets)}
        contents = self._originals[self._targets[0]]
        if contents is None:
            raise FileNotFoundError(f"{source} no longer exists.")

        self._document = _parse_vdf(contents, source)
        self._section_key = _section(self._document, "libraryfolders", source)
        libraries, self._metadata = _load_libraries(self._document[self._section_key])
        self._primary = libraries.pop(path_key(root), None)
        if self._primary is None:
            index = _next_index({index for index, _ in libraries.values()}, start=0)
            self._primary = index, {"path": str(root)}
        self._libraries = [self._primary, *libraries.values()]

    @property
    def paths(self):
        return [library["path"] for _, library in self._libraries]

    def validate_paths(self, paths):
        primary_path = self._primary[1]["path"]
        rows = {}
        for row, path in enumerate((primary_path, *paths)):
            if not path:
                continue
            if "\0" in path or not Path(path).is_absolute():
                raise ValueError(f"Entry {row} needs an absolute library path.")
            identity = path_key(path)
            if identity in rows:
                first_row, _ = rows[identity]
                raise ValueError(f"Entries {first_row} and {row} point to the same library.")
            rows[identity] = row, path
        return {identity: path for identity, (_, path) in rows.items()}

    def _collect(self, paths):
        wanted = self.validate_paths(paths)
        libraries = {}
        for key, library in self._libraries:
            path = library["path"]
            if wanted.pop(path_key(path), None) is not None:
                libraries[key] = _library_record(path) | library | {"mounted": "1"}
        for path in wanted.values():
            libraries[_next_index(libraries)] = _library_record(path)
        return libraries

    def _resolve_targets(self):
        return tuple(path.resolve() for path in self._paths)

    def _require_same_targets(self):
        if self._resolve_targets() != self._targets:
            raise OSError("A Steam library file moved while the tool was open. Exit Steam and reopen the tool.")

    def _require_unchanged_files(self):
        self._require_same_targets()
        for path, original in self._originals.items():
            _require_contents(path, original)

    def save(self, paths, *, confirm_create_folder, confirm_without_backup):
        self._require_unchanged_files()
        libraries = self._collect(paths)
        _fill_content_ids(libraries, self._metadata)

        for library in libraries.values():
            folder = Path(library["path"]) / "steamapps"
            if not folder.is_dir() and confirm_create_folder(folder):
                folder.mkdir(parents=True, exist_ok=True)

        # Creating a directory can make two spellings resolve to the same path.
        if len({path_key(library["path"]) for library in libraries.values()}) != len(libraries):
            raise ValueError("Multiple entries now point to the same library. Remove the duplicate and try again.")
        document = self._document | {self._section_key: self._metadata | libraries}
        contents = vdf.dumps(document, pretty=True).encode("utf-8")

        self._require_unchanged_files()
        originals = {path: original for path, original in self._originals.items() if path.parent.is_dir()}
        try:
            for path, original in originals.items():
                if original is not None:
                    _replace_file(path.with_suffix(".vdf.bak"), original)
        except OSError as error:
            if not confirm_without_backup(error):
                return False

        self._require_unchanged_files()
        self._write_copies(originals, contents)
        return True

    def _write_copies(self, originals, contents):
        written = []
        try:
            for path, original in originals.items():
                self._require_same_targets()
                _replace_file(path, contents, expected=original)
                written.append(path)
        except OSError as error:
            failed = []
            for path in reversed(written):
                try:
                    original = originals[path]
                    if _read_optional(path) == original:
                        continue
                    if original is None:
                        _require_contents(path, contents)
                        path.unlink()
                    else:
                        _replace_file(path, original, expected=contents)
                except OSError:
                    failed.append(str(path))
            if failed:
                raise OSError(f"{error}\nCould not restore: {', '.join(failed)}") from error
            raise
