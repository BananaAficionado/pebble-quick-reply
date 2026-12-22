"""The running server: builds the service from the settings, and rebuilds it when they change."""

import json
import threading
import time
import urllib.request
from collections import deque

from . import context
from .demo import Trial
from .secure import Channel
from .service import Service
from .suggest import Ollama

PLACE_LASTS = 3 * 86400  # Better no weather than last week's city.
DEFAULT_CANNED = "Sure thing!|I'll have to have a look|Yes|No|OK, thanks!|On my way|Can't talk now, I'll reply later|Call you soon"


def listed(text, separator=","):
    return [part.strip() for part in (text or "").split(separator) if part.strip()]


def connectors(env):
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
    for name in ("whatsapp", "messenger"):
        if env.get("QR_MATRIX_URL") and env.get("QR_" + name.upper()) == "1":
            from .matrix import Chats
            out.append(Chats(name, env["QR_MATRIX_URL"], env["QR_MATRIX_TOKEN"], env["QR_BRIDGE_SECRET"]))
    return out


def suggester(env, phone_place=lambda: None):
    urls, model = listed(env.get("OLLAMA_URLS")), env.get("OLLAMA_MODEL")
    return Ollama(urls, model, context=context.build(env, phone_place), facts_model=env.get("OLLAMA_FACTS_MODEL")) if urls and model else None


class Host:
    def __init__(self, settings):
        self.settings = settings
        self.started = time.time()
        self.phone_seen = None
        self.replies = 0
        self.place_refused = False  # The phone was asked where it is, and wouldn't say.
        self.pull = None  # A model being downloaded: {"model", "percent", "error"}.
        self._events = deque(maxlen=100)
        self._lock = threading.Lock()
        self._models, self._models_at = [], 0
        self.trial = Trial()
        self.service = None
        self.reload()

    def reload(self):
        """Puts the settings into effect. Raises ValueError, changing nothing, if they can't be."""
        env = self.settings.all()
        channel = Channel(env.get("QR_KEY", "").strip().lower())
        service = Service(connectors(env) + [self.trial], suggester(env, self.phone_place), listed(env.get("QR_CANNED") or DEFAULT_CANNED, "|"),
                          int(env.get("QR_POLL_SECONDS") or 60))
        with self._lock:
            old, self.service, self.channel = self.service, service, channel
            self._models_at = 0
        if old:
            old.stop()
        threading.Thread(target=service.poll_forever, daemon=True).start()
        service.rehearse()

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
