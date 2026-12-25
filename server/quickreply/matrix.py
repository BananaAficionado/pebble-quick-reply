"""WhatsApp, Messenger and the other chat services, through the bridges that chats.py sets up.

A busy place, such as a channel or a big group, would fill the watch's short list. From there only what mentions
or answers me is shown, as one conversation. In code that's called crowded.
"""

import json
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import OrderedDict
from contextlib import closing

from .chats import BRIDGES, DOMAIN, ME
from .model import Message, Offline, Thread, Uncertain
from .pictures import LONGEST, MOST_BYTES

KEEP_MESSAGES = 20
CATCH_UP = 50  # How many of each room's messages to look through for a mention.
CROWD = 20  # A group with more people than this is busy enough to be crowded.
MEDIA = {"m.image": "[Photo]", "m.video": "[Video]", "m.audio": "[Voice message]", "m.file": "[File]", "m.location": "[Location]"}
STATUS = "com.beeper.message_send_status"
CONNECTING = "it's still connecting"
MISSING = "the %s bridge isn't running"


class Refused(Exception):
    def __init__(self, status, text):
        super().__init__(text)
        self.status = status


def ask(method, url, token, body=None, timeout=10):
    """Raises Refused with what the other end said, Offline if it isn't there, or Uncertain if it went quiet."""
    request = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode(), headers={
        "Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            text = json.load(e).get("error") or ""
        except (ValueError, AttributeError):
            text = ""
        raise Refused(e.code, str(text)[:300]) from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, TimeoutError):
            raise Uncertain("no answer") from None
        raise Offline("it isn't running") from None
    except (TimeoutError, ConnectionError, ValueError):
        raise Uncertain("no answer") from None


def plain(answer):
    """Bridges give words as {"key", "text"}, for translating."""
    if isinstance(answer, dict):
        if "text" in answer and set(answer) <= {"key", "text", "params"}:
            return str(answer["text"] or "")
        return {k: plain(v) for k, v in answer.items()}
    return [plain(v) for v in answer] if isinstance(answer, list) else answer


