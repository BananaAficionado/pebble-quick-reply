"""The management page: a small web app on a port of its own.

It can read and change everything, so: it has a password, saved secrets never go back to the browser,
and it never shows a message.
"""

import base64
import contextlib
import hashlib
import hmac
import ipaddress
import json
import os
import pkgutil
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from . import cloud, context, slack
from .chats import BRIDGES, added, finish, waiting
from .host import ASK_FIRST, DEFAULT_CANNED, addresses, connectors, fallback, listed, may_suggest, suggester
from .discord import Discord
from .fallback import PATIENCE
from .matrix import CONNECTING, MISSING, Bridge, Refused
from .model import Message, Offline, Uncertain
from .suggest import can_see

FILES = {"/": ("index.html", "text/html; charset=utf-8"), "/app.css": ("app.css", "text/css; charset=utf-8"),
         "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/icon.svg": ("icon.svg", "image/svg+xml"), "/shortcut.svg": ("shortcut.svg", "image/svg+xml"),
         "/watch.png": ("watch.png", "image/png"), "/slack-manifest.json": ("slack-manifest.json", "application/json")}
SESSION_SECONDS = 12 * 3600
TRIES, LOCKED_SECONDS = 5, 30

# What each account needs, with the part that says where its password goes.
ACCOUNTS = {
    "imessage": {"where": "BLUEBUBBLES_URL", "secret": "BLUEBUBBLES_PASSWORD"},
    "gmail": {"where": "GMAIL_ADDRESS", "secret": "GMAIL_APP_PASSWORD"},
}

CHATS = {name: b["title"] for name, b in BRIDGES.items()}


class Wrong(Exception):
    """Something to tell the person, in words they can act on."""

    def __init__(self, text, status=400):
        super().__init__(text)
        self.status = status


