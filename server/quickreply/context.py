"""What the server knows that may help answer a message: your calendar and the weather.

Code, not the model, decides what is relevant, because a small model mentions whatever it is shown.
A message about neither gets nothing.
"""

import json
import re
import ssl
import threading
import time
import urllib.request
from urllib.parse import quote
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import certifi

DAY_NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
DAY = re.compile(r"\b(today|tonight|tomorrow|tmrw|weekend|%s)\b" % "|".join(DAY_NAMES), re.I)
PERIODS = {"breakfast": (7, 10), "brunch": (10, 13), "morning": (8, 12), "lunch": (12, 14), "afternoon": (13, 17),
           "dinner": (18, 21), "evening": (18, 22), "tonight": (18, 22), "drinks": (18, 22)}
PERIOD = re.compile(r"\b(%s)\b" % "|".join(PERIODS), re.I)
CLOCK = re.compile(r"\b(?:(at|by|before|around|from) )?(\d{1,2})(?:[:.](\d\d))? ?(am|pm)?\b(?! ?(min|hour|people|of us|%|\$|days|weeks))", re.I)
FREE = re.compile(r"\b(free|busy|available|you around|any plans|you up to|you doing)\b", re.I)
PAST = re.compile(r"\b(yesterday|last (night|week|weekend)|did|was|were|have you|has|earlier)\b", re.I)
WEATHER = re.compile(r"\b(weather|forecast|rain\w*|sunny|umbrella|jacket|raincoat|snow\w*|storm\w*|windy|how (hot|cold|warm))\b", re.I)
OUTDOORS = re.compile(r"\b(hik\w+|beach|picnic|bbq|barbecue|camping|surf\w*|cycling|bike ride|park|swim\w*|golf|walk|run)\b", re.I)
ENDS = re.compile(r"\b(get in|gets in|land|lands|arrive|arrives|finish|finishes|end|ends|over|done|back)\b", re.I)
COMMON = set("the a an to at in on for of and or is are my your with what when time does do get you we me i".split())


@dataclass
class Event:
    title: str
    start: datetime
    end: datetime


class Forecast:
    def __init__(self, sky, low, high, rain):
        self.rain = rain or 0
        self.text = "%s, %d to %d degrees, %d%% chance of rain." % (sky, low, high, self.rain)


@dataclass
class Known:
    facts: list
    kind: str = ""   # The facts change what kind of answer fits.
    first: str = ""  # The reply that fits the facts best.
    fixed: dict = field(default_factory=dict)  # Replies worded here, as a small model gets the tone wrong.


