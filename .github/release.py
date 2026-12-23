"""Gets a folder of built files ready to be released: makes the server's update, signs what updates itself, and
lists it all in latest.json, which every copy of Quick Reply looks at.

    python .github/release.py FOLDER [ADDRESS]

The key is in TAURI_SIGNING_PRIVATE_KEY, and its password in TAURI_SIGNING_PRIVATE_KEY_PASSWORD. ADDRESS is where the
files will be, if that isn't GitHub.
"""

import json
import os
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
from quickreply import __version__, updates  # noqa: E402

PLATFORMS = {
    "darwin-aarch64": "Quick-Reply-Mac-Apple-Silicon.app.tar.gz", "darwin-x86_64": "Quick-Reply-Mac-Intel.app.tar.gz",
    "windows-x86_64": "Quick-Reply-Windows.exe", "linux-x86_64-appimage": "Quick-Reply-Linux.AppImage",
    "linux-x86_64-deb": "Quick-Reply-Linux.deb", "linux-x86_64-rpm": "Quick-Reply-Linux.rpm"}


def package(path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for file in [ROOT / "server" / "requirements.txt", *sorted((ROOT / "server" / "quickreply").rglob("*"))]:
            if file.is_file() and "__pycache__" not in file.parts:
                z.write(file, file.relative_to(ROOT / "server").as_posix())


def sign(path):
    npx = "npx.cmd" if os.name == "nt" else "npx"
    subprocess.run([npx, "-y", "@tauri-apps/cli@2.11.5", "signer", "sign", str(path)], check=True, stdout=subprocess.DEVNULL)
    signature = Path(str(path) + ".sig")
    # Everyone's copy checks against this key, so a release signed with another would never be installed.
    updates.verify(path.read_bytes(), signature.read_bytes(), os.environ.get("QR_TEST_PUBLIC_KEY"))
    return signature


def main(folder, address=None):
    folder = Path(folder)
    address = address or "%s/releases/download/v%s/" % (updates.REPO, __version__)
    package(folder / updates.PACKAGE)
    sign(folder / updates.PACKAGE)
    platforms = {}
    for platform, name in PLATFORMS.items():
        if (folder / name).exists():
            signature = sign(folder / name)
            platforms[platform] = {"url": address + name, "signature": signature.read_text()}
            signature.unlink()  # It's in the list.
    if len(platforms) < len(PLATFORMS) and "QR_TEST_PUBLIC_KEY" not in os.environ:
        sys.exit("Missing: %s" % ", ".join(set(PLATFORMS) - set(platforms)))
    (folder / "latest.json").write_text(json.dumps({
        "version": __version__, "notes": "%s/releases/tag/v%s" % (updates.REPO, __version__),
        "pub_date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "platforms": platforms}, indent=1))
    print("Signed", ", ".join(platforms), "and the server's")


main(*sys.argv[1:])
