"""Slack, through an app that each person makes in their own workspace.

Slack sends messages down a connection that this opens, so nothing has to be reachable from the internet. Each thread
is a conversation of its own, apart from its channel, so an answer always goes to the right one.
"""

import functools
import http.client
import json
import os
import pkgutil
import re
import ssl
import threading
import time
import urllib.parse
from collections import OrderedDict, deque

import certifi
import websocket

from .matrix import CONNECTING
from .model import Message, Offline, Thread, Uncertain
from .pictures import MOST_BYTES

API = "https://slack.com/api/"
FILES = "files.slack.com"  # The only place that a file is fetched from, as the token goes with the request.
LISTED = 15  # As many as the watch lists.
KEEP_MESSAGES, KEEP_TALKS = 20, 300
RECENT = 7 * 86400
QUIET = 30  # Seconds without a sound from Slack before asking whether it's still there.
GAP = 60  # Slack sends again what it couldn't deliver for a moment. After longer than this, look for what was missed.
SHOWN = (None, "bot_message", "file_share", "me_message", "thread_broadcast")  # Not people joining, new topics and the like.
UNSURE = ("fatal_error", "internal_error", "service_unavailable", "team_added_to_org")  # Slack may have done it anyway.
WORDS = {
    "invalid_auth": "Slack doesn't know that token. Copy it again", "not_authed": "Slack doesn't know that token. Copy it again",
    "token_revoked": "Slack signed it out. Connect it again", "account_inactive": "Slack signed it out. Connect it again",
    "token_expired": "Slack signed it out. Connect it again", "not_allowed_token_type": "that's the wrong kind of token",
    "missing_scope": "the Slack app is missing a permission", "link_disabled": "Socket Mode is off in the Slack app's settings",
    "channel_not_found": "you aren't in that conversation any more", "not_in_channel": "you aren't in that conversation any more",
    "is_archived": "that channel is archived", "thread_not_found": "that thread is gone", "cannot_reply_to_message": "that thread is gone",
    "messages_tab_disabled": "that app doesn't take messages", "cannot_dm_bot": "that app doesn't take messages",
    "restricted_action_thread_locked": "that thread is locked", "msg_too_long": "it's too long for Slack",
}


class Refused(Offline):
    """Slack answered, and said no."""

    def __init__(self, error):
        self.error = error if re.fullmatch(r"\w{1,60}", str(error)) else "unknown"
        super().__init__(WORDS.get(self.error) or ("your workspace doesn't let you post there" if self.error.startswith("restricted_action")
                                                   else "Slack said no (%s)" % self.error))


class Limited(Offline):
    """Asked too often."""

    def __init__(self, wait):
        self.wait = min(max(int(wait), 1), 600) if str(wait).isdigit() else 60
        super().__init__("Slack is busy. Try again in %d seconds" % self.wait)


@functools.cache
def trust():
    return ssl.create_default_context(cafile=certifi.where())


def _fetch(method, address, token, body=None, timeout=10, most=MOST_BYTES):
    """(status, headers, data). Doesn't follow a redirect, which could take the token elsewhere. Raises Offline if nothing
    was asked, or Uncertain if it was and no answer came."""
    to = urllib.parse.urlsplit(address)
    if to.scheme == "https":
        conn = http.client.HTTPSConnection(to.hostname, to.port, timeout=timeout, context=trust())
    else:
        conn = http.client.HTTPConnection(to.hostname, to.port, timeout=timeout)
    try:
        try:
            conn.connect()
        except OSError:
            raise Offline("Slack isn't reachable") from None
        try:
            conn.request(method, to.path + ("?" + to.query if to.query else ""), body, {
                "Authorization": "Bearer " + token, "Content-Type": "application/x-www-form-urlencoded", "User-Agent": "quick-reply"})
            r = conn.getresponse()
            return r.status, r.headers, r.read(most + 1)
        except (OSError, http.client.HTTPException):
            raise Uncertain("Slack stopped answering") from None
    finally:
        conn.close()


