"""Turns the server into a program that needs no Python, in desktop/server/, for the app to carry.

    python -m pip install -r server/requirements.txt pyinstaller==6.22.3
    python desktop/freeze.py
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "server"

with tempfile.TemporaryDirectory() as work:
    work = Path(work)
    (work / "start.py").write_text("from quickreply.__main__ import main\n\nmain()\n")
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", "--name", "quick-reply-server", "--console",
        "--paths", str(SOURCE), "--specpath", str(work), "--workpath", str(work / "work"), "--distpath", str(work / "dist"),
        "--collect-submodules", "quickreply", "--hidden-import", "_cffi_backend", "--add-data", "%s:quickreply/static" % (SOURCE / "quickreply" / "static"),
        "--collect-data", "certifi", "--collect-data", "tzdata", "--collect-data", "icalendar",
        "--exclude-module", "tkinter", "--exclude-module", "PIL", str(work / "start.py")], check=True)
    out = HERE / "server"
    shutil.rmtree(out, ignore_errors=True)
    # Links would be copied into the app as whole files, so only what they point at goes.
    shutil.copytree(work / "dist" / "quick-reply-server", out, symlinks=True)
print("Made", out)
