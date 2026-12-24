"""A second model, for when the first one fails or takes too long."""

import queue
import threading
import time

from .suggest import waiting_for

PATIENCE = 15  # Seconds the first one has to itself.
READY = 5  # When a fallback at home starts loading its model, which can take as long as answering.
LONGEST = 40  # Seconds until both are given up on. The phone waits a little longer.


class Fallback:
    wait = LONGEST + 5

    def __init__(self, first, second, note=None):
        self.first, self.second, self._note = first, second, note
        first.quiet = second.quiet = True  # What went wrong is told here, once it's known how it ended.
        self.costs = first.costs
        self.problem = ""  # Why the latest message got no replies.
        self.used = ""  # Why the latest message was answered by the second one.
        if hasattr(first, "warm"):
            self.warm = first.warm

    @property
    def pictures(self):
        return self.first.pictures

    def ahead(self, *args):
        """Before anybody has opened the message. Only the first one works then: the second may be a company's."""
        return self.first(*args)

    def describe(self, message):
        """Only photos that the first may look at, and only if it then says nothing."""
        return self.first.describe(message) or (self.second.describe(message) if self.second.pictures else "")

    def __call__(self, thread_name, messages, why=None, count=True, begun=None):
        """Up to three replies. `begun` is what the first one is already doing, if it worked ahead."""
        why = {} if why is None else why
        if not waiting_for(messages, why):
            return []  # Nothing to answer, or nothing that a model may see.
        answers, began, failed = queue.Queue(), time.monotonic(), {}

        def ask(model):
            def run():
                told, replies = {}, []
                try:
                    replies = begun.result(LONGEST) if begun and model is self.first else model(thread_name, messages, told, count)
                except Exception as e:
                    print("suggest: %s" % type(e).__name__, flush=True)
                answers.put((model, replies, told))
            threading.Thread(target=run, daemon=True).start()

        def next_until(seconds):
            try:
                return answers.get(timeout=max(0, began + seconds - time.monotonic()))
            except queue.Empty:
                return None

        ask(self.first)
        got = next_until(READY)
        if not got and hasattr(self.second, "warm"):
            threading.Thread(target=self.second.warm, daemon=True).start()
        got = got or next_until(PATIENCE)
        if not (got and got[1]):
            ask(self.second)
        slow = not got
        while True:
            if got and got[1]:
                break
            if got:
                failed[got[0]] = got[2].get("problem") or "%s gave no usable replies" % got[0].title
            if len(failed) == 2:
                break
            got = next_until(LONGEST)
            if not got:
                break
        reason = failed.get(self.first) or ("%s took over %d seconds" % (self.first.title, PATIENCE) if slow else "")
        if not got or not got[1]:
            self.used, self.problem = "", "%s, and the fallback failed too: %s" % (reason, failed.get(self.second) or "%s took too long" % self.second.title)
            why.update(problem=self.problem)
            if self._note:
                self._note("No suggestions: %s" % self.problem, bad=True)
            return []
        why.update(got[2])
        self.problem, self.used = "", reason if got[0] is self.second else ""
        if self.used:
            why.update(fallback=self.used)
            if self._note:
                self._note("Used the fallback model: %s" % self.used)
        return got[1]