def _ask(name, token, **fields):
    """The answer and its headers. Raises Refused, Limited, Offline or Uncertain."""
    status, headers, data = _fetch("POST", API + name, token, urllib.parse.urlencode(fields).encode())
    if status == 429:
        raise Limited(headers.get("Retry-After", ""))
    try:
        got = json.loads(data)
        good, error = got["ok"] is True, got.get("error")
    except (ValueError, KeyError, TypeError, AttributeError):
        if 300 <= status < 500:
            raise Offline("Slack said no (%d)" % status) from None
        raise Uncertain("Slack had a problem") from None
    if good:
        return got, headers
    if error in UNSURE:
        raise Uncertain("Slack had a problem")
    raise Limited(headers.get("Retry-After", "")) if error in ("ratelimited", "rate_limited") else Refused(error)


def enter(app_token, user_token):
    """Tries both tokens. Gives who they belong to, and an address to listen at. Nothing listens until that's opened: with
    two listeners, Slack gives each message to only one of them."""
    def named(which, run):
        try:
            return run()
        except Refused as e:
            raise Offline("%s: %s" % (which, e)) from None
    who, headers = named("User OAuth Token", lambda: _ask("auth.test", user_token))
    wanted = json.loads(pkgutil.get_data("quickreply", "static/slack-manifest.json"))["oauth_config"]["scopes"]["user"]
    granted = [s.strip() for s in headers.get("x-oauth-scopes", "").split(",") if s.strip()]
    missing = [s for s in wanted if s not in granted] if granted else []
    if missing:
        raise Offline("the Slack app is missing the permission %s. Add it, install the app again and copy the new token" % missing[0])
    return who, named("App-Level Token", lambda: _ask("apps.connections.open", app_token))[0]["url"]


def plain(text, person, channel):
    """Slack's markup as people would read it. `person` and `channel` turn an ID into a name."""
    def link(m):
        what, _, label = m[1].partition("|")
        if what.startswith("@"):
            return "@" + (label or person(what[1:]))
        if what.startswith("#"):
            return "#" + (label or channel(what[1:]))
        if what.startswith("!"):
            kind = what[1:].partition("^")[0]
            return label or ("@group" if kind == "subteam" else "" if kind == "date" else "@" + kind)
        address = re.sub(r"^(https?://(www\.)?|mailto:|tel:)", "", what).rstrip("/")
        if label and re.sub(r"^https?://(www\.)?", "", label).rstrip("/") != address:
            return label
        return address if len(address) <= 40 else address[:39] + "\u2026"
    text = re.sub(r"<([^<>]+)>", link, text)
    text = re.sub(r":skin-tone-\d:", "", text)
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&").strip()


