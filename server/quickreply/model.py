"""What every connector speaks, so nothing else needs to know which service a thread is on."""

import hashlib
from dataclasses import dataclass, field


class Offline(Exception):
    """The service can't be reached. Nothing was sent."""


class Uncertain(Exception):
    """The send was handed over but not confirmed, so it must not be retried automatically."""


@dataclass
class Message:
    id: str
    text: str
    ts: int
    me: bool = False
    who: str = ""


@dataclass
class Thread:
    service: str
    raw_id: str
    name: str
    preview: str
    ts: int
    last_id: str = ""
    last_me: bool = False
    unread: bool = False
    can_reply: bool = True
    group: bool = False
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
