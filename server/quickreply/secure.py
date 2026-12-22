"""Encrypts and authenticates everything between the phone and this server.

Both hold one secret key, copied by hand. Each message is sealed with NaCl's secretbox
(XSalsa20-Poly1305), so a network in between can neither read nor change it, with or without
Tailscale. src/pkjs/secure.js is the other half.
"""

import hashlib
import hmac
import json
import re
import threading
import time

from nacl.bindings import crypto_secretbox, crypto_secretbox_open
from nacl.exceptions import CryptoError

MAX_AGE = 120
PAD = 512


class Rejected(Exception):
    pass


def _derive(secret, purpose):
    return hashlib.sha512(b"quick-reply/2/" + purpose + b"/" + secret).digest()[:32]


class Channel:
    def __init__(self, key, clock=time.time):
        if not re.fullmatch(r"[0-9a-f]{64}", key):
            raise ValueError("the key must be 64 hexadecimal characters: openssl rand -hex 32")
        secret = bytes.fromhex(key)
        # A key for each direction, so an answer can't be played back as a request.
        self._requests = _derive(secret, b"request")
        self._answers = _derive(secret, b"answer")
        self._nonces = _derive(secret, b"answer-nonce")
        self._clock = clock
        self._lock = threading.Lock()
        self._seen = {}

    def open(self, wire):
        """The request inside, and its nonce. Raises Rejected for anything we didn't write just now."""
        try:
            raw = bytes.fromhex(wire)
            nonce, box = raw[:24], raw[24:]
            request = json.loads(crypto_secretbox_open(box, nonce, self._requests))
            sent = float(request["t"])
        except (ValueError, KeyError, TypeError, CryptoError):
            raise Rejected("unreadable") from None
        now = self._clock()
        if abs(now - sent) > MAX_AGE:
            raise Rejected("too old")
        with self._lock:
            for old in [n for n, t in self._seen.items() if abs(now - t) > 2 * MAX_AGE]:
                del self._seen[old]
            if nonce in self._seen:
                raise Rejected("repeated")
            self._seen[nonce] = now
        return request, nonce.hex()

    def seal(self, request_nonce, status, body):
        """Names the request it answers, so an old answer can't be passed off as a new one."""
        text = json.dumps({"re": request_nonce, "status": status, "body": body}).encode()
        # Padded, so its size says little about what it holds.
        text += b" " * (-len(text) % PAD)
        nonce = hmac.new(self._nonces, text, hashlib.sha512).digest()[:24]
        return (nonce + crypto_secretbox(text, nonce, self._answers)).hex()
