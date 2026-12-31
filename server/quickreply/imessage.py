"""iMessage and SMS through BlueBubbles Server, running on a Mac signed in to Messages."""

import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import uuid
from functools import partial

from .model import Message, Offline, Thread, Uncertain
from .pictures import LONGEST, MOST_BYTES

PAGE = 1000  # The most BlueBubbles gives at once.
LATEST = 15  # As many as the watch lists.


def _key(address):
    """One form for a phone number however it was typed: its last nine digits."""
    if "@" in address:
        return address.lower()
    digits = re.sub(r"\D", "", address)
    return digits[-9:] or address


class IMessage:
    name = "imessage"

    def __init__(self, url, password, filtered=False):
        self._url = url.rstrip("/")
        self._password = password
        self._names = None
        self._filtered = filtered  # Whether to list what Messages itself keeps apart.

    def _call(self, method, path, body=None, timeout=6, **query):
        query["password"] = self._password
        url = "%s/api/v1/%s?%s" % (self._url, path, urllib.parse.urlencode(query))
        request = urllib.request.Request(
            url, method=method, data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        # The URL holds the password, so no error raised from here may include it.
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.load(response).get("data")
        except urllib.error.HTTPError as e:
            raise Offline("BlueBubbles answered %d" % e.code) from None
        except urllib.error.URLError as e:
            if isinstance(e.reason, (TimeoutError, socket.timeout)):
                raise Offline("the Mac didn't answer") from None
            raise Offline("the Mac isn't reachable") from None
        except (TimeoutError, ConnectionError, ValueError):
            raise Uncertain("the Mac stopped answering") from None

    def _name(self, address):
        if self._names is None:
            names = {}
            for c in self._call("GET", "contact") or []:
                name = c.get("displayName") or " ".join(
                    filter(None, [c.get("firstName"), c.get("lastName")]))
                for entry in (c.get("phoneNumbers") or []) + (c.get("emails") or []):
                    if name and entry.get("address"):
                        names[_key(entry["address"])] = name
            self._names = names
        return self._names.get(_key(address), address)

    def _photo(self, attachment):
        """A smaller copy that BlueBubbles makes, which leaves out where and when it was taken."""
        wide, high = int(attachment.get("width") or 0), int(attachment.get("height") or 0)
        height = max(1, min(high, high * LONGEST // max(wide, high))) if wide and high else LONGEST
        url = "%s/api/v1/attachment/%s/download?%s" % (self._url, urllib.parse.quote(attachment["guid"], safe=""),
                                                       urllib.parse.urlencode({"height": height, "password": self._password}))
        with urllib.request.urlopen(url, timeout=15) as r:
            if r.headers.get_content_type() != "image/png":
                raise ValueError("not a smaller copy")  # The original says where it was taken.
            return r.read(MOST_BYTES + 1)

    def _message(self, m):
        said = m.get("text") or ""
        text = said.replace("\ufffc", "").strip()
        # A link's preview comes as attachments too, which nobody sent.
        sent = [] if text and "URLBalloon" in str(m.get("balloonBundleId")) else m.get("attachments") or []
        # A GIF comes as it is, not as a smaller copy.
        photos = [a for a in sent if a.get("guid") and str(a.get("mimeType") or "").startswith("image/")
                  and a["mimeType"] != "image/gif" and not a.get("isSticker")]
        if text:
            # Words can come with a photo, and the watch shows it beside the note this makes.
            if photos:
                text = "[Photo] " + text
            elif any(str(a.get("mimeType") or "").startswith(("image/", "video/", "audio/")) for a in sent):
                text = "[Attachment] " + text
        else:
            text = "[Photo]" if photos else "[Attachment]" if m.get("attachments") or "\ufffc" in said else "[Message]"
        handle = (m.get("handle") or {}).get("address", "")
        me = bool(m.get("isFromMe"))
        fetch = tuple(partial(self._photo, a) for a in photos)
        return Message(m["guid"], text, int((m.get("dateCreated") or 0) / 1000), me,
                       "" if me or not handle else self._name(handle).split()[0],
                       fetch[-1] if fetch else None, pictures=fetch, read=not me and bool(m.get("dateRead")))

    def threads(self):
        # BlueBubbles sorts only within each page, so every page is needed to find the latest chats.
        chats, page = [], None
        while page is None or len(page) == PAGE:
            page = self._call("POST", "chat/query", {
                "limit": PAGE, "offset": len(chats), "with": ["lastMessage"], "sort": "lastmessage"}) or []
            chats += page
        chats = sorted((c for c in chats if c.get("lastMessage") and (self._filtered or not c.get("isFiltered"))), key=lambda c: -(c["lastMessage"].get("dateCreated") or 0))
        out = []
        for chat in chats[:LATEST]:
            last = chat["lastMessage"]
            people = [self._name(p["address"]) for p in chat.get("participants") or []]
            name = chat.get("displayName") or ", ".join(people) or chat.get("chatIdentifier", "?")
            m = self._message(last)
            out.append(Thread(self.name, chat["guid"], name, m.text, m.ts, m.id, m.me, m.who,
                              unread=not m.me and not last.get("dateRead"), group=len(people) > 1))
        return out

    def messages(self, thread):
        path = "chat/%s/message" % urllib.parse.quote(thread.raw_id, safe="")
        rows = self._call("GET", path, limit=20, sort="DESC", **{"with": "handle,attachment"}) or []
        # Tapbacks arrive as messages of their own.
        rows = [r for r in rows if not r.get("associatedMessageType")]
        return [self._message(r) for r in reversed(rows[:10])]

    def send(self, thread, text):
        self._call("GET", "ping")  # Fails here, before anything is sent, when the Mac is off.
        try:
            self._call("POST", "message/text", {
                "chatGuid": thread.raw_id, "tempGuid": "qr-%s" % uuid.uuid4(),
                "message": text, "method": "apple-script"}, timeout=30)
        except Offline as e:
            raise Uncertain(str(e)) from None