def escaped(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def said(event):
    """The words of a message as Slack wrote them. Apps can put theirs in attachments."""
    return event.get("text") or next((str(a.get("text") or a.get("fallback")) for a in event.get("attachments") or []
                                      if a.get("text") or a.get("fallback")), "")


def is_photo(file):
    return str(file.get("mimetype") or "").startswith("image/")


def label(files):
    kinds = [str(f.get("mimetype") or "").partition("/")[0] for f in files]
    return "[Photo]" if "image" in kinds else {"video": "[Video]", "audio": "[Voice message]"}.get(kinds[0], "[File]")


def thumb(file):
    """The address of the biggest of the smaller copies that Slack makes of a photo, or None."""
    if not is_photo(file) or file["mimetype"] == "image/gif" or file.get("is_external"):
        return None
    for size in (1024, 960, 720, 480, 360):
        address = urllib.parse.urlsplit(str(file.get("thumb_%d" % size) or ""))
        if address.scheme == "https" and address.netloc == FILES:
            return address.geturl()
    return None


class Talk:
    """One conversation: with a person, with a group, or a single thread."""

    def __init__(self, direct, last="0"):
        self.direct, self.last = direct, last  # Whether it's outside any channel, and when anything was last said.
        self.place = {}  # Where it is, from Workspace._place.
        self.starter = ""  # Who began the thread, unless that was me.
        self.messages = {}  # Slack's ID, which is also when it was sent: Message.
        self.unread = False
        self.read = "0"  # The last message I had read in Slack itself.
        self.whole = False  # Whether what came before was looked up.

    @property
    def shown(self):
        # What I posted in a channel waits for somebody to answer it.
        return bool(self.messages) and (self.direct or any(not m.me for m in self.messages.values()))

    def title(self, thread):
        if self.direct:
            return "%s \u00b7 thread" % self.place["short"] if thread else self.place["title"]
        who = self.starter or next((m.who for m in reversed(self.messages.values()) if not m.me), "")
        # The channel comes first: the watch leaves out a sender's name that the title already starts with.
        return "%s \u00b7 %s" % (self.place["title"], who) if who else self.place["title"]


class Workspace:
    """One connection for each pair of tokens, however many connectors use it, and what has come through it."""

    _shared, _sharing = {}, threading.Lock()

    @classmethod
    def join(cls, app_token, user_token, path=None):
        with cls._sharing:
            key = app_token, user_token
            if key not in cls._shared:
                cls._shared[key] = cls(app_token, user_token, path)
            cls._shared[key]._users += 1
            return cls._shared[key]

    def leave(self):
        """The last one out closes the connection."""
        with self._sharing:
            self._users -= 1
            if self._users > 0:
                return
            self._shared.pop((self._app_token, self._token), None)
        self.close()

    def __init__(self, app_token, user_token, path=None):
        self._app_token, self._token, self._path = app_token, user_token, path
        self._users = 0
        self._me, self._account = "", ""
        self._talks = {}  # (channel, the thread's first message or ""): Talk. The threads here are the ones being followed.
        self._changed = threading.Condition()
        self._events, self._wanted = deque(), deque()  # What came, and which conversations to look up.
        self._resume = 0  # When Slack may be asked for old messages again.
        self._seen, self._gone = OrderedDict(), OrderedDict()  # Slack can send an event twice, or after its message was deleted.
        self._people, self._places = {}, {}
        self._problem, self._link, self._heard, self._written = CONNECTING, None, 0, None
        self._saving, self._stop = threading.Lock(), threading.Event()
        for run in (self._listen, self._work):
            threading.Thread(target=run, daemon=True).start()

    def close(self):
        self._stop.set()
        link = self._link
        if link:
            link.abort()  # Wakes the thread that's listening.
        with self._changed:
            self._changed.notify_all()
        with self._saving:  # Nothing is written after this.
            pass

    # Listening

    def _listen(self):
        link, wait = None, 1
        while not self._stop.is_set():
            began, up = time.monotonic(), False
            try:
                # When Slack asks for a new connection, that opens before the old one closes, so nothing falls between.
                new = self._connect()
                old, link, up = link, new, True
                self._link = new
                self._hang_up(old)
                self._hear(link)
            except Exception as e:
                # Not the message: it could hold the address, which works like a password.
                print("slack: %s" % type(e).__name__, flush=True)
                if not up or isinstance(e, Refused):
                    self._problem = str(e) if isinstance(e, (Offline, Uncertain)) else "Slack isn't reachable"
                    with self._changed:
                        self._changed.notify_all()
                self._hang_up(link)
                link = self._link = None
            if up and time.monotonic() - began > 60:
                wait = 1
                continue
            self._stop.wait(wait)
            wait = min(wait * 2, 60)
        self._hang_up(link)

    @staticmethod
    def _hang_up(link):
        if link:
            try:
                link.close(timeout=1)
            except Exception:  # It was gone already.
                pass
            link.shutdown()

    def _connect(self):
        who, address = enter(self._app_token, self._token)
        link = websocket.create_connection(address, timeout=QUIET, sslopt={"context": trust()})
        try:
            if json.loads(link.recv()).get("type") != "hello":
                raise Offline("Slack gave an unexpected answer")
        except Exception:
            link.shutdown()
            raise
        with self._changed:
            if not self._me:
                self._me, self._account = who["user_id"], "%s/%s" % (who.get("team_id"), who["user_id"])
                self._remember()
            self._events.append({"missed": time.time() - self._heard > GAP})
            self._heard, self._problem = time.time(), None
            self._changed.notify_all()
        return link

    def _hear(self, link):
        """Until Slack wants a new connection. Raises when this one breaks."""
        asked = False
        while not self._stop.is_set():
            try:
                kind, data = link.recv_data(control_frame=True)
            except websocket.WebSocketTimeoutException:
                if asked:
                    raise
                link.ping()
                asked = True
                continue
            asked, self._heard = False, time.time()
            if kind == websocket.ABNF.OPCODE_CLOSE:
                return
            if kind != websocket.ABNF.OPCODE_TEXT:
                continue
            got = json.loads(data)
            if got.get("envelope_id"):
                link.send(json.dumps({"envelope_id": got["envelope_id"]}))  # Or Slack sends it again.
            if got.get("type") == "disconnect":
                if got.get("reason") == "link_disabled":
                    raise Refused("link_disabled")
                return
            if got.get("type") == "events_api":
                with self._changed:
                    self._events.append(got.get("payload") or {})
                    self._changed.notify_all()

    # Keeping up, in one thread, so that events are taken in order and only it asks for names and old messages

    def _work(self):
        while True:
            with self._changed:
                while not self._events and not (self._wanted and time.monotonic() >= self._resume) and not self._stop.is_set():
                    self._changed.wait(max(self._resume - time.monotonic(), 0.01) if self._wanted else None)
                if self._stop.is_set():
                    return
                event, key = (self._events.popleft(), None) if self._events else (None, self._wanted.popleft())
            try:
                if key:
                    self._look_up(key)
                elif "missed" in event:
                    self._arrived(event["missed"])
                elif self._first(event.get("event_id")):
                    self._take(event.get("event") or {})
            except Exception as e:  # Not what it says: it could be from a message.
                print("slack: %s in a message" % type(e).__name__, flush=True)

    def _first(self, event_id):
        if event_id in self._seen:
            return False
        if event_id:
            self._seen[event_id] = True
            if len(self._seen) > 1000:
                self._seen.popitem(last=False)
        return True

    def _arrived(self, missed):
        """Connected. Names may have changed since, and after a while away so may the conversations."""
        self._people.clear()
        self._places.clear()
        if missed:
            with self._changed:
                latest = sorted(self._talks, key=lambda k: self._talks[k].last, reverse=True)[:LISTED]
                for key in latest:
                    if time.time() - float(self._talks[key].last) < RECENT:
                        self._talks[key].whole = False
                        self._want(key)

    def _want(self, key):
        if key not in self._wanted:
            self._wanted.append(key)

    def _take(self, event):
        if event.get("type") != "message":
            return
        channel, kind, new = event["channel"], event.get("subtype"), event.get("message") or {}
        if kind == "message_deleted" or (kind == "message_changed" and new.get("subtype") == "tombstone"):
            return self._drop(channel, event.get("deleted_ts") or new.get("ts"))
        if kind == "message_changed":
            return self._edit(channel, new)
        if kind not in SHOWN or event.get("hidden"):
            return
        direct = event["channel_type"] in ("im", "mpim") if event.get("channel_type") else channel.startswith("D")
        key = self._where(event, direct)
        if key:
            self._put(key, direct, [event], live=True)

    def _where(self, event, direct):
        """The conversation a message belongs to, or None if it isn't shown: a channel post that's nothing to do with me."""
        channel, ts, thread = event["channel"], event["ts"], event.get("thread_ts") or ""
        if direct:
            return channel, "" if thread == ts else thread
        key = channel, thread or ts
        mine = event.get("user") == self._me or event.get("parent_user_id") == self._me
        return key if mine or key in self._talks or re.search(r"<@%s[|>]" % re.escape(self._me), said(event)) else None

    def _put(self, key, direct, events, live=False):
        channel, thread = key
        place, made = self._place(channel, direct), [self._message(e) for e in events if (channel, e["ts"]) not in self._gone]
        if not made:
            return
        with self._changed:
            talk = self._talks.setdefault(key, Talk(direct))
            talk.place = place
            for m in made:
                talk.messages[m.id] = m
                if m.id == thread:
                    talk.starter = m.who
                    if live:
                        talk.whole = True  # It starts here, so there's nothing to look up.
            talk.messages = dict(sorted(talk.messages.items())[-KEEP_MESSAGES:])
            last = next(reversed(talk.messages.values()))
            talk.last = max(talk.last, last.id)
            if live:
                talk.unread = not last.me
            if talk.shown and not talk.whole:
                self._want(key)
            for old in sorted(self._talks, key=lambda k: self._talks[k].last)[:-KEEP_TALKS]:
                del self._talks[old]
        self._save()

    def _drop(self, channel, ts):
        self._gone[channel, ts] = True
        if len(self._gone) > 1000:
            self._gone.popitem(last=False)
        with self._changed:
            for (where, _), talk in self._talks.items():
                if where == channel:
                    talk.messages.pop(ts, None)

    def _edit(self, channel, new):
        # A link's preview also counts as a change. One to a message that isn't here is let go.
        with self._changed:
            old = [t.messages[new["ts"]] for (where, _), t in self._talks.items() if where == channel and new.get("ts") in t.messages]
        if old:
            text, pictures = self._content(new)
            for m in old:
                m.text, m.picture, m.pictures = text, pictures[-1] if pictures else None, pictures

    def _look_up(self, key):
        """What was said before, and what was missed. One or two questions, as Slack may allow only one a minute."""
        (channel, thread), talk, asked = key, self._talks.get(key), time.time()
        if not talk or talk.whole:
            return
        try:
            place, more = self._place(channel, talk.direct), False
            if thread:
                got = _ask("conversations.replies", self._token, channel=channel, ts=thread, limit=100)[0]
                rows, more = got["messages"], got.get("has_more")
                read = rows[0].get("last_read") if rows else None
                if more:  # The oldest come first, so skip to the latest that's known.
                    rows = rows[:1] + _ask("conversations.replies", self._token, channel=channel, ts=thread, oldest=talk.last,
                                           inclusive="true", limit=100)[0]["messages"]
            else:
                rows = [r for r in _ask("conversations.history", self._token, channel=channel, limit=15)[0]["messages"]
                        if r.get("thread_ts", r["ts"]) == r["ts"]]
                read = place["read"]
        except Limited as e:
            self._resume = time.monotonic() + e.wait
            with self._changed:
                self._wanted.appendleft(key)
            return
        except Refused:
            with self._changed:
                if talk.messages:
                    talk.whole = True  # Asking again won't help.
                else:
                    self._talks.pop(key, None)
            return
        except (Offline, Uncertain):
            return  # Asked for again with the next message, or when it's back.
        talk.whole = True
        rows = [r for r in rows if r.get("subtype") in SHOWN and not r.get("hidden")]
        if rows and not more:
            found, first = {r["ts"] for r in rows}, min(r["ts"] for r in rows)
            with self._changed:  # What was deleted meanwhile.
                for ts in [t for t in talk.messages if t not in found and t > first and float(t) < asked - GAP]:
                    del talk.messages[ts]
        self._put(key, talk.direct, rows)
        with self._changed:
            if talk.messages and read:
                last = next(reversed(talk.messages.values()))
                talk.read = read
                talk.unread = not last.me and last.id > read

    # Names and words

    def _person(self, user):
        """Somebody's name, and what to call them for short."""
        if user not in self._people:
            try:
                got = _ask("users.info", self._token, user=user)[0]["user"]
            except (Offline, Uncertain):
                return "Someone", "Someone"
            about = got.get("profile") or {}
            name = " ".join(str(about.get("display_name") or about.get("real_name") or got.get("real_name") or got.get("name") or "Someone").split())
            self._people[user] = name, name if got.get("is_bot") or user == "USLACKBOT" else name.split(" ")[0]
        return self._people[user]

    def _place(self, channel, direct):
        """Where a conversation is: what to call it, and up to when it was read, if Slack says."""
        if channel not in self._places:
            try:
                about = _ask("conversations.info", self._token, channel=channel)[0]["channel"]
                place = {"group": True, "reply": True, "read": about.get("last_read")}
                if about.get("is_im"):
                    title, short = self._person(about["user"])
                    place.update(title=title, short=short, group=False, reply=about["user"] != "USLACKBOT")
                elif about.get("is_mpim"):
                    people = _ask("conversations.members", self._token, channel=channel, limit=12)[0]["members"]
                    # Not a name first, or the watch would take it for the only person there.
                    title = "Group: " + ", ".join(self._person(p)[1] for p in people if p != self._me)
                    place.update(title=title, short=title)
                else:
                    place.update(title="#%s" % about["name"], short="#%s" % about["name"])
            except (Offline, Uncertain):
                name = "Slack" if direct else "#channel"
                return {"title": name, "short": name, "group": not channel.startswith("D"), "reply": True, "read": None}
            self._places[channel] = place
        return self._places[channel]

    def _content(self, event):
        text = plain(said(event), lambda user: self._person(user)[0], lambda channel: self._place(channel, False)["title"].lstrip("#"))
        files = [f for f in event.get("files") or [] if isinstance(f, dict)]
        pictures = tuple(functools.partial(self._photo, address) for address in map(thumb, files) if address)
        if files:
            text = ("%s %s" % (label(files), text)).strip()
        return text or "[Message]", pictures

    def _message(self, event):
        me, (text, pictures) = event.get("user") == self._me, self._content(event)
        who = "" if me else event.get("username") or (self._person(event["user"])[1] if event.get("user") else
                                                      (event.get("bot_profile") or {}).get("name") or "An app")
        return Message(event["ts"], text, int(float(event["ts"])), me, who, pictures[-1] if pictures else None, pictures=pictures)

    def _photo(self, address):
        status, headers, data = _fetch("GET", address, self._token)
        if status != 200 or not headers.get_content_type().startswith("image/"):
            raise ValueError("not a picture")
        return data

    # What outlives a restart: which conversations there are, as Slack can't list the threads I'm in. Never what they say

    def _remember(self):
        try:
            with open(self._path or os.devnull, encoding="utf-8") as f:
                kept = json.load(f)
            if kept["account"] == self._account:
                self._talks = {(str(c), str(t)): Talk(bool(direct), "%.6f" % float(last)) for c, t, direct, last in kept["talks"]}
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def _save(self):
        with self._saving:
            with self._changed:
                kept = json.dumps({"account": self._account, "talks": [[c, t, talk.direct, talk.last] for (c, t), talk in self._talks.items()]})
            if not self._path or kept == self._written or self._stop.is_set():
                return
            try:
                with os.fdopen(os.open(self._path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                    f.write(kept)
                os.replace(self._path + ".new", self._path)
                self._written = kept
            except OSError as e:
                print("slack: can't save (%s)" % e.strerror, flush=True)

    # For the connector

    def threads(self):
        with self._changed:
            # Only while it starts: if Slack is down, the other services shouldn't wait for it each time.
            self._changed.wait_for(lambda: self._problem != CONNECTING, 3)
            if self._problem:
                raise Offline(self._problem)
            out = []
            for (channel, thread), talk in self._talks.items():
                if talk.shown:
                    m = next(reversed(talk.messages.values()))
                    out.append(Thread("slack", "%s:%s" % (channel, thread) if thread else channel, talk.title(thread), m.text, m.ts, m.id, m.me, m.who,
                                      unread=talk.unread and not m.me, waiting=max(1, sum(not o.me and o.id > talk.read for o in talk.messages.values())), can_reply=talk.place["reply"], group=talk.place["group"]))
            return sorted(out, key=lambda t: t.last_id, reverse=True)[:LISTED]

    def messages(self, raw_id):
        channel, _, thread = raw_id.partition(":")
        with self._changed:
            talk = self._talks.get((channel, thread))
            return list(talk.messages.values()) if talk else []

    def send(self, raw_id, text):
        channel, _, thread = raw_id.partition(":")
        with self._changed:
            talk = self._talks.get((channel, thread))
        if not talk or not talk.place or not (thread or talk.direct):  # Never a new post in a channel.
            raise Offline("that conversation isn't there any more")
        ts = _ask("chat.postMessage", self._token, channel=channel, text=escaped(text), **({"thread_ts": thread} if thread else {}))[0].get("ts")
        if ts:  # It also comes back as an event, a moment later.
            with self._changed:
                talk.messages[ts] = Message(ts, text, int(float(ts)), True)
                talk.unread = False


def kept(folder):
    """Where the list of conversations is, or None if nothing is kept."""
    return os.path.join(folder, "slack.json") if folder else None


class Slack:
    """One person's Slack. Only ever answers in a conversation that's already there."""

    name = "slack"

    def __init__(self, app_token, user_token, path=None, suggest=False):
        self.suggest = suggest  # Whether a model may see any of it.
        self._space, self._left = Workspace.join(app_token, user_token, path), False

    def stop(self):
        if not self._left:
            self._left = True
            self._space.leave()

    def threads(self):
        return self._space.threads()

    def messages(self, thread):
        return self._space.messages(thread.raw_id)[-10:]

    def send(self, thread, text):
        self._space.send(thread.raw_id, text)