class Context:
    def __init__(self, calendar=None, weather=None, now=lambda: datetime.now().astimezone()):
        self._calendar, self._weather, self._now = calendar, weather, now

    def about(self, message, kind):
        try:
            return self._about(message, kind)
        except Exception as e:  # Suggestions still work without it. Not the message: URLs are secret.
            print("context: %s" % type(e).__name__, flush=True)
            return Known([])

    def _about(self, message, kind):
        now = self._now()
        if PAST.search(message) or kind not in ("yes_no", "question", "choice"):
            return Known([])
        days = self._days(message, now)
        asks_weather = bool(WEATHER.search(message))
        facts, first, fixed = [], "", {}
        if self._weather and (asks_weather or (OUTDOORS.search(message) and days)):
            forecasts = [(d, self._weather(d.date())) for d in days or [now]]
            facts = ["Forecast for %s: %s" % (day_name(d, now), f.text) for d, f in forecasts if f]
            if asks_weather and facts:
                return Known(facts, "forecast")
            if kind == "yes_no":
                # Not shown to the model, which would muddle its yes and no.
                facts = []
                if any(f and f.rain >= 50 for _, f in forecasts):
                    fixed["unsure"] = "Keen, but it looks like rain. Another day?"
        if self._calendar:
            if kind == "question":
                word, found = self._mentioned(message, now, days)
                if found:
                    ends = bool(ENDS.search(message))
                    at = found.end if ends else found.start
                    # Only the word they used: the rest of the title may be nobody's business.
                    return Known(["Me's %s %s at %s %s." % (word, "ends" if ends else "starts", clock(at), day_name(at, now))], "known")
                if FREE.search(message):
                    return Known([self._free(message, day, now)[0] for day in days or [now]], "known")
            elif days or FREE.search(message) or self._time(message):
                known = [self._free(message, day, now) for day in days or [now]]
                if kind == "choice":
                    facts += [fact for fact, _ in known]
                elif len(known) == 1 and known[0][1] is not None:
                    first = "no" if known[0][1] else "yes"
                    if known[0][1]:
                        fixed["no"] = "Sorry, I'm already busy then"
                elif FREE.search(message):
                    return Known([fact for fact, _ in known], "known")
        return Known(facts, "", first, fixed)

    @staticmethod
    def _time(message):
        return next((m for m in CLOCK.finditer(message)
                     if int(m.group(2)) < 24 and (m.group(1) or m.group(3) or m.group(4))), None)

    @staticmethod
    def _days(message, now):
        out = []
        for name in dict.fromkeys(m.lower() for m in DAY.findall(message)):
            if name in ("today", "tonight"):
                ahead = [0]
            elif name in ("tomorrow", "tmrw"):
                ahead = [1]
            elif name == "weekend":
                ahead = [(5 - now.weekday()) % 7, (6 - now.weekday()) % 7]
            else:
                ahead = [(DAY_NAMES.index(name) - now.weekday()) % 7]
            out += [now + timedelta(days=a) for a in ahead]
        return out

    def _free(self, message, day, now):
        """Whether Me is free then. Says nothing about what the plans are."""
        midnight = day.replace(hour=0, minute=0, second=0, microsecond=0)
        at = self._time(message)
        period = PERIOD.search(message)
        whole = False
        if at:
            hour = int(at.group(2))
            if (at.group(4) or "").lower() == "pm" and hour < 12 or not at.group(4) and hour < 8:
                hour += 12
            start = midnight + timedelta(hours=hour, minutes=int(at.group(3) or 0))
            end = start + timedelta(hours=1, minutes=30)
            when = "%s at %s" % (day_name(day, now), clock(start))
            if (at.group(1) or "").lower() in ("by", "before"):
                start, end, when = max(now, midnight + timedelta(hours=9)), start, "%s before %s" % (day_name(day, now), clock(start))
        elif period:
            name = period.group(1).lower()
            start, end = (midnight + timedelta(hours=h) for h in PERIODS[name])
            when = "tonight" if name == "tonight" else "%s around %s" % (day_name(day, now), name)
        else:
            start, end, when, whole = midnight + timedelta(hours=8), midnight + timedelta(hours=22), day_name(day, now), True
        events = [e for e in self._calendar(start, end) if e.start < end and e.end > start]
        if not events:
            return "Me is free %s." % when, False
        times = " and ".join("%s to %s" % (clock(e.start), clock(e.end)) for e in events[:3])
        if whole:
            return "%s Me is busy %s, and free otherwise." % (when.capitalize(), times), None
        return "Me already has plans %s (busy %s)." % (when, times), True

    def _mentioned(self, message, now, days):
        """An upcoming event named in the question, such as a flight."""
        asked = set(re.findall(r"\w{4,}", message.lower())) - COMMON
        start, end = (min(days), max(days) + timedelta(days=1)) if days else (now, now + timedelta(days=14))
        for e in self._calendar(start, end):
            shared = asked & set(re.findall(r"\w{4,}", e.title.lower()))
            if shared:
                return sorted(shared)[0], e
        return None, None


def clock(t):
    return t.strftime("%I:%M%p").lstrip("0").replace(":00", "").lower()


def day_name(t, now):
    ahead = (t.date() - now.date()).days
    return "today" if ahead == 0 else "tomorrow" if ahead == 1 else t.strftime("%A") if ahead < 7 else t.strftime("%A %d %B")


class Cached:
    def __init__(self, load, seconds):
        self._load, self._seconds, self._lock = load, seconds, threading.Lock()
        self._value, self._at = None, None

    def __call__(self):
        with self._lock:
            if self._at is None or time.monotonic() - self._at > self._seconds:
                self._value, self._at = self._load(), time.monotonic()
            return self._value


def fetch(url):
    # Some Pythons on a Mac come without the certificates that prove who a server is.
    trust = ssl.create_default_context(cafile=certifi.where())
    request = urllib.request.Request(url, headers={"User-Agent": "quick-reply"})
    with urllib.request.urlopen(request, timeout=6, context=trust) as r:
        return r.read()