class Room:
    def __init__(self, fetch=None):
        self._fetch = fetch  # Gets a photo, given its address.
        self.bridge, self.name, self.unread, self.encrypted = None, "", 0, False
        self.chat = ""  # What the other service calls it.
        self.hidden = False  # A request from a stranger, or someone blocked.
        self.people = {}
        self.power = {}
        self.since = 0  # When the bridge made this room.
        self.events = OrderedDict()  # Event ID: Message.
        self.asked = OrderedDict()  # Those that mention or answer me, and my own.
        self.mentions = 0  # How many of those are unread.

    def take(self, event):
        kind, content = event.get("type"), event.get("content") or {}
        if "state_key" in event:
            if kind == "m.bridge":
                bot = str(content.get("bridgebot", ""))
                self.bridge = next((b for b in BRIDGES if bot == "@%sbot:%s" % (b, DOMAIN)), self.bridge)
                channel = content.get("channel") or {}
                self.chat = str(channel.get("id") or "")
                self.hidden = bool(channel.get("com.beeper.message_request") or channel.get("com.beeper.user_blocked"))
            elif kind == "m.room.create":
                self.since = int(event.get("origin_server_ts", 0) / 1000)
            elif kind == "m.room.name":
                self.name = str(content.get("name") or "")
            elif kind == "m.room.power_levels":
                self.power = content
            elif kind == "m.room.member":
                who = event["state_key"]
                if content.get("membership") == "join":
                    self.people[who] = str(content.get("displayname") or "")
            return
        if kind == "m.room.redaction":
            for kept in (self.events, self.asked):
                kept.pop(event.get("redacts") or content.get("redacts"), None)
        elif kind == "m.room.message" and not self._bot(event["sender"]):
            relation = content.get("m.relates_to") or {}
            if relation.get("rel_type") == "m.replace":
                old = self.events.get(relation.get("event_id")) or self.asked.get(relation.get("event_id"))
                if old:
                    old.text = self._text(content.get("m.new_content") or {})
                return
            message = self._message(event)
            # The bridges also count an answer to something of mine as a mention.
            asked = message.me or ME in ((content.get("m.mentions") or {}).get("user_ids") or [])
            for kept in (self.events, self.asked) if asked else (self.events,):
                kept[message.id] = message
                while len(kept) > KEEP_MESSAGES:
                    kept.popitem(last=False)

    def _message(self, event):
        me = event["sender"] == ME
        who = "" if me else (self.people.get(event["sender"]) or "").split(" ")[0]
        return Message(event["event_id"], self._text(event["content"]), int(event["origin_server_ts"] / 1000), me, who, self._picture(event["content"]))

    def remember(self, event):
        """A mention from before anything else that's known here."""
        if event["type"] == "m.room.message" and event["event_id"] not in self.asked and event["content"].get("body"):
            self.asked[event["event_id"]] = self._message(event)
            self.asked = OrderedDict(sorted(self.asked.items(), key=lambda kept: kept[1].ts)[-KEEP_MESSAGES:])

    @staticmethod
    def _bot(sender):
        return any(sender == "@%sbot:%s" % (b, DOMAIN) for b in BRIDGES)

    @staticmethod
    def _text(content):
        body, kind = str(content.get("body") or "").strip(), content.get("msgtype")
        if kind not in MEDIA:
            return body or "[Message]"
        # A caption comes as the body, with the file's name beside it.
        caption = body if content.get("filename") and content["filename"] != body else ""
        return ("%s %s" % (MEDIA[kind], caption)).strip()

    def _picture(self, content):
        address = str(content.get("url") or "")
        if self._fetch and content.get("msgtype") == "m.image" and re.fullmatch(r"mxc://[A-Za-z0-9.:-]+/[A-Za-z0-9_=-]+", address):
            return lambda: self._fetch(address)
        return None

    @property
    def others(self):
        return [p for p in self.people if p != ME and not self._bot(p)]

    @property
    def title(self):
        return self.name or ", ".join(self.people[p] for p in self.others if self.people[p]) or "Unknown"

    @property
    def can_reply(self):
        users, events = self.power.get("users") or {}, self.power.get("events") or {}
        return users.get(ME, self.power.get("users_default", 0)) >= events.get("m.room.message", self.power.get("events_default", 0))

    def crowded(self, size=0):
        """Whether it's a channel, a topic or a big group. `size` is what the service says, as it may not name everyone."""
        if self.bridge != "telegram" or self.chat.startswith("user:"):
            return False
        return self.chat.count(":") > 1 or not self.can_reply or max(size, len(self.others)) > CROWD


