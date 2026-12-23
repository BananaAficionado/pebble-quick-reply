"""Starts the built app, or only its server, and checks that a phone could reach it and that it cleans up.

    python desktop/try_it.py server desktop/server/quick-reply-server
    python desktop/try_it.py app "/Applications/Quick Reply.app/Contents/MacOS/quick-reply" PICTURES

With a folder for PICTURES it also saves what's on the screen.
"""

import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request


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
    child.kill()
    child.wait()
    until("the server stops, even when the app crashes", lambda: not reachable(), 15)


{"server": server, "app": app}[sys.argv[1]](*sys.argv[2:])