class ICalendars:
    """Calendars published as private iCal addresses, which Google, Outlook and others offer."""

    def __init__(self, urls):
        import icalendar
        self._parse = icalendar.Calendar.from_ical
        self._feeds = [Cached(lambda u=re.sub(r"^webcal:", "https:", u): self._parse(fetch(u)), 600) for u in urls]

    def __call__(self, start, end):
        import recurring_ical_events
        out = []
        for feed in self._feeds:
            for e in recurring_ical_events.of(feed()).between(start, end):
                begins, ends = e["DTSTART"].dt, e["DTEND"].dt if "DTEND" in e else e["DTSTART"].dt
                # A birthday or holiday lasts all day without keeping anyone busy.
                if not isinstance(begins, datetime) or e.get("TRANSP") == "TRANSPARENT" or e.get("STATUS") == "CANCELLED":
                    continue
                out.append(Event(str(e.get("SUMMARY", "")), begins.astimezone(start.tzinfo), ends.astimezone(start.tzinfo)))
        return sorted(out, key=lambda e: e.start)


CODES = ((0, "clear"), (3, "cloudy"), (48, "foggy"), (57, "drizzle"), (67, "rain"), (77, "snow"), (82, "showers"),
         (86, "snow showers"), (99, "thunderstorms"))


def rounded(place):
    """Latitude and longitude to about 10 km. Raises ValueError if that isn't what it is."""
    lat, lon = (round(float(x), 1) for x in place.split(","))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Not a place")
    return lat, lon


def find_place(name):
    """Where a town is, as (its full name, latitude and longitude). None if there's no such town."""
    found = json.loads(fetch("https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + quote(name))).get("results")
    if not found:
        return None
    town = found[0]
    parts = dict.fromkeys(town[k] for k in ("name", "admin1", "country") if town.get(k))
    return ", ".join(parts), "%s,%s" % rounded("%s,%s" % (town["latitude"], town["longitude"]))


def weather_mode(env):
    """Where the weather is for: "auto" is wherever the phone is, "manual" a set place, "off" none."""
    return env.get("QR_WEATHER") or ("manual" if env.get("QR_PLACE") else "off")


class OpenMeteo:
    """Told only a position rounded to about 10 km, and nothing about any message."""

    def __init__(self, where):
        self._where = where  # Asked each time, since a phone moves. None while nobody knows.
        self._place, self._days = None, None

    def __call__(self, date):
        place = self._where()
        if not place:
            return None
        if place != self._place:
            self._days = Cached(lambda: json.loads(fetch(
                "https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&timezone=auto&forecast_days=10&daily="
                "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max" % rounded(place)))["daily"], 3600)
            self._place = place
        d = self._days()
        if date.isoformat() not in d["time"]:
            return None
        i = d["time"].index(date.isoformat())
        sky = next(name for code, name in CODES if d["weather_code"][i] <= code)
        return Forecast(sky, d["temperature_2m_min"][i], d["temperature_2m_max"][i], d["precipitation_probability_max"][i])


def demo_context(now=lambda: datetime.now().astimezone()):
    """A made-up week: lunch on Sunday, dinner tonight, a flight on Friday, and rain on Saturday."""
    def calendar(start, end):
        now = datetime.now(start.tzinfo).replace(minute=0, second=0, microsecond=0)
        def at(weekday, hour, hours, title):
            day = now + timedelta(days=(weekday - now.weekday()) % 7)
            return Event(title, day.replace(hour=hour), day.replace(hour=hour) + timedelta(hours=hours))
        week = [at(6, 12, 2, "Lunch with Priya"), at(now.weekday(), 19, 2, "Dinner with Alex"), at(4, 14, 1, "Flight to Sydney")]
        return sorted((e for e in week if e.start < end and e.end > start), key=lambda e: e.start)

    def weather(date):
        return Forecast(*(("rain", 11, 16, 85) if date.weekday() == 5 else ("clear", 14, 26, 5)))
    return Context(calendar, weather, now)


def build(env, phone_place=lambda: None):
    zone = ZoneInfo(env["QR_TIMEZONE"]) if env.get("QR_TIMEZONE") else None

    def now():  # A container's own clock is usually set to UTC.
        return datetime.now(zone) if zone else datetime.now().astimezone()
    calendars = [u.strip() for u in env.get("QR_CALENDARS", "").split(",") if u.strip()]
    mode = weather_mode(env)
    if not calendars and mode == "off":
        return demo_context(now) if env.get("QR_DEMO") == "1" else None
    where = phone_place if mode == "auto" else lambda: env.get("QR_PLACE")
    return Context(ICalendars(calendars) if calendars else None, OpenMeteo(where) if mode != "off" else None, now)
