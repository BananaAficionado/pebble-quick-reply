"""Joins the connectors and the model. Holds messages in memory only."""

import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import replace

from . import guard
from .model import Message, Offline, Uncertain, told
from .pictures import MOST_DESCRIBED
from .thumbs import thumbnail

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
        self._read_to = {}  # And which message that was, as what was said last can also be a reaction.
        self._readers = ThreadPoolExecutor(12)  # One for each service, so that none waits for another.
        self._model = ThreadPoolExecutor(1)
        self._opened = ThreadPoolExecutor(2)  # For opened messages when there's a fallback, so none waits behind another.
        self._early = set()  # Which suggestions were asked for ahead, without a fallback.
        self._looker = ThreadPoolExecutor(2)
        self._descriptions = OrderedDict()  # What photos show. In memory only, as messages are.
        self._thumbs, self._shrinking = OrderedDict(), threading.Lock()
        self._seen = OrderedDict()  # Conversations that were looked at, so one can be answered after what it said has disappeared.
        self._latest = {}  # The last message of each conversation that was read, which can say more than the list does.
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
        for c in self._connectors.values():
            if hasattr(c, "stop"):
                c.stop()
        self._readers.shutdown(wait=False)
        self._model.shutdown(wait=False)
        self._looker.shutdown(wait=False)
        self._opened.shutdown(wait=False)

    def _forget(self):
        """Drops what's kept of messages that have disappeared."""
        with self._lock:
            now = time.time()
            self._latest = {chat: m for chat, m in self._latest.items() if not 0 < m.until <= now}
            if any(0 < t.until <= now for t in self._known.values()):
                self._known, self._listed_at = {}, 0

    def threads(self, max_age=10):
        self._forget()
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
            thread = self._seen.get(thread_id)
        if thread is None:
            raise KeyError(thread_id)
        return thread

    def messages(self, thread):
        messages = self._connectors[thread.service].messages(thread)
        with self._lock:
            if thread.until:
                self._seen[thread.id] = replace(thread, preview="", until=0)
                while len(self._seen) > 20:
                    self._seen.popitem(last=False)
            if messages:
                self._latest[thread.id] = messages[-1]
        return messages

    # Photos, for a watch that wants to be told what they show

    @property
    def sees(self):
        """Whether photos may go to the model, and it can look at them."""
        return bool(getattr(self._suggester, "pictures", False))

    def _may_think(self, thread):
        """Whether a model may see what's in a conversation. A connector can say no for all of its own."""
        return self._suggester is not None and getattr(self._connectors[thread.service], "suggest", True)

    def look(self, thread, messages, only=None):
        """Has the model describe the newest photos from others, once each, or `only` the one with that ID."""
        if not self.sees or not self._may_think(thread):
            return []
        held, jobs = guard.withheld(messages), []
        held |= guard.beside(messages, held)
        for m in [m for m in messages if m.picture and not m.me and only in (None, m.id)][-MOST_DESCRIBED:]:
            if m.id in held:
                continue
            with self._lock:
                job = self._descriptions.get((thread.id, m.id))
                if job is None or (job.done() and (job.exception() or not job.result())):
                    job = self._descriptions[thread.id, m.id] = self._looker.submit(self._suggester.describe, m)
                    while len(self._descriptions) > 200:
                        self._descriptions.popitem(last=False)
                jobs.append(job)
        return jobs

    def thumbnail(self, thread, message_id, width, height, number=None):
        """A photo small enough for the watch, or nothing. No model sees it. `number` says which, if the message has several."""
        width, height = min(max(width, 16), 200), min(max(height, 16), 200)
        key = (thread.id, message_id, number, width, height)
        with self._shrinking:  # One at a time, as a whole photo takes a lot of memory.
            if key not in self._thumbs:
                message = next((m for m in self.messages(thread) if m.id == message_id), None)
                fetch = message and message.photo(number)
                try:
                    small = thumbnail(fetch(), width, height) if fetch else b""
                    if message and message.until:
                        return small
                    self._thumbs[key] = small
                except Exception as e:  # Not what it says, as that can hold an address with a password.
                    print("thumbnail: %s" % type(e).__name__, flush=True)
                    return b""
                while len(self._thumbs) > 60:
                    self._thumbs.popitem(last=False)
            return self._thumbs[key]

    def _description(self, thread, message_id):
        with self._lock:
            job = self._descriptions.get((thread.id, message_id))
        return job.result() if job and job.done() and not job.exception() else ""

    def shown(self, thread, message, describe=False):
        """What the watch shows for a message. For a photo: who sent it and, if wanted and known by now, what it shows."""
        who = "You" if message.me else message.who or ("" if thread.group else thread.name.split(" ")[0])
        return told(message.text, who, self._description(thread, message.id) if describe else "", message.photos) or message.text

    def preview(self, thread, describe=False):
        last = self._latest.get(thread.id)
        if not last or last.id != thread.last_id:
            last = Message(thread.last_id, thread.preview, thread.ts, thread.last_me, thread.last_who)
        text = self.shown(thread, last, describe)
        if text != last.text:
            return text.replace("\n", " \u00b7 ")
        return ("You: " if last.me else "") + text

    def mark_read(self, thread, message="", key=""):
        """Read on the watch, up to `message`. The `key` is from when it was shown, as more may have been said since."""
        if key in ("", thread.key):
            self._read[thread.id] = thread.last_id
        if message:
            self._read_to[thread.id] = message

    def waiting(self, thread, messages):
        """How many of a conversation's latest messages nobody has read or answered. The newest always counts."""
        count = 0
        for m in reversed(messages):
            if m.me or m.read or m.id == self._read_to.get(thread.id):
                break
            count += 1
        return max(1, min(count, thread.waiting or count))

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
                    messages = self.messages(t)
                    message = next((m for m in reversed(messages) if not m.me), None)
                    if message:
                        if self._wants_reply(t):
                            self._job(t)  # Started now, to be ready when Reply is pressed.
                        return replace(t, waiting=self.waiting(t, messages)), message
            pause = next(pauses, 3)
            if time.monotonic() + pause > until:
                return None, None
            time.sleep(pause)

    def _job(self, thread, ahead=False):
        """The suggestions for a conversation, asked for once. `ahead` is before anybody has opened the message."""
        key, early = (thread.id, thread.last_id), getattr(self._suggester, "ahead", None)
        with self._lock:
            job = self._suggestions.get(key)
            if key in self._early and not ahead:
                self._early.discard(key)
                if not (job.done() and not job.exception() and job.result()):
                    # That went without the fallback, which now gets its turn.
                    begun = job
                    job = self._suggestions[key] = self._opened.submit(lambda: self._suggester(thread.name, self.messages(thread), begun=begun))
            elif job is None or (job.done() and (job.exception() or not job.result())):
                ask = early if ahead and early else self._suggester
                job = self._suggestions[key] = (self._opened if early and not ahead else self._model).submit(lambda: ask(thread.name, self.messages(thread)))
                if ahead and early:
                    self._early.add(key)
            while len(self._suggestions) > 40:
                self._early.discard(self._suggestions.popitem(last=False)[0])
            return job

    def rehearse(self):
        """Has the model read its instructions for each kind of message once. A slow machine takes half a
        minute over that the first time, and seconds from then on."""
        if getattr(self._suggester, "costs", False):
            return
        if hasattr(self._suggester, "warm"):
            self._model.submit(self._suggester.warm)
        for text in REHEARSAL if self._suggester else ():
            self._model.submit(getattr(self._suggester, "ahead", self._suggester), "Sam", [Message("rehearsal", t, 0) for t in text.split("|")], None, False)

    def _wants_reply(self, thread):
        return (self._may_think(thread) and thread.can_reply and not thread.last_me
                and (thread.id, thread.last_id) not in self._answered)

    def suggestions(self, thread, wait=None):
        if not self._wants_reply(thread):
            return []
        try:
            return self._job(thread).result(timeout=wait or getattr(self._suggester, "wait", 25))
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
            with self._lock:
                last = self._latest.get(thread.id)
            self.mark_read(thread, last.id if last else "")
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
                        self._job(t, ahead=True)
            except Exception as e:
                print("poll: %s" % type(e).__name__, flush=True)
            self._stopped.wait(self._poll_seconds)