class Matrix:
    """One connection for all the bridges, kept up to date from the moment it's first used."""

    _shared, _lock = {}, threading.Lock()

    @classmethod
    def at(cls, url, token):
        with cls._lock:
            if (url, token) not in cls._shared:
                cls._shared[url, token] = cls(url, token)
            return cls._shared[url, token]

    def __init__(self, url, token):
        self._url, self._token = url.rstrip("/"), token
        self._rooms, self._statuses = {}, OrderedDict()
        self._changed = threading.Condition()
        self._problem = "it's still starting"
        threading.Thread(target=self._follow, daemon=True).start()

    def _call(self, method, path, body=None, patience=10, **query):
        return ask(method, "%s/_matrix/client/v3/%s?%s" % (self._url, path, urllib.parse.urlencode(dict(query, user_id=ME))),
                   self._token, body, patience)

    def _photo(self, address):
        """A smaller copy that the message store makes, which leaves out where and when it was taken."""
        query = urllib.parse.urlencode({"width": LONGEST, "height": LONGEST, "method": "scale", "user_id": ME})
        request = urllib.request.Request("%s/_matrix/client/v1/media/thumbnail/%s?%s" % (self._url, address.removeprefix("mxc://"), query),
                                         headers={"Authorization": "Bearer " + self._token})
        with urllib.request.urlopen(request, timeout=10) as r:
            return r.read(MOST_BYTES + 1)

    def _follow(self):
        since, wait = None, 1
        lazy = json.dumps({"presence": {"types": []}, "account_data": {"types": []}, "room": {
            "account_data": {"types": []}, "ephemeral": {"types": []}, "timeline": {"limit": CATCH_UP}}})
        while True:
            try:
                if since is None:
                    self._arrive()
                got = self._call("GET", "sync", patience=60, filter=lazy, **({"since": since, "timeout": 25000} if since else {}))
                self._take(got)
                if since is None:
                    self._look_back()
                since, wait = got["next_batch"], 1
            except Exception as e:
                # Not the message: it could say what was in a chat.
                if not isinstance(e, Uncertain):
                    print("matrix: %s" % type(e).__name__, flush=True)
                    self._problem = "its message store isn't running"
                time.sleep(wait)
                wait = min(wait * 2, 30)

    def _arrive(self):
        try:
            ask("POST", self._url + "/_matrix/client/v3/register", self._token,
                {"type": "m.login.application_service", "username": ME[1:].partition(":")[0], "inhibit_login": True})
        except Refused as e:
            if e.status != 400:  # Already there.
                raise

    def _look_back(self):
        """Finds older mentions, which a busy room's latest messages may not reach back to."""
        for one in self._call("GET", "notifications", only="highlight", limit=50).get("notifications") or []:
            with self._changed:
                if one["room_id"] in self._rooms:
                    self._rooms[one["room_id"]].remember(one["event"])

    def _take(self, got):
        with self._changed:
            for room_id, data in (got.get("rooms", {}).get("join") or {}).items():
                room = self._rooms.setdefault(room_id, Room(self._photo))
                for event in (data.get("state") or {}).get("events", []) + (data.get("timeline") or {}).get("events", []):
                    if event.get("type") == STATUS:
                        about = (event["content"].get("m.relates_to") or {}).get("event_id")
                        self._statuses[about] = event["content"]
                        while len(self._statuses) > 100:
                            self._statuses.popitem(last=False)
                    else:
                        room.take(event)
                counts = data.get("unread_notifications") or {}
                room.unread, room.mentions = counts.get("notification_count", room.unread), counts.get("highlight_count", room.mentions)
            for room_id in got.get("rooms", {}).get("leave") or {}:
                self._rooms.pop(room_id, None)
            self._problem = None
            self._changed.notify_all()

    def rooms(self, bridge):
        with self._changed:
            if self._problem:
                self._changed.wait(3)
            if self._problem:
                raise Offline(self._problem)
            return [(i, r) for i, r in self._rooms.items() if r.bridge == bridge and r.events and not r.hidden]

    # A conversation is a room's ID. With a space after it, it's only what was asked of me there.

    def messages(self, place):
        room_id, asked, _ = place.partition(" ")
        with self._changed:
            room = self._rooms.get(room_id)
            return list((room.asked if asked else room.events).values()) if room else []

    def send(self, place, text, title, wait=25):
        room_id, asked, _ = place.partition(" ")
        path = "rooms/%s/send/m.room.message/%s" % (urllib.parse.quote(room_id, safe=""), uuid.uuid4())
        content = {"msgtype": "m.text", "body": text}
        # Others may have said a lot since, so it says which message it answers.
        about = next((m.id for m in reversed(self.messages(place)) if not m.me), None) if asked else None
        if about:
            content["m.relates_to"] = {"m.in_reply_to": {"event_id": about}}
        try:
            sent = self._call("PUT", path, content, patience=15)["event_id"]
        except Refused as e:
            raise Offline("Quick Reply couldn't pass it on (%d)" % e.status) from None
        until = time.monotonic() + wait
        with self._changed:
            while True:
                status = self._statuses.get(sent) or {}
                if status.get("status") == "SUCCESS":
                    return
                failed = str(status.get("message") or "%s didn't take it" % title)[:120]
                if status.get("status") == "FAIL_PERMANENT":
                    raise Offline(failed)
                if status.get("status") == "FAIL_RETRIABLE":  # Bridges also say this when they got no answer.
                    raise Uncertain(failed)
                left = until - time.monotonic()
                if left <= 0:
                    raise Uncertain("%s hasn't confirmed it" % title)
                self._changed.wait(left)


