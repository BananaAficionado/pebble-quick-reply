"""Joins the connectors and the model. Holds messages in memory only."""

import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from .model import Message, Offline, Uncertain

REHEARSAL = ("Can you pick up milk on the way home?", "I didn't get the job", "Did you want the red one or the blue one?",
             "What time does it start?", "I got the job!", "How was your weekend?", "Running ten minutes late",
             "Can you get milk?|Did you book the vet?")


class Service:
    def __init__(self, connectors, suggester=None, canned=(), poll_seconds=60):
        self._connectors = {c.name: c for c in connectors}
        self._suggester = suggester
        self.canned = list(canned)
        self._poll_seconds = poll_seconds
        self._lock = threading.Lock()
        self._known = {}
        self._offline = []
        self._listed_at = 0
        self._suggestions = OrderedDict()
        self._sent = OrderedDict()
        self._answered = set()  # A sent email isn't in the inbox, so Gmail can't tell us.
        self._read = {}  # What had been said in each conversation when a watch last opened it.
        self._readers = ThreadPoolExecutor(8)
        self._model = ThreadPoolExecutor(1)
        self._stopped = threading.Event()
        self.errors = {}  # What is wrong with each connector that isn't answering.

    @property
    def suggester(self):
        return self._suggester

    @property
    def names(self):
        return list(self._connectors)

    def stop(self):
        """For when another takes over. Lets what is under way finish."""
        self._stopped.set()
        self._readers.shutdown(wait=False)
        self._model.shutdown(wait=False)

    def threads(self, max_age=10):
        with self._lock:
            fresh = time.monotonic() - self._listed_at < max_age and self._listed_at
        if not fresh:
            jobs = {name: self._readers.submit(c.threads) for name, c in self._connectors.items()}
            found, offline, errors = {}, [], {}
            for name, job in jobs.items():
                try:
                    found.update((t.id, t) for t in job.result(timeout=20))
                except (Offline, Uncertain, FutureTimeout) as e:
                    offline.append(name)
                    errors[name] = str(e) or "took too long to answer"
                except Exception as e:  # One broken connector must not hide the others.
                    print("%s: %s while listing" % (name, type(e).__name__), flush=True)
                    offline.append(name)
                    errors[name] = "an unexpected answer (%s)" % type(e).__name__
            with self._lock:
                self._known, self._offline, self._listed_at = found, offline, time.monotonic()
                self.errors = errors
        with self._lock:
            return sorted(self._known.values(), key=lambda t: -t.ts), list(self._offline)

    def thread(self, thread_id):
        with self._lock:
            thread = self._known.get(thread_id)
        if thread is None:
            self.threads(max_age=0)
            with self._lock:
                thread = self._known.get(thread_id)
        if thread is None:
            raise KeyError(thread_id)
        return thread

    def messages(self, thread):
        return self._connectors[thread.service].messages(thread)

    def mark_read(self, thread):
        self._read[thread.id] = thread.last_id

    def unread(self, thread):
        return thread.unread and self._read.get(thread.id) != thread.last_id and (thread.id, thread.last_id) not in self._answered

    def refresh(self):
        """Looks at every service again the next time anyone asks."""
        with self._lock:
            self._listed_at = 0

    def opened(self):
        """Someone's watch just opened the popup."""
        for c in self._connectors.values():
            if hasattr(c, "opened"):
                c.opened()
                with self._lock:
                    self._listed_at = 0

    def arrive(self):
        """Brings the next made-up message, if there are any."""
        demo = self._connectors.get("demo")
        if demo:
            demo.arrive()
            with self._lock:
                self._listed_at = 0
        return bool(demo)

    def newest(self, seen, wait=0, fresh_seconds=600, archived=False):
        """The latest incoming message not in `seen`, waiting up to `wait` seconds for one.

        The phone is told about a message by the app it came from, so we can be asked for it
        moments before we can see it.
        """
        until = time.monotonic() + wait
        # Quick looks first, while someone watches the popup open, then gentler on the services.
        pauses = iter((0.3, 0.3, 0.5, 0.5, 1, 1))
        while True:
            threads, _ = self.threads(max_age=0.2)
            for t in threads:
                if (archived or not t.archived) and not t.last_me and t.key not in seen and time.time() - t.ts < fresh_seconds:
                    message = next((m for m in reversed(self.messages(t)) if not m.me), None)
                    if message:
                        if self._wants_reply(t):
                            self._job(t)  # Started now, to be ready when Reply is pressed.
                        return t, message
            pause = next(pauses, 3)
            if time.monotonic() + pause > until:
                return None, None
            time.sleep(pause)

    def _job(self, thread):
        key = (thread.id, thread.last_id)
        with self._lock:
            job = self._suggestions.get(key)
            if job is None or (job.done() and (job.exception() or not job.result())):
                job = self._model.submit(
                    lambda: self._suggester(thread.name, self.messages(thread)))
                self._suggestions[key] = job
                while len(self._suggestions) > 40:
                    self._suggestions.popitem(last=False)
            return job

    def rehearse(self):
        """Has the model read its instructions for each kind of message once. A slow machine takes half a
        minute over that the first time, and seconds from then on."""
        if getattr(self._suggester, "costs", False):
            return
        if hasattr(self._suggester, "warm"):
            self._model.submit(self._suggester.warm)
        for text in REHEARSAL if self._suggester else ():
            self._model.submit(self._suggester, "Sam", [Message("rehearsal", t, 0) for t in text.split("|")], None, False)

    def _wants_reply(self, thread):
        return (self._suggester is not None and thread.can_reply and not thread.last_me
                and (thread.id, thread.last_id) not in self._answered)

    def suggestions(self, thread, wait=25):
        if not self._wants_reply(thread):
            return []
        try:
            return self._job(thread).result(timeout=wait)
        except Exception:  # Canned replies still work without the model.
            return []

    def reply(self, thread, text, nonce):
        """Sends once per nonce: a repeat gets the first attempt's outcome."""
        with self._lock:
            entry = self._sent.get(nonce)
            first = entry is None
            if first:
                entry = self._sent[nonce] = {"done": threading.Event(), "result": None}
                while len(self._sent) > 200:
                    self._sent.popitem(last=False)
        if not first:
            entry["done"].wait(40)
            return entry["result"] or ("uncertain", "Still sending")
        try:
            self._connectors[thread.service].send(thread, text)
            entry["result"] = ("sent", "")
            self._answered.add((thread.id, thread.last_id))
        except Offline as e:
            entry["result"] = ("failed", str(e))
        except Exception as e:
            entry["result"] = ("uncertain", str(e) if isinstance(e, Uncertain) else "Unexpected error")
        finally:
            entry["done"].set()
            with self._lock:
                self._listed_at = 0
        return entry["result"]

    def poll_forever(self):
        """Drafts suggestions as messages arrive, so they are ready when the watch asks. A model that's
        paid for waits until a message opens on the watch."""
        ahead = not getattr(self._suggester, "costs", False)
        while not self._stopped.is_set():
            try:
                threads, _ = self.threads(max_age=0)
                for t in [t for t in threads if ahead and not t.archived and time.time() - t.ts < 3600][:3]:
                    if self._wants_reply(t):
                        self._job(t)
            except Exception as e:
                print("poll: %s" % type(e).__name__, flush=True)
            self._stopped.wait(self._poll_seconds)
