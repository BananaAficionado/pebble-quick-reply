"""The running server: builds the service from the settings, and rebuilds it when they change."""

import ipaddress
import json
import os
import socket
import threading
import time
import urllib.request
from collections import deque

from . import cloud, context
from .chats import added
from .demo import Trial
from .fallback import Fallback
from .secure import Channel
from .service import Service
from .stats import Stats
from .suggest import Ollama
from .updates import Updates

PLACE_LASTS = 3 * 86400  # Better no weather than last week's city.
DEFAULT_CANNED = "Sure thing!|I'll have to have a look|Yes|No|OK, thanks!|On my way|Can't talk now, I'll reply later|Call you soon"
ASK_FIRST = {"slack": "Slack", "telegram": "Telegram"}  # No model sees these until you say so on the page.


def listed(text, separator=","):
    return [part.strip() for part in (text or "").split(separator) if part.strip()]


def may_suggest(env, name):
    """Whether a model may see what's in a service. Some are left out until that's chosen."""
    return name not in ASK_FIRST or env.get("QR_%s_AI" % name.upper()) == "1"


def connectors(env, folder=None):
    out = []
    if env.get("QR_DEMO") == "1":
        from .demo import Demo
        out.append(Demo())
    if env.get("GMAIL_ADDRESS") and env.get("GMAIL_APP_PASSWORD"):
        from .gmail import Gmail
        out.append(Gmail(env["GMAIL_ADDRESS"], env["GMAIL_APP_PASSWORD"]))
    if env.get("BLUEBUBBLES_URL") and env.get("BLUEBUBBLES_PASSWORD"):
        from .imessage import IMessage
        out.append(IMessage(env["BLUEBUBBLES_URL"], env["BLUEBUBBLES_PASSWORD"], env.get("QR_FILTERED") == "1"))
    if env.get("SLACK_APP_TOKEN") and env.get("SLACK_USER_TOKEN"):
        from . import slack
        out.append(slack.Slack(env["SLACK_APP_TOKEN"], env["SLACK_USER_TOKEN"], slack.kept(folder), may_suggest(env, "slack")))
    for name in added(env):
        if env.get("QR_MATRIX_URL") and env.get("QR_" + name.upper()) == "1":
            from .matrix import Archive, Chats, Sizes
            kept = os.path.join(folder, "chats", name, name + ".db") if folder else None
            # Where the photos are, to delete those that disappear.
            more = {"files": os.path.join(folder, "chats", "matrix", "media") if folder else None, "suggest": may_suggest(env, name)}
            if kept and name == "whatsapp":
                more["archive"] = Archive(kept)
            elif kept and name == "telegram":
                more["sizes"] = Sizes(kept)
            elif name == "discord":
                from .discord import Discord, News
                more.update(bridge=Discord(name, env["QR_BRIDGE_SECRET"]), news=News(kept) if kept else None)
            out.append(Chats(name, env["QR_MATRIX_URL"], env["QR_MATRIX_TOKEN"], env["QR_BRIDGE_SECRET"], **more))
    return out


def fallback(env):
    """Which kind of model steps in when the chosen one fails, or "" for none. It can't be the same one again."""
    kind, first = env.get("QR_AI_FALLBACK", ""), cloud.chosen(env)
    if first == "off" or kind not in ("ollama", *cloud.PROVIDERS):
        return ""
    return "" if kind == first and (kind != "ollama" or env.get("OLLAMA_FALLBACK_MODEL") == env.get("OLLAMA_MODEL")) else kind


def suggester(env, phone_place=lambda: None, stats=None, note=None):
    """Whatever suggests replies, or None if that's off or not set up."""
    kind = cloud.chosen(env)
    if kind == "off":
        return None
    known = context.build(env, phone_place)

    def made(kind, setting):
        if kind == "ollama":
            urls, model = listed(env.get("OLLAMA_URLS")), env.get("OLLAMA_%sMODEL" % setting)
            return Ollama(urls, model, context=known, facts_model=env.get("OLLAMA_FACTS_MODEL"),
                          stats=stats, pictures=env.get("OLLAMA_%sPICTURES" % setting) == model) if urls and model else None
        place = cloud.account(env, kind)
        return cloud.Cloud(place, known, env.get("QR_AI_FACTS") == "1", stats, int(env.get("QR_AI_LIMIT") or 0),
                           note=note) if place and place["model"] else None

    first = made(kind, "")
    second = made(fallback(env), "FALLBACK_") if first and fallback(env) else None
    return Fallback(first, second, note) if second else first


