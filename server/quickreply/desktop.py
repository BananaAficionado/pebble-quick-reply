"""The server inside the desktop app, which starts it, shows its page and stops it.

They talk over stdin and stdout. The app writes one line, a secret that opens the management page without a
password, and this answers with one line of JSON saying where it is. Later lines ask it to install an update, or
say that there is one. When stdin closes, the app has gone.
"""

import json
import os
import socket
import sys
import threading

from . import __version__, admin
from .__main__ import Server, begin, handler
from .host import Host, addresses
from .settings import Settings

PHONE_PORT, PAGE_PORT = 8787, 8788


def tell(**what):
    print(json.dumps(what), flush=True)


def free(port):
    """Whether nobody listens there, on any of this computer's addresses. Asks as well as tries, as some systems
    let two programs share a port."""
    for address in ["127.0.0.1", *filter(None, addresses().values())]:
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex((address, port)) == 0:
                return False
    try:
        with socket.socket() as s:
            if os.name != "nt":  # Or it looks taken for a minute after this was last closed.
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("0.0.0.0", port))
        return True
    except OSError:
        return False


def start(folder, token, **app):
    """The two servers. Raises ValueError or OSError with why it can't."""
    os.makedirs(folder, mode=0o700, exist_ok=True)
    settings = Settings(os.path.join(folder, "settings.env"))
    first = not settings.all().get("QR_KEY")
    begin(settings)
    port = int(settings.all().get("QR_PORT") or PHONE_PORT)
    if not free(port):
        # Later on the phone knows the port, so it can't just move.
        port = next((p for p in range(port + 1, port + 20) if first and free(p)), None)
        if not port:
            raise ValueError("Another program is using port %s. Close it, then start Quick Reply again."
                             % (settings.all().get("QR_PORT") or PHONE_PORT))
    if first:
        settings.save({"QR_PORT": port, "QR_PUBLIC_PORT": port, "QR_AI": "off"})
    host = Host(settings, desktop=token, **app)
    phone = Server(("0.0.0.0", port), handler(host))
    page = Server(("127.0.0.1", PAGE_PORT if free(PAGE_PORT) else 0), admin.handler(host))
    host.updates.start()
    return phone, page


def main(folder, version=__version__, how=""):
    token = sys.stdin.readline().strip()
    if len(token) < 32:
        sys.exit("The desktop app starts this.")
    try:
        phone, page = start(folder, token, version=version, how=how, tell=tell)
    except (ValueError, OSError) as e:
        tell(error=str(e) if isinstance(e, ValueError) else "Can't start: %s" % (e.strerror or type(e).__name__))
        sys.exit(1)
    for server in (phone, page):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    tell(page=page.server_port, phone=phone.server_port)
    while sys.stdin.readline():
        pass
    os._exit(0)  # Without waiting for anything that's still being fetched.