class Bridge:
    """Signing in and out of one service."""

    def __init__(self, name, secret, url=None):
        self.name, self.title = name, BRIDGES[name]["title"]
        self._url, self._secret = url or "http://%s:%d" % (name, BRIDGES[name]["port"]), secret

    def _call(self, method, path, body=None, timeout=60):
        return plain(ask(method, "%s/_matrix/provision/%s?user_id=%s" % (self._url, path, urllib.parse.quote(ME)), self._secret, body, timeout))

    def logins(self):
        return self._call("GET", "v4/whoami", timeout=5).get("logins") or []

    def problem(self):
        """What is wrong with the sign-in, or None."""
        try:
            logins = self.logins()
        except (Refused, Offline, Uncertain):
            return MISSING % self.title
        if not logins:
            return "it isn't signed in"
        state = logins[0].get("state") or {}
        kind = state.get("state_event", "")
        if kind in ("CONNECTED", "BACKFILLING", "RUNNING"):
            return None
        if kind == "BAD_CREDENTIALS":
            return "%s signed it out. Connect it again" % self.title
        if kind in ("CONNECTING", "STARTING", ""):
            return CONNECTING
        return "it's reconnecting" if kind == "TRANSIENT_DISCONNECT" else str(state.get("message") or kind)[:120]

    def settle(self, patience=6, pause=1):
        """Waits for a new sign-in to connect, so that it isn't first shown as a failure."""
        until = time.monotonic() + patience
        while self.problem() == CONNECTING and time.monotonic() < until:
            time.sleep(pause)

    def flows(self):
        # Those that need a browser we control, or a sign-in to renew, aren't for this page.
        return [f for f in self._call("GET", "v4/login/flows").get("flows") or []
                if not f.get("relogin_only") and not f.get("required_client_capabilities") and f["id"] not in ("messenger", "bot", "manual")]

    def start(self, flow):
        return self._call("POST", "v4/login/start/" + urllib.parse.quote(flow, safe=""), {})

    def step(self, login, step, txn, kind, fields=None):
        path = "v4/login/step/%s/%s/%s" % (urllib.parse.quote(login, safe=""), urllib.parse.quote(step, safe=""), kind)
        return plain(ask("POST", "%s/_matrix/provision/%s?%s" % (self._url, path, urllib.parse.urlencode({"user_id": ME, "txn_id": txn})),
                         self._secret, fields or {}, 150))

    def cancel(self, login):
        self._call("POST", "v3/login/cancel/" + urllib.parse.quote(login, safe=""), {}, timeout=10)

    def sign_out(self):
        for login in self.logins():
            self._call("POST", "v3/logout/" + urllib.parse.quote(login["id"], safe=""), {}, timeout=30)


class Sizes:
    """How many people are in each Telegram group, from what the bridge keeps for itself. A group can hide who's in it."""

    def __init__(self, path):
        self._path, self._sizes = path, {}

    def refresh(self):
        try:
            with closing(sqlite3.connect("file:%s?mode=ro" % urllib.parse.quote(self._path), uri=True, timeout=1)) as db:
                self._sizes = dict(db.execute("SELECT mxid, json_extract(metadata, '$.member_count') FROM portal WHERE mxid IS NOT NULL"))
        except sqlite3.Error as e:
            print("group sizes: %s" % e, flush=True)

    def of(self, room_id):
        return self._sizes.get(room_id) or 0


