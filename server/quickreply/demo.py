"""Made-up conversations, for the emulator and for trying the watch app without any accounts."""

import itertools
import threading
import time

from .model import Message, Thread


ARRIVING = (
    ("sam", "Are you free for dinner tonight?"),
    ("mum", "What time does your flight get in?"),
    ("team", "Want to go for a hike on Saturday?"),
    ("sam", "Did you want the spicy one or the mild one?"),
    ("mum", "Thanks so much for fixing my laptop!"),
    ("sam", "I didn't get the job"),
    ("team", "Is it going to rain on Saturday?"),
    ("sam", "Why didn't you call me back yesterday?"),
    ("mum", "What are you up to this weekend?"),
    ("team", "Can anyone bring a spare tent?"),
)


class Trial:
    """One made-up message, sent on request to try everything out. The answer goes nowhere."""

    name, LASTS = "test", 600

    def __init__(self):
        self._lock = threading.Lock()
        self._count, self._messages = 0, []
        self.sent_at, self.step = 0, ""  # How far it got: sent, shown, answered or closed.
        self._opening = ""  # Which opening of the watch app showed it.

    def arrive(self):
        with self._lock:
            self._count += 1
            self.sent_at, self.step, self._opening = int(time.time()), "sent", ""
            self._messages = [Message("test%d" % self._count, "This is a test. Did it reach your watch?", self.sent_at, who="Test")]

    def reached(self, step, opening=""):
        self._opening = self._opening or opening
        if self.step in ("sent", "shown"):
            self.step = step

    def closed(self, opening):
        """Removes it once the watch app that showed it has closed, which the next opening gives away."""
        with self._lock:
            if not (self._messages and opening and self._opening and opening != self._opening):
                return False
            self._messages = []
            if self.step != "answered":
                self.step = "closed"
            return True

    def threads(self):
        with self._lock:
            if not self._messages or time.time() - self.sent_at > self.LASTS:
                return []
            last = self._messages[-1]
            return [Thread(self.name, "test%d" % self._count, "Test message", last.text, last.ts, last.id, last.me, unread=not last.me)]

    def messages(self, thread):
        with self._lock:
            return list(self._messages)

    def send(self, thread, text):
        with self._lock:
            self._messages.append(Message("answer%d" % self._count, text, int(time.time()), True))
        self.reached("answered")


class Demo:
    name = "demo"

    def __init__(self):
        now = int(time.time())
        self._lock = threading.Lock()
        self._arriving = itertools.cycle(ARRIVING)
        self._arrived = float("-inf")
        self._threads = {
            "sam": ("Sam Lee", [
                (False, "Hey, are we still on for tonight?", 1500),
                (True, "Yep! What time were you thinking?", 1380),
                (False, "Maybe 7? There's a new ramen place on Smith St", 600),
                (False, "Want me to book a table for 4?", 120),
            ]),
            "mum": ("Mum", [
                (True, "Landed safely", 90000),
                (False, "Wonderful! Call me when you get a chance, no rush at all. Dad says hi and "
                        "wants to know if you found the charger he packed.", 5400),
            ]),
            "team": ("Weekend Hike", [
                (False, "Forecast looks good for Saturday", 9000),
                (False, "Who's driving?", 8400),
            ]),
        }
        self._data = {
            key: (name, [Message("%s%d" % (key, i), text, now - ago, me, "" if me else name.split()[0])
                         for i, (me, text, ago) in enumerate(rows)])
            for key, (name, rows) in self._threads.items()
        }

    def opened(self):
        """Any real notification can open the popup, so there's always a made-up one to show."""
        if time.monotonic() - self._arrived > 10:
            self.arrive()

    def arrive(self):
        key, text = next(self._arriving)
        with self._lock:
            self._arrived = time.monotonic()
            name, msgs = self._data[key]
            msgs.append(Message("%s%d" % (key, len(msgs)), text, int(time.time()), False, name.split()[0]))

    def threads(self):
        with self._lock:
            return [Thread(self.name, key, name, msgs[-1].text, msgs[-1].ts, msgs[-1].id,
                           msgs[-1].me, unread=not msgs[-1].me)
                    for key, (name, msgs) in self._data.items()]

    def messages(self, thread):
        with self._lock:
            return list(self._data[thread.raw_id][1])

    def send(self, thread, text):
        with self._lock:
            msgs = self._data[thread.raw_id][1]
            msgs.append(Message("%s%d" % (thread.raw_id, len(msgs)), text, int(time.time()), True))
