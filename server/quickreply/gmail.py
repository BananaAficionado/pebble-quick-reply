"""Gmail over IMAP and SMTP with an app password. Reads without marking anything as read."""

import email
import email.policy
import html
import imaplib
import re
import smtplib
import socket
from email.message import EmailMessage
from email.utils import parseaddr, parsedate_to_datetime

from .model import Message, Offline, Thread, Uncertain

_NO_REPLY = re.compile(r"(no|not|do-?not)[-_.]?reply|notifications?@|mailer-daemon", re.I)


def _parse(raw):
    return email.message_from_bytes(raw, policy=email.policy.default)


def _ts(msg):
    try:
        return int(parsedate_to_datetime(msg["Date"]).timestamp())
    except (TypeError, ValueError):
        return 0


def body_text(msg):
    """The part someone wrote, without quoted history or signature."""
    part = msg.get_body(("plain", "html"))
    if part is None:
        return ""
    try:
        text = part.get_content()
    except (LookupError, ValueError):
        return ""
    if part.get_content_type() == "text/html":
        text = re.sub(r"(?is)<(style|script|head|blockquote).*?</\1>", " ", text)
        text = re.sub(r"(?i)<br[^>]*>|</(p|div|tr|li)>", "\n", text)
        text = html.unescape(re.sub(r"<[^>]+>", "", text))
    text = text.replace("\r\n", "\n")
    text = re.split(r"(?m)^On [^\n]{5,200}(?:\n[^\n]{0,200})?wrote:\s*$|^-{2,} ?Original Message", text)[0]
    text = "\n".join(l for l in text.split("\n") if not l.startswith(">"))
    text = text.split("\n-- \n")[0]
    return re.sub(r"\s*\n\s*\n\s*", "\n", re.sub(r"[ \t]+", " ", text)).strip()


class Gmail:
    name = "gmail"

    def __init__(self, address, password, imap=None, smtp=None):
        self._address = address.lower()
        self._password = password.replace(" ", "")
        self._imap = imap or (lambda: imaplib.IMAP4_SSL("imap.gmail.com", timeout=10))
        self._smtp = smtp or (lambda: smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15))

    def _open(self):
        try:
            conn = self._imap()
            conn.login(self._address, self._password)
            return conn
        except imaplib.IMAP4.error:
            raise Offline("Gmail refused the sign-in") from None
        except (OSError, socket.timeout):
            raise Offline("Gmail isn't reachable") from None

    def _close(self, conn):
        try:
            conn.logout()
        except (OSError, imaplib.IMAP4.error):
            pass

    @staticmethod
    def _fetch(conn, uids, what):
        """[(attributes, bytes)] for each message, oldest first."""
        if not uids:
            return []
        _, data = conn.uid("FETCH", b",".join(uids).decode(), what)
        return [(d[0].decode(errors="replace"), d[1]) for d in data if isinstance(d, tuple)]

    def _is_me(self, msg):
        return parseaddr(msg.get("From", ""))[1].lower() == self._address

    def threads(self):
        conn = self._open()
        try:
            conn.select("INBOX", readonly=True)
            _, found = conn.uid("SEARCH", "X-GM-RAW", '"category:primary newer_than:7d"')
            rows = self._fetch(conn, (found[0] or b"").split()[-20:],
                               "(X-GM-THRID FLAGS BODY.PEEK[HEADER.FIELDS "
                               "(FROM REPLY-TO SUBJECT DATE MESSAGE-ID)])")
        except (OSError, imaplib.IMAP4.error):
            raise Offline("Gmail stopped answering") from None
        finally:
            self._close(conn)
        latest = {}
        for attributes, raw in rows:
            thread_id = re.search(r"X-GM-THRID (\d+)", attributes)
            if not thread_id:
                continue
            msg = _parse(raw)
            name, address = parseaddr(msg.get("From", ""))
            reply_to = parseaddr(msg.get("Reply-To", ""))[1] or address
            thread = Thread(self.name, thread_id[1], name or address, msg.get("Subject", "(no subject)"),
                            _ts(msg), msg.get("Message-ID", ""), self._is_me(msg),
                            unread="\\Seen" not in attributes,
                            can_reply=not _NO_REPLY.search(reply_to))
            if thread.ts >= getattr(latest.get(thread.raw_id), "ts", 0):
                latest[thread.raw_id] = thread
        return list(latest.values())

    def _load(self, thread):
        conn = self._open()
        try:
            _, boxes = conn.list()
            # "All Mail" is named in the account's language, so find it by its flag.
            everything = next((re.search(r'"([^"]+)"\s*$', b.decode())[1]
                               for b in boxes if b"\\All" in b), "[Gmail]/All Mail")
            conn.select('"%s"' % everything, readonly=True)
            _, found = conn.uid("SEARCH", "X-GM-THRID", thread.raw_id)
            rows = self._fetch(conn, (found[0] or b"").split()[-8:], "(BODY.PEEK[]<0.200000>)")
            return [_parse(raw) for _, raw in rows]
        except (OSError, imaplib.IMAP4.error):
            raise Offline("Gmail stopped answering") from None
        finally:
            self._close(conn)

    def messages(self, thread):
        out = []
        for msg in self._load(thread):
            me = self._is_me(msg)
            name, address = parseaddr(msg.get("From", ""))
            out.append(Message(msg.get("Message-ID", ""), body_text(msg) or "[No text]", _ts(msg), me,
                               "" if me else (name or address).split()[0]))
        return out

    def send(self, thread, text):
        """Answers the last person who wrote, never everyone on the thread."""
        history = self._load(thread)
        last = next((m for m in reversed(history) if not self._is_me(m)), None)
        if last is None:
            raise Offline("no one to reply to")
        to = parseaddr(last.get("Reply-To", ""))[1] or parseaddr(last.get("From", ""))[1]
        subject = " ".join(last.get("Subject", "").split())
        reply = EmailMessage()
        reply["From"], reply["To"] = self._address, to
        reply["Subject"] = subject if subject.lower().startswith("re:") else "Re: " + subject
        if last.get("Message-ID"):
            message_id = str(last["Message-ID"]).strip()
            reply["In-Reply-To"] = message_id
            reply["References"] = " ".join((str(last.get("References", "")) + " " + message_id).split())
        reply.set_content(text)
        try:
            smtp = self._smtp()
            smtp.login(self._address, self._password)
        except (OSError, smtplib.SMTPException):
            raise Offline("Gmail didn't accept the connection") from None
        try:
            smtp.send_message(reply)
        except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused):
            raise Offline("Gmail refused the message") from None
        except (OSError, smtplib.SMTPException):
            raise Uncertain("Gmail stopped answering") from None
        try:
            smtp.quit()
        except (OSError, smtplib.SMTPException):
            pass
