# steam-library-setup-tool
Small tool to add additional library folders to Steam

The primary use of this tool is to easily add library folders on drives that already have library folders on them.  Steam restricts this for some reason.

Exit Steam before opening the tool. It looks for `libraryfolders.vdf` on Windows, macOS, and Linux, including Flatpak and Snap installations. If it finds multiple installations, select one or browse for another file. If it finds none, open `libraryfolders.vdf` from your Steam installation's `config` or `steamapps` directory.

Enter the library folder that contains `steamapps`. You can also select `steamapps` in the folder picker. Saving backs up the existing Steam library lists alongside the originals as `libraryfolders.vdf.bak`. Restart Steam after saving.

### Default install library

Steam's `libraryfolders.vdf` lists registered libraries. Steam stores the default install choice separately. To change it, open **Steam → Settings → Storage**, select a library, and choose **Make Default** from its menu.

Dependencies:

* Python 3.15 or newer ([Python 3.15.3](https://www.python.org/downloads/release/python-3153/) recommended)
* [vdf 3.4](https://pypi.org/project/vdf/3.4/) by Rossen Georgiev
* Tkinter (your Linux distribution may package it separately from Python)

The `.python-version` file sets the recommended Python version for tools that support automatic interpreter selection.

Install the runtime dependency:

```powershell
py -3.15 -m pip install -r requirements.txt
py -3.15 steam_library_setup_tool.py
```

On Linux and macOS, use the command for your Python 3.15 interpreter.

```sh
python3.15 -m pip install -r requirements.txt
python3.15 steam_library_setup_tool.py
```

To build a release with Python 3.15, install PyInstaller into the same Python environment and run the release script.

```powershell
py -3.15 -m pip install pyinstaller==6.22.3
py -3.15 release.py
```

On Linux and macOS, use `python3.15` in place of `py -3.15`. Build on the operating system you want to distribute to.
