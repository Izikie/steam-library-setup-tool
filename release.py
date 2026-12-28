import shutil
import subprocess
import os
import sys

SCRIPT_NAME = "steam_library_setup_tool"

if sys.version_info < (3, 15):
    raise SystemExit("Python 3.15 or newer is required. Python 3.15.3 is recommended.")

subprocess.run(
    [sys.executable, "-m", "PyInstaller", "--noconsole", "--onefile", SCRIPT_NAME + ".py"],
    check=True,
)

# Add the version to the file
version = input( "Enter the release version: " )
shutil.move(
        os.path.join( "dist", SCRIPT_NAME + ".exe" ),
        os.path.join( "dist", SCRIPT_NAME + "-{}".format( version ) + ".exe" )
        )
