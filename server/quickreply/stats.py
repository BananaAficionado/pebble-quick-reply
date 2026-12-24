"""How the AI model is doing: counts, times and tokens for each day. Never a message, a reply or a name."""

import json
import os
import threading
from datetime import datetime, timedelta, timezone

KEEP_DAYS = 92
SUMS = ("n", "failed", "calls", "ms", "in", "out", "cost", "neurons")


def today():
    """In UTC, as the providers' own days and months are."""
    return datetime.now(timezone.utc).date()


def blank():
    return dict.fromkeys(SUMS, 0) | {"ms_min": None, "ms_max": None, "tokens_min": None, "tokens_max": None}


def least(a, b):
    return b if a is None else a if b is None else min(a, b)


def most(a, b):
    return b if a is None else a if b is None else max(a, b)


def merged(rows):
    out = blank()
    for row in rows:
        for k in SUMS:
            out[k] += row.get(k) or 0
        for k in ("ms_min", "tokens_min"):
            out[k] = least(out[k], row.get(k))
        for k in ("ms_max", "tokens_max"):
            out[k] = most(out[k], row.get(k))
    return out


class Stats:
    def __init__(self, path=None, day=today):
        self._path, self._day = path, day
        self._lock = threading.Lock()
        self.last = 0  # How long the latest one took, in milliseconds.
        self._days = self._read()

    def _read(self):
        try:
            with open(self._path, encoding="utf-8") as f:
                days = json.load(f)["days"]
            return {d: {m: blank() | {k: v for k, v in row.items() if k in blank() and isinstance(v, (int, float, type(None)))}
                        for m, row in models.items()} for d, models in days.items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {}  # Only numbers are lost.

    def _write(self):
        if not self._path:
            return
        try:
            new = self._path + ".new"
            with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                json.dump({"days": self._days}, f, separators=(",", ":"))
            os.replace(new, self._path)
        except OSError as e:
            print("stats: %s" % type(e).__name__, flush=True)

    def add(self, provider, model, ok, ms=0, tokens_in=0, tokens_out=0, calls=1, cost=0, neurons=0):
        """One message answered, or not, by a model. It may have taken more than one call. With None for `ok` it was
        something else, such as describing a photo: only what it used counts."""
        tokens = tokens_in + tokens_out
        row = {"n": int(ok is True), "failed": int(ok is False), "calls": calls, "ms": ms if ok else 0, "in": tokens_in, "out": tokens_out,
               "cost": cost, "neurons": neurons, "ms_min": ms if ok else None, "ms_max": ms if ok else None,
               "tokens_min": tokens if ok and tokens else None, "tokens_max": tokens if ok and tokens else None}
        with self._lock:
            self.last, day = self.last if ok is None else ms, self._day()
            models = self._days.setdefault(day.isoformat(), {})
            name = "%s|%s" % (provider, model)
            models[name] = merged([models.get(name, blank()), row])
            for old in [d for d in self._days if d <= (day - timedelta(days=KEEP_DAYS)).isoformat()]:
                del self._days[old]
            self._write()

    def clear(self):
        with self._lock:
            self._days = {}
            self._write()

    def _rows(self, since, provider=None):
        return [(d, name, row) for d, models in self._days.items() if d >= since for name, row in models.items()
                if not provider or name.partition("|")[0] == provider]

    def total(self, since, provider=None):
        with self._lock:
            return merged(row for _, _, row in self._rows(since.isoformat(), provider))

    def month(self, provider):
        """What a provider has done for Quick Reply this calendar month."""
        return self.total(self._day().replace(day=1), provider)

    def summary(self):
        """For the page: totals and models for each length of time, and each of the last 30 days."""
        day, out = self._day(), {"periods": {}, "daily": []}
        with self._lock:
            for days in (1, 7, 30, 90):
                rows = self._rows((day - timedelta(days=days - 1)).isoformat())
                models = {}
                for _, name, row in rows:
                    models.setdefault(name, []).append(row)
                out["periods"][str(days)] = {"total": merged(r for _, _, r in rows), "models": sorted(
                    ({"provider": n.partition("|")[0], "model": n.partition("|")[2], **merged(rs)} for n, rs in models.items()),
                    key=lambda m: -(m["n"] + m["failed"]))}
            for ago in range(29, -1, -1):
                d = (day - timedelta(days=ago)).isoformat()
                row = merged(self._days.get(d, {}).values())
                out["daily"].append({"day": d, "n": row["n"], "tokens": row["in"] + row["out"]})
        return out
