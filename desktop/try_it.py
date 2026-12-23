"""Starts the built app, or only its server, and checks that a phone could reach it and that it cleans up.

    python desktop/try_it.py server desktop/server/quick-reply-server
    python desktop/try_it.py app "/Applications/Quick Reply.app/Contents/MacOS/quick-reply"
"""

import json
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


def app(program):
    child = subprocess.Popen([program])
    until("the app starts its server", reachable)
    time.sleep(5)
    assert child.poll() is None, "The app stopped"
    child.kill()
    child.wait()
    until("the server stops, even when the app crashes", lambda: not reachable(), 15)


{"server": server, "app": app}[sys.argv[1]](sys.argv[2])
