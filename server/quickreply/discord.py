"""What's different about Discord. Its bridge is older than the others, so signing in to it works in another way, and
it's the only one with servers to choose from. Conversations go through matrix.py like everyone's.
"""

import json
import re
import secrets
import sqlite3
import time
import urllib.parse
from contextlib import closing

import websocket

from .chats import ME
from .matrix import CONNECTING, MISSING, Bridge, Refused
from .model import Offline, Uncertain

NEWS = 5  # Discord's number for a channel where only a few people can post.
STUCK = "Discord didn't finish the sign-in. It may have asked for a CAPTCHA, which can't be shown here. Try again, or use a computer's browser"
TOKEN = {"type": "user_input", "login_id": "token", "step_id": "discord.token", "user_input": {"fields": [
    {"id": "token", "type": "password", "name": "What you copied"}]}}


class Discord(Bridge):
    _waiting = {}  # The sign-in with a QR code that's going on, if one is: its ID and its connection.
    _woken = 0

    def problem(self):
        try:
            now = self._call("GET", "v1/ping", timeout=5).get("Discord") or {}
        except (Refused, Offline, Uncertain):
            return MISSING % self.title
        if not now.get("logged_in"):
            return "it isn't signed in"
        if now.get("connected"):
            return None
        # It gives up after a few minutes without a connection, such as when the router restarts.
        if time.monotonic() - Discord._woken > 300:
            if Discord._woken:
                try:
                    self._call("POST", "v1/reconnect", {}, timeout=5)
                except (Refused, Offline, Uncertain):
                    pass
            Discord._woken = time.monotonic()
        return CONNECTING

    def flows(self):
        return [{"id": "qr", "name": "QR code", "description": ""}, {"id": "token", "name": "Token", "description": ""}]

    def start(self, flow):
        if flow != "qr":
            return TOKEN
        self.cancel()
        address = "ws%s/_matrix/provision/v1/login/qr?user_id=%s" % (self._url.removeprefix("http"), urllib.parse.quote(ME))
        try:
            link = websocket.create_connection(address, timeout=20, header=["Authorization: Bearer " + self._secret])
        except websocket.WebSocketBadStatusException as e:
            raise Refused(e.status_code, "") from None
        except (websocket.WebSocketException, OSError):
            raise Offline("it isn't running") from None
        login = secrets.token_hex(8)
        Discord._waiting[login] = link
        return self._next(login, link)

    def _next(self, login, link):
        try:
            told = json.loads(link.recv() or "{}")
        except (websocket.WebSocketException, OSError, ValueError):
            told = {}
        if told.get("code"):
            link.settimeout(150)  # Longer than the code lasts.
            return {"type": "display_and_wait", "login_id": login, "step_id": "discord.qr", "instructions": "Scan this code, then approve it in the app.",
                    "display_and_wait": {"type": "qr", "data": told["code"]}}
        self.cancel(login)
        if told.get("success"):
            return {"type": "complete"}
        raise Refused(400, STUCK if told.get("error") in (None, "Failed to log in") else str(told["error"])[:120])

    def step(self, login, step, txn, kind, fields=None):
        if login == "token":
            token = str((fields or {}).get("token", "")).strip().strip("\"'")
            if not re.fullmatch(r"[\w.-]{50,200}", token):
                raise Refused(400, "That doesn't look like the right value. Copy it again")
            self._call("POST", "v1/login/token", {"token": token})
            return {"type": "complete"}
        link = Discord._waiting.get(login)
        if link is None:
            raise Refused(400, "That sign-in is over. Start again")
        return self._next(login, link)

    def cancel(self, login=None):
        for one in [login] if login else list(Discord._waiting):
            link = Discord._waiting.pop(one, None)
            if link:
                link.close(timeout=1)

    def sign_out(self):
        self._call("POST", "v1/logout", {}, timeout=30)

    def servers(self):
        """The servers I'm in, and whether their channels are passed on."""
        found = self._call("GET", "v1/guilds", timeout=10).get("guilds") or []
        return sorted(({"id": g["id"], "name": g["name"], "on": g["bridging_mode"] != "nothing"} for g in found), key=lambda g: g["name"].lower())

    def use(self, server, on):
        path = "v1/guilds/" + urllib.parse.quote(server, safe="")
        if on:  # A channel is added once somebody posts in it, which asks less of Discord than adding them all.
            self._call("POST", path, {"auto_create_channels": False})
        else:
            self._call("DELETE", path)


class News:
    """The channels that only a few people can post in, from what the bridge keeps for itself."""

    def __init__(self, path):
        self._path, self._rooms = path, set()

    def refresh(self):
        try:
            with closing(sqlite3.connect("file:%s?mode=ro" % urllib.parse.quote(self._path), uri=True, timeout=1)) as db:
                self._rooms = {room for (room,) in db.execute("SELECT mxid FROM portal WHERE type = ? AND mxid IS NOT NULL", (NEWS,))}
        except sqlite3.Error as e:
            print("read-only channels: %s" % e, flush=True)

    def __contains__(self, room_id):
        return room_id in self._rooms
