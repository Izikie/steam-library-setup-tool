import os
import subprocess
import sys
from pathlib import Path


SCRIPT_NAME = "steam_library_setup_tool"
PROJECT_DIR = Path(__file__).resolve().parent


def main():
    if sys.version_info < (3, 15):
        raise SystemExit("Python 3.15 or newer is required. Python 3.15.3 is recommended.")

    subprocess.run(
        [
            sys.executable, "-m", "PyInstaller", "--noconsole", "--onefile",
            "--add-data", "logo.png:.", f"{SCRIPT_NAME}.py",
        ],
        cwd=PROJECT_DIR,
        check=True,
    )

    version = input("Enter the release version: ")
    extension = ".exe" if os.name == "nt" else ""
    dist = PROJECT_DIR / "dist"
    (dist / f"{SCRIPT_NAME}{extension}").replace(dist / f"{SCRIPT_NAME}-{version}{extension}")


if __name__ == "__main__":
    main()
