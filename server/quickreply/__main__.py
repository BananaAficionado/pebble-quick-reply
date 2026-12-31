import base64
import os
import secrets
import signal
import socketserver
import sys
import threading
from concurrent.futures import wait
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import admin, pair, updates
from .host import Host
from .model import Offline, Uncertain
from .secure import Rejected
from .settings import Settings


REFUSED = {"unreadable": "Refused a phone with the wrong pairing code",
           "too old": "Refused an old request. Is the phone's clock right?",
           "repeated": "Refused a repeated request"}


def said(service, thread, message, describe):
    """A message's text. For a photo that starts with a note about it, which nobody wrote, so that's also given apart."""
    text = service.shown(thread, message, describe)
    return {"text": text, "note": "" if text == message.text else text.partition("\n")[0]}


def run(service, request):
    """One decrypted request in, (status, body) out."""
    # The phone's own settings.
    op, archived, describe = request.get("op"), request.get("archived") is True, request.get("describe") is True
    try:
        # What was read on the watch since the phone last asked for anything.
        for item in request.get("read") or []:
            try:
                service.mark_read(service.thread(str(item.get("id"))), str(item.get("message") or ""), str(item.get("key") or "?"))
            except KeyError:
                pass  # It's gone, as a test message is once the watch app has closed.
        if op == "read":
            return 200, {}
        if op == "threads":
            threads, offline = service.threads()
            return 200, {"offline": offline, "canned": service.canned, "photos": service.sees,
                         "threads": [row(service, t, describe) for t in threads if archived or not t.archived][:20]}
        if op == "newest":
            seen = [str(s) for s in request.get("seen") or []][-50:]
            if request.get("opened"):
                service.opened()
            thread, message = service.newest(seen, min(float(request.get("wait", 0)), 20), archived=archived)
            if not thread:
                return 200, {"canned": service.canned, "photos": service.sees, "thread": None}
            # Shown at once. The phone asks again for what the photo shows, as that can take a while.
            looking = bool(describe and message.picture) and any(
                not job.done() for job in service.look(thread, service.messages(thread), message.id))
            words = said(service, thread, message, describe)
            if not words["note"] and thread.group and message.who:
                words["text"] = "%s: %s" % (message.who, message.text)
            return 200, {"canned": service.canned, "photos": service.sees, "thread": dict(
                row(service, thread, describe), **words, who=message.who, group=thread.group, waiting=thread.waiting, message=message.id, photo=bool(message.picture), photos=message.photos, describing=looking)}
        thread = service.thread(str(request.get("id")))
        if op in ("messages", "described"):
            messages, looking = service.messages(thread), []
            # One that opened by itself hasn't been read until somebody touches the watch.
            if op == "messages" and request.get("peek") is not True:
                service.mark_read(thread, messages[-1].id if messages else "")
            if describe:
                looking = service.look(thread, messages)
            if op == "described":
                wait(looking, timeout=40)
            return 200, {"describing": any(not job.done() for job in looking),
                         "messages": [{"id": m.id, "me": m.me, "who": m.who, "ts": m.ts, "photo": bool(m.picture), "photos": m.photos, **said(service, thread, m, describe)}
                                      for m in messages]}
        if op == "thumbnail":
            small = service.thumbnail(thread, str(request.get("message")), int(request.get("width")), int(request.get("height")),
                                      None if request.get("number") is None else int(request.get("number")))
            return 200, {"png": base64.b64encode(small).decode()}
        if op == "suggestions":
            return 200, {"suggestions": service.suggestions(thread)}
        if op == "reply":
            text, nonce = str(request.get("text", "")).strip(), str(request.get("nonce", ""))
            if not text or not nonce:
                return 400, {"error": "Needs text and nonce"}
            status, detail = service.reply(thread, text, nonce)
            return 200, {"status": status, "detail": detail}
    except KeyError:
        return 404, {"error": "Conversation not found"}
    except (Offline, Uncertain) as e:
        return 503, {"error": str(e)}
    except (TypeError, ValueError):
        return 400, {"error": "Bad request"}
    return 404, {"error": "Not found"}


def locate(host, request):
    try:
        host.phone_moved(str(request.get("place", "")))
    except ValueError:
        return 400, {"error": "Bad request"}
    return 200, {}


def row(service, t, describe=False):
    return {"id": t.id, "service": t.service, "name": t.name, "key": t.key,
            "preview": service.preview(t, describe),
            "ts": t.ts, "unread": service.unread(t), "canReply": t.can_reply}


