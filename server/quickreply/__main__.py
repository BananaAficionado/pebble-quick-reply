import os
import signal
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import context
from .model import Offline, Uncertain
from .secure import Channel, Rejected
from .service import Service
from .suggest import Ollama

DEFAULT_CANNED = "Yes|No|OK, thanks!|On my way|Can't talk now, I'll reply later|Call you soon"


def build(env):
    connectors = []
    if env.get("QR_DEMO") == "1":
        from .demo import Demo
        demo = Demo()
        connectors.append(demo)
        # kill -USR1 brings the next made-up message.
        signal.signal(signal.SIGUSR1, lambda *_: threading.Thread(target=demo.arrive).start())
    if env.get("GMAIL_ADDRESS"):
        from .gmail import Gmail
        connectors.append(Gmail(env["GMAIL_ADDRESS"], env["GMAIL_APP_PASSWORD"]))
    if env.get("BLUEBUBBLES_URL"):
        from .imessage import IMessage
        connectors.append(IMessage(env["BLUEBUBBLES_URL"], env["BLUEBUBBLES_PASSWORD"]))
    if not connectors:
        sys.exit("No services set up: see .env.example")
    model = env.get("OLLAMA_MODEL")
    urls = [u.strip() for u in env.get("OLLAMA_URLS", "").split(",") if u.strip()]
    return Service(connectors, Ollama(urls, model, context=context.build(env)) if model and urls else None,
                   [c.strip() for c in env.get("QR_CANNED", DEFAULT_CANNED).split("|") if c.strip()],
                   int(env.get("QR_POLL_SECONDS", "60")))


def run(service, request):
    """One decrypted request in, (status, body) out."""
    op = request.get("op")
    try:
        if op == "threads":
            threads, offline = service.threads()
            return 200, {"offline": offline, "canned": service.canned,
                         "threads": [row(t) for t in threads[:20]]}
        if op == "newest":
            seen = [str(s) for s in request.get("seen") or []][-50:]
            if request.get("opened"):
                service.opened()
            thread, message = service.newest(seen, min(float(request.get("wait", 0)), 20))
            return 200, {"canned": service.canned, "thread": thread and dict(
                row(thread), text=message.text if not thread.group or not message.who
                else "%s: %s" % (message.who, message.text), who=message.who)}
        thread = service.thread(str(request.get("id")))
        if op == "messages":
            return 200, {"messages": [{"me": m.me, "who": m.who, "text": m.text, "ts": m.ts}
                                      for m in service.messages(thread)]}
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


def row(t):
    return {"id": t.id, "service": t.service, "name": t.name, "key": t.key,
            "preview": ("You: " if t.last_me else "") + t.preview,
            "ts": t.ts, "unread": t.unread, "canReply": t.can_reply}


def handler(service, channel):
    class Handler(BaseHTTPRequestHandler):
        timeout = 60

        def log_message(self, *args):
            pass  # Nothing about who wrote what is kept.

        def _answer(self, status, data=b""):
            self.send_response(status)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._answer(200, b"ok") if self.path == "/health" else self._answer(404)

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if self.path != "/v2" or not 0 < length <= 40000:
                return self._answer(400)
            try:
                request, nonce = channel.open(self.rfile.read(length).decode("ascii", "replace"))
            except Rejected:
                return self._answer(403)
            status, body = run(service, request)
            self._answer(200, channel.seal(nonce, status, body).encode())

    return Handler


def load(path):
    for line in open(path):
        name, equals, value = line.strip().partition("=")
        if equals and not name.startswith("#"):
            os.environ.setdefault(name, value)


def main():
    if len(sys.argv) > 1:
        load(sys.argv[1])
    try:
        channel = Channel(os.environ.get("QR_KEY", "").strip().lower())
    except ValueError as e:
        sys.exit("QR_KEY: %s" % e)
    service = build(os.environ)
    threading.Thread(target=service.poll_forever, daemon=True).start()
    address = (os.environ.get("QR_HOST", "0.0.0.0"), int(os.environ.get("QR_PORT", "8787")))
    print("quick-reply on %s:%d" % address, flush=True)
    ThreadingHTTPServer(address, handler(service, channel)).serve_forever()


if __name__ == "__main__":
    main()
