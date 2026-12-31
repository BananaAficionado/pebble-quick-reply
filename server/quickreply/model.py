"""What every connector speaks, so nothing else needs to know which service a thread is on."""

import hashlib
from dataclasses import dataclass, field
from typing import Callable, Optional


class Offline(Exception):
    """The service can't be reached. Nothing was sent."""


class Uncertain(Exception):
    """The send was handed over but not confirmed, so it must not be retried automatically."""


# What connectors put for things that aren't words, and how the watch says it.
SENT = {"[Photo]": "a photo", "[Video]": "a video", "[Voice message]": "a voice message", "[File]": "a file",
        "[Location]": "a location", "[Attachment]": "an attachment"}


def told(text, who, description="", photos=1):
    """"Sam sent a photo", or "3 photos", with any caption on the next line. None for a message that is only words."""
    label = next((s for s in SENT if text == s or text.startswith(s + " ")), None)
    if not label:
        return None
    several = label == "[Photo]" and photos > 1
    what = "%d photos" % photos if several else SENT[label]
    said = "%s sent %s" % (who, what) if who else "Sent %s" % what
    if description:
        said += (", the last: " if several else ": ") + description
    caption = text[len(label):].strip()
    return "%s\n%s" % (said, caption) if caption else said


@dataclass
class Message:
    id: str
    text: str
    ts: int
    me: bool = False
    who: str = ""
    picture: Optional[Callable] = field(default=None, repr=False, compare=False)  # Fetches the photo, if there is one, or else the last.
    until: float = 0  # When it disappears, if it does. Nothing may keep it past then.
    read: bool = False  # Whether I read it on another device, if the service says.
    pictures: tuple = field(default=(), repr=False, compare=False)  # The same for each of them, if there are several.

    @property
    def photos(self):
        """How many photos it has."""
        return len(self.pictures) or int(bool(self.picture))

    def photo(self, number=None):
        """What fetches one of them, counting from 0, or the one that stands for them all. None if there's no such photo."""
        if number is None or number == 0 and not self.pictures:
            return self.picture
        return self.pictures[number] if 0 <= number < len(self.pictures) else None


@dataclass
class Thread:
    service: str
    raw_id: str
    name: str
    preview: str
    ts: int
    last_id: str = ""
    last_me: bool = False
    last_who: str = ""
    unread: bool = False
    waiting: int = 0  # How many messages are unread, at least 1, or 0 if the service doesn't count them.
    can_reply: bool = True
    group: bool = False
    until: float = 0  # When its last message disappears, if it does.
    archived: bool = False  # Put away on the service. Listed only for a phone that asks.
    extra: dict = field(default_factory=dict)

    @property
    def id(self):
        digest = hashlib.sha256(self.raw_id.encode()).hexdigest()[:12]
        return "%s-%s" % (self.service, digest)

    @property
    def key(self):
        """Changes with each new message, so the phone can tell what it has already shown."""
        return hashlib.sha256(("%s\0%s\0%s" % (self.raw_id, self.last_id, self.ts)).encode()).hexdigest()[:12]