def handler(host):
    class Handler(BaseHTTPRequestHandler):
        timeout = 60

        def log_message(self, *args):
            pass  # Nothing about who wrote what is kept.

        def _answer(self, status, data=b"", headers=()):
            self.send_response(status)
            for name, value in headers or (("Content-Type", "text/plain"),):
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/pair":  # The same for everyone. The code is in the part of the address that isn't sent.
                return self._answer(200, pair.PAGE, pair.HEADERS)
            self._answer(200, b"ok") if self.path == "/health" else self._answer(404)

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if self.path != "/v2" or not 0 < length <= 40000:
                return self._answer(400)
            try:
                channel = host.channel
                request, nonce = channel.open(self.rfile.read(length).decode("ascii", "replace"))
            except Rejected as e:
                host.note(REFUSED[str(e)], bad=True)
                return self._answer(403)
            host.phone_asked()
            op, about_test = request.get("op"), str(request.get("id", "")).startswith("test-")
            opening = str(request.get("opening", ""))[:40]
            if host.trial.closed(opening):
                host.service.refresh()
            if op == "test":
                host.send_test()
                status, body = 200, {}
            else:
                status, body = locate(host, request) if op == "place" else run(host.service, request)
            if status == 200 and ((op == "newest" and (body["thread"] or {}).get("service") == "test") or (op == "messages" and about_test)
                                  or (op == "threads" and any(t["service"] == "test" for t in body["threads"]))):
                host.trial.reached("shown", opening)
            if op in ("newest", "threads") and status == 200:
                body["locate"] = host.locating  # Only then does the phone look up where it is.
            if op == "reply" and status == 200 and about_test:
                host.note("The test message was answered from the watch")
            elif op == "reply" and status == 200:
                sent = body["status"] == "sent"
                host.replies += sent
                host.note("Sent a reply" if sent else "A reply %s" % (
                    "wasn't sent" if body["status"] == "failed" else "may not have been sent"), bad=not sent)
            self._answer(200, channel.seal(nonce, status, body).encode())

    return Handler


def ours():
    return " It must belong to user %d." % os.getuid() if hasattr(os, "getuid") else ""


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows this would let two programs share a port, and either could get the messages.
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        """Without looking up this computer's name, which isn't used and takes many seconds on some networks."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def begin(settings):
    """What `./quick-reply setup` does, for where there is no such command, such as TrueNAS or Portainer."""
    try:
        env, new = settings.all(), {}
    except PermissionError:
        sys.exit("Can't start: the settings file belongs to another user.%s" % ours())
    if not env.get("QR_KEY"):
        new["QR_KEY"] = secrets.token_hex(32)
        if not env.get("QR_DEMO"):
            new["QR_DEMO"] = "1"
    if env.get("QR_PASSWORD") and not env.get("QR_ADMIN_PASSWORD"):  # Only the first one: it can be changed on the page.
        if len(env["QR_PASSWORD"]) < 10:
            sys.exit("Can't start: QR_PASSWORD needs at least 10 characters")
        new["QR_ADMIN_PASSWORD"] = admin.hashed(env["QR_PASSWORD"])
    try:
        if new:
            settings.save(new)
    except OSError as e:
        sys.exit("Can't start: the data folder can't be written to (%s).%s" % (e.strerror, ours()))


def main():
    if sys.argv[1:2] == ["--desktop"]:
        from . import desktop
        return desktop.main(*sys.argv[2:])
    settings = Settings(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("QR_SETTINGS"),
                        {**os.environ, "QR_TIMEZONE": os.environ.get("QR_TIMEZONE") or os.environ.get("TZ") or "UTC"})
    updates.boot(settings.folder)
    begin(settings)
    env = settings.all()
    try:
        host = Host(settings)
    except ValueError as e:
        sys.exit("Can't start: %s" % e)
    # kill -USR1 brings the next made-up message.
    if hasattr(signal, "SIGUSR1"):
        signal.signal(signal.SIGUSR1, lambda *_: threading.Thread(target=host.service.arrive).start())
    phone = (env.get("QR_HOST") or "0.0.0.0", int(env.get("QR_PORT") or 8787))
    page = (env.get("QR_ADMIN_HOST") or "127.0.0.1", int(env.get("QR_ADMIN_PORT") or 8788))
    threading.Thread(target=Server(page, admin.handler(host)).serve_forever, daemon=True).start()
    print("Quick Reply: phone on %s:%d, management page on %s:%d" % (phone + page), flush=True)
    if not env.get("QR_ADMIN_PASSWORD"):
        # Of no use once a password has been chosen.
        print("Open the management page and choose a password. Setup code: %s" % admin.setup_code(env["QR_KEY"]), flush=True)
    host.updates.start()
    updates.settle(settings.folder, *phone)
    Server(phone, handler(host)).serve_forever()


if __name__ == "__main__":
    main()