def own_address(towards):
    """This computer's address on the way to another. Nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect((towards, 9))
            return ipaddress.ip_address(s.getsockname()[0])
        except OSError:
            return None


def addresses():
    """Where a phone could reach this computer: over Tailscale, and on the home network."""
    tailscale, home = own_address("100.100.100.100"), own_address("192.0.2.1")
    tailscale = tailscale if tailscale and tailscale in ipaddress.ip_network("100.64.0.0/10") else None
    if home and (home == tailscale or home.is_loopback or not home.is_private):
        home = None
    return {"tailscale": str(tailscale or ""), "home": str(home or "")}


class Host:
    def __init__(self, settings, desktop=None, **app):
        self.settings = settings
        self.desktop = desktop  # What the desktop app proves itself with. None on a server.
        self.stats = Stats(settings.folder and os.path.join(settings.folder, "stats.json"))
        self.started = time.time()
        self.phone_seen = None
        self.replies = 0
        self.place_refused = False  # The phone was asked where it is, and wouldn't say.
        self.pull = None  # A model being downloaded: {"model", "percent", "error"}.
        self._events = deque(maxlen=100)
        self._lock = threading.Lock()
        self._models, self._models_at = [], 0
        self.trial = Trial()
        self.updates = Updates(self, **app)
        self.service = None
        self.reload()

    def reload(self):
        """Puts the settings into effect. Raises ValueError, changing nothing, if they can't be."""
        env = self.settings.all()
        channel = Channel(env.get("QR_KEY", "").strip().lower())
        # The connectors come last: one that keeps a connection open must not be left behind if the rest can't be used.
        model, canned, pause = suggester(env, self.phone_place, self.stats, self.note), listed(env.get("QR_CANNED") or DEFAULT_CANNED, "|"), int(env.get("QR_POLL_SECONDS") or 60)
        service = Service(connectors(env, self.settings.folder) + [self.trial], model, canned, pause)
        with self._lock:
            old, self.service, self.channel = self.service, service, channel
            self._models_at = 0
        if old:
            old.stop()
        threading.Thread(target=service.poll_forever, daemon=True).start()
        service.rehearse()

    @property
    def model_problem(self):
        """Why the latest message got no suggestions, if that's known."""
        return getattr(self.service.suggester, "problem", "")

    def note(self, text, bad=False):
        """Remembers that something happened. Never who wrote, or what."""
        with self._lock:
            last = self._events[-1] if self._events else None
            if last and last["text"] == text:
                last.update(t=int(time.time()), times=last["times"] + 1)
            else:
                self._events.append({"t": int(time.time()), "text": text, "bad": bad, "times": 1})

    def events(self):
        with self._lock:
            return [dict(e) for e in reversed(self._events)]

    def send_test(self):
        self.trial.arrive()
        self.service.refresh()
        self.note("Sent a test message")

    @property
    def locating(self):
        return context.weather_mode(self.settings.all()) == "auto"

    def phone_place(self):
        """Roughly where the phone last said it was, or None."""
        place, _, at = self.settings.all().get("QR_PHONE_PLACE", "").rpartition(",")
        return place if place and time.time() - int(at) < PLACE_LASTS else None

    def phone_moved(self, place):
        """The phone says where it is, or gives an empty place if it can't or may not.

        iPhones only say while the Pebble app is on screen, so the last answer is kept. Only the last.
        """
        if not self.locating:
            return
        self.place_refused = not place
        if place:
            place = "%s,%s" % context.rounded(place)
            self.settings.save({"QR_PHONE_PLACE": "%s,%d" % (place, time.time())})

    def phone_asked(self):
        if not self.phone_seen or time.time() - self.phone_seen > 600:
            self.note("The phone connected")
        self.phone_seen = time.time()

    def models(self):
        """Each model server: whether it answers, and which models it has."""
        with self._lock:
            if time.monotonic() - self._models_at < 5 and self._models_at:
                return self._models
        out = []
        for url in listed(self.settings.all().get("OLLAMA_URLS")):
            try:
                with urllib.request.urlopen(url.rstrip("/") + "/api/tags", timeout=1.5) as r:
                    out.append({"url": url, "up": True, "models": sorted(m["name"] for m in json.load(r)["models"])})
            except (OSError, ValueError, KeyError, TypeError):
                out.append({"url": url, "up": False, "models": []})
        with self._lock:
            self._models, self._models_at = out, time.monotonic()
        return out

    def download(self, url, model):
        """Has a model server fetch a model, which takes minutes."""
        if self.pull and not self.pull.get("error"):
            raise ValueError("Already downloading %s" % self.pull["model"])
        Ollama([url], model)  # Refuses one that would run in Ollama's cloud.
        state = self.pull = {"model": model, "percent": 0}

        def run():
            try:
                request = urllib.request.Request(url.rstrip("/") + "/api/pull", headers={"Content-Type": "application/json"},
                                                 data=json.dumps({"model": model}).encode())
                with urllib.request.urlopen(request, timeout=120) as r:
                    for line in r:
                        step = json.loads(line)
                        if step.get("error"):
                            raise ValueError(step["error"])
                        if step.get("total"):
                            state["percent"] = int(100 * step.get("completed", 0) / step["total"])
                self.pull = None
                self.note("Downloaded %s" % model)
            except (OSError, ValueError) as e:
                state["error"] = str(e)[:200] or "The download stopped"
                self.note("Couldn't download %s" % model, bad=True)
            self._models_at = 0
        threading.Thread(target=run, daemon=True).start()
