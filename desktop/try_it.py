"""Starts the built app, or only its server, and checks that a phone could reach it and that it cleans up.

    python desktop/try_it.py server desktop/server/quick-reply-server
    python desktop/try_it.py app "/Applications/Quick Reply.app/Contents/MacOS/quick-reply" PICTURES

    python desktop/try_it.py update PROGRAM KIND SITE

With a folder for PICTURES it also saves what's on the screen. The last one serves the folder SITE, starts an older
copy that installs updates by itself, and waits for it to become the version there.
"""

import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def get(url, data=None, **headers):
    with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=5) as r:
        return r.read().decode()


def reachable(port=8787):
    try:
        return "pairing code" in get("http://127.0.0.1:%d/pair" % port)
    except OSError:
        return False


def until(what, true, seconds=60):
    end = time.time() + seconds
    while not true():
        if time.time() > end:
            sys.exit("Gave up waiting: " + what)
        time.sleep(0.5)
    print("OK:", what)


def server(program):
    token = secrets.token_hex(32)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        child = subprocess.Popen([program, "--desktop", folder], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        child.stdin.write(token + "\n")
        child.stdin.flush()
        where = json.loads(child.stdout.readline())
        page = "http://127.0.0.1:%d/" % where["page"]
        state = json.loads(get(page + "api/state", b"{}", **{"X-Quick-Reply": "1", "X-Quick-Reply-App": token}))
        assert state["desktop"], state
        assert "app.js" in get(page)
        until("the phone's port answers", lambda: reachable(where["phone"]), 10)
        # Encryption, time zones and certificates come from files that are easy to leave out.
        r = json.loads(get(page + "api/pairing_code", b'{"by": "home"}', **{"X-Quick-Reply": "1", "X-Quick-Reply-App": token}))
        assert "#" in r["code"]
        child.stdin.close()
        assert child.wait(10) == 0
    print("OK: the server stops with the app")


WINDOWS_SCREEN = """
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$b = [Windows.Forms.Screen]::PrimaryScreen.Bounds; $i = New-Object Drawing.Bitmap $b.Width, $b.Height
[Drawing.Graphics]::FromImage($i).CopyFromScreen(0, 0, 0, 0, $b.Size); $i.Save('%s')
"""
# A real click on the menu bar icon, which opens the panel.
MAC_CLICK = """
import AppKit
let find = NSAppleScript(source: "tell application \\"System Events\\" to tell process \\"quick-reply\\" to get position of menu bar item 1 of menu bar 2")!
var why: NSDictionary?
let at = find.executeAndReturnError(&why)
if let why { print(why); exit(1) }
let point = CGPoint(x: Double(at.atIndex(1)!.int32Value) + 12, y: Double(at.atIndex(2)!.int32Value) + 12)
for kind in [CGEventType.mouseMoved, .leftMouseDown, .leftMouseUp] {
  CGEvent(mouseEventSource: nil, mouseType: kind, mouseCursorPosition: point, mouseButton: .left)!.post(tap: .cghidEventTap)
  usleep(100_000)
}
"""


def picture(folder, name):
    path = os.path.join(folder, name + ".png")
    if sys.platform == "darwin":
        run = ["screencapture", "-x", path]
    elif os.name == "nt":
        run = ["powershell", "-Command", WINDOWS_SCREEN % path]
    else:
        run = ["import", "-window", "root", path]
    subprocess.run(run, timeout=60)


def running():
    """How the app started its server, which says the app's version and how it was installed."""
    if os.name == "nt":
        ask = ["powershell", "-Command", "Get-CimInstance Win32_Process -Filter \"name='quick-reply-server.exe'\" | ForEach-Object CommandLine"]
    else:
        ask = ["ps", "-axww", "-o", "args="]
    out = subprocess.run(ask, capture_output=True, text=True, timeout=60).stdout
    return [line.split()[-2:] for line in out.splitlines() if "quick-reply-server" in line and "--desktop" in line]


def update(program, kind, site):
    data = {"darwin": Path.home() / "Library/Application Support", "win32": Path(os.environ.get("APPDATA", ""))}.get(
        sys.platform, Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")) / "io.github.bananaaficionado.quickreply"
    data.mkdir(parents=True, exist_ok=True)
    with open(data / "settings.env", "a") as f:
        f.write("QR_UPDATES=auto\n")
    want = json.loads((Path(site) / "latest.json").read_text())["version"]

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            print("Fetched", self.path, flush=True)
    server = ThreadingHTTPServer(("127.0.0.1", 8099), partial(Quiet, directory=site))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    subprocess.Popen([program, "--hidden"], env=dict(os.environ, QR_UPDATE_SOURCE="http://127.0.0.1:8099/"))
    until("the old version starts", lambda: running() == [["0.0.1", kind]])
    until("the old version answers", reachable)
    until("it becomes %s by itself" % want, lambda: running() == [[want, kind]], 240)
    until("the new version answers", reachable)
    time.sleep(5)
    assert running() == [[want, kind]], running()


def app(program, pictures=None):
    child = subprocess.Popen([program])
    until("the app starts its server", reachable)
    time.sleep(8)
    if pictures:
        os.makedirs(pictures, exist_ok=True)
        picture(pictures, "window")
        if sys.platform == "darwin":
            with tempfile.NamedTemporaryFile("w", suffix=".swift") as f:
                f.write(MAC_CLICK)
                f.flush()
                subprocess.run(["swift", f.name], timeout=120)
            time.sleep(2)
            picture(pictures, "panel")
    assert child.poll() is None, "The app stopped"
    print("It says it is", running())
    child.kill()
    child.wait()
    until("the server stops, even when the app crashes", lambda: not reachable(), 15)


{"server": server, "app": app, "update": update}[sys.argv[1]](*sys.argv[2:])
