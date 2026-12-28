# steam-library-setup-tool
Small tool to add additional library folders to Steam

The primary use of this tool is to easily add library folders on drives that already have library folders on them.  Steam restricts this for some reason.

Dependencies:

* Python 3.15 or newer ([Python 3.15.3](https://www.python.org/downloads/release/python-3153/) recommended)
* [vdf 3.4](https://pypi.org/project/vdf/3.4/) by Rossen Georgiev

The `.python-version` file sets the recommended Python version for tools that support automatic interpreter selection.

Install the runtime dependency:

```powershell
py -3.15 -m pip install -r requirements.txt
```

To build a release with Python 3.15, install PyInstaller into the same Python environment and run the release script.

```powershell
py -3.15 -m pip install pyinstaller==6.22.3
py -3.15 release.py
```