class Archive:
    """Which WhatsApp chats are archived, from what the bridge keeps for itself. It can also mark their rooms,
    but not one that's archived for the first time after linking."""

    def __init__(self, path):
        self._path, self._chats, self._others, self._failed = path, {}, {}, False

    def refresh(self):
        try:
            with closing(sqlite3.connect("file:%s?mode=ro" % urllib.parse.quote(self._path), uri=True, timeout=1)) as db:
                chats = dict(db.execute("SELECT chat_jid, archived FROM whatsmeow_chat_settings"))
                pairs = db.execute("SELECT lid, pn FROM whatsmeow_lid_map WHERE lid || '@lid' IN (SELECT chat_jid FROM whatsmeow_chat_settings)"
                                   " OR pn || '@s.whatsapp.net' IN (SELECT chat_jid FROM whatsmeow_chat_settings)").fetchall()
        except sqlite3.Error as e:
            if not self._failed:  # What was last known still holds.
                print("archived chats: %s" % e, flush=True)
            self._failed = True
            return
        others = {}
        for lid, number in pairs:
            lid, number = lid + "@lid", number + "@s.whatsapp.net"
            others[lid], others[number] = number, lid
        self._chats, self._others, self._failed = chats, others, False

    def __contains__(self, chat):
        # WhatsApp knows a person by a number and by an ID, and may have used either.
        return bool(self._chats.get(chat, self._chats.get(self._others.get(chat))))


class Chats:
    """One service's conversations. Only ever answers in them: it can't start one."""

    def __init__(self, name, url, token, secret, matrix=None, bridge=None, archive=None, sizes=None, suggest=True):
        self.name, self._title = name, BRIDGES[name]["title"]
        self._matrix = matrix or Matrix.at(url, token)
        self._bridge = bridge or Bridge(name, secret)
        self._archive, self._sizes = archive, sizes
        self.suggest = suggest  # Whether a model may see any of it.
        self._problem, self._asked = None, 0

    def _check(self, max_age=20):
        # Good news keeps for a while. A problem may be over in a moment.
        if not self._asked or time.monotonic() - self._asked > (min(max_age, 3) if self._problem else max_age):
            self._problem, self._asked = self._bridge.problem(), time.monotonic()
        if self._problem:
            raise Offline(self._problem)

    def threads(self):
        self._check()
        out, rooms = [], self._matrix.rooms(self.name)
        # Bridges can't always say that older messages were read, so only what came after linking counts as
        # unread. Not after this room was made: a new message can be what made it.
        linked = min((room.since for _, room in rooms), default=0)
        for known in filter(None, (self._archive, self._sizes)):
            known.refresh()
        for room_id, room in rooms:
            if room.crowded(self._sizes.of(room_id) if self._sizes else 0):
                out += self._mentions(room_id, room, linked)
                continue
            m = next(reversed(room.events.values()))
            out.append(Thread(self.name, room_id, room.title, m.text, m.ts, m.id, m.me, m.who, unread=room.unread > 0 and not m.me and m.ts >= linked,
                              can_reply=room.can_reply, group=len(room.others) > 1,
                              archived=bool(self._archive) and room.chat in self._archive))
        out.sort(key=lambda t: -t.ts)
        # Counted apart, so archived ones don't take the place of others.
        return [t for t in out if not t.archived][:15] + [t for t in out if t.archived][:15]

    def _mentions(self, room_id, room, linked):
        """A crowded room's conversation, once somebody has asked me something there."""
        who = next((m.who for m in reversed(room.asked.values()) if not m.me), None)
        if who is None:
            return []
        m = next(reversed(room.asked.values()))
        # The place comes first: the watch leaves out a sender's name that the title already starts with.
        return [Thread(self.name, room_id + " ", " \u00b7 ".join(filter(None, (room.title, who))), m.text, m.ts, m.id, m.me, m.who,
                       unread=room.mentions > 0 and not m.me and m.ts >= linked, can_reply=room.can_reply, group=True)]

    def messages(self, thread):
        return self._matrix.messages(thread.raw_id)[-10:]

    def send(self, thread, text):
        self._check(max_age=5)  # Fails here, before anything is sent.
        self._matrix.send(thread.raw_id, text, self._title)