def hashed(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return "%s$%s" % (base64.b64encode(salt).decode(), base64.b64encode(digest).decode())


def setup_code(key):
    """Proves someone can see the server's own screen, before a password exists. `quick-reply` prints it."""
    return hashlib.sha256(("quick-reply/admin/" + key).encode()).hexdigest()[:20]


class Doors:
    """Who may come in."""

    def __init__(self, settings, desktop=None):
        self._settings = settings
        self._desktop = desktop
        self._sessions = {}
        self._lock = threading.Lock()
        self._failed, self._locked_until = 0, 0

    def is_set_up(self):
        return bool(self._settings.all().get("QR_ADMIN_PASSWORD"))

    def _attempt(self, right):
        """One guess at a time: hashing is slow on purpose, and needs memory."""
        with self._lock:
            wait = self._locked_until - time.monotonic()
            if wait > 0:
                raise Wrong("Too many tries. Wait %d seconds." % (wait + 1), 429)
            if right():
                self._failed = 0
                return True
            self._failed += 1
            if self._failed >= TRIES:
                self._failed, self._locked_until = 0, time.monotonic() + LOCKED_SECONDS
            return False

    def is_app(self, token):
        """Whether this is the desktop app, which made the secret up when it started us."""
        return bool(self._desktop) and hmac.compare_digest(str(token).encode(), self._desktop.encode())

    def knows(self, password):
        def right():
            saved = self._settings.all().get("QR_ADMIN_PASSWORD", "")
            if not saved:
                return False
            return hmac.compare_digest(hashed(password, base64.b64decode(saved.partition("$")[0])), saved)
        return self._attempt(right)

    def choose(self, password):
        if len(password) < 10:
            raise Wrong("Use at least 10 characters.")
        self._settings.save({"QR_ADMIN_PASSWORD": hashed(password)})
        with self._lock:
            self._sessions.clear()

    def set_up(self, code, password):
        if self.is_set_up():
            raise Wrong("This server already has a password.", 403)
        expected = setup_code(self._settings.all().get("QR_KEY", ""))
        if not self._attempt(lambda: hmac.compare_digest(code.strip().lower().encode(), expected.encode())):
            raise Wrong("That isn't the setup code. It is in the server's log, and ./quick-reply admin prints it.", 403)
        self.choose(password)

    def enter(self):
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._sessions[token] = time.monotonic()
        return token

    def leave(self, token):
        with self._lock:
            self._sessions.pop(token, None)

    def inside(self, token):
        with self._lock:
            now = time.monotonic()
            # The desktop app's own window stays open for as long as it runs.
            for old in [t for t, at in self._sessions.items() if now - at > SESSION_SECONDS and not self._desktop]:
                del self._sessions[old]
            if token not in self._sessions:
                return False
            self._sessions[token] = now
            return True


def reachable_name(host, settings):
    """Whether a browser could honestly be asking for us by this name.

    A web page elsewhere can point a name of its own at this address and then talk to us as if we were
    part of it. It can't do that with a plain address, or with a name only Tailscale hands out.
    """
    name = urlsplit("//" + host).hostname or ""
    if name == "localhost" or name.endswith(".ts.net") or name in listed(settings.all().get("QR_ADMIN_NAMES")):
        return True
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


class Page:
    """What the buttons do. Each method takes the request's fields and returns what to show."""

    def __init__(self, host, doors):
        self._host, self._settings, self._doors = host, host.settings, doors

    def _env(self):
        return self._settings.all()

    def _apply(self, changes, note):
        before = self._env()
        self._settings.save(changes)
        try:
            self._host.reload()
        except ValueError as e:
            self._settings.save({k: before.get(k, "") for k in changes})
            raise Wrong(str(e)[:1].upper() + str(e)[1:] + ".") from None
        self._host.note(note)
        return self.state()

    def state(self, **_):
        env, host = self._env(), self._host
        # Asked together, as any of them may be slow to say it isn't there.
        with ThreadPoolExecutor(2) as both:
            models = both.submit(host.models)
            threads, offline = host.service.threads(max_age=4 if host.service.errors else 30)
            models = models.result()
        errors, running = host.service.errors, host.service.names
        accounts = {}
        for name, needs in ACCOUNTS.items():
            accounts[name] = {"where": env.get(needs["where"], ""), "saved": bool(env.get(needs["secret"])),
                              "on": name in running, "ok": name in running and name not in offline,
                              "error": errors.get(name, "")}
        accounts["imessage"]["filtered"] = env.get("QR_FILTERED") == "1"
        accounts["slack"] = {"saved": bool(env.get("SLACK_APP_TOKEN") and env.get("SLACK_USER_TOKEN")), "on": "slack" in running,
                             "ok": "slack" in running and "slack" not in offline, "error": errors.get("slack", ""),
                             "connecting": errors.get("slack") == CONNECTING}
        for name in CHATS:
            ready = name in added(env)
            accounts[name] = {"ready": ready, "waits": ready and waiting(self._chats(), name), "on": name in running,
                              "ok": name in running and name not in offline, "error": errors.get(name, ""),
                              "connecting": errors.get(name) == CONNECTING}
        for name in ASK_FIRST:
            accounts[name]["suggest"] = may_suggest(env, name)
        return {
            "version": host.updates.version, "updates": host.updates.state(), "desktop": bool(host.desktop), "found": addresses(), "uptime": int(time.time() - host.started),
            "address": env.get("QR_ADDRESS", ""), "timezone": env.get("QR_TIMEZONE", ""),
            "demo": env.get("QR_DEMO") == "1", "accounts": accounts, "conversations": sum(t.service != "test" and not t.archived for t in threads),
            "phone_seen": host.phone_seen and int(host.phone_seen), "replies": host.replies,
            "ai": self._ai(env), "stats": host.stats.summary(),
            "model": env.get("OLLAMA_MODEL", ""), "servers": models, "pull": host.pull,
            "calendars": [urlsplit(u).hostname or "calendar" for u in listed(env.get("QR_CALENDARS"))],
            "weather": context.weather_mode(env), "place": env.get("QR_PLACE_NAME") or env.get("QR_PLACE", ""),
            "phone_place": host.phone_place(), "place_refused": host.place_refused,
            "canned": listed(env.get("QR_CANNED") or DEFAULT_CANNED, "|"),
            "events": host.events(), "now": int(time.time()),
        }

    # Phone

    def pairing_code(self, by="", **_):
        """The code, for one of the ways to reach this computer: "saved", "tailscale" or "home"."""
        env, found = self._env(), addresses()
        saved = env.get("QR_ADDRESS", "")
        ways = {"saved": saved, "tailscale": found["tailscale"], "home": found["home"]}
        address = ways.get(by) if by else saved or found["tailscale"] or found["home"]
        if not address:
            raise Wrong("The server's address isn't set. Add it in Settings." if not self._host.desktop
                        else "This computer isn't on a network. Connect it, then try again.")
        if not address.startswith("https://"):
            address += ":%s" % (env.get("QR_PUBLIC_PORT") or 8787)
        out = {"code": "%s#%s" % (address, env["QR_KEY"]), "qr": None}
        # Anyone on the same Wi-Fi could change a page on its way to the phone, so only where that's sealed.
        if address.startswith("https://") or self._sealed(address):
            import segno
            link = "%s/pair#%s" % (address if address.startswith("https://") else "http://" + address, env["QR_KEY"])
            out["qr"] = ["".join(map(str, row)) for row in segno.make(link, error="l", micro=False).matrix]
        return out

    @staticmethod
    def _sealed(address):
        try:
            return ipaddress.ip_address(address.partition(":")[0]) in ipaddress.ip_network("100.64.0.0/10")
        except ValueError:
            return False

    def new_key(self, password="", **_):
        self._confirm(password)
        self._apply({"QR_KEY": secrets.token_hex(32)}, "Made a new pairing code")
        return self.pairing_code()

    # Accounts

    def save_account(self, name="", where="", secret="", **_):
        if name not in ACCOUNTS:
            raise Wrong("There's no such account.")
        needs, env, where = ACCOUNTS[name], self._env(), where.strip()
        if name == "imessage":
            where = where.rstrip("/")
            if not re.fullmatch(r"https?://[^\s/@?#]+", where):
                raise Wrong("The address should look like http://100.x.y.z:1234")
        elif not re.fullmatch(r"[^\s@]+@[^\s@]+", where):
            raise Wrong("Enter the whole email address.")
        if not secret:
            # A saved password only ever goes where it was meant for.
            if where != env.get(needs["where"]) or not env.get(needs["secret"]):
                raise Wrong("Enter the password.")
            secret = env[needs["secret"]]
        try:
            found = len(connectors({needs["where"]: where, needs["secret"]: secret})[0].threads())
        except (Offline, Uncertain) as e:
            raise Wrong("Not saved: %s." % e) from None
        except Exception as e:
            raise Wrong("Not saved: an unexpected answer (%s)." % type(e).__name__) from None
        state = self._apply({needs["where"]: where, needs["secret"]: secret, "QR_DEMO": "0"},
                            "Connected %s" % ("iMessage" if name == "imessage" else "Gmail"))
        return dict(state, message="Connected. Found %d recent conversation%s." % (found, "" if found == 1 else "s"))

    def show_filtered(self, on=False, **_):
        return self._apply({"QR_FILTERED": "1" if on else "0"}, "Changed which iMessage chats are shown")

    def remove_account(self, name="", **_):
        if name not in ACCOUNTS:
            raise Wrong("There's no such account.")
        needs = ACCOUNTS[name]
        return self._apply({needs["where"]: "", needs["secret"]: ""},
                           "Removed %s" % ("iMessage" if name == "imessage" else "Gmail"))

    def _chats(self):
        return os.path.join(self._settings.folder or "", "chats")

    def telegram_app(self, app="", secret="", **_):
        """The ID and hash that Telegram gives each person who asks. The bridge starts once it has them, and they go nowhere else."""
        app, secret = app.strip(), secret.strip().lower()
        if "telegram" not in added(self._env()):
            raise Wrong("On the server, run ./quick-reply chats telegram first.")
        if not re.fullmatch(r"[1-9]\d{3,11}", app):
            raise Wrong("The api_id is a number, such as 12345678.")
        if not re.fullmatch(r"[0-9a-f]{32}", secret):
            raise Wrong("The api_hash is 32 letters and numbers.")
        again = not waiting(self._chats(), "telegram")
        finish(self._chats(), "telegram", {"api_id": int(app), "api_hash": secret})
        self._host.note("Saved Telegram's app ID")
        if again:
            return dict(self.state(), message="Saved. Now restart the Telegram bridge: run ./quick-reply chats telegram on the server.")
        until = time.monotonic() + 20
        while time.monotonic() < until and Bridge("telegram", self._env()["QR_BRIDGE_SECRET"]).problem() == MISSING % "Telegram":
            time.sleep(1)
        return dict(self.state(), message="Saved. Now sign in.")

    def chat_suggestions(self, name="", on=False, **_):
        if name not in ASK_FIRST:
            raise Wrong("There's no such choice.")
        return self._apply({"QR_%s_AI" % name.upper(): "1" if on else "0"}, "Turned suggestions for %s %s" % (ASK_FIRST[name], "on" if on else "off"))

    def servers(self, server="", on=False, **_):
        """Discord's servers. `server` turns one on or off."""
        if server:
            self._bridge("discord", lambda b: b.use(str(server), bool(on)))
            self._host.note("%s a Discord server" % ("Added" if on else "Removed"))
        return {"servers": self._bridge("discord", lambda b: b.servers())}

    def save_slack(self, app="", user="", **_):
        """Two tokens: one to listen with, and one to read and answer as the person. An empty one stays as it was."""
        env, app, user = self._env(), app.strip(), user.strip()
        app, user = app or env.get("SLACK_APP_TOKEN", ""), user or env.get("SLACK_USER_TOKEN", "")
        if app.startswith("xoxp-") and user.startswith("xapp-"):
            raise Wrong("Those two are the wrong way round.")
        if not re.fullmatch(r"xoxp-[A-Za-z0-9-]+", user):
            raise Wrong("The User OAuth Token starts with xoxp-. It's under Install App, once the app is installed.")
        if not re.fullmatch(r"xapp-[A-Za-z0-9-]+", app):
            raise Wrong("The App-Level Token starts with xapp-. It's under Basic Information, once you've made one.")
        try:
            slack.enter(app, user)
        except (Offline, Uncertain) as e:
            raise Wrong("Not saved. %s." % e) from None
        state = self._apply({"SLACK_APP_TOKEN": app, "SLACK_USER_TOKEN": user, "QR_DEMO": "0"}, "Connected Slack")
        return dict(state, message="Connected. New messages will appear as they arrive.")

    def remove_slack(self, **_):
        """Forgets everything about it here, and the choice about suggestions too, as the next one may be another workspace."""
        state = self._apply({"SLACK_APP_TOKEN": "", "SLACK_USER_TOKEN": "", "QR_SLACK_AI": "0"}, "Removed Slack")
        if self._settings.folder:
            with contextlib.suppress(FileNotFoundError):
                os.remove(slack.kept(self._settings.folder))
        return state

    def _bridge(self, name, run):
        """Has a bridge do something, putting what goes wrong in words."""
        env = self._env()
        if name not in CHATS:
            raise Wrong("There's no such account.")
        if name not in added(env):
            raise Wrong("On the server, run ./quick-reply chats %s first." % name)
        try:
            return run((Discord if name == "discord" else Bridge)(name, env["QR_BRIDGE_SECRET"]))
        except Refused as e:
            raise Wrong(str(e) or "%s refused (%d)." % (CHATS[name], e.status)) from None
        except Offline:
            raise Wrong("The %s bridge isn't running. On the server, run ./quick-reply chats %s." % (CHATS[name], name)) from None
        except Uncertain:
            raise Wrong("%s took too long. Start again." % CHATS[name]) from None

    def _signing_in(self, name, step):
        """What to show next. Codes and passwords pass through here and aren't kept."""
        if step.get("type") == "complete":
            self._bridge(name, lambda b: b.settle())
            state = self._apply({"QR_" + name.upper(): "1", "QR_DEMO": "0"}, "Connected %s" % CHATS[name])
            return {"done": True, "state": dict(state, message="Linked. Your conversations will appear over the next few minutes.")}
        kind = step.get("type")
        if kind not in ("user_input", "cookies", "display_and_wait"):
            raise Wrong("%s wants a kind of check this page can't do yet, such as a passkey." % CHATS[name])
        part = step.get(kind) or {}
        shown = {"done": False, "login": step["login_id"], "step": step["step_id"], "txn": step.get("txn_id", ""), "kind": kind,
                 "text": step.get("instructions") or ""}
        if kind == "display_and_wait":
            shown["code"] = part.get("data", "") if part.get("type") != "nothing" else ""
            if part.get("type") == "qr":
                import segno
                shown["qr"] = ["".join(map(str, row)) for row in segno.make(part["data"], error="l", micro=False).matrix]
                shown["code"] = ""
        else:
            shown["url"] = part.get("url", "")
            shown["fields"] = [{k: f.get(k) for k in ("id", "type", "name", "description", "options", "default_value", "pattern", "required")} for f in part.get("fields") or []]
            # A captcha's picture. Only plain images: anything else could carry more than a picture.
            shown["pictures"] = ["data:%s;base64,%s" % (a["info"]["mimetype"], a["content"]) for a in part.get("attachments") or []
                                 if (a.get("info") or {}).get("mimetype") in ("image/png", "image/jpeg", "image/gif", "image/webp")
                                 and re.fullmatch(r"[A-Za-z0-9+/=]+", a.get("content") or "")]
        return shown

    def chat_ways(self, name="", **_):
        return {"ways": self._bridge(name, lambda b: [{"id": f["id"], "name": f["name"], "about": f["description"]} for f in b.flows()])}

    def chat_start(self, name="", way="", **_):
        return self._signing_in(name, self._bridge(name, lambda b: b.start(str(way))))

    def chat_next(self, name="", login="", step="", txn="", kind="", fields=None, **_):
        if kind not in ("user_input", "cookies", "display_and_wait"):
            raise Wrong("Start again.")
        return self._signing_in(name, self._bridge(name, lambda b: b.step(str(login), str(step), str(txn), kind, dict(fields or {}))))

    def chat_cancel(self, name="", login="", **_):
        self._bridge(name, lambda b: b.cancel(str(login)))
        return {}

    def chat_remove(self, name="", **_):
        try:
            self._bridge(name, lambda b: b.sign_out())
            told = "Disconnected."
        except Wrong:
            if name not in CHATS:
                raise
            told = "Turned off here, but it may still be signed in. Remove it in %s's own settings." % CHATS[name]
        # The choice about suggestions goes too, as the next one may be another account.
        forget = {"QR_%s_AI" % name.upper(): "0"} if name in ASK_FIRST else {}
        return dict(self._apply({"QR_" + name.upper(): "0", **forget}, "Removed %s" % CHATS[name]), message=told)

    def demo(self, on=False, **_):
        return self._apply({"QR_DEMO": "1" if on else "0"}, "Turned the demo %s" % ("on" if on else "off"))

    def demo_message(self, **_):
        if not self._host.service.arrive():
            raise Wrong("Turn the demo on first.")
        return self.state()

    def send_test(self, **_):
        self._host.send_test()
        return self.test_step()

    def test_step(self, **_):
        trial = self._host.trial
        return {"step": trial.step, "left": max(0, int(trial.sent_at + trial.LASTS - time.time()))}

    # Suggestions

    def save_model(self, servers="", model="", pictures=False, spare=False, **_):
        """`spare` makes it the fallback, and leaves the main model as it is."""
        urls = listed(servers.replace("\n", ","))
        if any(not re.fullmatch(r"https?://[^\s/@?#]+/?", u) for u in urls):
            raise Wrong("Each address should look like http://100.x.y.z:11434")
        model = model.strip()
        seen = bool(pictures and model) and any(can_see(u, model) for u in urls)
        if spare:
            self._can_spare("ollama", model)
            if not urls or not model:
                raise Wrong("Enter a server and a model.")
            state = self._apply({"QR_AI_FALLBACK": "ollama", "OLLAMA_URLS": ",".join(urls), "OLLAMA_FALLBACK_MODEL": model,
                                 "OLLAMA_FALLBACK_PICTURES": model if seen else ""}, "Changed the fallback model")
        else:
            state = self._apply({"QR_AI": "ollama", "OLLAMA_URLS": ",".join(urls), "OLLAMA_MODEL": model, "OLLAMA_PICTURES": model if seen else ""},
                                "Changed the AI model")
        return dict(state, message="Saved. Photos stay off: no server has that model yet, or it can't look at them.") if pictures and not seen else state

    def _can_spare(self, name, model=""):
        env = self._env()
        if not suggester(env):
            raise Wrong("Set up the main model first.")
        if name == cloud.chosen(env) and (name != "ollama" or model == env.get("OLLAMA_MODEL")):
            raise Wrong("That's already your main model. Choose another one to fall back on.")

    def no_fallback(self, **_):
        return self._apply({"QR_AI_FALLBACK": ""}, "Turned the fallback model off")

    def _ai(self, env):
        """Which model is in use and what's saved for each kind. Never a key."""
        kind = cloud.chosen(env)
        out = {"kind": kind, "problem": self._host.model_problem,
               "pictures": bool(env.get("OLLAMA_MODEL")) and env.get("OLLAMA_PICTURES") == env.get("OLLAMA_MODEL"),
               "facts": env.get("QR_AI_FACTS") == "1", "usage": env.get("QR_AI_USAGE") == "1",
               "limit": int(env.get("QR_AI_LIMIT") or 0), "free_neurons": cloud.FREE_NEURONS, "providers": {}}
        for name, about in cloud.PROVIDERS.items():
            out["providers"][name] = {
                "title": about["title"], "company": about["company"], "plan": about["usage"], "model": cloud.setting(env, name, "MODEL") or about["model"],
                "saved": bool(cloud.setting(env, name, "KEY")), "admin": bool(cloud.setting(env, name, "ADMIN_KEY")), "ready": bool(cloud.account(env, name)),
                "account": cloud.setting(env, name, "ACCOUNT") if name == "cloudflare" else "", "url": cloud.setting(env, name, "URL") if name == "custom" else "",
                "pictures": cloud.sees(env, name) and (name != kind or getattr(self._host.service.suggester, "pictures", False))}
        out["month"] = self._host.stats.month(kind) if kind in cloud.PROVIDERS else None
        local = env.get("OLLAMA_FALLBACK_MODEL", "")
        out["fallback"] = {"kind": fallback(env), "model": local, "pictures": bool(local) and env.get("OLLAMA_FALLBACK_PICTURES") == local,
                           "used": getattr(self._host.service.suggester, "used", ""), "after": PATIENCE}
        return out

    def ai_off(self, **_):
        return self._apply({"QR_AI": "off"}, "Turned suggestions off")

    def _cloud(self, name, key, account, url, model=""):
        """The settings somebody typed for a provider, checked, over those already saved."""
        if name not in cloud.PROVIDERS:
            raise Wrong("There's no such provider.")
        env, key, account, changes = self._env(), key.strip(), account.strip().lower(), {}
        moved = False
        if name == "cloudflare":
            if not re.fullmatch(r"[0-9a-f]{32}", account):
                raise Wrong("The account ID is 32 letters and numbers. It's in the address bar of Cloudflare's dashboard.")
            changes["QR_CLOUDFLARE_ACCOUNT"] = account
        if name == "custom":
            try:
                changes["QR_CUSTOM_URL"] = cloud.check_url(url)
            except ValueError as e:
                raise Wrong("%s." % e) from None
            moved = changes["QR_CUSTOM_URL"] != env.get("QR_CUSTOM_URL")
        if re.search(r"[^\x21-\x7e]", key):
            raise Wrong("That key has something extra in it. Copy it again.")
        if key or moved:  # A saved key only ever goes where it was meant for.
            changes["QR_%s_KEY" % name.upper()] = key
        elif not cloud.setting(env, name, "KEY") and name != "custom":
            raise Wrong("Enter the API key.")
        changes["QR_%s_MODEL" % name.upper()] = re.sub(r"\s", "", model) or cloud.PROVIDERS[name]["model"]
        return changes, dict(env, **changes)

    def ai_models(self, name="", key="", account="", url="", **_):
        _, env = self._cloud(name, key, account, url)
        try:
            return {"models": cloud.models(cloud.account(env, name))}
        except cloud.Refusal as e:
            raise Wrong("%s." % e) from None

    def save_ai(self, name="", key="", account="", url="", model="", facts=False, agree=False, pictures=False, spare=False, **_):
        """Tries a provider with a made-up message, and uses it from then on if that works. `spare` makes it the
        fallback, and leaves the main model as it is."""
        changes, env = self._cloud(name, key, account, url, model)
        if not changes["QR_%s_MODEL" % name.upper()]:
            raise Wrong("Enter the model's name.")
        away = name != "custom" or not cloud.private(urlsplit(changes["QR_CUSTOM_URL"]).hostname)
        if away and not agree:
            raise Wrong("Tick the box first.")
        if spare:
            self._can_spare(name)
        why = {}
        try_it = cloud.Cloud(cloud.account(env, name), stats=self._host.stats)
        if not try_it("Sam", [Message("try", "Are you free for lunch tomorrow?", int(time.time()))], why):
            raise Wrong("Not saved: %s." % (why.get("problem") or "it gave no replies"))
        took, seen, told = self._host.stats.last / 1000, False, ""
        if pictures:
            try:
                seen = try_it.can_see()
                told = " It can look at photos too." if seen else " Photos stay off: this model can't look at them."
            except cloud.Refusal as e:
                told = " Photos stay off: %s." % e
        changes["QR_%s_PICTURES" % name.upper()] = try_it.model if seen else ""
        if not (spare and cloud.chosen(env) in cloud.PROVIDERS):  # One choice for both, made with the main one.
            changes["QR_AI_FACTS"] = "1" if facts else "0"
        changes["QR_AI_FALLBACK" if spare else "QR_AI"] = name
        state = self._apply(changes, "Changed the %s to %s" % ("fallback model" if spare else "AI model", cloud.PROVIDERS[name]["title"]))
        return dict(state, message="Working. It took %.1f seconds.%s" % (took, told))

    def forget_ai(self, name="", **_):
        if name not in cloud.PROVIDERS:
            raise Wrong("There's no such provider.")
        blank = {"QR_%s_%s" % (name.upper(), what): "" for what in ("KEY", "ADMIN_KEY", "MODEL", "ACCOUNT", "URL", "PICTURES")}
        if cloud.chosen(self._env()) == name:
            blank["QR_AI"] = "off"
        if self._env().get("QR_AI_FALLBACK") == name:
            blank["QR_AI_FALLBACK"] = ""
        return self._apply(blank, "Removed %s" % cloud.PROVIDERS[name]["title"])

    # Usage

    def save_limit(self, tokens=0, **_):
        tokens = re.sub(r"[,.\s]", "", str(tokens)) or "0"
        if not tokens.isdigit() or len(tokens) > 12:
            raise Wrong("Enter a whole number of tokens, or leave it empty for no limit.")
        return self._apply({"QR_AI_LIMIT": int(tokens)}, "Changed the monthly limit")

    def save_plan(self, on=False, key="", **_):
        """Whether to ask the provider how much of the plan is used. Some want a second key for that."""
        name, key = cloud.chosen(self._env()), key.strip()
        if name not in cloud.PROVIDERS:
            raise Wrong("Choose a cloud model first.")
        changes = {"QR_AI_USAGE": "1" if on else "0"}
        if on:
            if cloud.PROVIDERS[name]["usage"] == "admin" and key:
                changes["QR_%s_ADMIN_KEY" % name.upper()] = key
            self._plan(dict(self._env(), **changes), name)
        elif cloud.PROVIDERS[name]["usage"] == "admin":
            changes["QR_%s_ADMIN_KEY" % name.upper()] = ""
        self._settings.save(changes)
        return self.state()

    def _plan(self, env, name):
        try:
            return cloud.plan_usage(env, name, self._host.stats)
        except cloud.Refusal as e:
            raise Wrong("%s." % e) from None
        except (KeyError, TypeError, ValueError, AttributeError):
            raise Wrong("%s gave an answer this version doesn't understand." % cloud.PROVIDERS[name]["title"]) from None

    def plan(self, **_):
        env = self._env()
        name = cloud.chosen(env)
        if name not in cloud.PROVIDERS or env.get("QR_AI_USAGE") != "1":
            return {"plan": None}
        return {"plan": self._plan(env, name)}

    def clear_stats(self, **_):
        self._host.stats.clear()
        self._host.note("Cleared the AI usage figures")
        return self.state()

    def download_model(self, url="", spare=False, **_):
        env = self._env()
        model = env.get("OLLAMA_FALLBACK_MODEL" if spare else "OLLAMA_MODEL")
        if url not in listed(env.get("OLLAMA_URLS")) or not model:
            raise Wrong("Save the model first.")
        try:
            self._host.download(url, model)
        except ValueError as e:
            raise Wrong("%s." % e) from None
        return self.state()

    def add_calendar(self, url="", **_):
        url = re.sub(r"^webcal:", "https:", url.strip())
        if not re.fullmatch(r"https?://[^\s,]+", url):
            raise Wrong("Paste the calendar's whole iCal address.")
        now = datetime.now(timezone.utc)
        try:
            found = len(context.ICalendars([url])(now, now + timedelta(days=7)))
        except Exception:  # Not what it says, as that can hold the address.
            raise Wrong("Not added: that address didn't return a calendar.") from None
        have = listed(self._env().get("QR_CALENDARS"))
        if url in have:
            raise Wrong("That calendar is already added.")
        state = self._apply({"QR_CALENDARS": ",".join(have + [url])}, "Added a calendar")
        return dict(state, message="Added. %d event%s in the next week." % (found, "" if found == 1 else "s"))

    def remove_calendar(self, index=-1, **_):
        have = listed(self._env().get("QR_CALENDARS"))
        if not isinstance(index, int) or not 0 <= index < len(have):
            raise Wrong("That calendar is already gone.")
        del have[index]
        return self._apply({"QR_CALENDARS": ",".join(have)}, "Removed a calendar")

    def save_weather(self, mode="", place="", **_):
        # The place that isn't in use is forgotten.
        blank = {"QR_WEATHER": mode, "QR_PLACE": "", "QR_PLACE_NAME": "", "QR_PHONE_PLACE": ""}
        self._host.place_refused = False
        if mode == "off":
            return self._apply(blank, "Turned the weather off")
        if mode == "auto":
            return dict(self._apply(blank, "Set the weather to follow the phone"),
                        message="Saved. Open Quick Reply on your watch, with the Pebble app open on your phone.")
        if mode != "manual" or not place.strip():
            raise Wrong("Enter a town, or latitude and longitude such as 51.5, -0.1")
        try:
            try:
                name, spot = "", "%s,%s" % context.rounded(place)
            except ValueError:
                found = context.find_place(place.strip()[:100])
                if not found:
                    raise Wrong("No town by that name. Check the spelling, or enter latitude and longitude.") from None
                name, spot = found
            today = context.OpenMeteo(lambda: spot)(datetime.now(self._zone()).date())
        except Wrong:
            raise
        except Exception:
            raise Wrong("Not saved: Open-Meteo didn't answer.") from None
        state = self._apply(dict(blank, QR_PLACE=spot, QR_PLACE_NAME=name), "Set the place for the weather")
        return dict(state, message="Saved. Today in %s: %s" % (name or spot, today.text) if today else "Saved.")

    def try_message(self, text="", **_):
        if not text.strip():
            raise Wrong("Type a message to try.")
        ask = suggester(self._env(), stats=self._host.stats)
        if not ask:
            raise Wrong("Set up a model first.")
        why, began = {}, time.monotonic()
        replies = ask("Sam", [Message("try", text.strip()[:400], int(time.time()))], why)
        if not replies and (why.get("problem") or not why.get("kind")):
            raise Wrong("%s." % (why.get("problem") or "No model server answered"))
        return {"replies": replies, "why": why, "ms": int((time.monotonic() - began) * 1000)}

    def save_canned(self, canned=(), **_):
        lines = [re.sub(r"\s+", " ", str(c).replace("|", "/")).strip()[:100] for c in canned][:50]
        lines = [c for c in lines if c]
        if len(lines) > 10:
            raise Wrong("The watch shows up to 10.")
        return self._apply({"QR_CANNED": "|".join(lines)}, "Changed the quick replies")

    # Settings

    def _zone(self):
        name = self._env().get("QR_TIMEZONE")
        return ZoneInfo(name) if name else None

    def save_basics(self, address="", timezone="", **_):
        address, timezone = address.strip().rstrip("/"), timezone.strip()
        if not re.fullmatch(r"(https://)?[A-Za-z0-9.-]+", address):
            raise Wrong("Enter only the address, such as 100.x.y.z, or https://reply.example.com for Cloudflare.")
        try:
            ZoneInfo(timezone)
        except Exception:
            raise Wrong("Enter a time zone such as Europe/London.") from None
        return self._apply({"QR_ADDRESS": address, "QR_TIMEZONE": timezone}, "Changed the settings")

    # Updates

    def _update(self, run):
        try:
            run()
        except ValueError as e:
            raise Wrong("%s." % e) from None
        return self.state()

    def save_updates(self, mode="", **_):
        return self._update(lambda: self._host.updates.choose(mode))

    def check_updates(self, **_):
        return self._update(self._host.updates.check)

    def install_update(self, **_):
        return self._update(self._host.updates.install)

    def update_ended(self, problem="", later=False, **_):
        """From the desktop app."""
        self._host.updates.finished(str(problem), bool(later))
        return {}

    def _confirm(self, password):
        if not self._host.desktop and not self._doors.knows(password):
            raise Wrong("That isn't the current password.", 403)

    def change_password(self, old="", new="", **_):
        self._confirm(old)
        self._doors.choose(new)
        self._host.note("Changed the page's password")
        return {"signed_out": True}


ACTIONS = {name for name in vars(Page) if not name.startswith("_")}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def handler(host):
    doors = Doors(host.settings, host.desktop)
    page = Page(host, doors)

    class Handler(BaseHTTPRequestHandler):
        timeout = 60
        server_version, sys_version = "QuickReply", ""

        def log_message(self, *args):
            pass

        def _send(self, status, data, kind="application/json", cookie=None):
            self.send_response(status)
            for name, value in (("Content-Type", kind), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"),
                                ("Content-Security-Policy", CSP), ("X-Content-Type-Options", "nosniff"),
                                ("Referrer-Policy", "no-referrer")):
                self.send_header(name, value)
            if cookie is not None:
                self.send_header("Set-Cookie", "qr=%s; Path=/; HttpOnly; SameSite=Strict%s" % (cookie, "" if cookie else "; Max-Age=0"))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def _json(self, status, body, cookie=None):
            self._send(status, json.dumps(body).encode(), cookie=cookie)

        def _token(self):
            try:
                found = SimpleCookie(self.headers.get("Cookie", "")).get("qr")
            except CookieError:
                return ""
            return found.value if found else ""

        def _known_name(self):
            # A tunnel pointed at the wrong port would put this page on the internet.
            if self.headers.get("Cf-Ray") and host.settings.all().get("QR_ADMIN_CLOUDFLARE") != "1":
                self._json(403, {"error": "This page doesn't answer through Cloudflare. Point the tunnel at port 8787, not 8788."})
                return False
            if reachable_name(self.headers.get("Host", ""), host.settings):
                return True
            self._json(403, {"error": "Open this page by the server's address, or add its name to QR_ADMIN_NAMES."})
            return False

        def do_GET(self):
            if not self._known_name():
                return
            if self.path == "/api/session":
                return self._json(200, {"set_up": doors.is_set_up(), "desktop": bool(host.desktop), "inside": doors.inside(self._token())})
            if self.path in FILES:
                name, kind = FILES[self.path]
                return self._send(200, pkgutil.get_data("quickreply", "static/" + name), kind)
            self._json(404, {"error": "Not found"})

        do_HEAD = do_GET

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if not 0 <= length <= 20000:
                self.close_connection = True
                return self._json(413, {"error": "Too much"})
            raw = self.rfile.read(length)
            if not self._known_name():
                return
            # Another site can make a browser post here, but can't add this header or hide where it's from.
            origin = self.headers.get("Origin")
            if self.headers.get("X-Quick-Reply") != "1" or (origin and urlsplit(origin).netloc != self.headers.get("Host")):
                return self._json(403, {"error": "Not from this page"})
            name = self.path.removeprefix("/api/")
            try:
                fields = json.loads(raw or b"{}")
                if not isinstance(fields, dict):
                    raise ValueError
                if name == "setup":
                    doors.set_up(str(fields.get("code", "")), str(fields.get("password", "")))
                    return self._json(200, {}, doors.enter())
                if name == "app":  # The desktop app's window, coming in without a password.
                    if not doors.is_app(fields.get("token", "")):
                        raise Wrong("Open this from the Quick Reply app.", 403)
                    return self._json(200, {}, doors.enter())
                if name == "login":
                    if not doors.knows(str(fields.get("password", ""))):
                        host.note("Someone gave the wrong password for this page", bad=True)
                        raise Wrong("That isn't the password.", 403)
                    return self._json(200, {}, doors.enter())
                if not doors.inside(self._token()) and not doors.is_app(self.headers.get("X-Quick-Reply-App", "")):
                    return self._json(401, {"error": "Sign in first"})
                if name == "logout":
                    doors.leave(self._token())
                    return self._json(200, {}, "")
                if name not in ACTIONS:
                    return self._json(404, {"error": "Not found"})
                self._json(200, getattr(page, name)(**fields))
            except Wrong as e:
                self._json(e.status, {"error": str(e)})
            except (ValueError, TypeError, AttributeError):
                self._json(400, {"error": "Something in that form isn't right"})
            except OSError as e:
                self._json(500, {"error": "Couldn't save: %s" % (e.strerror or type(e).__name__)})

    return Handler
