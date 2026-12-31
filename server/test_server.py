import base64
import contextlib
import email.policy
import functools
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
import threading
import time
import unittest
from collections import OrderedDict
from concurrent.futures import wait
from unittest import mock
from zoneinfo import ZoneInfo
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import urllib.error
import urllib.request
import zipfile
import zlib
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler

from nacl.bindings import crypto_secretbox, crypto_secretbox_open
from nacl.signing import SigningKey
from PIL import Image

from quickreply.__main__ import Server, handler, run, begin
from quickreply.demo import Demo
from quickreply.discord import Discord, News
from quickreply import admin, chats, cloud, desktop, fallback, guard, pair, pictures, slack, suggest, thumbs, updates
from quickreply.matrix import Archive, Bridge, Chats, Matrix, Refused, Room, Sizes
from quickreply.fallback import Fallback
from quickreply.gmail import Gmail, body_text
from quickreply.host import Host, connectors, suggester
from quickreply.settings import Settings
from quickreply.slack import Slack, Workspace
from quickreply.imessage import IMessage
from quickreply.model import Message, Offline, Thread, Uncertain, told
from quickreply.secure import Channel, _derive
from quickreply.service import Service
from quickreply.stats import Stats
from quickreply.context import Context, Event, Forecast, ICalendars, Known
from quickreply.suggest import Ollama, Waiting, clean, kind_of

KEY = "a1" * 32


def serve(handler_class):
    server = Server(("127.0.0.1", 0), handler_class)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, "http://127.0.0.1:%d" % server.server_port


def fake(routes, seen):
    """A server answering from {(method, path prefix): body}."""
    class Fake(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _do(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            seen.append((self.command, self.path, json.loads(body) if body else None))
            for (method, prefix), answer in routes.items():
                if method == self.command and self.path.startswith(prefix):
                    if answer == "hang up":
                        self.connection.close()
                        return
                    data = json.dumps(answer).encode()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
            self.send_error(404)
        do_GET = do_POST = _do
    return Fake


def private(path):
    """Whether only its owner can read a file. Windows decides that by the folder, which is the user's own."""
    return os.name == "nt" or os.stat(path).st_mode & 0o777 == 0o600


class Phone:
    """What src/pkjs/secure.js does, on a server's own Channel class."""

    def __init__(self, url, key=KEY):
        self.url, self.key, self.count = url, key, 0

    def seal(self, **request):
        self.count += 1
        text = json.dumps(dict({"t": time.time(), "n": self.count}, **request)).encode()
        nonce = hashlib.sha512(text).digest()[:24]
        return nonce, (nonce + crypto_secretbox(text, nonce, _derive(bytes.fromhex(self.key), b"request"))).hex()

    def post(self, wire):
        with urllib.request.urlopen(self.url + "/v2", wire.encode(), timeout=5) as r:
            return r.read().decode()

    def open(self, nonce, wire):
        raw = bytes.fromhex(wire)
        answer = json.loads(crypto_secretbox_open(raw[24:], raw[:24], _derive(bytes.fromhex(self.key), b"answer")))
        assert answer["re"] == nonce.hex()
        return answer["status"], answer["body"]

    def call(self, **request):
        nonce, wire = self.seal(**request)
        return self.open(nonce, self.post(wire))


class Http(unittest.TestCase):
    def host(self):
        host = Host(Settings(env={"QR_KEY": KEY}))
        host.service = Service([Demo()], lambda n, m: ["A", "B", "C"])
        return host

    def setUp(self):
        self.server, self.url = serve(handler(self.host()))
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.phone = Phone(self.url)

    def test_a_test_message_goes_when_the_app_closes(self):
        host = Host(Settings(env={"QR_KEY": KEY}))
        server, url = serve(handler(host))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        phone, page = Phone(url), admin.Page(host, None)
        listed = lambda opening: [t["service"] for t in phone.call(op="threads", opening=opening)[1]["threads"]]
        self.assertEqual(listed("a"), [])
        page.send_test()
        self.assertEqual((listed("b"), listed("b"), page.test_step()["step"]), (["test"], ["test"], "shown"))
        self.assertEqual((listed("c"), page.test_step()["step"]), ([], "closed"))
        page.send_test()
        thread = phone.call(op="newest", seen=[], opening="d")[1]["thread"]
        phone.call(op="reply", id=thread["id"], text="Yes", nonce="n", opening="d")
        self.assertEqual((listed("d"), listed("e"), page.test_step()["step"]), (["test"], [], "answered"))

    def test_a_test_message_goes_there_and_back(self):
        host = Host(Settings(env={"QR_KEY": KEY}))
        host.service._suggester = lambda n, m: ["Yes", "No", "Maybe"]
        server, url = serve(handler(host))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        phone, page = Phone(url), admin.Page(host, None)
        self.assertEqual(phone.call(op="threads")[1]["threads"], [])
        self.assertEqual(phone.call(op="test")[0], 200)
        self.assertEqual(page.test_step()["step"], "sent")
        thread = phone.call(op="newest", seen=[])[1]["thread"]
        self.assertEqual((thread["service"], page.test_step()["step"]), ("test", "shown"))
        self.assertEqual(phone.call(op="suggestions", id=thread["id"])[1]["suggestions"], ["Yes", "No", "Maybe"])
        self.assertEqual(phone.call(op="reply", id=thread["id"], text="Yes", nonce="n")[1]["status"], "sent")
        self.assertEqual((page.test_step()["step"], host.replies, page.state()["conversations"]), ("answered", 0, 0))
        page.send_test()
        again = phone.call(op="newest", seen=[thread["key"]])[1]["thread"]
        self.assertNotEqual(again["key"], thread["key"])
        host.trial.sent_at -= 601
        host.service.refresh()
        self.assertEqual((phone.call(op="threads")[1]["threads"], page.test_step()["left"]), ([], 0))

    def refused(self, wire):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.phone.post(wire)
        caught.exception.close()
        return caught.exception.code

    def test_nothing_readable_on_the_wire(self):
        nonce, wire = self.phone.seal(op="threads")
        answer = self.phone.post(wire)
        self.assertIn("Sam Lee", json.dumps(self.phone.open(nonce, answer)))
        for text in (wire, answer, bytes.fromhex(wire).decode("latin1"), bytes.fromhex(answer).decode("latin1")):
            self.assertNotIn("Sam", text)
            self.assertNotIn("threads", text)

    def test_refuses_wrong_key_tampering_replay_old_and_plain(self):
        self.assertEqual(self.refused(Phone(self.url, "b" * 64).seal(op="threads")[1]), 403)
        _, wire = self.phone.seal(op="threads")
        self.assertEqual(self.refused(wire[:-1] + ("0" if wire[-1] != "0" else "1")), 403)
        self.phone.post(wire)
        self.assertEqual(self.refused(wire), 403)
        self.assertEqual(self.refused(self.phone.seal(op="threads", t=time.time() - 600)[1]), 403)
        self.assertEqual(self.refused(json.dumps({"op": "threads"})), 403)

    def test_weak_keys_are_refused(self):
        for key in ("", "password", "a" * 63):
            with self.assertRaises(ValueError):
                Channel(key)

    def test_read_suggest_and_reply_once(self):
        thread = self.phone.call(op="threads")[1]["threads"][0]
        self.assertEqual(thread["name"], "Sam Lee")
        i = thread["id"]
        self.assertEqual(self.phone.call(op="suggestions", id=i)[1]["suggestions"], ["A", "B", "C"])
        before = len(self.phone.call(op="messages", id=i)[1]["messages"])
        for _ in range(2):  # The phone retried.
            self.assertEqual(self.phone.call(op="reply", id=i, text="Yes", nonce="1")[1]["status"], "sent")
        messages = self.phone.call(op="messages", id=i)[1]["messages"]
        self.assertEqual(len(messages), before + 1)
        self.assertTrue(messages[-1]["me"])
        # Nothing to suggest once the last word is yours.
        self.assertEqual(self.phone.call(op="suggestions", id=i)[1]["suggestions"], [])

    def test_newest_shows_each_message_once(self):
        first = self.phone.call(op="newest", seen=[])[1]["thread"]
        self.assertEqual((first["name"], first["text"]), ("Sam Lee", "Want me to book a table for 4?"))
        self.assertIsNone(self.phone.call(op="newest", seen=[first["key"]])[1]["thread"])

    def test_bad_requests(self):
        self.assertEqual(self.phone.call(op="messages", id="nope")[0], 404)
        self.assertEqual(self.phone.call(op="nope")[0], 404)
        self.assertEqual(self.phone.call(op="newest", wait="x")[0], 400)


class Services(unittest.TestCase):
    def test_one_offline_service_leaves_the_rest(self):
        class Down:
            name = "imessage"

            def threads(self):
                raise Offline("the Mac isn't reachable")
        threads, offline = Service([Demo(), Down()]).threads()
        self.assertEqual((len(threads), offline), (3, ["imessage"]))

    def test_newest_waits_for_a_message_still_arriving(self):
        demo = Demo()
        service = Service([demo])
        seen = [t.key for t in demo.threads()]

        def arrive():
            demo._data["mum"][1].append(Message("new", "Are you up?", int(time.time()), who="Mum"))
        threading.Timer(1, arrive).start()
        thread, message = service.newest(seen, wait=6)
        self.assertEqual((thread.name, message.text), ("Mum", "Are you up?"))

    def test_uncertain_send_is_not_retried(self):
        class Flaky(Demo):
            sends = 0

            def send(self, thread, text):
                self.sends += 1
                raise Uncertain("no answer")
        flaky = Flaky()
        service = Service([flaky])
        thread = service.threads()[0][0]
        self.assertEqual([service.reply(thread, "Hi", "n")[0] for _ in range(2)], ["uncertain"] * 2)
        self.assertEqual(flaky.sends, 1)


class Suggestions(unittest.TestCase):
    def test_falls_back_to_the_second_server(self):
        seen = []
        answer = {"message": {"content": json.dumps({"yes": "Yes", "no": '"Not tonight"', "unsure": "yes"})}}
        server, url = serve(fake({("GET", "/api/version"): {}, ("POST", "/api/chat"): answer}, seen))
        got = Ollama(["http://127.0.0.1:9", url], "small:1b")("Sam", [Message("1", "Do you want dinner?", 0)])
        self.assertEqual(got, ["Yes", "Not tonight"])
        self.assertIn("New message: Do you want dinner?", seen[-1][2]["messages"][-1]["content"])
        server.shutdown(); server.server_close()

    def test_the_message_decides_the_kind(self):
        for text, kind in (("Did you want the spicy one or the mild one?", "choice"), ("Are you coming on Sunday?", "yes_no"),
                           ("Are you coming or not?", "yes_no"), ("What time do you land?", "question"),
                           ("How was the trip?", "check_in"), ("Why didn't you call?", "upset"),
                           ("Thanks for the lift!", "thanks"), ("I got the job", None), ("Tu viens dimanche ?", None)):
            self.assertEqual(kind_of(text), kind, text)

    def test_unhelpful_replies_are_dropped(self):
        asked = "Did you want the spicy one or the mild one?"
        self.assertEqual(clean(["Do you want the spicy one or the mild one", "Do you want the spicy one or the mild one?",
                                "The spicy one please"], asked, asked), ["The spicy one please"])
        self.assertEqual(clean(["I land at 9", "I'm in on Monday", "I'm just a robot", "Not sure yet"], "When?", "When?"),
                         ["Not sure yet"])

    def test_nothing_is_suggested_for_codes(self):
        self.assertEqual(Ollama(["http://127.0.0.1:9"], "small:1b")("Eve", [Message("1", "What's your PIN?", 0)]), [])

    def test_no_model_running(self):
        self.assertEqual(Ollama(["http://127.0.0.1:9"], "small:1b")("Sam", []), [])

    def test_refuses_cloud_models(self):
        for model in ("big:cloud", "big:120b-cloud"):
            with self.assertRaises(ValueError):
                Ollama([], model)

    def test_clean_bad_output(self):
        self.assertEqual(clean("not a list"), [])
        self.assertEqual(clean(["My PIN is 1234", "x" * 200, "Pinning it down", ""]), ["Pinning it down"])


class Relevance(unittest.TestCase):
    now = datetime(2026, 12, 22, 10, tzinfo=timezone(timedelta(hours=11)))  # A Tuesday.

    def about(self, message, kind=None):
        def event(day, start, end, title):
            return Event(title, self.now.replace(day=day, hour=start), self.now.replace(day=day, hour=end))
        events = [event(22, 19, 21, "Therapy"), event(25, 14, 15, "Flight to Sydney"), event(27, 12, 14, "Lunch with Priya")]
        rain = {26: 85}
        return Context(lambda a, b: [e for e in events if e.start < b and e.end > a],
                       lambda d: Forecast("rain", 11, 16, rain.get(d.day, 0)), lambda: self.now).about(message, kind or kind_of(message))

    def test_unrelated_messages_are_told_nothing(self):
        for text in ("Did you want the spicy one or the mild one?", "Can anyone bring a spare tent?", "Where did you park?",
                     "Did you finish the report today?", "Can you pick up 2 pizzas?", "Why didn't you call me?"):
            known = self.about(text)
            self.assertEqual((known.facts, known.fixed, known.kind), ([], {}, ""), text)

    def test_busy_or_free_without_saying_why(self):
        busy = self.about("Are you free tonight?")
        self.assertEqual((busy.first, list(busy.fixed)), ("no", ["no"]))
        self.assertEqual(self.about("Dinner on Thursday at 7?").first, "yes")
        self.assertEqual(self.about("Are you coming for lunch on Sunday?").first, "no")
        self.assertEqual(self.about("Can we talk at 8:30pm tonight?").first, "no")
        weekend = self.about("What are you up to this weekend?")
        self.assertEqual(weekend.facts, ["Me is free Saturday.", "Sunday Me is busy 12pm to 2pm, and free otherwise."])
        for text in ("Are you free tonight?", "Any plans tonight?", "What time is lunch on Sunday?", "What are you doing today?"):
            self.assertNotRegex(repr(self.about(text)), "Therapy|Priya", text)

    def test_details_and_weather(self):
        self.assertEqual(self.about("What time does your flight get in?").facts, ["Me's flight ends at 3pm Friday."])
        self.assertIn("85% chance", self.about("Is it going to rain on Saturday?").facts[0])
        self.assertIn("unsure", self.about("Want to go for a hike on Saturday?").fixed)
        self.assertEqual(self.about("Want to go for a hike on Sunday?").fixed, {})

    def test_a_broken_calendar_costs_nothing_else(self):
        def broken(start, end):
            raise OSError("https://secret")
        self.assertEqual(Context(broken).about("Are you free tonight?", "yes_no").facts, [])

    def test_reads_a_calendar_feed(self):
        feed = "\r\n".join((
            "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//t//t//EN",
            "BEGIN:VEVENT", "UID:1", "SUMMARY:Gym", "DTSTART:20261201T070000Z", "DTEND:20261201T080000Z", "RRULE:FREQ=WEEKLY", "END:VEVENT",
            "BEGIN:VEVENT", "UID:2", "SUMMARY:Birthday", "DTSTART;VALUE=DATE:20261222", "DTEND;VALUE=DATE:20261223", "END:VEVENT",
            "END:VCALENDAR", ""))

        class Feed(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(feed.encode())
        server, url = serve(Feed)
        events = ICalendars([url + "/basic.ics"])(self.now, self.now + timedelta(hours=12))
        self.assertEqual([(e.title, e.start.hour, e.end.hour) for e in events], [("Gym", 18, 19)])
        server.shutdown(); server.server_close()


class IMessages(unittest.TestCase):
    chat = {"guid": "iMessage;-;+61400111222", "displayName": "", "participants": [{"address": "+61400111222"}],
            "lastMessage": {"guid": "m1", "text": "Hi", "isFromMe": False, "dateCreated": 1700000000000}}

    def start(self, routes):
        self.seen = []
        self.server, url = serve(fake(routes, self.seen))
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        return IMessage(url, "secret")

    def test_groups_are_marked(self):
        group = dict(self.chat, guid="iMessage;+;chat1", displayName="Hike",
                     participants=[{"address": "+61400111222"}, {"address": "+61400333444"}])
        im = self.start({("GET", "/api/v1/contact"): {"data": []},
                         ("POST", "/api/v1/chat/query"): {"data": [self.chat, group]}})
        self.assertEqual([(t.name == "Hike", t.group) for t in im.threads()], [(False, False), (True, True)])

    def test_what_messages_filters_is_left_out_unless_wanted(self):
        im = self.start({("GET", "/api/v1/contact"): {"data": []}, ("POST", "/api/v1/chat/query"): {"data": [
            dict(self.chat, isFiltered=False), dict(self.chat, guid="codes", isFiltered=True)]}})
        self.assertEqual([t.raw_id for t in im.threads()], [self.chat["guid"]])
        self.assertEqual(len(IMessage(im._url, "secret", filtered=True).threads()), 2)

    def test_the_latest_chats_are_listed_wherever_they_are(self):
        chats = [dict(self.chat, guid="c%d" % i, lastMessage=dict(self.chat["lastMessage"], guid="m%d" % i, dateCreated=i * 1000))
                 for i in range(1, 38)] + [dict(self.chat, guid="empty", lastMessage=None)]
        im = self.start({("GET", "/api/v1/contact"): {"data": []}, ("POST", "/api/v1/chat/query"): {"data": chats}})
        self.assertEqual([t.ts for t in im.threads()], list(range(37, 22, -1)))
        self.assertGreater(self.seen[0][2]["limit"], 37)

    def test_names_come_from_contacts_and_tapbacks_are_dropped(self):
        im = self.start({
            ("GET", "/api/v1/contact"): {"data": [{"displayName": "Ana Ruiz", "phoneNumbers": [{"address": "0400 111 222"}]}]},
            ("POST", "/api/v1/chat/query"): {"data": [self.chat]},
            ("GET", "/api/v1/chat/"): {"data": [
                {"guid": "m2", "text": "Liked", "associatedMessageType": "like", "dateCreated": 2000},
                {"guid": "m1", "text": "Hi", "handle": {"address": "+61400111222"}, "dateCreated": 1000}]}})
        thread = im.threads()[0]
        self.assertEqual((thread.name, thread.ts, thread.unread), ("Ana Ruiz", 1700000000, True))
        self.assertEqual([(m.who, m.text) for m in im.messages(thread)], [("Ana", "Hi")])
        self.assertIn("iMessage%3B-%3B%2B61400111222", self.seen[-1][1])

    def test_send(self):
        im = self.start({("GET", "/api/v1/ping"): {"data": "pong"}, ("POST", "/api/v1/message/text"): {"data": {}}})
        im.send(Thread("imessage", "g", "", "", 0), "Yes")
        self.assertEqual((self.seen[-1][2]["chatGuid"], self.seen[-1][2]["message"]), ("g", "Yes"))

    def test_mac_off_is_offline_and_dropped_send_is_uncertain(self):
        with self.assertRaises(Offline) as caught:
            IMessage("http://127.0.0.1:9", "secret").send(Thread("imessage", "g", "", "", 0), "Yes")
        self.assertNotIn("secret", str(caught.exception))
        im = self.start({("GET", "/api/v1/ping"): {"data": "pong"}, ("POST", "/api/v1/message/text"): "hang up"})
        with self.assertRaises(Uncertain):
            im.send(Thread("imessage", "g", "", "", 0), "Yes")


class FakeImap:
    def __init__(self, box):
        self.box = box

    def login(self, *a): pass
    def logout(self): pass
    def list(self): return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\All \\HasNoChildren) "/" "[Gmail]/Alle"']

    def select(self, name, readonly):
        assert readonly
        self.selected = name

    def uid(self, command, *args):
        if command == "SEARCH":
            return "OK", [b" ".join(b"%d" % (i + 1) for i in range(len(self.box)))]
        assert "PEEK" in args[1]
        return "OK", [x for i, m in enumerate(self.box)
                      for x in ((b"%d (X-GM-THRID 77 FLAGS () BODY[] {9}" % i, bytes(m)), b")")]


class Gmails(unittest.TestCase):
    def mail(self, sender, text, date, **headers):
        m = EmailMessage(policy=email.policy.default)
        m["From"], m["Subject"], m["Date"] = sender, "Lunch", date
        for k, v in headers.items():
            m[k.replace("_", "-")] = v
        m.set_content(text)
        return m

    def test_read_and_reply_in_thread(self):
        sent = []

        class Smtp:
            def login(self, *a): pass
            def send_message(self, m): sent.append(m)
            def quit(self): pass
        box = [self.mail("Ana Ruiz <ana@x.org>", "Free at 1?\n\nOn Mon, Ana wrote:\n> old", "Mon, 01 Dec 2025 10:00:00 +0000", Message_ID="<a@x>"),
               self.mail("me@gmail.com", "Checking", "Mon, 01 Dec 2025 11:00:00 +0000", Message_ID="<b@x>")]
        gmail = Gmail("me@gmail.com", "pw", imap=lambda: FakeImap(box), smtp=Smtp)
        thread = gmail.threads()[0]
        self.assertTrue(thread.last_me)
        self.assertEqual([(m.me, m.text) for m in gmail.messages(thread)], [(False, "Free at 1?"), (True, "Checking")])
        gmail.send(thread, "Yes!")
        self.assertEqual((sent[0]["To"], sent[0]["Subject"], sent[0]["In-Reply-To"]), ("ana@x.org", "Re: Lunch", "<a@x>"))

    def test_no_reply_senders(self):
        box = [self.mail("Shop <no-reply@shop.com>", "Sale", "Mon, 01 Dec 2025 10:00:00 +0000")]
        self.assertFalse(Gmail("me@gmail.com", "p", imap=lambda: FakeImap(box)).threads()[0].can_reply)

    def test_html_only(self):
        m = EmailMessage()
        m.set_content("<style>x{}</style><p>Hi &amp; bye</p><blockquote>old</blockquote>", subtype="html")
        from quickreply.gmail import _parse
        self.assertEqual(body_text(_parse(bytes(m))), "Hi & bye")


class Unanswered(unittest.TestCase):
    def waiting(self, *rows, gap=60):
        return Waiting([Message(str(i), text, i * gap, me=who == "Me", who="" if who == "Me" else who)
                        for i, (who, text) in enumerate(rows)])

    def test_one_person_over_several_messages(self):
        w = self.waiting(("Me", "Hi"), ("Sam", "are you around"), ("Sam", "tonight?"), ("Sam", "no rush"))
        self.assertEqual((w.text, len(w.asked), w.group), ("are you around\ntonight?\nno rush", 1, False))
        self.assertEqual(kind_of(w.text), "yes_no")
        self.assertEqual(len(self.waiting(("Sam", "Can you get milk?"), ("Sam", "Did you book the vet?")).asked), 2)

    def test_what_me_answered_is_done(self):
        w = self.waiting(("Sam", "Free Friday?"), ("Me", "Yep"), ("Sam", "Great, see you then"))
        self.assertEqual((w.text, w.asked), ("Great, see you then", []))
        self.assertEqual(self.waiting(("Sam", "Lunch?"), ("Sam", "Morning!"), gap=86400).text, "Morning!")

    def test_group_still_answering(self):
        w = self.waiting(("Sam", "Who's up for the beach?"), ("Priya", "I\u2019m in!"), ("Tom", "me too, can bring snacks"))
        self.assertEqual((w.text, [m.who for m in w.since]), ("Who's up for the beach?", ["Priya", "Tom"]))
        self.assertEqual(kind_of(w.text), "yes_no")

    def test_group_moved_on(self):
        w = self.waiting(("Sam", "Who's up for the beach?"), ("Priya", "I'm in!"), ("Tom", "Guys I got the job!!"))
        self.assertEqual((w.text, w.since), ("Guys I got the job!!", []))

    def test_group_question_for_someone_else(self):
        for text in ("Priya, did you bring the tent?", "did you bring the tent priya?"):
            self.assertTrue(self.waiting(("Priya", "yeah!"), ("Sam", text)).elsewhere, text)
        self.assertFalse(self.waiting(("Priya", "yeah!"), ("Sam", "Priya's coming, are you?")).elsewhere)


class Reading(unittest.TestCase):
    def test_opening_or_answering_marks_as_read(self):
        service = Service([Demo()])

        def unread():
            return {t["name"]: t["unread"] for t in run(service, {"op": "threads"})[1]["threads"]}

        ids = {t["name"]: t["id"] for t in run(service, {"op": "threads"})[1]["threads"]}
        first, second = [n for n, u in unread().items() if u][:2]
        run(service, {"op": "messages", "id": ids[first]})
        self.assertEqual((unread()[first], unread()[second]), (False, True))
        run(service, {"op": "reply", "id": ids[second], "text": "Ok", "nonce": "n"})
        self.assertFalse(unread()[second])
        for _ in range(8):
            service.arrive()
        self.assertTrue(unread()[first], "a new message should show again")

    def test_counts_what_nobody_has_read(self):
        service, seen = Service([Demo()]), []

        def newest(**more):
            thread = run(service, {"op": "newest", "seen": seen, **more})[1]["thread"]
            seen.append(thread["key"])
            return thread

        def sam(text):
            """Sam says something, and nobody else does."""
            demo = service._connectors["demo"]
            demo._arriving = iter([("sam", text)])
            service.arrive()

        first = newest()  # Sam's last two, as I answered the ones before.
        self.assertEqual((first["name"], first["waiting"], first["group"]), ("Sam Lee", 2, False))
        sam("Hello?")
        second = newest()
        self.assertEqual(second["waiting"], 3, "seeing one isn't reading it")
        run(service, {"op": "messages", "id": second["id"], "peek": True})
        sam("Anyone?")
        third = newest()
        self.assertEqual(third["waiting"], 4, "nor is a chat that opened by itself")
        sam("Never mind")
        # The phone says which one was read, which is no longer the last.
        self.assertEqual(run(service, {"op": "read", "read": [{"id": third["id"], "message": third["message"], "key": third["key"]}]}), (200, {}))
        fourth = newest()
        self.assertEqual((fourth["waiting"], fourth["unread"]), (1, True))
        sam("Bye")
        fifth = newest(read=[{"id": fourth["id"], "message": fourth["message"], "key": fourth["key"]}, {"id": "gone"}])
        self.assertEqual(fifth["waiting"], 1, "should hear of it as the app opens too")
        run(service, {"op": "reply", "id": fifth["id"], "text": "Hi", "nonce": "n"})
        sam("There you are")
        self.assertEqual(newest()["waiting"], 1)

    def test_what_was_read_elsewhere_is_not_counted(self):
        service = Service([])
        said = [Message(str(i), "Hi", i, read=i == 1) for i in range(5)]
        thread = Thread("imessage", "a", "Sam", "Hi", 4, "4")
        self.assertEqual(service.waiting(thread, said), 3)
        self.assertEqual(service.waiting(replace(thread, waiting=2), said), 2, "the service may know better")
        self.assertEqual(service.waiting(thread, said + [Message("5", "Ok", 5, True)]), 1)

    def test_a_tuned_model_gets_only_the_chat(self):
        seen = []
        server, url = serve(fake({("GET", "/api/version"): {}, ("POST", "/api/chat"): {
            "message": {"content": "Yes, count me in\nNot today, sorry\nLet me check"}}}, seen))
        self.addCleanup(server.shutdown)
        got = Ollama([url], "quick-reply:1.7b")("Sam", [Message("1", "Do you want dinner?", 0)])
        self.assertEqual(got, ["Yes, count me in", "Not today, sorry", "Let me check"])
        asked = [body["messages"][0]["content"] for _, path, body in seen if path == "/api/chat"]
        self.assertEqual(asked, ["Sam: Do you want dinner?\n\nThree replies from Me:"])


    def test_a_tuned_model_leaves_facts_to_the_other(self):
        class Knows:
            def about(self, text, kind):
                return Known(["Me's flight starts at 6am."], "known")
        seen = []
        server, url = serve(fake({("GET", "/api/version"): {}, ("POST", "/api/chat"): {"message": {
            "content": json.dumps({"answer": "It's at 6am", "short": "6am", "offer": "6am, see you there?"})}}}, seen))
        self.addCleanup(server.shutdown)
        got = Ollama([url], "quick-reply:1.7b", context=Knows(), facts_model="qwen3:1.7b")("Sam", [Message("1", "When's your flight?", 0)])
        self.assertEqual(got, ["It's at 6am", "6am", "6am, see you there?"])
        self.assertEqual([b["model"] for _, path, b in seen if path == "/api/chat"], ["qwen3:1.7b"])


class InRooms(unittest.TestCase):
    ROOM, SAM = "!r:quickreply.local", "@whatsapp_1:quickreply.local"

    def setUp(self):
        self.matrix = Matrix.__new__(Matrix)
        self.matrix._rooms, self.matrix._statuses = {}, OrderedDict()
        self.matrix._changed, self.matrix._problem = threading.Condition(), None
        self.matrix._call = self.called
        self.sent, self.outcome = [], "SUCCESS"
        self.bridge = mock.Mock(problem=lambda: None)
        self.chats = Chats("whatsapp", "", "", "", self.matrix, self.bridge)
        self.take(state=[
            self.state("m.bridge", "x", {"bridgebot": "@whatsappbot:quickreply.local"}), self.state("m.room.name", "", {"name": "Sam Lee"}),
            *(self.state("m.room.member", who, {"membership": "join", "displayname": name})
              for who, name in ((self.SAM, "Sam Lee"), ("@me:quickreply.local", "me"), ("@whatsappbot:quickreply.local", "Bridge")))])

    def state(self, kind, key, content):
        return {"type": kind, "state_key": key, "content": content, "sender": "@whatsappbot:quickreply.local"}

    def said(self, event_id, text, who=SAM, kind="m.text", **more):
        return {"type": "m.room.message", "event_id": event_id, "sender": who, "origin_server_ts": 1000 * 1700000000,
                "content": dict({"msgtype": kind, "body": text}, **more)}

    def take(self, *timeline, state=()):
        self.matrix._take({"rooms": {"join": {self.ROOM: {"state": {"events": list(state)}, "timeline": {"events": list(timeline)}}}}})

    def called(self, method, path, body=None, patience=0, **query):
        self.sent.append(body)
        status = {"m.relates_to": {"event_id": "$mine"}, "status": self.outcome, "message": "Not allowed"}
        threading.Timer(0.05, lambda: self.take({"type": "com.beeper.message_send_status", "content": status, "sender": "b"})).start()
        return {"event_id": "$mine"}


class ChatRooms(InRooms):
    def test_reads_a_conversation(self):
        self.assertEqual(self.chats.threads(), [])  # Nothing said yet.
        self.take(self.said("$1", "Hi"), self.said("$2", "beach.jpg", kind="m.image", filename="beach.jpg"),
                  self.said("$3", "Look!", kind="m.image", filename="b.jpg"), self.said("$4", "a notice", "@whatsappbot:quickreply.local"),
                  self.said("$5", "* Hello", **{"m.relates_to": {"rel_type": "m.replace", "event_id": "$1"}, "m.new_content": {"body": "Hello"}}),
                  {"type": "m.room.redaction", "redacts": "$2", "content": {}, "sender": self.SAM, "event_id": "$6"},
                  self.said("$7", "Nice", "@me:quickreply.local"))
        thread, = self.chats.threads()
        self.assertEqual((thread.name, thread.group, thread.last_me, thread.can_reply), ("Sam Lee", False, True, True))
        self.assertEqual([(m.who, m.text) for m in self.chats.messages(thread)], [("Sam", "Hello"), ("Sam", "[Photo] Look!"), ("", "Nice")])

    def test_archived_chats_are_left_out(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            path = os.path.join(folder, "whats app.db")
            db = sqlite3.connect(path)
            self.addCleanup(db.close)
            # As whatsmeow makes them, and written to while they're read.
            db.executescript("""PRAGMA journal_mode=WAL;
                CREATE TABLE whatsmeow_chat_settings (our_jid TEXT, chat_jid TEXT, muted_until BIGINT NOT NULL DEFAULT 0,
                    pinned BOOLEAN NOT NULL DEFAULT false, archived BOOLEAN NOT NULL DEFAULT false, PRIMARY KEY (our_jid, chat_jid));
                CREATE TABLE whatsmeow_lid_map (lid TEXT PRIMARY KEY, pn TEXT UNIQUE NOT NULL);""")
            db.execute("INSERT INTO whatsmeow_lid_map VALUES ('9', '61400111222')")

            def put(chat, archived):
                db.execute("INSERT OR REPLACE INTO whatsmeow_chat_settings (our_jid, chat_jid, archived) VALUES ('me', ?, ?)", (chat, archived))
                db.commit()

            service = Service([Chats("whatsapp", "", "", "", self.matrix, self.bridge, Archive(path))])
            self.addCleanup(service.stop)

            def shown(**asked):
                """How many a phone gets, both in its list and as something new."""
                service.refresh()
                listed = len(run(service, dict({"op": "threads"}, **asked))[1]["threads"])
                service._listed_at = 0
                with mock.patch("quickreply.service.time.time", return_value=1700000060):
                    new = run(service, dict({"op": "newest", "wait": 0}, **asked))[1]["thread"]
                self.assertEqual(listed, int(bool(new)))
                return listed

            self.take(self.said("$1", "Hi"), state=[self.state("m.bridge", "x", {
                "bridgebot": "@whatsappbot:quickreply.local", "channel": {"id": "9@lid"}})])
            self.assertEqual(shown(), 1)
            put("61400111222@s.whatsapp.net", True)  # Under the other name for the same person.
            self.assertEqual(shown(), 0)
            self.take(self.said("$2", "Hello?"))
            self.assertEqual(shown(), 0)
            self.assertEqual(shown(archived=True), 1)
            self.assertEqual(shown(archived="false"), 0)
            put("9@lid", False)
            self.assertEqual(shown(), 1)
            put("9@lid", True)
            self.assertEqual(shown(), 0)
            db.execute("DROP TABLE whatsmeow_lid_map")
            db.commit()
            with contextlib.redirect_stdout(io.StringIO()) as said:
                self.assertEqual((shown(), shown()), (0, 0))  # As last known.
            self.assertEqual(said.getvalue().count("archived chats:"), 1)
            db.close()

    def test_an_instagram_request_waits_until_it_is_accepted(self):
        self.chats = Chats("instagram", "", "", "", self.matrix, self.bridge)
        bridge = lambda request: self.state("m.bridge", "x", {
            "bridgebot": "@instagrambot:quickreply.local", "channel": {"id": "1", "com.beeper.message_request": request}})
        self.take(self.said("$1", "Buy followers"), state=[bridge(True)])
        self.assertEqual(self.chats.threads(), [])
        self.take(state=[bridge(False)])
        self.assertEqual([t.preview for t in self.chats.threads()], ["Buy followers"])

    def test_messages_from_before_linking_are_not_unread(self):
        made = lambda ts: dict(self.state("m.room.create", "", {}), origin_server_ts=1000 * ts)
        self.take(made(1700000100), self.said("$1", "Old news"))
        self.matrix._rooms[self.ROOM].unread = 1
        self.assertFalse(self.chats.threads()[0].unread)
        self.take(dict(self.said("$2", "New"), origin_server_ts=1000 * 1700000200))
        self.matrix._rooms[self.ROOM].unread = 2
        thread = self.chats.threads()[0]
        self.assertTrue(thread.unread)
        service, said = Service([]), self.chats.messages(thread)
        self.assertEqual((len(said), service.waiting(thread, said)), (2, 1), "nor counted")
        self.take(dict(self.said("$2b", "More"), origin_server_ts=1000 * 1700000210))
        for unread, waiting in ((3, 2), (1, 1), (0, 1)):  # None are left once they've been read on the phone.
            self.matrix._rooms[self.ROOM].unread = unread
            thread = self.chats.threads()[0]
            self.assertEqual(service.waiting(thread, self.chats.messages(thread)), waiting)
        self.matrix._rooms[self.ROOM].unread = 3
        # Someone new writes, and the bridge makes a room for it a moment later.
        self.ROOM = "!new:quickreply.local"
        self.take(dict(self.said("$3", "Hello"), origin_server_ts=1000 * 1700000300),
                  state=[made(1700000302), self.state("m.bridge", "x", {"bridgebot": "@whatsappbot:quickreply.local"})])
        self.matrix._rooms[self.ROOM].unread = 1
        self.assertEqual([t.unread for t in self.chats.threads()], [True, True])

    def test_sending_waits_for_the_other_service(self):
        self.take(self.said("$1", "Hi"))
        thread, = self.chats.threads()
        self.chats.send(thread, "Hello!")
        self.assertEqual(self.sent, [{"msgtype": "m.text", "body": "Hello!"}])
        self.matrix._statuses.clear()
        self.outcome = "FAIL_PERMANENT"
        with self.assertRaisesRegex(Offline, "Not allowed"):
            self.chats.send(thread, "Again")
        self.matrix._statuses.clear()
        self.outcome = "PENDING"
        with self.assertRaises(Uncertain):
            self.matrix.send(self.ROOM, "Again", "WhatsApp", wait=0.2)

    def test_signed_out_sends_nothing(self):
        self.take(self.said("$1", "Hi"))
        thread, = self.chats.threads()
        self.bridge.problem = lambda: "it isn't signed in"
        self.chats._asked = 0
        with self.assertRaises(Offline):
            self.chats.send(thread, "Hello!")
        self.assertEqual(self.sent, [])

    def test_a_new_sign_in_gets_time_to_connect(self):
        states = ["CONNECTING", "", "CONNECTED"]
        bridge = Bridge("whatsapp", "")
        bridge.logins = lambda: [{"state": {"state_event": states.pop(0) if len(states) > 1 else states[0]}}]
        self.assertEqual(bridge.problem(), "it's still connecting")
        bridge.settle(patience=5, pause=0)
        self.assertIsNone(bridge.problem())
        states[:] = ["TRANSIENT_DISCONNECT"]
        self.assertEqual(bridge.problem(), "it's reconnecting")

    def test_a_problem_is_asked_about_again_sooner(self):
        self.bridge.problem = lambda: "it's still connecting"
        with self.assertRaises(Offline):
            self.chats.threads()
        self.bridge.problem = lambda: None
        with mock.patch("quickreply.matrix.time.monotonic", return_value=self.chats._asked + 4):
            self.chats._check()

    def test_setup_is_private_and_happens_once(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = Settings(os.path.join(folder, "settings.env"))
            self.assertTrue(chats.set_up(os.path.join(folder, "chats"), settings))
            files = [p for p in Path(folder).rglob("*") if p.is_file()]
            self.assertTrue(all(private(p) for p in files))
            before = {p: p.read_bytes() for p in files}
            self.assertFalse(chats.set_up(os.path.join(folder, "chats"), settings))
            self.assertEqual(before, {p: p.read_bytes() for p in files})

    def test_adding_a_service_keeps_the_others(self):
        with tempfile.TemporaryDirectory() as folder:
            settings, at = Settings(os.path.join(folder, "settings.env")), os.path.join(folder, "chats")
            self.assertEqual(chats.set_up(at, settings), ["whatsapp", "messenger"])
            settings.save({"QR_WHATSAPP": "1"})
            # As an older version left it, and used since.
            settings._path and Path(settings._path).write_text("".join(
                row for row in Path(settings._path).read_text().splitlines(True) if not row.startswith("QR_CHATS")))
            Path(at, "whatsapp", "whatsapp.db").write_bytes(b"the sign-in")
            Path(at, "matrix", "matrix.db").write_bytes(b"the messages")
            home, was = Path(at, "matrix", "homeserver.yaml"), settings.all()
            before = {p: p.read_bytes() for p in Path(at).rglob("*") if p.is_file()}
            matrix = json.loads(before.pop(home))

            self.assertEqual(chats.set_up(at, settings, ["telegram", "whatsapp"]), ["telegram"])
            self.assertEqual(before, {p: p.read_bytes() for p in before})
            self.assertEqual(settings.all(), dict(was, QR_CHATS="whatsapp,messenger,telegram"))
            matrix["app_service_config_files"].append("/data/telegram.yaml")
            self.assertEqual(matrix["redaction_retention_period"], "1m")
            self.assertEqual(json.loads(home.read_text()), matrix)
            self.assertEqual(chats.set_up(at, settings, ["telegram"]), [])

            # An older version's message store also learns to forget what disappears.
            home.write_text(json.dumps({k: v for k, v in matrix.items() if k not in chats.FORGETTING}))
            self.assertEqual(chats.set_up(at, settings, ["signal"]), ["signal"])
            self.assertEqual(json.loads(home.read_text()), dict(matrix, app_service_config_files=[*matrix["app_service_config_files"], "/data/signal.yaml"]))
            self.assertTrue(json.loads(Path(at, "signal", "config.yaml").read_text())["bridge"]["view_limited_media"])
            self.assertFalse(chats.waiting(at, "signal"))

            added = json.loads(Path(at, "matrix", "telegram.yaml").read_text())
            self.assertNotIn(added["as_token"], "".join(map(str, before.values())))
            self.assertTrue(chats.waiting(at, "telegram"))
            chats.finish(at, "telegram", {"api_id": 1234567, "api_hash": "0" * 32})
            self.assertFalse(chats.waiting(at, "telegram"))
            made = json.loads(Path(at, "telegram", "config.yaml").read_text())
            self.assertEqual((made["network"]["api_id"], made["appservice"]["as_token"]), (1234567, added["as_token"]))
            self.assertEqual(made["double_puppet"]["secrets"]["quickreply.local"], "as_token:" + was["QR_MATRIX_TOKEN"])
            self.assertTrue(all(private(p) for p in Path(folder).rglob("*") if p.is_file() and p.suffix != ".db" and p != Path(settings._path)))

    def test_the_parts_for_truenas_match_the_compose_file(self):
        def parts(name):
            text = Path(__file__).with_name(name).read_text()
            found = re.findall(r"^  (\w+):(?: &bridge)?\n((?:    .*\n)+)", text, re.M)
            return {n: re.findall(r"^    (?:image|entrypoint|init): .*$", body, re.M) for n, body in found if n == "matrix" or n in chats.BRIDGES}
        self.assertEqual(set(parts("compose.yaml")), {"matrix", *chats.BRIDGES})
        self.assertEqual({n: sorted(p) for n, p in parts("truenas-chats.yaml").items()}, {n: sorted(p) for n, p in parts("compose.yaml").items()})

    def test_the_older_bridge_gets_its_settings_where_it_looks_for_them(self):
        with tempfile.TemporaryDirectory() as folder:
            settings, at = Settings(os.path.join(folder, "settings.env")), os.path.join(folder, "chats")
            chats.set_up(at, settings, ["discord"])
            made, env = json.loads(Path(at, "discord", "config.yaml").read_text()), settings.all()
            registered = json.loads(Path(at, "matrix", "discord.yaml").read_text())
        self.assertEqual(set(made), {"homeserver", "appservice", "bridge", "logging"})
        self.assertEqual((made["appservice"]["as_token"], made["appservice"]["hs_token"]), (registered["as_token"], registered["hs_token"]))
        self.assertIn("discord.db", made["appservice"]["database"]["uri"])
        bridge = made["bridge"]
        self.assertEqual(bridge["provisioning"], {"shared_secret": env["QR_BRIDGE_SECRET"], "prefix": "/_matrix/provision"})
        self.assertEqual(bridge["login_shared_secret_map"], {"quickreply.local": "as_token:" + env["QR_MATRIX_TOKEN"]})
        self.assertEqual((bridge["permissions"], bridge["username_template"]), ({"@me:quickreply.local": "admin"}, "discord_{{.}}"))
        self.assertTrue(bridge["message_status_events"] and bridge["forbid_dming_strangers"])
        self.assertFalse(bridge["message_error_notices"] or bridge["federate_rooms"])
        self.assertEqual(made["logging"]["min_level"], "warn")

    def test_a_changed_message_store_is_left_alone(self):
        with tempfile.TemporaryDirectory() as folder:
            settings, at = Settings(os.path.join(folder, "settings.env")), os.path.join(folder, "chats")
            chats.set_up(at, settings, ["whatsapp"])
            Path(at, "matrix", "homeserver.yaml").write_text("server_name: mine\n")
            before = {p: p.read_bytes() for p in Path(folder).rglob("*") if p.is_file()}
            with mock.patch.dict(os.environ, QR_SETTINGS=settings._path):
                self.assertIn("Nothing was changed", chats.main(at, ["telegram"]))
                self.assertIn("no telegrm", chats.main(at, ["telegrm"]))
            self.assertEqual(before, {p: p.read_bytes() for p in Path(folder).rglob("*") if p.is_file()})


class Disappearing(InRooms):
    def setUp(self):
        super().setUp()
        self.now = 1700000000
        for where in ("matrix", "service"):
            patch = mock.patch("quickreply.%s.time.time" % where, lambda: self.now)
            patch.start()
            self.addCleanup(patch.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.matrix._files = folder.name
        self.photo = Path(folder.name, "local_content", "ab", "cd", "efgh")
        self.photo.parent.mkdir(parents=True)
        self.photo.write_bytes(b"a photo")
        self.chats = Chats("signal", "", "", "", self.matrix, self.bridge)
        self.take(state=[self.state("m.bridge", "x", {"bridgebot": "@signalbot:quickreply.local", "channel": {"id": "1"}})])
        self.service = Service([self.chats])
        self.addCleanup(self.service.stop)

    @staticmethod
    def after(seconds):
        return {"com.beeper.disappearing_timer": {"type": "after_read", "timer": seconds * 1000}}

    def shown(self):
        self.service.refresh()
        return [t.preview for t in self.service.threads()[0]]

    def test_gone_everywhere_when_its_time_is_up(self):
        self.take(self.said("$1", "Stays"), self.said("$2", "Goes", **self.after(60)),
                  self.said("$3", "p.jpg", kind="m.image", url="mxc://quickreply.local/abcdefgh", **self.after(60)))
        thread, = self.service.threads()[0]
        self.assertEqual([m.text for m in self.service.messages(thread)], ["Stays", "Goes", "[Photo]"])
        self.now += 61
        self.assertEqual(self.shown(), ["Stays"])
        self.assertEqual([m.text for m in self.service.messages(thread)], ["Stays"])
        self.assertNotIn("Goes", repr((self.service._latest, self.service._known)))
        for one in self.matrix._expired():
            self.assertEqual(one[1], "@signalbot:quickreply.local")  # Anyone else would delete it for everybody.
            self.matrix._erase(*one)
        self.assertFalse(self.photo.exists())
        self.assertEqual(self.matrix._expired(), [])

    def test_an_open_chat_can_still_be_answered(self):
        self.take(self.said("$1", "Goes", **self.after(60)))
        thread, = self.service.threads()[0]
        self.service.messages(thread)
        self.now += 61
        self.assertEqual(self.shown(), [])
        still = self.service.thread(thread.id)
        self.assertEqual((still.name, still.preview), ("Sam Lee", ""))
        self.chats.send(still, "Yes")

    def test_mine_and_changed_ones_go_too(self):
        self.take(self.said("$0", "Stays"), state=[self.state("com.beeper.disappearing_timer", "", self.after(60)["com.beeper.disappearing_timer"])])
        self.take(self.said("$1", "From the watch", "@me:quickreply.local"), self.said("$2", "Helo", **self.after(60)),
                  self.said("$3", "* Hello", **{"m.relates_to": {"rel_type": "m.replace", "event_id": "$2"}, "m.new_content": {"body": "Hello"}}))
        self.assertEqual(self.shown(), ["Hello"])
        self.now += 61
        self.assertEqual(self.shown(), ["Stays"])
        self.assertEqual({event_id for _, _, event_id, _ in self.matrix._expired()}, {"$1", "$2", "$3"})

    def test_what_can_be_seen_once_is_not_shown(self):
        self.take(self.said("$1", "p.jpg", kind="m.image", url="mxc://quickreply.local/abcdefgh", **{"com.beeper.view_limited": {"type": "count", "count": 1}}))
        thread, = self.service.threads()[0]
        self.assertEqual((thread.preview, self.service.messages(thread)[0].picture), ("[View-once photo]", None))
        self.assertEqual(self.matrix._rooms[self.ROOM].unseen, ["mxc://quickreply.local/abcdefgh"])
        self.matrix._remove(["mxc://quickreply.local/abcdefgh", "mxc://elsewhere/abcdefgh", "mxc://quickreply.local/../../etc"])
        self.assertFalse(self.photo.exists())

    def test_no_model_sees_them(self):
        why = {}
        self.assertIsNone(suggest.waiting_for([Message("1", "Lunch?", self.now, until=self.now + 60)], why))
        self.assertIsNotNone(suggest.waiting_for([Message("1", "Lunch?", self.now)], why))


class CrowdedRooms(InRooms):
    """Places too busy for the watch's list, where only what's meant for me is shown."""

    def setUp(self):
        super().setUp()
        self.chats = Chats("telegram", "", "", "", self.matrix, self.bridge)
        self.name("Hiking", "channel:7")

    def name(self, name, chat, **power):
        self.take(state=[self.state("m.bridge", "x", {"bridgebot": "@telegrambot:quickreply.local", "channel": {"id": chat}}),
                         self.state("m.room.name", "", {"name": name}), self.state("m.room.power_levels", "", power)])

    def crowd(self, people):
        self.take(state=[self.state("m.room.member", "@telegram_%d:quickreply.local" % n, {"membership": "join", "displayname": "Person %d" % n})
                         for n in range(people)])

    ASKED = {"m.mentions": {"user_ids": ["@me:quickreply.local"]}}

    def listed(self):
        return [(t.name, t.preview, t.can_reply) for t in self.chats.threads()]

    def test_a_small_group_is_an_ordinary_chat(self):
        self.crowd(5)
        self.take(self.said("$1", "Who's in?"))
        self.assertEqual(self.listed(), [("Hiking", "Who's in?", True)])

    def test_a_big_group_shows_only_what_is_meant_for_me(self):
        self.crowd(30)
        self.take(self.said("$1", "Nice day"), self.said("$2", "Me too", "@me:quickreply.local"))
        self.assertEqual(self.listed(), [])  # My own post waits for an answer.
        self.take(self.said("$3", "@me are you coming?", **self.ASKED), *(self.said("$x%d" % n, "Chatter") for n in range(60)))
        self.assertEqual(self.listed(), [("Hiking \u00b7 Sam", "@me are you coming?", True)])
        thread, = self.chats.threads()
        self.assertEqual([m.text for m in self.chats.messages(thread)], ["Me too", "@me are you coming?"])
        self.chats.send(thread, "On my way")
        self.assertEqual(self.sent[-1]["m.relates_to"], {"m.in_reply_to": {"event_id": "$3"}})
        self.take({"type": "m.room.redaction", "redacts": "$3", "content": {}, "sender": self.SAM, "event_id": "$4"})
        self.assertEqual(self.listed(), [])

    def test_a_group_that_hides_its_people_is_still_big(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            path = os.path.join(folder, "telegram.db")
            db = sqlite3.connect(path)
            self.addCleanup(db.close)
            db.execute("CREATE TABLE portal (id TEXT, mxid TEXT, metadata jsonb NOT NULL)")
            db.execute("INSERT INTO portal VALUES ('channel:7', ?, '{\"member_count\": 5000}')", (self.ROOM,))
            db.commit()
            self.chats._sizes = Sizes(path)
            self.take(self.said("$1", "Chatter"))
            self.assertEqual(self.listed(), [])

    def test_topics_and_read_only_channels(self):
        self.name("Plans - Hiking", "channel:7:12")
        self.take(self.said("$1", "Chatter"), self.said("$2", "@me?", **self.ASKED))
        self.assertEqual(self.listed(), [("Plans - Hiking \u00b7 Sam", "@me?", True)])
        self.name("News", "channel:8", events_default=42)
        self.assertEqual(self.listed(), [("News \u00b7 Sam", "@me?", False)])
        self.name("Sam", "user:1", events_default=42)  # A person is never a crowd.
        self.assertEqual(self.listed(), [("Sam", "@me?", False)])

    def test_mentions_from_before_it_started(self):
        self.crowd(30)
        self.take(self.said("$9", "@me now", **self.ASKED))
        early = dict(self.said("$1", "@me before", **self.ASKED), origin_server_ts=1000 * 1600000000)
        self.matrix._call = lambda *a, **query: {"notifications": [{"room_id": r, "event": early} for r in (self.ROOM, "!left:quickreply.local")]}
        self.matrix._look_back()
        self.matrix._look_back()
        self.assertEqual([m.text for m in self.chats.messages(self.chats.threads()[0])], ["@me before", "@me now"])

    def test_no_answer_from_the_service_is_not_a_no(self):
        self.take(self.said("$1", "Hi"))
        self.outcome = "FAIL_RETRIABLE"
        with self.assertRaisesRegex(Uncertain, "Not allowed"):
            self.chats.send(self.chats.threads()[0], "Hello")

    def test_requests_from_strangers_are_left_out(self):
        self.take(self.said("$1", "Buy now"), state=[self.state("m.bridge", "x", {
            "bridgebot": "@telegrambot:quickreply.local", "channel": {"id": "user:1", "com.beeper.message_request": True}})])
        self.assertEqual(self.listed(), [])

    def test_no_model_sees_telegram_unless_allowed(self):
        self.take(self.said("$1", "Do you want dinner?"), self.said("$2", "b.jpg", kind="m.image", url="mxc://quickreply.local/a"))
        asked = []

        class Model:
            pictures = True

            def __call__(self, name, messages):
                asked.append(name)
                return ["Yes"]

            def describe(self, message):
                asked.append(message.id)
                return "a dog"
        for allowed in (False, True):
            self.chats.suggest = allowed
            service = Service([self.chats], Model())
            self.addCleanup(service.stop)
            thread, = service.threads()[0]
            self.assertEqual(service.suggestions(thread), ["Yes"] if allowed else [])
            wait(service.look(thread, service.messages(thread)))
            self.assertEqual(bool(asked), allowed)


class DiscordRooms(InRooms):
    """Servers, where each thread is a conversation of its own, and a channel shows only what's meant for me."""

    ASKED, ME = {"m.mentions": {"user_ids": ["@me:quickreply.local"]}}, "@me:quickreply.local"
    SAM, KIM = "@discord_1:quickreply.local", "@discord_2:quickreply.local"

    def setUp(self):
        super().setUp()
        self.news = set()
        self.chats = Chats("discord", "", "", "", self.matrix, self.bridge, news=mock.MagicMock(
            __contains__=lambda _, room_id: room_id in self.news))
        self.place({"network": {"id": "9"}}, "#general")
        self.take(state=[self.state("m.room.member", who, {"membership": "join", "displayname": name})
                         for who, name in ((self.SAM, "Sam Lee"), (self.KIM, "Kim Park"))])

    def place(self, more, name):
        self.take(state=[self.state("m.bridge", "x", dict({"bridgebot": "@discordbot:quickreply.local", "channel": {"id": "7"}}, **more)),
                         self.state("m.room.name", "", {"name": name})])

    def said(self, event_id, text, who=SAM, root=None, at=0, **more):
        if root:
            more["m.relates_to"] = {"rel_type": "m.thread", "event_id": root, "is_falling_back": True, "m.in_reply_to": {"event_id": root}}
        return dict(super().said(event_id, text, who, **more), origin_server_ts=1000 * (1700000000 + at))

    def listed(self):
        return [(t.name, t.preview, t.can_reply) for t in self.chats.threads()]

    def test_a_direct_message_is_an_ordinary_chat(self):
        self.place({}, "Sam Lee")
        self.take(self.said("$1", "Hi"))
        self.assertEqual(self.listed(), [("Sam Lee", "Hi", True)])
        self.chats.send(self.chats.threads()[0], "Hello")
        self.assertEqual(self.sent[-1], {"msgtype": "m.text", "body": "Hello"})

    def test_a_channel_shows_only_what_is_meant_for_me(self):
        self.take(self.said("$1", "Nice day"), self.said("$2", "@everyone hello", **{"m.mentions": {"room": True}}))
        self.assertEqual(self.listed(), [])
        self.take(self.said("$3", "Coming, @me?", **self.ASKED), self.said("$4", "Chatter", self.KIM))
        self.assertEqual(self.listed(), [("#general \u00b7 Sam", "Coming, @me?", True)])
        self.chats.send(self.chats.threads()[0], "Yes")
        self.assertEqual(self.sent[-1]["m.relates_to"], {"m.in_reply_to": {"event_id": "$3"}})

    def test_a_thread_is_a_conversation_of_its_own(self):
        self.take(self.said("$1", "Lunch plans"), self.said("$2", "Pizza?", self.KIM, "$1", 1), self.said("$3", "Other talk", at=2))
        self.assertEqual(self.listed(), [])  # Not one that I'm in.
        self.take(self.said("$4", "Sure", self.ME, "$1", 3), self.said("$5", "At noon", self.KIM, "$1", 4), self.said("$6", "@me look", at=5, **self.ASKED))
        self.assertEqual(self.listed(), [("#general \u00b7 Sam", "@me look", True), ("#general \u00b7 Sam", "At noon", True)])
        asked, thread = self.chats.threads()
        self.assertNotEqual(asked.id, thread.id)
        self.assertEqual([(m.who, m.text) for m in self.chats.messages(thread)], [("Sam", "Lunch plans"), ("Kim", "Pizza?"), ("", "Sure"), ("Kim", "At noon")])
        self.chats.send(thread, "See you")
        self.assertEqual(self.sent[-1]["m.relates_to"], {
            "rel_type": "m.thread", "event_id": "$1", "is_falling_back": True, "m.in_reply_to": {"event_id": "$5"}})
        self.take({"type": "m.room.redaction", "redacts": "$5", "content": {}, "sender": self.KIM, "event_id": "$7"},
                  self.said("$8", "* Yes", self.ME, **{"m.relates_to": {"rel_type": "m.replace", "event_id": "$4"}, "m.new_content": {"body": "Yes"}}))
        self.assertEqual([m.text for m in self.chats.messages(thread)], ["Lunch plans", "Pizza?", "Yes"])

    def test_a_mention_in_a_thread_and_one_i_started(self):
        self.take(self.said("$1", "Lunch plans"), self.said("$2", "@me?", self.KIM, "$1", 1, **self.ASKED))
        self.take(self.said("$3", "Help, please", self.ME), self.said("$4", "What with?", self.KIM, "$3", 2))
        self.assertEqual(self.listed(), [("#general \u00b7 Kim", "What with?", True), ("#general \u00b7 Sam", "@me?", True)])

    def test_who_started_a_thread_is_looked_up_once(self):
        self.take(self.said("$2", "Pizza?", self.KIM, "$1"), self.said("$9", "Hm", self.KIM, "$8"))  # In the same second.
        asked = []

        def call(method, path, **query):
            asked.append(path)
            if path.endswith("%248"):
                raise Refused(404, "Not found")
            return dict(self.said("$1", "Lunch plans"), unsigned={"m.relations": {"m.thread": {"current_user_participated": True}}})
        self.matrix._call = call
        self.matrix._find_starts()
        self.matrix._find_starts()
        self.assertEqual(len(asked), 2)
        self.assertEqual(self.listed(), [("#general \u00b7 Sam", "Pizza?", True)])
        self.assertEqual([m.text for m in self.chats.messages(self.chats.threads()[0])], ["Lunch plans", "Pizza?"])

    def test_a_mention_in_a_thread_from_before_it_started(self):
        self.take(self.said("$9", "Chatter"))
        self.matrix._call = lambda *a, **query: {"notifications": [
            {"room_id": self.ROOM, "event": self.said("$2", "@me?", self.KIM, "$1", **self.ASKED)},
            {"room_id": self.ROOM, "event": self.said("$3", "@everyone", self.KIM, **{"m.mentions": {"room": True}})}]}
        self.matrix._look_back()
        self.assertEqual(self.listed(), [("#general \u00b7 Kim", "@me?", True)])

    def photo(self, event_id, who=SAM, at=0, root=None, **more):
        return self.said(event_id, "p.jpg", who, root, at, msgtype="m.image", url="mxc://quickreply.local/abcdefgh", **more)

    def test_photos_posted_with_a_mention_come_with_it(self):
        self.take(self.photo("$0", at=-5), self.said("$1", "@me, which one?", **self.ASKED), self.photo("$2"), self.photo("$3", self.KIM), self.photo("$4"),
                  self.said("$5", "The red one", self.KIM), self.photo("$6", at=1))
        thread, = self.chats.threads()
        self.assertEqual((thread.name, thread.preview, thread.last_id), ("#general \u00b7 Sam", "@me, which one?", "$1"))
        shown = self.chats.messages(thread)
        self.assertEqual([(m.id, m.text, bool(m.picture)) for m in shown], [("$2", "[Photo]", True), ("$4", "[Photo]", True), ("$1", "@me, which one?", False)])
        self.assertEqual([m.id for m in suggest.waiting_for(shown, {}).photos if m.picture], ["$2", "$4"])
        self.chats.send(thread, "This")
        self.assertEqual(self.sent[-1]["m.relates_to"], {"m.in_reply_to": {"event_id": "$1"}})
        self.take({"type": "m.room.redaction", "redacts": "$2", "content": {}, "sender": self.SAM, "event_id": "$7"})
        self.assertEqual([m.id for m in self.chats.messages(thread)][:2], ["$4", "$1"])

    def test_photos_with_a_mention_from_before_it_started(self):
        self.take(self.said("$9", "Chatter", at=9))
        asked = []

        def call(method, path, **query):
            asked.append(path)
            if path == "notifications":
                return {"notifications": [{"room_id": self.ROOM, "event": self.said("$1", "@me?", **self.ASKED)},
                                          {"room_id": self.ROOM, "event": self.said("$7", "@me, gone?", at=3, **self.ASKED)}]}
            if path.endswith("%247"):
                raise Refused(404, "Not found")
            return {"events_after": [self.photo("$2"), self.photo("$3", at=1), self.state("m.room.name", "", {"name": "x"})]}
        self.matrix._call = call
        self.matrix._look_back()
        self.assertEqual(len(asked), 3)
        self.assertEqual([m.id for m in self.chats.messages(self.chats.threads()[0])], ["$2", "$1", "$7"])

    def test_spoilers_stay_covered(self):
        hidden = {"page.codeberg.everypizza.msc4193.spoiler": True, "body": "Who wins", "filename": "SPOILER_p.jpg"}
        self.take(self.said("$1", "@me look", **self.ASKED), dict(self.photo("$2"), content=dict(self.photo("$2")["content"], **hidden)),
                  dict(self.photo("$3"), content=dict(self.photo("$3")["content"], msgtype="m.video", **hidden)))
        shown = self.chats.messages(self.chats.threads()[0])
        self.assertEqual([(m.text, m.picture) for m in shown], [("[Spoiler photo]", None), ("[Spoiler video]", None), ("@me look", None)])

    def test_nothing_is_sent_to_a_thread_that_is_gone(self):
        self.take(self.said("$1", "Help", self.ME), self.said("$2", "What with?", self.KIM, "$1", 1))
        thread, = self.chats.threads()
        self.matrix._rooms[self.ROOM].talks.clear()
        with self.assertRaises(Offline):
            self.chats.send(thread, "This")
        self.assertEqual(self.sent, [])

    def test_read_only_channels_offer_no_reply(self):
        self.take(self.said("$1", "@me won", **self.ASKED), self.said("$2", "Congrats @me", self.KIM, "$1", 1, **self.ASKED))
        self.news.add(self.ROOM)
        self.assertEqual([(t.preview, t.can_reply) for t in self.chats.threads()], [("Congrats @me", True), ("@me won", False)])

    def test_a_channel_that_refused_offers_no_reply_again(self):
        self.take(self.said("$1", "@me?", **self.ASKED))
        call = self.matrix._call

        def refuse(*a, **k):
            status = {"m.relates_to": {"event_id": "$mine"}, "status": "FAIL_PERMANENT", "message": "You don't have the permissions to do that"}
            threading.Timer(0.05, lambda: self.take({"type": "com.beeper.message_send_status", "content": status, "sender": "b"})).start()
            return {"event_id": "$mine"}
        self.matrix._call = refuse
        with self.assertRaisesRegex(Offline, "permissions"):
            self.chats.send(self.chats.threads()[0], "Yes")
        self.assertEqual(self.listed(), [("#general \u00b7 Sam", "@me?", False)])


class DiscordBridge(unittest.TestCase):
    """The older bridge's own way of signing in, against a stand-in for it."""

    def setUp(self):
        self.seen, self.now, self.script = [], {"logged_in": False, "connected": False}, []
        case = self

        class Fake(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _frame(self, body):
                data = json.dumps(body).encode()
                self.wfile.write(bytes([0x81]) + (bytes([len(data)]) if len(data) < 126 else b"\x7e" + len(data).to_bytes(2, "big")) + data)

            def _do(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                path = self.path.partition("?")[0].removeprefix("/_matrix/provision/")
                case.seen.append((self.command, path, json.loads(body) if body else None))
                if self.headers["Authorization"] != "Bearer s" or "user_id=%40me%3Aquickreply.local" not in self.path:
                    return self.send_error(401)
                if path == "v1/login/qr":
                    self.send_response(101)
                    key = self.headers["Sec-WebSocket-Key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
                    for k, v in (("Upgrade", "websocket"), ("Connection", "Upgrade"), ("Sec-WebSocket-Accept", base64.b64encode(hashlib.sha1(key.encode()).digest()).decode())):
                        self.send_header(k, v)
                    self.end_headers()
                    for one in case.script:
                        self._frame(one)
                    self.close_connection = True
                    return
                status, out = 200, {"success": True}
                if path == "v1/ping":
                    out = {"Discord": case.now, "mxid": "@me:quickreply.local"}
                elif path == "v1/guilds":
                    out = {"guilds": [{"id": "2", "name": "chess", "bridging_mode": "nothing"}, {"id": "1", "name": "Book club", "bridging_mode": "create-on-message"}]}
                elif path == "v1/login/token" and "bad" in str(body):
                    status, out = 401, {"error": "Failed to connect to Discord"}
                elif self.command == "DELETE":
                    status, out = 204, None
                data = b"" if out is None else json.dumps(out).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            do_GET = do_POST = do_DELETE = _do

        server, url = serve(Fake)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.discord = Discord("discord", "s", url)
        self.addCleanup(self.discord.cancel)
        Discord._woken = 0

    def test_scanning_a_code(self):
        self.script = [{"code": "https://discordapp.com/ra/abc", "timeout": 120}, {"success": True, "id": "5"}]
        shown = self.discord.start("qr")
        self.assertEqual((shown["type"], shown["display_and_wait"]), ("display_and_wait", {"type": "qr", "data": "https://discordapp.com/ra/abc"}))
        self.assertEqual(self.discord.step(shown["login_id"], shown["step_id"], "", shown["type"]), {"type": "complete"})
        with self.assertRaisesRegex(Refused, "over"):
            self.discord.step(shown["login_id"], shown["step_id"], "", shown["type"])

    def test_a_code_that_does_not_work(self):
        for script, says in (([{"code": "x"}, {"success": False, "error": "Failed to log in"}], "CAPTCHA"), ([{"code": "x"}], "CAPTCHA")):
            self.script = script
            shown = self.discord.start("qr")
            with self.assertRaisesRegex(Refused, says):
                self.discord.step(shown["login_id"], shown["step_id"], "", shown["type"])
        self.script = [{"success": False, "error": "You're already logged into Discord"}]
        with self.assertRaisesRegex(Refused, "already"):
            self.discord.start("qr")
        with self.assertRaises(Offline):
            Discord("discord", "s", "http://127.0.0.1:9").start("qr")

    def test_signing_in_with_a_browser(self):
        shown = self.discord.start("token")
        give = lambda token: self.discord.step(shown["login_id"], shown["step_id"], "", shown["type"], {"token": token})
        self.assertEqual(give(' "%s" ' % ("a" * 60)), {"type": "complete"})
        self.assertEqual(self.seen[-1], ("POST", "v1/login/token", {"token": "a" * 60}))
        for wrong in ("", "short", "Bot " + "a" * 60, "bad" + "a" * 60):
            with self.assertRaises(Refused):
                give(wrong)

    def test_what_is_wrong(self):
        self.assertIn("signed in", self.discord.problem())
        self.now = {"logged_in": True, "connected": True}
        self.assertIsNone(self.discord.problem())
        self.now = {"logged_in": True, "connected": False}
        self.assertIn("connecting", self.discord.problem())
        self.assertNotIn("v1/reconnect", [path for _, path, _ in self.seen])
        Discord._woken -= 301
        self.discord.problem()
        self.discord.problem()
        self.assertEqual([path for _, path, _ in self.seen].count("v1/reconnect"), 1)
        self.assertIn("isn't running", Discord("discord", "s", "http://127.0.0.1:9").problem())

    def test_choosing_servers(self):
        self.assertEqual([(s["name"], s["on"]) for s in self.discord.servers()], [("Book club", True), ("chess", False)])
        self.discord.use("2", True)
        self.discord.use("1", False)
        self.assertEqual(self.seen[-2:], [("POST", "v1/guilds/2", {"auto_create_channels": False}), ("DELETE", "v1/guilds/1", None)])

    def test_which_channels_are_read_only(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            path = os.path.join(folder, "discord.db")
            db = sqlite3.connect(path)
            self.addCleanup(db.close)
            db.execute("CREATE TABLE portal (dcid TEXT, type INTEGER NOT NULL, mxid TEXT)")
            db.executemany("INSERT INTO portal VALUES (?, ?, ?)", [("1", 5, "!news"), ("2", 0, "!general"), ("3", 5, None)])
            db.commit()
            news = News(path)
            news.refresh()
            self.assertEqual(("!news" in news, "!general" in news, None in news), (True, False, False))
            db.close()


def until(true, seconds=8):
    """Waits for something that another thread brings about, and gives it."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        got = true()
        if got:
            return got
        time.sleep(0.01)
    raise AssertionError("gave up waiting")


class FakeSlack:
    """Slack's API and the connection it sends events down, with a made-up workspace."""

    ME, SAM, PRIYA, BOT = "U0ME", "U0SAM", "U0PRIYA", "U0BOT"

    def __init__(self, test):
        self.people = {self.ME: "Alex Doe", self.SAM: "Sam Lee", self.PRIYA: "Priya Rao", self.BOT: "Build Robot"}
        self.places = {"D1": {"is_im": True, "user": self.SAM}, "G1": {"is_mpim": True, "name": "mpdm-a"}, "D2": {"is_im": True, "user": self.BOT},
                       "C1": {"name": "general"}, "C2": {"name": "random"}}
        self.log = []  # Every message there is, for when old ones are asked for.
        self.answers = {}  # What a method answers in place of the usual: a body, (status, headers, body) or "hang up".
        self.scopes = ",".join(json.loads(Path(slack.__file__).with_name("static").joinpath("slack-manifest.json").read_text())["oauth_config"]["scopes"]["user"])
        self.asked, self.acked, self.links, self.opened = [], [], [], 0
        self.count, self.start = 0, int(time.time()) - 300
        outer = self

        class Fake(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                fields = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode()))
                method = self.path.removeprefix("/api/")
                outer.asked.append((method, fields, self.headers["Authorization"]))
                answer = outer.answers.get(method) or outer.usual(method, fields)
                if answer == "hang up":
                    self.close_connection = True
                    return self.connection.shutdown(socket.SHUT_RDWR)
                status, headers, body = answer if isinstance(answer, tuple) else (200, {}, answer)
                data = json.dumps(body).encode()
                self.send_response(status)
                for k, v in {"Content-Length": str(len(data)), "x-oauth-scopes": outer.scopes, **headers}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                """A connection for events, as in RFC 6455."""
                accept = hashlib.sha1((self.headers["Sec-WebSocket-Key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
                self.wfile.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n"
                                  % base64.b64encode(accept).decode()).encode())
                self.close_connection = True
                outer.write(self.connection, {"type": "hello"})
                outer.links.append(self.connection)
                outer.opened += 1
                try:
                    while True:
                        first, length = self.rfile.read(2)
                        length &= 127
                        if length == 126:
                            length = int.from_bytes(self.rfile.read(2), "big")
                        mask, data = self.rfile.read(4), self.rfile.read(length)
                        if first & 15 == 1:
                            outer.acked.append(json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(data)))["envelope_id"])
                        elif first & 15 == 8:
                            break
                except (OSError, ValueError):
                    pass
                outer.links.remove(self.connection)

        self.server, url = serve(Fake)
        self.socket = url.replace("http", "ws") + "/link"
        for undo in (self.server.server_close, self.server.shutdown):
            test.addCleanup(undo)
        patch = mock.patch.object(slack, "API", url + "/api/")
        patch.start()
        test.addCleanup(patch.stop)

    def usual(self, method, fields):
        if method == "auth.test":
            return {"ok": True, "team": "Example", "team_id": "T1", "user_id": self.ME}
        if method == "apps.connections.open":
            return {"ok": True, "url": self.socket}
        if method == "users.info":
            return {"ok": True, "user": {"profile": {"display_name": self.people[fields["user"]]}, "is_bot": fields["user"] == self.BOT}}
        if method == "conversations.info":
            return {"ok": True, "channel": self.places[fields["channel"]]} if fields["channel"] in self.places else {"ok": False, "error": "channel_not_found"}
        if method == "conversations.members":
            return {"ok": True, "members": [self.ME, self.SAM, self.PRIYA]}
        if method in ("conversations.history", "conversations.replies"):
            here, ts = [m for m in self.log if m["channel"] == fields["channel"]], fields.get("ts")
            if ts:  # The oldest first. The other way round without a thread.
                return {"ok": True, "messages": [m for m in here if ts in (m["ts"], m.get("thread_ts"))]}
            return {"ok": True, "messages": [m for m in here if m.get("thread_ts", m["ts"]) == m["ts"] or m.get("subtype") == "thread_broadcast"][::-1]}
        if method == "chat.postMessage":
            return {"ok": True, "ts": self.ts()}
        return {"ok": False, "error": "unknown_method"}

    @staticmethod
    def write(connection, body, opcode=1):
        data = json.dumps(body).encode()
        size = bytes([len(data)]) if len(data) < 126 else b"\x7e" + len(data).to_bytes(2, "big")
        connection.sendall(bytes([128 | opcode]) + size + data)

    def ts(self):
        self.count += 1
        return "%d.%06d" % (self.start + self.count, self.count)

    def event(self, channel, text="", user=SAM, **more):
        kind = {"D": "im", "G": "mpim"}.get(channel[0], "channel")
        return dict({"type": "message", "channel": channel, "channel_type": kind, "user": user, "text": text, "ts": self.ts()}, **more)

    def send(self, event, event_id=None, link=-1):
        """Gives the message's ID."""
        self.count += 1
        if event.get("ts") and not event.get("hidden") and event not in self.log:
            self.log.append(event)
        if event.get("subtype") in ("message_changed", "message_deleted"):
            self.log = [event["message"] if m["ts"] == event.get("message", {}).get("ts") else m for m in self.log if m["ts"] != event.get("deleted_ts")]
        event_id = event_id or "Ev%d" % self.count
        self.write(self.links[link], {"type": "events_api", "envelope_id": "E" + event_id, "payload": {"event_id": event_id, "event": event}})
        return event.get("ts")

    def say(self, *args, **more):
        return self.send(self.event(*args, **more))

    def calls(self, method):
        return [fields for m, fields, _ in self.asked if m == method]


class Slacks(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSlack(self)
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.folder.cleanup)
        self.path = slack.kept(self.folder.name)
        self.slack = self.connect()

    def connect(self, **more):
        made = Slack("xapp-1", "xoxp-1", self.path, **more)
        self.addCleanup(made.stop)
        made.threads()
        return made

    def titles(self):
        """The conversations, once everything sent so far has been taken in."""
        space = self.slack._space
        mark = self.fake.say("D2", "mark", self.fake.BOT)

        def idle():
            with space._changed:  # Its thread waits here once nothing is left to do, or to look up.
                return ("D2", "") in space._talks and mark in space._talks["D2", ""].messages and not space._wanted and space._changed._waiters
        until(idle)
        return {t.name: t for t in self.slack.threads() if t.raw_id != "D2"}

    def only(self):
        thread, = self.titles().values()
        return thread

    def texts(self, thread):
        return [(m.who, m.text) for m in self.slack.messages(thread)]

    def posted(self, thread, text="On my way"):
        self.slack.send(thread, text)
        return self.fake.calls("chat.postMessage")[-1]

    def test_direct_messages_are_answered_where_they_are(self):
        self.fake.say("D1", "Lunch?")
        self.fake.say("G1", "Hello both")
        self.fake.say("G1", "Hi!", self.fake.PRIYA)
        found = self.titles()
        self.assertEqual(set(found), {"Sam Lee", "Group: Sam, Priya"})
        one, group = found["Sam Lee"], found["Group: Sam, Priya"]
        self.assertEqual((one.group, one.unread, one.preview), (False, True, "Lunch?"))
        self.assertEqual((group.group, self.texts(group)), (True, [("Sam", "Hello both"), ("Priya", "Hi!")]))
        self.assertEqual(self.posted(one), {"channel": "D1", "text": "On my way"})
        self.assertEqual(self.posted(group, "a < b & c"), {"channel": "G1", "text": "a &lt; b &amp; c"})
        self.assertFalse(self.titles()["Sam Lee"].unread)
        self.assertEqual(self.texts(one)[-1], ("", "On my way"))

    def test_a_thread_in_a_direct_message_is_its_own_conversation(self):
        parent = self.fake.say("D1", "Two things")
        reply = self.fake.say("D1", "First thing", thread_ts=parent)
        found = self.titles()
        self.assertEqual(set(found), {"Sam Lee", "Sam \u00b7 thread"})
        thread = found["Sam \u00b7 thread"]
        self.assertNotEqual(thread.id, found["Sam Lee"].id)
        self.assertEqual(self.texts(found["Sam Lee"]), [("Sam", "Two things")])
        self.assertEqual(self.texts(thread), [("Sam", "Two things"), ("Sam", "First thing")])
        self.assertEqual(self.posted(thread), {"channel": "D1", "text": "On my way", "thread_ts": parent})
        self.assertNotEqual(reply, parent)
        self.assertEqual(self.posted(found["Sam Lee"]), {"channel": "D1", "text": "On my way"})

    def test_a_mention_in_a_channel_is_answered_in_a_thread_under_it(self):
        self.fake.say("C1", "Nothing to do with you")
        self.fake.say("C1", "<@U0PRIYA> can you look?")
        self.fake.say("C1", "<!channel> lunch is here")
        post = self.fake.say("C1", "<@U0ME> is it live?")
        thread = self.only()
        self.assertEqual((thread.name, thread.group, self.texts(thread)), ("#general \u00b7 Sam", True, [("Sam", "@Alex Doe is it live?")]))
        self.assertEqual(self.posted(thread), {"channel": "C1", "text": "On my way", "thread_ts": post})
        self.assertEqual(self.fake.calls("conversations.replies"), [])  # It starts there, so there's nothing to look up.
        # Whatever follows in the thread belongs to it, and the answer still goes under the first message.
        self.fake.say("C1", "Thanks!", self.fake.PRIYA, thread_ts=post)
        again = self.only()
        self.assertEqual((again.id, again.name, again.last_who, len(self.texts(again))), (thread.id, thread.name, "Priya", 3))
        self.assertEqual(self.posted(again)["thread_ts"], post)

    def test_threads_i_am_in_are_followed(self):
        # One I started, which shows once somebody answers.
        mine = self.fake.say("C1", "Shall we ship?", self.fake.ME)
        self.assertEqual(self.titles(), {})
        self.fake.say("C1", "Yes!", thread_ts=mine)
        thread = self.only()
        self.assertEqual((thread.name, self.posted(thread)["thread_ts"]), ("#general \u00b7 Sam", mine))
        # One I answered in, one that mentions me later on, and one from before this was running.
        for channel, how, first in (("C2", {"user": self.fake.ME}, "I can"), ("C2", {}, "ask <@U0ME>"), ("C1", {"parent_user_id": self.fake.ME}, "Done")):
            parent = self.fake.say(channel, "Who can help?", self.fake.PRIYA)
            self.fake.say(channel, "Not me", thread_ts=parent)
            self.titles()
            self.assertFalse([t for t in self.slack.threads() if t.raw_id.endswith(parent)])  # Nothing to do with me yet.
            self.fake.say(channel, first, thread_ts=parent, **how)
            self.fake.say(channel, "And then?", self.fake.PRIYA, thread_ts=parent)
            self.titles()
            thread, = [t for t in self.slack.threads() if t.raw_id.endswith(parent)]
            said = [text.replace("@Alex Doe", "<@U0ME>") for _, text in self.texts(thread)]
            self.assertEqual((thread.name, said), ("#%s \u00b7 Priya" % self.fake.places[channel]["name"], ["Who can help?", "Not me", first, "And then?"]))
            self.assertEqual(self.posted(thread)["thread_ts"], parent)
        self.assertFalse(any("reply_broadcast" in f for f in self.fake.calls("chat.postMessage")))

    def test_never_posts_to_a_channel_itself(self):
        self.fake.say("C1", "<@U0ME> hello")
        thread = self.only()
        thread.raw_id = "C1"
        with self.assertRaises(Offline):
            self.slack.send(thread, "Oops")
        self.assertEqual(self.fake.calls("chat.postMessage"), [])

    def test_words(self):
        person, channel = {"U1": "Sam Lee"}.get, {"C1": "general"}.get
        for text, shown in (("Hi <@U1>, see <#C1|> &amp; <#C9|random>", "Hi @Sam Lee, see #general & #random"), ("<!here> 1 &lt; 2 &amp;lt;", "@here 1 < 2 &lt;"),
                            ("<!subteam^S1|@ops> <!subteam^S2>", "@ops @group"), ("<!date^1392734382^{date}|Feb 18>", "Feb 18"),
                            ("<https://www.example.com/a/|https://www.example.com/a/>", "example.com/a"), ("<https://example.com|the plan>", "the plan"),
                            ("<mailto:a@example.com|a@example.com>", "a@example.com"), (":wave::skin-tone-3:", ":wave:"),
                            ("<https://example.com/%s>" % ("x" * 60), "example.com/" + "x" * 27 + "\u2026")):
            self.assertEqual(slack.plain(text, person, channel), shown)

    def test_edits_deletions_and_repeats(self):
        first = self.fake.event("D1", "Lunhc?")
        self.fake.send(first, "Ev-a")
        gone, late = self.fake.event("D1", "Wrong person"), self.fake.event("D1", "Said before")
        self.fake.say("D1", "Hello?")
        self.fake.send(first, "Ev-a")  # Slack didn't hear that it arrived.
        self.fake.send(first, "Ev-b")
        self.fake.send(late)  # Out of order.
        self.fake.send(gone)
        self.fake.say("D1", subtype="message_changed", hidden=True, message=dict(first, text="Lunch?"))
        self.fake.say("D1", subtype="message_deleted", hidden=True, deleted_ts=gone["ts"])
        self.fake.send(gone)
        self.fake.say("D1", "<@U0SAM> joined", subtype="channel_join")
        self.fake.say("D1", hidden=True, message=first)  # A reply was made, which Slack also says in this way.
        self.assertEqual(self.texts(self.only()), [("Sam", t) for t in ("Lunch?", "Said before", "Hello?")])
        self.assertEqual(self.fake.acked.count("EEv-a"), 2)

    def test_apps_files_and_shared_replies(self):
        image = {"mimetype": "image/jpeg", "thumb_360": "https://files.slack.com/t/small.jpg", "thumb_1024": "https://files.slack.com/t/big.jpg"}
        post = self.fake.say("C1", "<@U0ME> build failed", None, subtype="bot_message", username="Build Robot")
        self.fake.say("C1", "Again", thread_ts=post, subtype="thread_broadcast", root={})
        self.fake.say("D1", "Look", subtype="file_share", files=[image])
        self.fake.say("D1", files=[{"mimetype": "video/mp4"}])
        self.fake.say("D1", files=[{"mimetype": "application/pdf"}])
        self.fake.say("D1", attachments=[{"fallback": "A shared post"}])
        self.fake.say("D1")
        found = self.titles()
        self.assertEqual(set(found), {"#general \u00b7 Build Robot", "Sam Lee"})  # Told to the channel too, but only here once.
        self.assertEqual(len(self.texts(found["#general \u00b7 Build Robot"])), 2)
        self.assertEqual([t for _, t in self.texts(found["Sam Lee"])], ["[Photo] Look", "[Video]", "[File]", "A shared post", "[Message]"])
        with mock.patch.object(slack, "_fetch", return_value=(200, email.message_from_string("Content-Type: image/jpeg"), b"jpeg")) as fetched:
            self.assertEqual(self.slack.messages(found["Sam Lee"])[0].picture(), b"jpeg")
        self.assertEqual(fetched.call_args[0], ("GET", "https://files.slack.com/t/big.jpg", "xoxp-1"))
        self.fake.say("D1", "Both", files=[image, {"mimetype": "application/pdf"}, image])
        self.assertEqual([m.photos for m in self.slack.messages(self.titles()["Sam Lee"])], [1, 0, 0, 0, 0, 2])

    def test_the_token_goes_with_photos_to_slack_only(self):
        for address in ("https://files.slack.com.evil.example/a.jpg", "https://evil.example/files.slack.com", "http://files.slack.com/a.jpg",
                        "https://files.slack.com@evil.example/a.jpg", "https://files.slack.com:99/a.jpg"):
            self.assertIsNone(slack.thumb({"mimetype": "image/png", "thumb_360": address}), address)
        good = {"mimetype": "image/png", "thumb_360": "https://files.slack.com/a.png"}
        self.assertTrue(slack.thumb(good))
        self.assertIsNone(slack.thumb(dict(good, is_external=True)))
        self.assertIsNone(slack.thumb(dict(good, mimetype="image/gif")))

    def test_nothing_sent_or_perhaps_sent(self):
        self.fake.say("D1", "Lunch?")
        service = Service([self.slack])
        self.addCleanup(service.stop)
        thread = self.only()
        limited = (429, {"Retry-After": "7"}, {"ok": False, "error": "ratelimited"})
        for n, (answer, outcome, detail) in enumerate((
                ({"ok": False, "error": "is_archived"}, "failed", "archived"), ({"ok": False, "error": "restricted_action"}, "failed", "doesn't let you"),
                (limited, "failed", "7 seconds"), ({"ok": False, "error": "token_revoked"}, "failed", "Connect it again"),
                ({"ok": False, "error": "fatal_error"}, "uncertain", ""), ((502, {}, "oops"), "uncertain", ""), ("hang up", "uncertain", "stopped answering"))):
            self.fake.answers["chat.postMessage"] = answer
            for _ in range(2):  # The phone asking again gets the same outcome, and nothing more is sent.
                status, told = service.reply(thread, "Yes", "nonce%d" % n)
                self.assertEqual(status, outcome, answer)
                self.assertIn(detail, told)
            self.assertEqual(len(self.fake.calls("chat.postMessage")), n + 1)
        with mock.patch.object(slack, "API", "http://127.0.0.1:9/api/"), self.assertRaisesRegex(Offline, "isn't reachable"):
            self.slack.send(thread, "Yes")

    def test_a_new_connection_opens_before_the_old_one_closes(self):
        self.fake.say("D1", "One")
        self.titles()
        old = self.fake.links[0]
        with mock.patch.object(Workspace, "_hang_up", wraps=Workspace._hang_up) as hung:
            self.fake.write(old, {"type": "disconnect", "reason": "refresh_requested"})
            until(lambda: self.fake.opened == 2 and len(self.fake.links) == 1)
            self.assertEqual(hung.call_count, 1)
        self.fake.say("D1", "Two")
        self.assertEqual([t for _, t in self.texts(self.only())], ["One", "Two"])
        self.assertEqual(len(self.fake.calls("conversations.history")), 2)  # Once for each conversation, and nothing was missed.

    def test_picks_up_after_the_connection_breaks(self):
        first = self.fake.say("D1", "One")
        self.titles()
        self.slack._space._heard = 0  # As after a night asleep.
        self.fake.log += [self.fake.event("D1", "Two"), self.fake.event("D1", "In a thread", thread_ts=first)]
        self.fake.links[0].shutdown(socket.SHUT_RDWR)
        until(lambda: self.fake.opened == 2 and self.fake.links)
        self.assertEqual(self.slack.threads()[0].service, "slack")  # A moment's break isn't worth mentioning.
        self.assertIn(("Sam", "Two"), self.texts(self.only()))
        self.assertNotIn(("Sam", "In a thread"), self.texts(self.only()))

    def test_what_was_deleted_while_away_goes(self):
        first, second = self.fake.say("D1", "One"), self.fake.say("D1", "Two")
        self.fake.say("D1", "Three")
        self.titles()
        self.fake.log = [m for m in self.fake.log if m["ts"] != second]
        self.slack._space._heard = 0
        self.fake.links[0].shutdown(socket.SHUT_RDWR)
        until(lambda: self.fake.opened == 2 and self.fake.links)
        self.assertEqual([t for _, t in self.texts(self.only())], ["One", "Three"])

    def test_says_what_is_wrong(self):
        self.fake.answers["auth.test"] = {"ok": False, "error": "token_revoked"}
        self.fake.links[0].shutdown(socket.SHUT_RDWR)
        until(lambda: self.slack._space._problem)
        began = time.monotonic()
        with self.assertRaisesRegex(Offline, "User OAuth Token: Slack signed it out"):
            self.slack.threads()
        self.assertLess(time.monotonic() - began, 1)  # Other services don't wait for it.

    def test_one_connection_however_many_ask(self):
        self.fake.say("D1", "One")
        self.titles()
        other = self.connect(suggest=True)  # As when a setting changes: the new one starts before the old one stops.
        self.slack.stop()
        self.slack.stop()
        self.assertEqual((self.fake.opened, [t.name for t in other.threads() if t.raw_id == "D1"]), (1, ["Sam Lee"]))
        other.stop()
        until(lambda: not self.fake.links)
        self.assertEqual(Workspace._shared, {})

    def test_a_restart_keeps_the_threads_but_not_the_words(self):
        parent = self.fake.event("C1", "Shall we ship?", self.fake.ME)
        self.fake.send(parent)
        reply = self.fake.event("C1", "Maybe tomorrow", thread_ts=parent["ts"])
        self.fake.send(reply)
        before = self.only()
        kept = until(lambda: Path(self.path).exists() and Path(self.path).read_text())
        self.assertTrue(private(self.path))
        self.assertIn(parent["ts"], kept)
        for secret in ("ship", "tomorrow", "Sam", "general", "xoxp", "xapp"):
            self.assertNotIn(secret, kept)
        self.slack.stop()
        later = self.fake.event("C1", "Ship it", thread_ts=parent["ts"])
        parent["last_read"] = reply["ts"]
        self.fake.log.append(later)
        until(lambda: not self.fake.links)
        self.slack = self.connect()
        thread = self.only()
        self.assertEqual((thread.id, thread.unread, [t for _, t in self.texts(thread)]), (before.id, True, ["Shall we ship?", "Maybe tomorrow", "Ship it"]))

    def test_old_messages_wait_when_slack_says_so(self):
        self.fake.answers["conversations.history"] = (429, {"Retry-After": "1"}, {"ok": False, "error": "ratelimited"})
        self.fake.log.append(self.fake.event("D1", "Earlier"))
        self.fake.say("D1", "Now")
        until(lambda: self.fake.calls("conversations.history"))
        until(lambda: self.slack.threads() and self.texts(self.slack.threads()[0]) == [("Sam", "Now")])
        del self.fake.answers["conversations.history"]
        until(lambda: len(self.texts(self.slack.threads()[0])) == 2)
        self.assertLess(len(self.fake.calls("conversations.history")), 4)

    def test_no_model_sees_any_of_it_until_allowed(self):
        class Model(Seer):
            asked = ()

            def __call__(self, name, messages, why=None, count=True, begun=None):
                self.asked += tuple(m.text for m in messages)
                return ["Yes"]
            ahead = __call__
        image = {"mimetype": "image/png", "thumb_360": "https://files.slack.com/a.png"}
        self.fake.say("D1", "Lunch?")
        self.fake.say("D1", files=[image])
        self.only()

        def used(connector):
            model = Model()
            model.go.set()
            service = Service([connector, Demo()], model, poll_seconds=0.05)
            threading.Thread(target=service.poll_forever, daemon=True).start()
            slacks = next(t["id"] for t in run(service, {"op": "threads"})[1]["threads"] if t["service"] == "slack" and t["name"] == "Sam Lee")
            seen = []
            while (body := run(service, {"op": "newest", "seen": seen, "describe": True})[1])["thread"]:
                seen.append(body["thread"]["key"])
            for op in ("messages", "described", "suggestions"):
                body = run(service, {"op": op, "id": slacks, "describe": True})[1]
            until(lambda: any("table" in t for t in model.asked))  # The demo's, so the model was at work.
            time.sleep(0.2)
            service.stop()
            return "Lunch?" in model.asked, bool(model.looked), body["suggestions"]
        self.assertEqual(used(Slack("xapp-1", "xoxp-1", self.path)), (False, False, []))
        self.assertEqual(used(Slack("xapp-1", "xoxp-1", self.path, suggest=True)), (True, True, ["Yes"]))

    def test_nothing_private_is_logged(self):
        with contextlib.redirect_stdout(io.StringIO()) as told:
            self.fake.send({"type": "message", "channel": "D1", "text": "a secret plan"})  # Without what every message has.
            self.fake.say("D1", "a secret plan")
            self.titles()
            self.fake.answers["auth.test"] = {"ok": False, "error": "invalid_auth"}
            self.fake.links[0].shutdown(socket.SHUT_RDWR)
            until(lambda: self.slack._space._problem)
        self.assertIn("slack: ", told.getvalue())
        for private_thing in ("secret", "Sam", "xoxp", "xapp", "link"):
            self.assertNotIn(private_thing, told.getvalue())


class AskFirst(InRooms):
    def test_no_model_sees_slack_or_telegram_until_each_is_allowed(self):
        """From the saved settings on, by every way there is: drafted ahead, opened, asked for, and photos."""
        class Model:
            pictures, costs = True, False

            def __init__(self):
                self.saw, self.looked = set(), set()

            def __call__(self, name, messages, why=None, count=True, begun=None):
                self.saw |= {m.text for m in messages}
                return ["Yes"]
            ahead = __call__

            def describe(self, message):
                self.looked.add(message.text)
                return "a dog"

        fake = FakeSlack(self)
        env = {"SLACK_APP_TOKEN": "xapp-1", "SLACK_USER_TOKEN": "xoxp-1", "QR_MATRIX_URL": "http://x", "QR_MATRIX_TOKEN": "t", "QR_BRIDGE_SECRET": "s",
               "QR_CHATS": "telegram,signal", "QR_TELEGRAM": "1", "QR_SIGNAL": "1"}
        now = {"origin_server_ts": int(time.time() * 1000)}
        for place in ("telegram", "signal"):
            self.ROOM = "!%s:quickreply.local" % place
            self.take(dict(self.said("$1", "words in " + place), **now),
                      dict(self.said("$2", "photo in " + place, kind="m.image", filename="p.jpg", url="mxc://quickreply.local/abcdefgh"), **now),
                      state=[self.state("m.bridge", "x", {"bridgebot": "@%sbot:quickreply.local" % place, "channel": {"id": "user:1"}}),
                             self.state("m.room.member", self.SAM, {"membership": "join", "displayname": "Sam Lee"})])
        with mock.patch.object(Matrix, "at", lambda *a: self.matrix), mock.patch.object(Bridge, "problem", lambda b: None):
            for allowed in ((), ("slack",), ("telegram",), ("slack", "telegram")):
                model = Model()
                service = Service(connectors(dict(env, **{"QR_%s_AI" % name.upper(): "1" for name in allowed})), model, poll_seconds=0.05)
                self.addCleanup(service.stop)
                until(lambda: "slack" not in service.threads(max_age=0)[1] and fake.links)
                fake.say("D1", "words in slack")
                fake.say("D1", "photo in slack", files=[{"mimetype": "image/png", "thumb_360": "https://files.slack.com/a.png"}])
                until(lambda: any(t.preview == "[Photo] photo in slack" for t in service.threads(max_age=0)[0]))
                threading.Thread(target=service.poll_forever, daemon=True).start()
                seen, asked = [], {}
                while (got := run(service, {"op": "newest", "seen": seen, "describe": True})[1])["thread"]:
                    seen.append(got["thread"]["key"])
                for t in service.threads()[0]:
                    for op in ("messages", "described", "suggestions"):
                        got = run(service, {"op": op, "id": t.id, "describe": True})[1]
                    asked[t.service] = got["suggestions"]
                time.sleep(0.2)  # A few more rounds of drafting ahead.
                service.stop()
                for place in ("slack", "telegram", "signal"):
                    may = place == "signal" or place in allowed
                    with self.subTest(allowed=allowed, place=place):
                        self.assertEqual((any(place in text for text in model.saw), any(place in text for text in model.looked), asked[place]),
                                         (may, may, ["Yes"] if may else []))


def provider(answers, seen, headers=()):
    """A model provider. `answers` maps a path to a body, or to a function of the request that gives (status, body)."""
    class Fake(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _do(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            asked = {"path": self.path, "headers": dict(self.headers), "body": json.loads(body) if body else None}
            seen.append(asked)
            for prefix, answer in answers.items():
                if self.path.startswith(prefix):
                    status, out = answer(asked) if callable(answer) else (200, answer)
                    data = json.dumps(out).encode()
                    self.send_response(status)
                    for k, v in headers:
                        self.send_header(k, v)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
            self.send_error(404)
        do_GET = do_POST = _do
    return Fake


def chat_answer(text="Yes, love to\nSorry, I can't\nLet me check", **usage):
    return {"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 200, "completion_tokens": 20, **usage}}


class CloudModels(unittest.TestCase):
    ASKED = [Message("1", "Hi Jo, it's about Friday", 1, who="Priya Shah"), Message("2", "Do you want dinner?", 2, who="Priya Shah")]

    def place(self, answers, name="custom", headers=()):
        self.seen = []
        server, url = serve(provider(answers, self.seen, headers))
        self.addCleanup(server.shutdown)
        return {"name": name, "url": url, "key": "sk-secret", "model": "small"}

    def test_claude(self):
        stats = Stats()
        place = self.place({"/messages": {"content": [{"type": "text", "text": "Yes, love to\nSorry, I can't\nLet me check"}],
                                          "usage": {"input_tokens": 150, "output_tokens": 30}}}, "claude")
        self.assertEqual(cloud.Cloud(place, stats=stats)("Priya Shah", self.ASKED), ["Yes, love to", "Sorry, I can't", "Let me check"])
        asked = self.seen[0]
        self.assertEqual(asked["headers"]["X-Api-Key"], "sk-secret")
        self.assertEqual(asked["body"]["thinking"], {"type": "disabled"})
        self.assertNotIn("temperature", asked["body"])
        self.assertEqual({k: v for k, v in stats.month("claude").items() if k in ("n", "failed", "calls", "in", "out")},
                         {"n": 1, "failed": 0, "calls": 1, "in": 150, "out": 30})

    def test_names_stay_home(self):
        place = self.place({"/chat": chat_answer()})
        cloud.Cloud(place)("Priya Shah", self.ASKED)
        sent = json.dumps(self.seen[0]["body"])
        self.assertNotIn("Priya", sent)
        self.assertIn("Friend: ", sent)
        cloud.Cloud(place)("Hike", [Message("1", "Who's in?", 1, who="Ann"), Message("2", "Me!", 2, who="Bob")])
        self.assertIn("Friend 2: Me!", self.seen[1]["body"]["messages"][1]["content"])

    def test_the_calendar_stays_home_unless_allowed(self):
        class Knows:
            def about(self, text, kind):
                return Known(["Me is busy 7pm to 9pm."], "", "no", {"no": "Sorry, I'm already busy then"})
        place = self.place({"/chat": chat_answer()})
        self.assertEqual(cloud.Cloud(place, Knows())("Sam", self.ASKED[1:]), ["Sorry, I'm already busy then", "Yes, love to", "Let me check"])
        self.assertNotIn("busy", json.dumps(self.seen[0]["body"]))
        cloud.Cloud(place, Knows(), share_facts=True)("Sam", self.ASKED[1:])
        self.assertIn("Me is busy 7pm", json.dumps(self.seen[1]["body"]))

    def test_nothing_is_sent_for_codes(self):
        place = self.place({"/chat": chat_answer()})
        self.assertEqual(cloud.Cloud(place)("Bank", [Message("1", "What's your PIN?", 0)]), [])
        self.assertEqual(self.seen, [])

    def test_what_a_model_refuses_is_not_tried_again(self):
        def fussy(asked):
            return (200, chat_answer()) if asked["body"].get("reasoning_effort") == "low" else (400, {"error": "unsupported"})
        ask = cloud.Cloud(self.place({"/chat": fussy}, "openai"))
        self.assertEqual(len(ask("Sam", self.ASKED)), 3)
        self.assertEqual(len(ask("Sam", self.ASKED)), 3)
        self.assertEqual([s["body"].get("reasoning_effort") for s in self.seen], ["none", "minimal", "low", "low"])
        self.assertIs(self.seen[0]["body"]["store"], False)
        self.assertIn("max_completion_tokens", self.seen[0]["body"])

    def test_problems_are_said_plainly_and_counted(self):
        stats, notes = Stats(), []
        ask = cloud.Cloud(self.place({"/chat": lambda _: (401, {"error": {"message": "bad key sk-secret"}})}), stats=stats,
                          note=lambda text, bad: notes.append(text))
        self.assertEqual(ask("Sam", self.ASKED), [])
        self.assertEqual(ask.problem, "Another server refused the key (401)")
        self.assertEqual(notes, ["No suggestions: Another server refused the key (401)"])
        self.assertEqual((stats.month("custom")["n"], stats.month("custom")["failed"]), (0, 1))

    def test_a_redirect_does_not_get_the_key(self):
        class Away(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(302)
                self.send_header("Location", there + "/chat/completions")
                self.end_headers()
        seen = []
        other, there = serve(provider({"/chat": chat_answer()}, seen))
        server, url = serve(Away)
        self.addCleanup(server.shutdown)
        self.addCleanup(other.shutdown)
        self.assertEqual(cloud.Cloud({"name": "custom", "url": url, "key": "k", "model": "m"})("Sam", self.ASKED), [])
        self.assertEqual(seen, [])

    def test_the_monthly_limit(self):
        ask = cloud.Cloud(self.place({"/chat": chat_answer()}), stats=Stats(), limit=400)
        self.assertEqual([len(ask("Sam", self.ASKED)) for _ in range(3)], [3, 3, 0])
        self.assertEqual(len(self.seen), 2)
        self.assertIn("limit", ask.problem)

    def test_untidy_answers(self):
        place = self.place({"/chat": chat_answer("<think>They want dinner.</think>\n1. Yes, love to\n- \"Sorry, I can't\"\n\n3) Let me check")})
        self.assertEqual(cloud.Cloud(place)("Sam", self.ASKED), ["Yes, love to", "Sorry, I can't", "Let me check"])

    def test_addresses(self):
        self.assertEqual(cloud.check_url(" https://api.groq.com/openai/v1/chat/completions "), "https://api.groq.com/openai/v1")
        self.assertEqual(cloud.check_url("http://100.72.0.1:1234/v1/"), "http://100.72.0.1:1234/v1")
        for bad in ("http://example.com/v1", "ftp://example.com", "https://user:pass@example.com", "example.com", "https://a.b/v1?key=1"):
            with self.assertRaises(ValueError, msg=bad):
                cloud.check_url(bad)

    def test_only_one_that_is_chosen_is_used(self):
        self.assertEqual(cloud.chosen({}), "off")
        self.assertEqual(cloud.chosen({"OLLAMA_URLS": "http://o", "OLLAMA_MODEL": "m"}), "ollama")  # As before there was a choice.
        self.assertEqual(cloud.chosen({"OLLAMA_URLS": "http://o", "OLLAMA_MODEL": "m", "QR_AI": "off"}), "off")
        self.assertEqual(cloud.chosen({"QR_CLAUDE_KEY": "k"}), "off")

    def test_a_paid_model_waits_to_be_asked(self):
        asked = []

        class Paid:
            costs = True

            def __call__(self, name, messages, why=None, count=True):
                asked.append(name)
                return ["Yes"]
        service = Service([Demo()], Paid(), poll_seconds=0.05)
        service.rehearse()
        threading.Thread(target=service.poll_forever, daemon=True).start()
        time.sleep(0.4)
        self.assertEqual(asked, [])
        self.assertEqual(service.suggestions(service.threads()[0][0]), ["Yes"])
        service.stop()

    def usage(self, name, answers, env, **ours):
        place, stats = self.place(answers), Stats()
        stats.add(name, "small", True, 900, **ours)
        real = cloud.ask
        with mock.patch.object(cloud, "ask", lambda title, url, *a, **k: real(title, place["url"] + "/" + url.partition("://")[2], *a, **k)):
            return cloud.plan_usage(env, name, stats)

    def test_claude_plan(self):
        got = self.usage("claude", {
            "/api.anthropic.com/v1/organizations/analytics/usage": {"data": [{"usage": {"total_tokens": 10000}}], "has_more": False},
            "/api.anthropic.com/v1/organizations/analytics/cost": {"data": [{"cost": {"amount": "250.500000"}}], "has_more": False},
        }, {"QR_CLAUDE_ADMIN_KEY": "admin"}, tokens_in=400, tokens_out=100)
        self.assertEqual((got["month"], got["ours"], got["share"], round(got["cost"], 3)), (10000, 500, 5.0, 2.505))
        self.assertEqual(self.seen[0]["headers"]["X-Api-Key"], "admin")
        with self.assertRaises(cloud.Refusal):
            cloud.plan_usage({}, "claude", Stats())

    def test_openai_plan_over_several_pages(self):
        def usage(asked):
            if "page=two" in asked["path"]:
                return 200, {"data": [{"results": [{"input_tokens": 100, "output_tokens": 100}]}], "has_more": False}
            return 200, {"data": [{"results": [{"input_tokens": 700, "output_tokens": 100}]}, {"results": []}], "has_more": True, "next_page": "two"}
        got = self.usage("openai", {
            "/api.openai.com/v1/organization/usage": usage,
            "/api.openai.com/v1/organization/costs": {"data": [{"results": [{"amount": {"value": 0.5, "currency": "usd"}}]}], "has_more": False},
        }, {"QR_OPENAI_ADMIN_KEY": "admin"}, tokens_in=200, tokens_out=50)
        self.assertEqual((got["month"], got["share"], got["cost"]), (1000, 25.0, 0.5))

    def test_openrouter_plan(self):
        got = self.usage("openrouter", {"/openrouter.ai/api/v1/key": {"data": {
            "usage_monthly": 2, "limit": 10, "limit_remaining": 7.5, "limit_reset": "monthly", "free_model_daily_requests": {"limit": 50, "used": 12}}}},
            {"QR_OPENROUTER_KEY": "k"}, cost=0.5)
        self.assertEqual((got["month"], got["share"], got["used"], got["limit"]), (2, 25.0, 2.5, 10))
        self.assertEqual(got["more"], ["12 of 50 free requests used today."])

    def test_cloudflare_plan(self):
        env = {"QR_CLOUDFLARE_KEY": "k", "QR_CLOUDFLARE_ACCOUNT": "a" * 32}
        path = "/api.cloudflare.com/client/v4/graphql"
        group = lambda n: [{"sum": {"totalNeurons": n}}]
        got = self.usage("cloudflare", {path: {"data": {"viewer": {"accounts": [{"today": group(2500), "month": group(8000)}]}}, "errors": None}},
                         env, neurons=80)
        self.assertEqual((got["used"], got["limit"], got["month"], got["share"]), (2500, 10000, 8000, 1.0))
        with self.assertRaisesRegex(cloud.Refusal, "Account Analytics"):
            self.usage("cloudflare", {path: {"data": None, "errors": [{"message": "not authorized"}]}}, env)

    def test_cloudflare_says_what_each_answer_cost(self):
        stats = Stats()
        cloud.Cloud(self.place({"/chat": chat_answer()}, "cloudflare", [("cf-ai-neurons", "15.5")]), stats=stats)("Sam", self.ASKED)
        self.assertEqual(stats.month("cloudflare")["neurons"], 15.5)


PHOTO = base64.b64decode(pictures.two_colours()[0].base64)


def photo_message(fetched, text="[Photo]", data=PHOTO):
    return Message("1", text, 1, who="Sam", picture=lambda: fetched.append(1) or data)


def colours_in(url):
    """Looks at a test picture as a model would: its first row's outermost dots."""
    data = base64.b64decode(url.partition("base64,")[2])
    start = data.index(b"IDAT") + 4
    row = zlib.decompress(data[start:start + int.from_bytes(data[start - 8:start - 4])])[1:769]
    names = {v: k for k, v in pictures.COLOURS.items()}
    return "%s, %s" % (names[tuple(row[:3])].title(), names[tuple(row[-3:])])


def looks(asked):
    """A model that can see."""
    said = asked["body"]["messages"][-1]["content"]
    if isinstance(said, list) and said[0]["text"] == pictures.TEST:
        return 200, chat_answer(colours_in(said[1]["image_url"]["url"]))
    return 200, chat_answer()


class Pretend:
    """A model that answers, or doesn't, after a while."""
    pictures = costs = False

    def __init__(self, title, replies=(), after=0, problem="", costs=False, pictures=False):
        self.title, self.replies, self.after, self.problem, self.costs, self.pictures = title, list(replies), after, problem, costs, pictures
        self.asked, self.looked = [], 0

    def __call__(self, name, messages, why=None, count=True):
        self.asked.append(messages[-1].text)
        time.sleep(self.after)
        if self.problem == "crash":
            raise RuntimeError
        if self.problem:
            why["problem"] = self.problem
        return self.replies

    def describe(self, message):
        self.looked += 1
        return self.replies[0] if self.replies else ""


@mock.patch.multiple(fallback, READY=0.1, PATIENCE=0.3, LONGEST=1.2)
class FallingBack(unittest.TestCase):
    ASKED = [Message("1", "Do you want dinner?", 1, who="Sam")]

    def ask(self, first, second, messages=None):
        self.notes, self.why = [], {}
        self.both = Fallback(first, second, lambda text, bad=False: self.notes.append((text, bad)))
        began = time.monotonic()
        replies = self.both("Sam", messages or self.ASKED, self.why)
        self.took = time.monotonic() - began
        return replies

    def test_not_asked_when_the_first_answers(self):
        second = Pretend("B", ["b"])
        self.assertEqual(self.ask(Pretend("A", ["a"], 0.15), second), ["a"])
        self.assertEqual((second.asked, self.notes, self.both.used), ([], [], ""))

    def test_steps_in_at_once_after_a_failure(self):
        for first in (Pretend("A", problem="A didn't answer"), Pretend("A"), Pretend("A", problem="crash")):
            self.assertEqual(self.ask(first, Pretend("B", ["b"])), ["b"])
            self.assertLess(self.took, 0.25)
            self.assertTrue(self.why["fallback"].startswith("A "))
            self.assertEqual(self.notes, [("Used the fallback model: " + self.why["fallback"], False)])

    def test_steps_in_when_the_first_is_slow(self):
        self.assertEqual(self.ask(Pretend("A", ["a"], 2), Pretend("B", ["b"])), ["b"])
        self.assertTrue(0.25 < self.took < 0.8, self.took)
        self.assertIn("A took over", self.both.used)

    def test_a_late_answer_still_counts(self):
        self.assertEqual(self.ask(Pretend("A", ["a"], 0.5), Pretend("B", ["b"], 2)), ["a"])
        self.assertEqual(self.both.used, "")
        self.assertEqual(self.ask(Pretend("A", ["a"], 0.5), Pretend("B", problem="B is out")), ["a"])

    def test_says_so_when_both_fail(self):
        self.assertEqual(self.ask(Pretend("A", problem="A is out"), Pretend("B", problem="B is out")), [])
        self.assertEqual(self.both.problem, "A is out, and the fallback failed too: B is out")
        self.assertEqual(len(self.notes), 1)
        self.assertEqual(self.ask(Pretend("A", ["a"], 2), Pretend("B", ["b"], 2)), [])
        self.assertLess(self.took, 1.6)

    def test_neither_sees_a_code(self):
        first, second = Pretend("A"), Pretend("B")
        self.assertEqual(self.ask(first, second, [Message("1", "What's your PIN?", 1)]), [])
        self.assertEqual((first.asked, second.asked, self.notes), ([], [], []))

    def test_photos_only_go_where_they_are_allowed(self):
        photo = Message("1", "[Photo]", 1)
        off = Pretend("B", ["A dog"])
        self.assertEqual(Fallback(Pretend("A", pictures=True), off).describe(photo), "")
        self.assertEqual(off.looked, 0)
        self.assertEqual(Fallback(Pretend("A", pictures=True), Pretend("B", ["A dog"], pictures=True)).describe(photo), "A dog")
        self.assertFalse(Fallback(Pretend("A"), Pretend("B", pictures=True)).pictures)

    def test_a_cloud_fallback_waits_until_a_message_is_opened(self):
        home, company = Pretend("Home"), Pretend("Company", ["b"], costs=True)
        service = Service([Demo()], Fallback(home, company))
        thread = next(t for t in service.threads()[0] if service._wants_reply(t))
        service._job(thread, ahead=True).result(5)
        self.assertEqual((len(home.asked), company.asked), (1, []))
        self.assertEqual(service.suggestions(thread), ["b"])
        self.assertEqual((len(home.asked), len(company.asked)), (1, 1))  # What the first had begun wasn't asked again.
        self.assertEqual(service.suggestions(thread), ["b"])
        self.assertEqual(len(company.asked), 1)
        service.stop()

    def test_what_was_done_ahead_is_used(self):
        home, company = Pretend("Home", ["a"], 0.1), Pretend("Company", ["b"], costs=True)
        service = Service([Demo()], Fallback(home, company))
        thread = next(t for t in service.threads()[0] if service._wants_reply(t))
        service._job(thread, ahead=True)
        self.assertEqual(service.suggestions(thread), ["a"])
        self.assertEqual((len(home.asked), company.asked), (1, []))
        service.stop()

    def test_chosen_by_the_settings(self):
        env = {"QR_AI": "gemini", "QR_GEMINI_KEY": "k", "OLLAMA_URLS": "http://127.0.0.1:9", "OLLAMA_MODEL": "small:1b"}
        self.assertIsInstance(suggester(env), cloud.Cloud)
        both = suggester(dict(env, QR_AI_FALLBACK="ollama", OLLAMA_FALLBACK_MODEL="big:7b"))
        self.assertEqual((both.first.name, both.second._model, both.costs), ("gemini", "big:7b", True))
        for same in ({"QR_AI_FALLBACK": "gemini"}, {"QR_AI_FALLBACK": "claude"}, {"QR_AI_FALLBACK": "nonsense"},
                     {"QR_AI": "ollama", "QR_AI_FALLBACK": "ollama", "OLLAMA_FALLBACK_MODEL": "small:1b"}):
            self.assertNotIsInstance(suggester(dict(env, **same)), Fallback, same)
        two = suggester(dict(env, QR_AI="ollama", QR_AI_FALLBACK="ollama", OLLAMA_FALLBACK_MODEL="big:7b"))
        self.assertEqual((two.first._model, two.second._model), ("small:1b", "big:7b"))
        self.assertIsNone(suggester(dict(env, QR_AI="off", QR_AI_FALLBACK="ollama")))


class Secrets(unittest.TestCase):
    place = CloudModels.place

    def test_what_looks_like_one(self):
        for text in ("The password is hunter2", "Your code is 482913", "OTP 482913, don't share it", "482 913 is your WhatsApp code", "G-482913 is your Google verification code",
                     "Use 482913 to log in", "482913", "What's your PIN?", "the pin is 4821", "What\u2019s your pin?", "my card pin", "Can you send me the code?", "Gate code 4821",
                     "Your code: A7X9Q2", "4111 1111 1111 1111", "Mein Passwort ist geheim", "Tu contrase\u00f1a", "\u9a8c\u8bc1\u7801 482913", "cvv 123", "Send me your seed phrase"):
            self.assertTrue(guard.secret(text), text)
        for text in ("Can you pin that photo up?", "See you at 1930", "It was 2019", "Can you review my code?", "The code won't compile", "Call me on 0400 111 222", "Postcode 3000",
                     "It's $1200", "Dinner at 7:30?", "Pinned it!", "Dress code is casual", "Meet at 12 Smith St, 3000", "Sign in at the front desk by 9", "I paid 1,250.00",
                     "Flight QF421 lands 18:45", "Bowling pins are heavy", "24/12/2026 works", "The zip code is 90210"):
            self.assertFalse(guard.secret(text), text)

    def sent(self, *rows):
        """What goes to the model when these are said, each with whether it was Me."""
        ask = cloud.Cloud(dict(self.place({"/chat": chat_answer()}), pictures=True))
        self.fetched = []
        ask("Sam", [Message(str(i), text, i, me, "" if me else "Sam", (lambda: self.fetched.append(1) or PHOTO) if "[Photo]" in text else None)
                    for i, (me, text) in enumerate(rows)])
        return json.dumps(self.seen[0]["body"]["messages"][-1]["content"]) if self.seen else None

    def test_nobodys_goes_anywhere(self):
        self.assertIsNone(self.sent((False, "Your code is 482913")))
        self.assertIsNone(self.sent((False, "Your code is"), (False, "4829")))
        self.assertIsNone(self.sent((False, "The password is below"), (False, "hunter2"), (False, "Got it?")))
        mine = self.sent((True, "The password is hunter2"), (False, "Thanks! Are you home?"))
        self.assertNotIn("hunter2", mine)
        self.assertIn("Are you home?", mine)
        older = self.sent((False, "The password is hunter2"), (True, "ok"), (False, "Hi"), (False, "You there?"), (False, "Are you home?"))
        self.assertNotIn("hunter2", older)
        self.assertIn("Are you home?", older)
        asked = self.sent((False, "What's the wifi password?"), (True, "Tr0ub4dor"), (True, "Case matters"), (True, "Bring wine"), (False, "Will do. Is 7 ok?"))
        self.assertNotIn("Tr0ub4dor", asked)
        self.assertIn("Bring wine", asked)

    def test_nor_do_photos_beside_one(self):
        self.assertIn("Look", self.sent((True, "Send me a photo of your card PIN"), (False, "[Photo] Look")))
        self.assertEqual(self.fetched, [])
        self.sent((True, "Send me a photo of the dog"), (False, "[Photo] Look"))
        self.assertEqual(self.fetched, [1])

    def test_ollama_is_told_no_more(self):
        seen = []
        server, url = serve(fake({("GET", "/api/version"): {}, ("POST", "/api/chat"): {"message": {"content": "Yes\nNo\nMaybe"}}}, seen))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        Ollama([url], "quick-reply:1.7b")("Sam", [Message("1", "The password is hunter2", 1, True), Message("2", "Thanks! Are you home?", 2, who="Sam")])
        self.assertIn("Are you home?", json.dumps(seen[-1][2]))
        self.assertNotIn("hunter2", json.dumps([s[2] for s in seen]))


class Photos(unittest.TestCase):
    place = CloudModels.place

    def test_a_photo_is_not_even_fetched_unless_turned_on(self):
        fetched = []
        ask = cloud.Cloud(self.place({"/chat": chat_answer()}))
        self.assertTrue(ask("Sam", [photo_message(fetched)]))
        self.assertEqual((fetched, self.seen[0]["body"]["messages"][-1]["content"].count("[Photo]") > 0), ([], True))

    def test_each_provider_gets_it_its_own_way(self):
        place = dict(self.place({"/chat": chat_answer()}), pictures=True)
        self.assertEqual(len(cloud.Cloud(place)("Sam", [photo_message([])])), 3)
        words, photo = self.seen[0]["body"]["messages"][-1]["content"]
        self.assertIn(pictures.ABOUT, words["text"])
        self.assertEqual(photo["image_url"]["url"], "data:image/png;base64," + base64.b64encode(PHOTO).decode())
        place = dict(self.place({"/messages": {"content": [{"type": "text", "text": "Nice\nWow\nWhere is it?"}], "usage": {}}}, "claude"), pictures=True)
        self.assertEqual(cloud.Cloud(place)("Sam", [photo_message([])]), ["Nice", "Wow", "Where is it?"])
        self.assertEqual(self.seen[0]["body"]["messages"][0]["content"][0]["source"],
                         {"type": "base64", "media_type": "image/png", "data": base64.b64encode(PHOTO).decode()})

    def test_only_the_newest_photo_being_answered_goes(self):
        old, new, first = [], [], []
        ask = cloud.Cloud(dict(self.place({"/chat": chat_answer()}), pictures=True))
        ask("Sam", [photo_message(old), Message("2", "Nice", 2, True), photo_message(first), photo_message(new, "[Photo] Which one?")])
        self.assertEqual((old, first, new), ([], [], [1]))
        ask("Sam", [photo_message(old), Message("2", "my password is x", 2, who="Sam")])
        self.assertEqual((old, len(self.seen)), ([], 1))

    def test_a_photo_that_cannot_be_used_leaves_the_words(self):
        ask = cloud.Cloud(dict(self.place({"/chat": chat_answer()}), pictures=True))
        with contextlib.redirect_stdout(io.StringIO()):
            for data in (b"<svg/>", PHOTO + b"0" * pictures.MOST_BYTES, None):
                self.assertTrue(ask("Sam", [photo_message([], data=data)]))
        self.assertTrue(all(isinstance(s["body"]["messages"][-1]["content"], str) for s in self.seen))

    def test_a_model_that_refuses_one_gets_no_more(self):
        def blind(asked):
            return (400, {}) if isinstance(asked["body"]["messages"][-1]["content"], list) else (200, chat_answer())
        notes, fetched = [], []
        ask = cloud.Cloud(dict(self.place({"/chat": blind}), pictures=True), note=lambda text, bad: notes.append(text))
        self.assertTrue(ask("Sam", [photo_message(fetched)]))
        self.assertTrue(ask("Sam", [photo_message(fetched)]))
        self.assertEqual((fetched, ask.pictures, len(notes), len(self.seen)), ([1], False, 1, 3))

    def test_a_model_has_to_show_that_it_sees(self):
        for answer, sees in ((looks, True), (chat_answer("I can't see pictures"), False), (lambda _: (404, {}), False), (lambda _: (400, {}), False)):
            self.assertEqual(cloud.Cloud(self.place({"/chat": answer})).can_see(), sees)
        with self.assertRaises(cloud.Refusal):
            cloud.Cloud(self.place({"/chat": lambda _: (429, {})})).can_see()

    def test_choosing_another_model_turns_it_off(self):
        env = {"QR_CLAUDE_KEY": "k", "QR_CLAUDE_PICTURES": cloud.PROVIDERS["claude"]["model"]}
        self.assertTrue(cloud.account(env, "claude")["pictures"])
        self.assertFalse(cloud.account(dict(env, QR_CLAUDE_MODEL="other"), "claude")["pictures"])
        for name in cloud.PROVIDERS:  # Off for all to begin with.
            self.assertFalse(cloud.sees({}, name))
            self.assertFalse(cloud.sees({"QR_%s_MODEL" % name.upper(): "m"}, name))

    def ollama(self, model="eyes:2b", able=("completion", "vision"), pictures=True):
        self.seen = []
        answer = {"message": {"content": json.dumps({"nice": "Lovely!", "notice": "Great colours", "ask": "Where is that?"})}}
        server, url = serve(fake({("GET", "/api/version"): {}, ("POST", "/api/show"): {"capabilities": list(able)}, ("POST", "/api/chat"): answer}, self.seen))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return Ollama([url], model, pictures=pictures)

    def test_ollama_shows_it_only_to_a_model_that_can_see(self):
        self.assertEqual(self.ollama()("Sam", [photo_message([])]), ["Lovely!", "Great colours", "Where is that?"])
        self.assertEqual(self.seen[-1][2]["messages"][-1]["images"], [base64.b64encode(PHOTO).decode()])
        for how in ({"able": ["completion"]}, {"pictures": False}, {"model": "quick-reply:1.7b"}):
            self.ollama(**how)("Sam", [photo_message([])])
            self.assertNotIn("images", json.dumps([s[2] for s in self.seen]), how)

    def test_where_photos_come_from(self):
        """Always the smaller copy the service makes, never the original, which says where it was taken."""
        asked = []

        class Store(BaseHTTPRequestHandler):
            kind = "image/png"

            def log_message(self, *a):
                pass

            def do_GET(self):
                asked.append((self.path, self.headers.get("Authorization")))
                self.send_response(200)
                self.send_header("Content-Type", self.kind)
                self.end_headers()
                self.wfile.write(PHOTO)
        server, url = serve(Store)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        im = IMessage(url, "secret")
        im._names = {}
        sent = {"guid": "m", "text": "\ufffc", "attachments": [{"guid": "at_0/A", "mimeType": "image/heic", "width": 4032, "height": 3024}]}
        message = im._message(sent)
        self.assertEqual((message.text, message.picture()), ("[Photo]", PHOTO))
        self.assertEqual(asked[0][0], "/api/v1/attachment/at_0%2FA/download?height=960&password=secret")
        Store.kind = "image/jpeg"
        with self.assertRaises(ValueError):
            message.picture()
        for kind in ("image/gif", "video/mp4", None):
            other = im._message({"guid": "m", "text": "", "attachments": [{"guid": "a", "mimeType": kind}]})
            self.assertEqual((other.text, other.picture), ("[Attachment]", None))
        pair = im._message({"guid": "m", "text": "\ufffc\ufffc", "attachments": [{"guid": g, "mimeType": k} for g, k in (("a", "image/png"), ("b", "video/mp4"), ("c", "image/png"))]})
        Store.kind = "image/png"
        self.assertEqual([pair.photo(n)() for n in range(pair.photos)], [PHOTO] * 2)
        self.assertEqual([re.search(r"attachment/(\w+)", path)[1] for path, _ in asked[-2:]], ["a", "c"])
        # The watch draws a photo beside the note about it, so words sent with one mustn't replace that.
        words = lambda kind, **more: im._message({"guid": "m", "text": "\ufffcLook!", "attachments": [{"guid": "a", "mimeType": kind}], **more})
        self.assertEqual((words("image/heic").text, bool(words("image/heic").picture)), ("[Photo] Look!", True))
        self.assertEqual([words(k).text for k in ("image/gif", "video/mp4", "audio/x-caf")], ["[Attachment] Look!"] * 3)
        # A link's preview comes as attachments too, which nobody sent.
        self.assertEqual([m.text for m in (words(None), words("image/png", balloonBundleId="com.apple.messages.URLBalloonProvider"))], ["Look!"] * 2)

        matrix = Matrix.__new__(Matrix)
        matrix._url, matrix._token, asked[:] = url, "token", []
        room = Room(matrix._photo)

        def take(address, kind="m.image"):
            room.take({"type": "m.room.message", "event_id": address, "sender": "@whatsapp_1:quickreply.local", "origin_server_ts": 1000,
                       "content": {"msgtype": kind, "body": "a.jpg", "url": address}})
            return room.events[address].picture
        self.assertEqual(take("mxc://quickreply.local/abc_1")(), PHOTO)
        path, token = asked[0]
        self.assertTrue(path.startswith("/_matrix/client/v1/media/thumbnail/quickreply.local/abc_1?"), path)
        self.assertEqual(token, "Bearer token")
        self.assertIsNone(take("mxc://quickreply.local/../../v3/account"))
        self.assertIsNone(take("https://example.com/a.jpg"))
        self.assertIsNone(take("mxc://quickreply.local/film", "m.video"))


class Seer:
    """A model that can look at photos."""

    pictures = True

    def __init__(self, says="a dog on a beach"):
        self.says, self.looked, self.go = says, [], threading.Event()

    def __call__(self, name, messages, why=None, count=True):
        return []

    def describe(self, message):
        self.go.wait(5)
        self.looked.append(message.id)
        return self.says


def photo(size=(1200, 900), kind="PNG", mode="RGB", colour="red"):
    out = io.BytesIO()
    Image.new(mode, size, colour).save(out, kind)
    return out.getvalue()


class Thumbnails(unittest.TestCase):
    def test_small_and_in_the_watchs_colours(self):
        noise = io.BytesIO()
        Image.effect_noise((1200, 900), 200).convert("RGB").save(noise, "PNG")
        for data in (photo(), photo(kind="JPEG"), photo((20, 1200)), photo(mode="RGBA", colour=(255, 0, 0, 90)), noise.getvalue()):
            small = thumbs.thumbnail(data, 160, 120)
            self.assertLessEqual(len(small), thumbs.MOST_BYTES)
            self.assertEqual((small[24], small[25]), (4, 3), "should be 4 bits with a palette")
            with Image.open(io.BytesIO(small)) as shown:
                self.assertTrue(shown.width <= 160 and shown.height <= 120)
                self.assertTrue(all(part in thumbs.SHADES for _, c in shown.convert("RGB").getcolors() for part in c))

    def test_a_small_thing_keeps_its_colour(self):
        scene = Image.new("RGB", (800, 600), (90, 160, 235))
        scene.paste((215, 30, 30), (600, 450, 640, 490))
        out = io.BytesIO()
        scene.save(out, "PNG")
        with Image.open(io.BytesIO(thumbs.thumbnail(out.getvalue(), 160, 120))) as shown:
            r, g, b = shown.convert("RGB").getpixel((124, 94))
        self.assertTrue(r >= 170 and g <= 85 and b <= 85, (r, g, b))

    def test_what_isnt_a_photo(self):
        gif = io.BytesIO()
        Image.new("RGB", (9, 9)).save(gif, "GIF")
        for data in (b"", b"<html>", gif.getvalue(), photo()[:200], photo((6000, 6000))):
            with self.assertRaises((ValueError, OSError)):
                thumbs.thumbnail(data, 160, 120)

    def test_the_watch_asks_for_one(self):
        fetched = []
        def fetch():
            fetched.append(1)
            return photo()
        demo = Demo()
        demo._data = {"sam": ("Sam Lee", [Message("a", "Hi", 1, who="Sam"), Message("b", "[Photo]", 2, who="Sam", picture=fetch),
                                          Message("c", "[Photo]", 3, who="Sam", picture=lambda: b"nonsense")])}
        service = Service([demo], lambda *a, **k: self.fail("No model should be asked"), [])
        self.addCleanup(service.stop)
        sam = demo.threads()[0].id
        ask = lambda **r: run(service, dict({"op": "thumbnail", "id": sam, "width": 144, "height": 110}, **r))
        status, answer = ask(message="b")
        self.assertEqual((status, base64.b64decode(answer["png"])[:4]), (200, b"\x89PNG"))
        ask(message="b")
        self.assertEqual(fetched, [1])
        for message in ("a", "c", "nobody"):
            self.assertEqual(ask(message=message), (200, {"png": ""}))
        self.assertEqual(ask(message="b", width="wide")[0], 400)
        self.assertEqual([m["photo"] for m in run(service, {"op": "messages", "id": sam})[1]["messages"]], [False, True, True])

    def test_each_of_several(self):
        colours = ("red", "blue", "lime")
        several = tuple(functools.partial(photo, colour=c) for c in colours)
        demo = Demo()
        demo._data = {"sam": ("Sam Lee", [Message("a", "[Photo] Look!", 1, who="Sam", picture=several[-1], pictures=several),
                                          Message("b", "[Photo]", 2, who="Sam", picture=photo)])}
        service = Service([demo], None, [])
        self.addCleanup(service.stop)
        sam = demo.threads()[0].id

        def colour(**more):
            png = base64.b64decode(run(service, dict({"op": "thumbnail", "id": sam, "message": "a", "width": 144, "height": 110}, **more))[1]["png"])
            return Image.open(io.BytesIO(png)).convert("RGB").getpixel((5, 5)) if png else None
        shown = [(255, 0, 0), (0, 0, 255), (0, 255, 0)]
        self.assertEqual([colour(number=n) for n in (0, 1, 2)], shown)
        self.assertEqual((colour(), colour(number=3), colour(number=-1)), (shown[-1], None, None))  # An older phone gives no number.
        self.assertEqual((colour(message="b", number=0), colour(message="b", number=1)), (shown[0], None))
        self.assertEqual([(m["photos"], m["note"]) for m in run(service, {"op": "messages", "id": sam})[1]["messages"]],
                         [(3, "Sam sent 3 photos"), (1, "Sam sent a photo")])
        self.assertEqual(told("[Photo]", "Sam", "a dog", 2), "Sam sent 2 photos, the last: a dog")


class PhotosOnTheWatch(unittest.TestCase):
    def start(self, *messages, model=None, group=False):
        demo, now = Demo(), int(time.time())
        demo._data = {"sam": ("Hike" if group else "Sam Lee", [
            Message("m%d" % i, text, now - 60 + i, me, "" if me else "Sam", picture=(lambda: PHOTO) if "[Photo]" in text else None)
            for i, (me, text) in enumerate(messages)])}
        if group:
            listed = demo.threads
            demo.threads = lambda: [setattr(t, "group", True) or t for t in listed()]
        self.model = model
        service = Service([demo], model)
        self.addCleanup(service.stop)
        return lambda op, **more: run(service, dict({"op": op, "id": demo.threads()[0].id, "seen": []}, **more))[1]

    def test_it_says_who_sent_what(self):
        self.assertEqual(told("[Photo]", "Sam"), "Sam sent a photo")
        self.assertEqual(told("[Photo] Look!", "Sam", "a dog"), "Sam sent a photo: a dog\nLook!")
        self.assertEqual((told("[Voice message]", "You"), told("[Attachment]", "")), ("You sent a voice message", "Sent an attachment"))
        self.assertIsNone(told("See the [Photo] I sent", "Sam"))
        ask = self.start((True, "[Photo]"), (False, "Nice"), (False, "[Photo] Look!"))
        self.assertEqual([m["text"] for m in ask("messages")["messages"]], ["You sent a photo", "Nice", "Sam sent a photo\nLook!"])
        self.assertEqual(ask("threads")["threads"][0]["preview"], "Sam sent a photo \u00b7 Look!")
        newest = ask("newest")["thread"]
        self.assertEqual((newest["text"], newest["note"]), ("Sam sent a photo\nLook!", "Sam sent a photo"))
        self.assertEqual([m["note"] for m in ask("messages")["messages"]], ["You sent a photo", "", "Sam sent a photo"])
        group = self.start((False, "[Photo]"), group=True)
        self.assertEqual(group("newest")["thread"]["text"], "Sam sent a photo")
        self.assertEqual(self.start((False, "Hi"), group=True)("newest")["thread"]["text"], "Sam: Hi")
        self.assertEqual(self.start((True, "Hi"))("threads")["threads"][0]["preview"], "You: Hi")

    def test_a_description_follows_when_wanted(self):
        ask = self.start((False, "[Photo]"), model=Seer())
        first = ask("newest", describe=True)["thread"]
        self.assertEqual((first["text"], first["describing"]), ("Sam sent a photo", True))  # Doesn't wait for the model.
        self.model.go.set()
        later = ask("described", describe=True)
        self.assertEqual([(m["id"], m["text"]) for m in later["messages"]], [(first["message"], "Sam sent a photo: a dog on a beach")])
        self.assertEqual((later["describing"], ask("messages", describe=True)["describing"]), (False, False))
        self.assertEqual(ask("threads", describe=True)["threads"][0]["preview"], "Sam sent a photo: a dog on a beach")
        self.assertEqual(ask("messages")["messages"][0]["text"], "Sam sent a photo")  # Turned off again.
        self.assertEqual(self.model.looked, ["m0"])  # Once is enough.

    def test_nothing_is_looked_at_unless_wanted_and_allowed(self):
        photos = ((False, "[Photo]"),)
        for how, describe in ((Seer(), False), (mock.Mock(pictures=False), True), (None, True), (lambda n, m: [], True)):
            ask = self.start(*photos, model=how)
            if isinstance(how, Seer):
                how.go.set()
            self.assertEqual((ask("described", describe=describe)["messages"][0]["text"], ask("newest", describe=describe)["thread"]["describing"]),
                             ("Sam sent a photo", False))
            self.assertEqual(ask("threads")["photos"], isinstance(how, Seer))
            if isinstance(how, Seer):
                self.assertEqual(how.looked, [])

    def test_only_the_last_few_from_others_and_none_beside_a_password(self):
        ask = self.start(*[(False, "[Photo]")] * 5, (True, "[Photo]"), model=Seer())
        self.model.go.set()
        ask("described", describe=True)
        self.assertEqual(sorted(self.model.looked), ["m2", "m3", "m4"])
        for beside in (((False, "[Photo]"), (False, "The password is in it")), ((True, "Send me your card PIN"), (False, "[Photo]"))):
            ask = self.start(*beside, model=Seer())
            self.model.go.set()
            ask("newest", describe=True)
            self.assertIn("Sam sent a photo", [m["text"] for m in ask("described", describe=True)["messages"]])
            self.assertEqual(self.model.looked, [])

    def test_no_description_leaves_the_plain_words(self):
        ask = self.start((False, "[Photo]"), model=Seer(""))
        self.model.go.set()
        self.assertEqual(ask("described", describe=True)["messages"][0]["text"], "Sam sent a photo")

    def test_descriptions_are_tidied(self):
        for said, kept in (('"A dog on a beach."', "a dog on a beach"), ("This photo shows two  cats\nasleep", "two cats asleep"), ("Paris at night", "Paris at night"),
                           ("I'm sorry, I can't help with that", ""), ("I can\u2019t see it", ""), ("", ""), ("Screenshot of a train ticket", "Screenshot of a train ticket")):
            self.assertEqual(pictures.tidy(said), kept)
        self.assertLessEqual(len(pictures.tidy("word " * 100)), 160)

    def test_models_describe_and_only_what_it_used_is_counted(self):
        stats = Stats()
        place = dict(CloudModels.place(self, {"/chat": chat_answer("A dog on a beach.")}), pictures=True)
        ask = cloud.Cloud(place, stats=stats)
        self.assertEqual(ask.describe(photo_message([])), "a dog on a beach")
        month = stats.month("custom")
        self.assertEqual((month["n"], month["failed"], month["calls"], month["in"], month["out"]), (0, 0, 1, 200, 20))
        self.assertEqual((cloud.Cloud(place, stats=stats, limit=100).describe(photo_message([])), len(self.seen)), ("", 1))  # Used up.
        self.assertEqual((cloud.Cloud(dict(place, pictures=False)).describe(photo_message([])), len(self.seen)), ("", 1))
        blind = cloud.Cloud(dict(CloudModels.place(self, {"/chat": lambda _: (400, {})}), pictures=True))
        self.assertEqual((blind.describe(photo_message([])), blind.pictures), ("", False))

        answer = {"message": {"content": json.dumps({"description": "Two cats asleep"})}}
        for able, said in ((["vision"], "two cats asleep"), ([], "")):
            server, url = serve(fake({("POST", "/api/show"): {"capabilities": able}, ("POST", "/api/chat"): answer}, []))
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            self.assertEqual(Ollama([url], "eyes:2b", pictures=True).describe(photo_message([])), said)


class Numbers(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = os.path.join(self.folder.name, "stats.json")

    def test_totals_and_days(self):
        day = [date(2026, 12, 1)]
        stats = Stats(self.path, lambda: day[0])
        stats.add("ollama", "small", True, 1000, 100, 20)
        day[0] = date(2026, 12, 23)
        stats.add("ollama", "small", True, 3000, 300, 30, calls=2)
        stats.add("ollama", "small", False)
        stats.add("claude", "haiku", True, 500, 200, 10)
        got = stats.summary()["periods"]
        self.assertEqual({k: got["7"]["total"][k] for k in ("n", "failed", "ms", "ms_min", "ms_max", "tokens_min", "tokens_max")},
                         {"n": 2, "failed": 1, "ms": 3500, "ms_min": 500, "ms_max": 3000, "tokens_min": 210, "tokens_max": 330})
        self.assertEqual([m["model"] for m in got["30"]["models"]], ["small", "haiku"])
        self.assertEqual(got["30"]["total"]["n"], 3)
        self.assertEqual(stats.summary()["daily"][-1], {"day": "2026-12-23", "n": 2, "tokens": 540})
        self.assertEqual(Stats(self.path, lambda: day[0]).summary(), stats.summary())  # Kept over a restart.
        self.assertTrue(private(self.path))
        day[0] = date(2027, 6, 1)
        stats.add("ollama", "small", True, 1, 1, 1)
        self.assertNotIn("2026-12-23", Path(self.path).read_text())  # Old days go.

    def test_only_numbers_are_kept(self):
        seen = []
        server, url = serve(fake({("GET", "/api/version"): {}, ("POST", "/api/chat"): {
            "message": {"content": "Yes, count me in\nNot today, sorry\nLet me check"}, "prompt_eval_count": 40, "eval_count": 15}}, seen))
        self.addCleanup(server.shutdown)
        Ollama([url], "quick-reply:1.7b", stats=Stats(self.path))("Priya", [Message("1", "Do you want dinner?", 0)])
        kept = json.loads(Path(self.path).read_text())["days"]
        row = kept[max(kept)]["ollama|quick-reply:1.7b"]
        self.assertEqual((row["n"], row["in"], row["out"]), (1, 40, 15))
        self.assertTrue(all(isinstance(v, (int, float)) for v in row.values()))
        self.assertNotRegex(Path(self.path).read_text(), "Priya|dinner|count me")

    def test_a_broken_file_starts_afresh(self):
        for text in ("", "[]", '{"days": {"2026-12-23": 4}}'):
            Path(self.path).write_text(text)
            self.assertEqual(Stats(self.path).summary()["periods"]["90"]["total"]["n"], 0)


class DesktopApp(unittest.TestCase):
    TOKEN = "t" * 40

    def start(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with mock.patch.object(desktop, "PHONE_PORT", 18787):
            phone, page = desktop.start(folder.name, self.TOKEN)
        for server in (phone, page):
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
        return folder.name, phone, page

    def call(self, page, name, fields=None, **headers):
        request = urllib.request.Request("http://127.0.0.1:%d/api/%s" % (page.server_port, name), json.dumps(fields or {}).encode(),
                                         {"X-Quick-Reply": "1", **{k.replace("_", "-"): v for k, v in headers.items()}})
        try:
            with urllib.request.urlopen(request, timeout=30) as r:
                return r.status, json.load(r), r.headers
        except urllib.error.HTTPError as e:
            return e.code, json.load(e), e.headers

    def test_only_the_app_gets_in_without_a_password(self):
        _, phone, page = self.start()
        self.assertEqual(self.call(page, "state")[0], 401)
        self.assertEqual(self.call(page, "app", {"token": "wrong"})[0], 403)
        self.assertEqual(self.call(page, "state", X_Quick_Reply_App="wrong")[0], 401)
        self.assertEqual(self.call(page, "state", X_Quick_Reply_App=self.TOKEN)[0], 200)
        status, _, headers = self.call(page, "app", {"token": self.TOKEN})
        self.assertEqual(status, 200)
        status, state, _ = self.call(page, "state", Cookie=headers["Set-Cookie"].partition(";")[0])
        self.assertEqual((state["desktop"], state["ai"]["kind"], state["demo"]), (True, "off", True))
        code = self.call(page, "new_key", X_Quick_Reply_App=self.TOKEN)[1]["code"]  # No password to ask for.
        self.assertRegex(code, r":%d#[0-9a-f]{64}$" % phone.server_port)

    def test_it_can_start_again_straight_after_closing(self):
        folder, phone, _ = self.start()
        with urllib.request.urlopen("http://127.0.0.1:%d/pair" % phone.server_port) as r:
            r.read()  # Leaves a connection that the system remembers for a while.
        self.assertFalse(desktop.free(phone.server_port))
        phone.shutdown()
        phone.server_close()
        self.assertTrue(desktop.free(phone.server_port))
        for server in desktop.start(folder, self.TOKEN):
            server.server_close()

    def test_starting_never_waits_for_a_name_to_be_looked_up(self):
        with mock.patch.object(socket, "getfqdn", side_effect=AssertionError("Looked it up")):
            Server(("127.0.0.1", 0), BaseHTTPRequestHandler).server_close()

    def test_a_second_copy_says_why_it_cannot_start(self):
        folder, phone, _ = self.start()
        with self.assertRaisesRegex(ValueError, "using port %d" % phone.server_port):
            desktop.start(folder, self.TOKEN)

    def test_a_server_has_no_way_in_for_apps(self):
        doors = admin.Doors(Settings())
        self.assertFalse(doors.is_app(""))
        self.assertFalse(doors.is_app("None"))


def wrapped(kind, data):
    return base64.b64encode(("untrusted comment: %s\n%s\n" % (kind, base64.b64encode(data).decode())).encode())


class Signer:
    """What signs a release, in the same format."""

    def __init__(self):
        self._key, self._id = SigningKey.generate(), os.urandom(8)
        self.public = wrapped("minisign public key", b"Ed" + self._id + bytes(self._key.verify_key)).decode()

    def __call__(self, data):
        return wrapped("signature", b"ED" + self._id + self._key.sign(hashlib.blake2b(data).digest()).signature)


class Updating(unittest.TestCase):
    HERE = Path(__file__).resolve().parent

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder, self.sign, self.files, self.told = Path(folder.name), Signer(), {}, []
        files = self.files

        class Site(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                data = files.get(self.path[1:])
                self.send_response(200 if data else 404)
                self.send_header("Content-Length", str(len(data or b"")))
                self.end_headers()
                self.wfile.write(data or b"")
        site, self.url = serve(Site)
        self.addCleanup(site.shutdown)
        for patch in (mock.patch.dict(os.environ, QR_UPDATE_SOURCE=self.url + "/"), mock.patch.object(updates, "PUBLIC_KEY", self.sign.public)):
            patch.start()
            self.addCleanup(patch.stop)

    def package(self, version, change=lambda name, text: text, needs=None):
        """This code as a release of another version."""
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for path in sorted((self.HERE / "quickreply").rglob("*")):
                name = path.relative_to(self.HERE).as_posix()
                if path.is_file() and "__pycache__" not in name:
                    z.writestr(name, self.altered(name, path.read_bytes(), version, change))
            z.writestr("requirements.txt", needs or (self.HERE / "requirements.txt").read_text())
        return out.getvalue()

    def altered(self, name, data, version, change=lambda name, text: text):
        if not name.endswith(".py"):
            return data
        text = data.decode()
        if name == "quickreply/__init__.py":
            text = re.sub(r'"[\d.]+"', '"%s"' % version, text)
        text = re.sub(r'(?m)^PUBLIC_KEY = .*$', 'PUBLIC_KEY = "%s"' % self.sign.public, text)
        return change(name, re.sub(r"(?m)^SETTLE = \d+", "SETTLE = 1", text)).encode()

    def release(self, version, **how):
        data = self.package(version, **how)
        self.files.update({"latest.json": json.dumps({"version": version}).encode(), updates.PACKAGE: data, updates.PACKAGE + ".sig": self.sign(data)})

    def host(self, how="app", version="1.0.0", mode=None):
        settings = Settings(str(self.folder / "settings.env"), {"QR_KEY": KEY})
        if mode:
            settings.save({"QR_UPDATES": mode})
        return Host(settings, desktop=how and "t" * 40, version=version, how=how, tell=lambda **what: self.told.append(what))

    def test_each_choice_does_what_it_says(self):
        self.files["latest.json"] = b'{"version": "1.2.0"}'
        for mode, told in (("off", []), ("notify", ["found"]), ("auto", ["install"])):
            self.told.clear()
            host = self.host(mode=mode)
            host.updates.step()
            host.updates.step()
            self.assertEqual([t["update"] for t in self.told], told, mode)
            self.assertEqual(host.updates.state()["checked"] > 0, mode != "off")

    def test_the_app_and_the_server_agree_on_the_key_and_version(self):
        from quickreply import __version__
        about = json.loads((self.HERE.parent / "desktop" / "tauri.conf.json").read_text())
        source = (self.HERE / "quickreply" / "updates.py").read_text()
        self.assertEqual(about["plugins"]["updater"]["pubkey"], re.search(r'(?m)^PUBLIC_KEY = "(.*)"$', source)[1])
        self.assertEqual({about["version"], json.loads((self.HERE.parent / "package.json").read_text())["version"]}, {__version__})

    def test_the_first_choice_is_to_be_told(self):
        self.assertEqual(self.host().updates.mode, "notify")

    def test_it_waits_until_the_watch_is_not_in_use(self):
        self.files["latest.json"] = b'{"version": "1.2.0"}'
        host = self.host(mode="auto")
        host.phone_seen = time.time() - 30
        host.updates.step()
        self.assertEqual(self.told, [])
        host.phone_seen = time.time() - 3600
        host.updates.step()
        self.assertEqual(self.told, [{"update": "install", "version": "1.2.0", "auto": True}])
        host.updates.finished(later=True)
        host.updates.step()
        self.assertEqual((len(self.told), host.updates.problem), (1, ""))

    def test_what_needs_a_password_is_never_started_by_itself(self):
        self.files["latest.json"] = b'{"version": "1.2.0"}'
        host = self.host("deb", mode="auto")
        host.updates.step()
        self.assertEqual([t["update"] for t in self.told], ["found"])
        host.updates.install()
        self.assertEqual(self.told[-1]["update"], "install")

    def test_an_older_or_equal_version_is_no_update(self):
        for version in ("1.0.0", "0.9.9", "0.10.0"):
            self.files["latest.json"] = json.dumps({"version": version}).encode()
            host = self.host(mode="auto")
            host.updates.step()
            self.assertEqual((self.told, host.updates.available), ([], False))
            self.assertRaises(ValueError, host.updates.install)
        self.assertTrue(updates.newer("0.10.0", "0.9.9"))

    def test_an_app_that_cannot_replace_itself_says_so(self):
        self.files["latest.json"] = b'{"version": "1.2.0"}'
        host = self.host("")
        self.assertEqual(host.updates.how, "self")  # On a server.
        host.desktop, host.updates = "t" * 40, updates.Updates(mock.Mock(settings=host.settings, desktop="t" * 40), "1.0.0")
        host.updates.check()
        self.assertTrue(host.updates.state()["by_hand"])
        self.assertRaises(ValueError, host.updates.install)

    def test_only_what_this_project_signed_is_kept(self):
        data = b"a new version"
        updates.verify(data, self.sign(data))
        for bad in (Signer()(data), self.sign(b"something else"), b"", b"bm90aGluZw=="):
            self.assertRaises(ValueError, updates.verify, data, bad)
        self.release("99.0.0")
        self.files[updates.PACKAGE + ".sig"] = Signer()(self.files[updates.PACKAGE])
        host = self.host("", mode="notify")
        host.updates.check()
        with mock.patch.object(updates, "restart") as restart:
            host.updates._replace()
        self.assertFalse(restart.called)
        self.assertIn("isn't signed", host.updates.problem)
        self.assertFalse((self.folder / "update").exists())

    def test_a_version_that_needs_more_is_left_to_be_done_by_hand(self):
        self.release("99.0.0", needs="PyNaCl==99\n")
        host = self.host("", mode="auto")
        host.updates.check()
        with mock.patch.object(updates, "restart") as restart:
            host.updates._replace()
        self.assertFalse(restart.called)
        self.assertTrue(host.updates.state()["by_hand"])
        host.updates.step()
        self.assertTrue(any(e["text"] == "Version 99.0.0 is out" for e in host.events()))

    def test_no_internet_is_said_and_tried_again_later(self):
        host = self.host(mode="auto")
        host.updates.step()
        self.assertIn("Couldn't reach GitHub", host.updates.state()["problem"])
        self.assertLess(host.updates._next - time.time(), updates.HOUR + 1)

    def run_server(self, version):
        """The real server as its own program, as in Docker, claiming to be `version`."""
        program = self.folder / "program"
        for path in (self.HERE / "quickreply").rglob("*"):
            name = path.relative_to(self.HERE).as_posix()
            if path.is_file() and "__pycache__" not in name:
                (program / name).parent.mkdir(parents=True, exist_ok=True)
                (program / name).write_bytes(self.altered(name, path.read_bytes(), version))
        shutil.copy(self.HERE / "requirements.txt", program)
        ports = []
        for _ in range(2):
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                ports.append(s.getsockname()[1])
        env = dict(os.environ, QR_PORT=str(ports[0]), QR_ADMIN_PORT=str(ports[1]), QR_PASSWORD="only for this test", PYTHONDONTWRITEBYTECODE="1")
        env.pop("QR_RUNNING", None)
        log = open(self.folder / "log", "w+")
        child = subprocess.Popen([sys.executable, "-m", "quickreply", str(self.folder / "data" / "settings.env")], cwd=program, env=env, stdout=log, stderr=log)
        self.addCleanup(log.close)
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        self.log = self.folder / "log"
        return ports[1]

    def ask(self, port, name, fields=None, cookie=""):
        request = urllib.request.Request("http://127.0.0.1:%d/api/%s" % (port, name), json.dumps(fields or {}).encode(), {"X-Quick-Reply": "1", "Cookie": cookie})
        with urllib.request.urlopen(request, timeout=10) as r:
            return json.load(r), (r.headers["Set-Cookie"] or "").partition(";")[0]

    def state(self, port, wanted=lambda s: True, seconds=30):
        end = time.time() + seconds
        while time.time() < end:
            try:
                cookie = self.ask(port, "login", {"password": "only for this test"})[1]
                state = self.ask(port, "state", cookie=cookie)[0]
                if wanted(state):
                    return state, cookie
            except (OSError, http.client.HTTPException):  # It may restart halfway through an answer.
                pass
            time.sleep(0.2)
        self.fail("Gave up waiting. " + self.log.read_text())

    def kept(self):
        return json.loads((self.folder / "data" / "update" / "installed.json").read_text())

    @unittest.skipIf(os.name == "nt", "A server on Windows runs in Docker")
    def test_a_server_replaces_itself_and_goes_back_from_a_broken_version(self):
        (self.folder / "data").mkdir()
        self.release("99.0.0")
        port = self.run_server("1.0.0")
        state, cookie = self.state(port)
        self.assertEqual((state["version"], state["updates"]["how"]), ("1.0.0", "self"))
        self.assertTrue(self.ask(port, "check_updates", cookie=cookie)[0]["updates"]["available"])
        self.ask(port, "install_update", cookie=cookie)
        state, cookie = self.state(port, lambda s: s["version"] == "99.0.0")
        self.assertIn("Updated from version 1.0.0 to 99.0.0", [e["text"] for e in state["events"]])
        with urllib.request.urlopen("http://127.0.0.1:%d/app.js" % port, timeout=5) as r:  # From inside the package.
            self.assertIn(b"use strict", r.read(200))
        self.state(port, lambda s: self.kept()["good"])

        self.release("99.0.1", change=lambda name, text: text.replace("def main():", "def main():\n    raise RuntimeError('broken')") if name.endswith("__main__.py") else text)
        self.ask(port, "check_updates", cookie=cookie)
        self.ask(port, "install_update", cookie=cookie)
        state, _ = self.state(port, lambda s: self.kept().get("bad") == "99.0.1")
        self.assertEqual((state["version"], state["updates"]["available"]), ("99.0.0", False))
        self.assertIn("Version 99.0.1 stopped: broken", self.log.read_text())


class Pairing(unittest.TestCase):
    def test_the_page_a_qr_code_opens(self):
        host = Host(Settings(env={"QR_KEY": KEY}))
        server, url = serve(handler(host))
        self.addCleanup(server.shutdown)
        with urllib.request.urlopen(url + "/pair") as r:
            text = r.read().decode()
            self.assertIn("script-src 'sha256-", r.headers["Content-Security-Policy"])
        self.assertIn("Copy the pairing code", text)
        self.assertNotIn(KEY, text)
        host.service.stop()

    def test_the_watch_shows_a_code_for_the_guide(self):
        import segno
        code = Path(__file__).parents[1].joinpath("src/c/setup.c").read_text("utf-8")
        rows = [int(x, 16) for x in re.findall(r"0x([0-9a-f]{8})", code)]
        link = re.search(r"// QR: (\S+)", code).group(1)
        want = segno.make(link, error="m", micro=False).matrix
        self.assertEqual(rows, [int("".join(map(str, row)), 2) for row in want])


class ManagementPage(unittest.TestCase):
    PASSWORD = "correct horse battery"

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.folder.name, "settings.env")
        self.settings = Settings(self.path, {"QR_DEMO": "1"})
        self.settings.save({"QR_KEY": KEY, "QR_ADDRESS": "100.64.0.1", "QR_TIMEZONE": "Europe/London"})
        self.host = Host(self.settings)
        self.server, self.url = serve(admin.handler(self.host))
        self.cookie = ""

    def tearDown(self):
        self.host.service.stop()
        self.server.shutdown()
        self.server.server_close()
        self.folder.cleanup()

    def call(self, name, fields=None, **headers):
        headers = {"X-Quick-Reply": "1", "Cookie": self.cookie, **{k.replace("_", "-"): v for k, v in headers.items()}}
        request = urllib.request.Request(self.url + "/api/" + name, json.dumps(fields or {}).encode(), headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as r:
                if r.headers.get("Set-Cookie"):
                    self.set_cookie = r.headers["Set-Cookie"]
                    self.cookie = self.set_cookie.partition(";")[0]
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def sign_in(self):
        self.assertEqual(self.call("setup", {"code": admin.setup_code(KEY), "password": self.PASSWORD})[0], 200)

    def test_a_server_without_the_setup_command_sets_itself_up(self):
        path = os.path.join(self.folder.name, "new.env")
        settings = Settings(path, {"QR_PASSWORD": "from the app's form", "QR_ADDRESS": "https://reply.example.com"})
        begin(settings)
        first = settings.all()
        self.assertEqual((len(first["QR_KEY"]), first["QR_DEMO"]), (64, "1"))
        self.assertTrue(admin.Doors(settings).knows("from the app's form"))
        self.assertNotIn("from the app's form", Path(path).read_text())
        begin(settings)
        self.assertEqual(settings.all(), first)
        with self.assertRaises(SystemExit):
            begin(Settings(os.path.join(self.folder.name, "short.env"), {"QR_PASSWORD": "short"}))
        if os.name != "nt":
            os.chmod(path, 0)  # As when the app's user is changed.
            with self.assertRaisesRegex(SystemExit, "another user"):
                begin(settings)

    def test_through_cloudflare(self):
        self.sign_in()
        self.assertEqual(self.call("save_basics", {"address": "https://reply.example.com/", "timezone": "UTC"})[0], 200)
        self.assertEqual(self.call("pairing_code")[1]["code"], "https://reply.example.com#" + KEY)
        self.assertEqual(self.call("save_basics", {"address": "http://reply.example.com", "timezone": "UTC"})[0], 400)
        self.assertEqual(self.call("state", Cf_Ray="abc")[0], 403)

    def test_nothing_works_before_signing_in(self):
        for name in admin.ACTIONS:
            self.assertEqual(self.call(name)[0], 401, name)

    def test_first_password_needs_the_code_and_can_be_set_once(self):
        self.assertEqual(self.call("setup", {"code": "0" * 20, "password": self.PASSWORD})[0], 403)
        self.assertEqual(self.call("setup", {"code": admin.setup_code(KEY), "password": "short"})[0], 400)
        self.sign_in()
        self.assertIn("HttpOnly", self.set_cookie)
        self.assertIn("SameSite=Strict", self.set_cookie)
        self.assertEqual(self.call("setup", {"code": admin.setup_code(KEY), "password": "another password"})[0], 403)
        self.assertNotIn(self.PASSWORD, Path(self.path).read_text())
        self.assertTrue(private(self.path))

    def test_guessing_is_slowed(self):
        self.sign_in()
        self.cookie = ""
        codes = [self.call("login", {"password": "guess"})[0] for _ in range(6)]
        self.assertEqual(codes, [403] * 5 + [429])
        self.assertEqual(self.call("login", {"password": self.PASSWORD})[0], 429)

    def test_other_sites_are_refused(self):
        self.sign_in()
        self.assertEqual(self.call("state", X_Quick_Reply="")[0], 403)
        self.assertEqual(self.call("state", Origin="http://evil.example")[0], 403)
        self.assertEqual(self.call("state", Host="evil.example")[0], 403)
        self.assertEqual(self.call("state", Host="server.tail1234.ts.net")[0], 200)
        self.assertEqual(self.call("_apply", {"changes": {}})[0], 404)

    def test_signing_out_ends_the_session(self):
        self.sign_in()
        kept = self.cookie
        self.call("logout")
        self.cookie = kept
        self.assertEqual(self.call("state")[0], 401)

    def test_saved_secrets_and_messages_stay_on_the_server(self):
        self.sign_in()
        self.settings.save({"GMAIL_APP_PASSWORD": "app-secret", "BLUEBUBBLES_PASSWORD": "bb-secret",
                            "QR_CALENDARS": "https://cal.example/private-abc/basic.ics",
                            "QR_CLAUDE_KEY": "ai-secret", "QR_CLAUDE_ADMIN_KEY": "admin-secret", "SLACK_USER_TOKEN": "xoxp-secret"})
        shown = json.dumps(self.call("state")[1])
        for secret in ("app-secret", "bb-secret", "private-abc", "ai-secret", "admin-secret", "xoxp-secret", KEY, "ramen", "Sam Lee"):
            self.assertNotIn(secret, shown)
        self.assertIn("cal.example", shown)

    def test_a_cloud_model_is_saved_once_agreed_and_working(self):
        self.sign_in()
        seen = []
        server, url = serve(provider({"/v1/chat": chat_answer(), "/v1/models": {"data": [{"id": "b"}, {"id": "a"}]}}, seen))
        self.addCleanup(server.shutdown)
        with mock.patch.dict(cloud.PROVIDERS["openai"], url=url + "/v1"):
            asked = {"name": "openai", "key": "sk-secret", "model": "gpt-6-luna"}
            self.assertEqual(self.call("save_ai", asked)[1]["error"], "Tick the box first.")
            self.assertEqual(seen, [])
            status, state = self.call("save_ai", dict(asked, agree=True))
            self.assertEqual((status, state["ai"]["kind"], state["ai"]["providers"]["openai"]["saved"]), (200, "openai", True))
            self.assertNotIn("sk-secret", json.dumps(state))
            self.assertEqual(state["stats"]["periods"]["1"]["total"]["n"], 1)
        self.assertEqual(self.call("ai_off")[1]["ai"]["kind"], "off")
        self.assertEqual(self.call("save_ai", {"name": "custom", "url": url + "/v1", "model": "a"})[0], 200)  # At home, so no box to tick.
        self.assertEqual(self.call("ai_models", {"name": "custom", "url": url + "/v1"})[1]["models"], ["a", "b"])
        self.assertEqual(self.call("save_ai", {"name": "claude", "agree": True})[1]["error"], "Enter the API key.")
        state = self.call("forget_ai", {"name": "openai"})[1]
        self.assertFalse(state["ai"]["providers"]["openai"]["saved"])
        self.assertEqual(state["ai"]["kind"], "custom")

    def test_a_fallback_is_saved_beside_the_main_model(self):
        self.sign_in()
        failing = []
        server, url = serve(provider({"/v1/chat": lambda asked: (503, {}) if failing else (200, chat_answer())}, []))
        answer = {"message": {"content": json.dumps({"yes": "Yes please", "no": "Not tonight", "unsure": "Maybe later"})}}
        home, home_url = serve(fake({("GET", "/api/version"): {}, ("POST", "/api/chat"): answer,
                                     ("GET", "/api/tags"): {"models": [{"name": "small:1b"}]}}, []))
        for s in (server, home):
            self.addCleanup(s.server_close)
            self.addCleanup(s.shutdown)
        local = {"servers": home_url, "model": "small:1b", "spare": True}
        self.assertEqual(self.call("save_model", local)[1]["error"], "Set up the main model first.")
        with mock.patch.dict(cloud.PROVIDERS["gemini"], url=url + "/v1"):
            asked = {"name": "gemini", "key": "sk-secret", "agree": True}
            self.assertEqual(self.call("save_ai", asked)[0], 200)
            state = self.call("save_model", local)[1]
            self.assertEqual((state["ai"]["kind"], state["ai"]["fallback"]["kind"], state["ai"]["fallback"]["model"]), ("gemini", "ollama", "small:1b"))
            self.assertIn("already your main model", self.call("save_ai", dict(asked, spare=True))[1]["error"])
            failing.append(1)
            tried = self.call("try_message", {"text": "Do you want dinner?"})[1]
            self.assertEqual(tried["replies"], ["Yes please", "Not tonight", "Maybe later"])
            self.assertIn("Gemini", tried["why"]["fallback"])
            self.assertEqual(self.call("no_fallback")[1]["ai"]["fallback"]["kind"], "")
            # The other way round: a company's model behind the one at home, once agreed.
            failing.clear()
            self.assertEqual(self.call("save_model", dict(local, spare=False))[1]["ai"]["kind"], "ollama")
            spare = {"name": "gemini", "spare": True}
            self.assertEqual(self.call("save_ai", spare)[1]["error"], "Tick the box first.")
            state = self.call("save_ai", dict(spare, agree=True))[1]
            self.assertEqual((state["ai"]["kind"], state["ai"]["fallback"]["kind"]), ("ollama", "gemini"))
            state = self.call("forget_ai", {"name": "gemini"})[1]
            self.assertEqual((state["ai"]["kind"], state["ai"]["fallback"]["kind"]), ("ollama", ""))

    def test_photos_are_off_until_asked_for_and_the_model_can_see(self):
        self.sign_in()
        seen = []
        server, url = serve(provider({"/sees/chat": looks, "/blind/chat": chat_answer()}, seen))
        self.addCleanup(server.shutdown)

        def save(way, **more):
            state = self.call("save_ai", dict({"name": "custom", "url": url + way, "model": "m"}, **more))[1]
            return state["ai"]["providers"]["custom"]["pictures"], self.host.service.suggester.pictures, state["message"]
        self.assertEqual(save("/sees")[:2], (False, False))
        self.assertNotIn("image_url", json.dumps([s["body"] for s in seen]))
        on = save("/sees", pictures=True)
        self.assertEqual(on[:2], (True, True))
        self.assertIn("can look at photos", on[2])
        off = save("/blind", pictures=True)  # Another server, though the model has the same name.
        self.assertEqual(off[:2], (False, False))
        self.assertIn("Photos stay off", off[2])

    def test_photos_with_ollama_depend_on_the_model(self):
        self.sign_in()
        able = ["completion", "vision"]
        server, url = serve(fake({("POST", "/api/show"): {"capabilities": able}, ("GET", "/api/tags"): {"models": []}}, []))
        self.addCleanup(server.shutdown)
        asked = {"servers": url, "model": "eyes:2b"}
        self.assertFalse(self.call("save_model", asked)[1]["ai"]["pictures"])
        self.assertTrue(self.call("save_model", dict(asked, pictures=True))[1]["ai"]["pictures"])
        self.settings.save({"OLLAMA_MODEL": "other"})
        self.assertFalse(self.call("state")[1]["ai"]["pictures"])
        able.remove("vision")
        state = self.call("save_model", dict(asked, pictures=True))[1]
        self.assertFalse(state["ai"]["pictures"])
        self.assertIn("Photos stay off", state["message"])

    def test_a_saved_key_is_not_sent_to_a_new_address(self):
        self.sign_in()
        self.settings.save({"QR_CUSTOM_URL": "https://good.example/v1", "QR_CUSTOM_KEY": "sk-secret"})
        seen = []
        server, url = serve(provider({"/v1/models": {"data": []}}, seen))
        self.addCleanup(server.shutdown)
        self.call("ai_models", {"name": "custom", "url": url + "/v1"})
        self.assertNotIn("Authorization", seen[0]["headers"])

    def test_the_pairing_code_as_a_picture_only_where_it_is_safe(self):
        self.sign_in()
        self.assertTrue(self.call("pairing_code")[1]["qr"])  # Tailscale
        self.settings.save({"QR_ADDRESS": "192.168.1.5"})
        self.assertIsNone(self.call("pairing_code")[1]["qr"])
        self.settings.save({"QR_ADDRESS": "https://reply.example.com"})
        self.assertTrue(self.call("pairing_code")[1]["qr"])

    def test_saved_password_is_not_sent_to_a_new_address(self):
        self.sign_in()
        self.settings.save({"BLUEBUBBLES_URL": "http://100.64.0.2:1234", "BLUEBUBBLES_PASSWORD": "bb-secret"})
        status, body = self.call("save_account", {"name": "imessage", "where": "http://evil.example:1234", "secret": ""})
        self.assertEqual((status, body["error"]), (400, "Enter the password."))

    def test_account_is_saved_only_once_it_connects(self):
        self.sign_in()
        status, body = self.call("save_account", {"name": "imessage", "where": "http://127.0.0.1:9", "secret": "x"})
        self.assertEqual(status, 400)
        self.assertIn("isn't reachable", body["error"])
        self.assertNotIn("BLUEBUBBLES_URL", Path(self.path).read_text())

    def test_new_key_takes_effect_at_once(self):
        self.sign_in()
        self.assertEqual(self.call("new_key", {"password": "wrong password"})[0], 403)
        old = self.host.channel
        code = self.call("new_key", {"password": self.PASSWORD})[1]["code"]
        self.assertIsNot(self.host.channel, old)
        self.assertTrue(code.startswith("100.64.0.1:8787#"))
        self.assertNotIn(KEY, code)

    def test_bad_settings_change_nothing(self):
        self.sign_in()
        status, _ = self.call("save_model", {"servers": "http://127.0.0.1:9", "model": "big:cloud"})
        self.assertEqual(status, 400)
        self.assertEqual(self.call("state")[1]["model"], "")
        self.assertEqual(self.call("save_basics", {"address": "a\nQR_KEY=0", "timezone": "Europe/London"})[0], 400)
        self.assertEqual(self.settings.all()["QR_KEY"], KEY)

    def test_both_pages_show_the_same_shortcut(self):
        here = Path(__file__).parent
        picture = (here / "quickreply/static/shortcut.svg").read_text("utf-8").strip()
        with urllib.request.urlopen(self.url + "/shortcut.svg", timeout=5) as r:
            self.assertEqual((r.headers["Content-Type"], r.read().decode().strip()), ("image/svg+xml", picture))
        if (here / "../config.html").exists():
            self.assertIn(picture, (here / "../config.html").read_text("utf-8"))

    def test_demo_turns_off_and_on(self):
        self.sign_in()
        self.assertEqual(self.call("state")[1]["conversations"], 3)
        self.assertEqual(self.call("demo", {"on": False})[1]["conversations"], 0)
        self.assertEqual(self.call("demo_message")[0], 400)
        self.assertEqual(self.call("demo", {"on": True})[1]["conversations"], 3)

    def test_weather_follows_the_phone_only_when_asked(self):
        self.sign_in()
        phone, url = serve(handler(self.host))
        try:
            ask = lambda op, **more: Phone(url).call(op=op, **more)
            state = lambda: self.call("state")[1]
            self.assertFalse(ask("threads")[1]["locate"])
            ask("place", place="-37.8136,144.9631")
            self.assertNotIn("QR_PHONE_PLACE", self.settings.all())  # Not wanted, so not kept.

            self.assertEqual(self.call("save_weather", {"mode": "auto"})[0], 200)
            self.assertTrue(ask("threads")[1]["locate"])
            ask("place", place="")
            self.assertTrue(state()["place_refused"])
            self.assertEqual(ask("place", place="-37.8136,144.9631")[0], 200)
            self.assertEqual((state()["phone_place"], state()["place_refused"]), ("-37.8,145.0", False))
            self.assertNotIn("8136", Path(self.path).read_text())
            self.assertEqual(ask("place", place="200,1")[0], 400)
            ask("place", place="")  # Refused later: the last place still stands.
            self.assertEqual(state()["phone_place"], "-37.8,145.0")
            self.settings.save({"QR_PHONE_PLACE": "-37.8,145.0,%d" % (time.time() - 4 * 86400)})
            self.assertIsNone(state()["phone_place"])

            self.assertEqual(self.call("save_weather", {"mode": "off"})[1]["weather"], "off")
            self.assertEqual(self.settings.all()["QR_PHONE_PLACE"], "")
        finally:
            phone.shutdown()
            phone.server_close()

    def test_weather_for_a_town(self):
        self.sign_in()
        day = datetime.now(ZoneInfo("Europe/London")).date().isoformat()
        def fetched(url):
            if "geocoding" in url:
                return json.dumps({"results": [{"name": "Melbourne", "admin1": "Victoria", "country": "Australia",
                                                "latitude": -37.814, "longitude": 144.96332}]} if "Melb" in url else {}).encode()
            self.assertIn("latitude=-37.8&longitude=145.0&", url)
            return json.dumps({"daily": {"time": [day], "weather_code": [0], "temperature_2m_min": [14],
                                         "temperature_2m_max": [26], "precipitation_probability_max": [5]}}).encode()
        with mock.patch("quickreply.context.fetch", fetched):
            status, body = self.call("save_weather", {"mode": "manual", "place": "Melbourne"})
            self.assertEqual((status, body["weather"], body["place"]), (200, "manual", "Melbourne, Victoria, Australia"))
            self.assertEqual(self.call("save_weather", {"mode": "manual", "place": "Nowhere"})[0], 400)
            self.assertEqual(self.call("save_weather", {"mode": "manual", "place": ""})[0], 400)
            self.assertEqual(self.call("save_weather", {"mode": "sideways"})[0], 400)
        self.assertEqual(self.call("state")[1]["place"], "Melbourne, Victoria, Australia")

    def test_connecting_a_chat_service(self):
        self.sign_in()
        self.assertIn("quick-reply chats", self.call("chat_start", {"name": "whatsapp", "way": "qr"})[1]["error"])
        self.settings.save({"QR_MATRIX_URL": "http://127.0.0.1:9", "QR_MATRIX_TOKEN": "t", "QR_BRIDGE_SECRET": "s"})
        self.assertIn("isn't running", self.call("chat_start", {"name": "whatsapp", "way": "qr"})[1]["error"])
        step = lambda **more: dict({"login_id": "L", "step_id": "S", "txn_id": "T", "instructions": "Scan it"}, **more)
        with mock.patch.multiple("quickreply.admin.Bridge", start=lambda b, way: step(type="display_and_wait", display_and_wait={"type": "qr", "data": "2@abc"}),
                                 step=lambda b, *a: step(type="complete", complete={}), sign_out=lambda b: None, settle=lambda b: None):
            shown = self.call("chat_start", {"name": "whatsapp", "way": "qr"})[1]
            self.assertEqual((shown["kind"], len(shown["qr"]), len(shown["qr"][0])), ("display_and_wait", 21, 21))
            self.assertNotIn("2@abc", json.dumps(shown))
            done = self.call("chat_next", dict(shown, name="whatsapp", fields={}))[1]
            self.assertTrue(done["done"] and done["state"]["accounts"]["whatsapp"]["on"])
            self.assertFalse(done["state"]["demo"])
            self.assertFalse(self.call("chat_remove", {"name": "whatsapp"})[1]["accounts"]["whatsapp"]["on"])
        self.assertEqual(self.call("chat_start", {"name": "../x", "way": "qr"})[0], 400)

    def test_telegram_waits_for_an_id_of_its_own(self):
        self.sign_in()
        self.assertIn("quick-reply chats telegram", self.call("telegram_app", {"app": "1234567", "secret": "a" * 32})[1]["error"])
        folder = os.path.join(self.settings.folder, "chats")
        chats.set_up(folder, self.settings, ["telegram"])
        accounts = self.call("state")[1]["accounts"]
        self.assertEqual((accounts["telegram"]["ready"], accounts["telegram"]["waits"], accounts["whatsapp"]["ready"]), (True, True, False))
        for app, secret in (("", "a" * 32), ("12x", "a" * 32), ("1234567", "a" * 31), ("1234567", "a" * 31 + '"')):
            self.assertEqual(self.call("telegram_app", {"app": app, "secret": secret})[0], 400)
        with mock.patch("quickreply.admin.Bridge.problem", lambda b: "it isn't signed in"):
            status, body = self.call("telegram_app", {"app": " 1234567 ", "secret": "A" * 32})
            self.assertEqual((status, body["accounts"]["telegram"]["waits"], body["message"]), (200, False, "Saved. Now sign in."))
            self.assertNotIn("a" * 32, json.dumps(body))
            self.assertIn("restart", self.call("telegram_app", {"app": "7654321", "secret": "b" * 32})[1]["message"])
        self.assertNotIn("a" * 32, Path(self.path).read_text())
        self.assertFalse(body["accounts"]["telegram"]["suggest"])
        self.assertTrue(self.call("chat_suggestions", {"name": "telegram", "on": True})[1]["accounts"]["telegram"]["suggest"])
        self.assertEqual(self.call("chat_suggestions", {"name": "whatsapp", "on": True})[0], 400)
        self.assertFalse(self.call("state")[1]["accounts"]["slack"]["suggest"])  # One says nothing about the other.
        with mock.patch("quickreply.admin.Bridge.sign_out"):  # The next one may be another account.
            self.assertFalse(self.call("chat_remove", {"name": "telegram"})[1]["accounts"]["telegram"]["suggest"])

    def test_connecting_slack(self):
        self.sign_in()
        fake, both = FakeSlack(self), {"app": "xapp-1-A", "user": "xoxp-1-B"}
        ask = lambda name, **fields: self.call(name, fields)[1]
        self.assertIn("starts with xoxp-", ask("save_slack", app="xapp-1-A", user="xoxb-1")["error"])
        self.assertIn("starts with xapp-", ask("save_slack", user="xoxp-1-B")["error"])
        self.assertIn("wrong way round", ask("save_slack", app=both["user"], user=both["app"])["error"])
        fake.answers["apps.connections.open"] = {"ok": False, "error": "invalid_auth"}
        self.assertIn("App-Level Token", ask("save_slack", **both)["error"])
        del fake.answers["apps.connections.open"]
        scopes, fake.scopes = fake.scopes, "chat:write"
        self.assertIn("channels:history", ask("save_slack", **both)["error"])
        fake.scopes = scopes
        self.assertEqual((fake.opened, self.settings.all().get("SLACK_USER_TOKEN")), (0, None))  # Trying them out listens to nothing.
        state = ask("save_slack", **both)
        self.assertEqual((state["accounts"]["slack"]["ok"], state["accounts"]["slack"]["suggest"], state["demo"]), (True, False, False))
        fake.say("D1", "Lunch at the secret place?")
        kept = os.path.join(self.folder.name, "slack.json")
        until(lambda: os.path.exists(kept))
        self.assertTrue(self.call("chat_suggestions", {"name": "slack", "on": True})[1]["accounts"]["slack"]["suggest"])
        self.assertTrue(self.host.service._connectors["slack"].suggest)
        self.assertEqual(self.call("save_model", {"servers": "http://127.0.0.1:9", "model": "big:cloud"})[0], 400)
        state = ask("save_slack")  # Both stay as they were.
        self.assertEqual((state["conversations"], fake.opened, len(fake.links)), (1, 1, 1))
        for private_thing in (*both.values(), "secret place", "Sam Lee"):
            self.assertNotIn(private_thing, json.dumps(state))
        self.assertEqual(self.host.service._connectors["slack"]._space._users, 1)
        ask("save_slack", app="xapp-2-A")
        until(lambda: fake.opened == 2 and len(fake.links) == 1)
        state = ask("remove_slack")
        self.assertEqual({k: state["accounts"]["slack"][k] for k in ("saved", "on", "suggest")}, {"saved": False, "on": False, "suggest": False})
        until(lambda: not fake.links)
        self.assertFalse(os.path.exists(kept))

    def test_every_kind_of_question_when_signing_in(self):
        self.sign_in()
        self.settings.save({"QR_MATRIX_URL": "http://127.0.0.1:9", "QR_MATRIX_TOKEN": "t", "QR_BRIDGE_SECRET": "s"})
        picture = lambda kind, content: {"content": content, "info": {"mimetype": kind}}
        asked = {"login_id": "L", "step_id": "S", "txn_id": "T", "type": "user_input", "user_input": {
            "fields": [{"id": "mfatype", "type": "select", "name": "How", "default_value": "B", "options": [{"value": "A", "label": "App"}, {"value": "B", "label": "Text"}]}],
            "attachments": [picture("image/png", "iVBORw0="), picture("audio/ogg", "T2dn"), picture("image/svg+xml", "PHN2Zz4="), picture("image/png", '"><script>')]}}
        with mock.patch("quickreply.admin.Bridge.start", lambda b, way: asked):
            shown = self.call("chat_start", {"name": "messenger", "way": "messenger-lite-android"})[1]
        self.assertEqual(shown["pictures"], ["data:image/png;base64,iVBORw0="])
        self.assertEqual((shown["fields"][0]["default_value"], shown["fields"][0]["options"][0]["label"]), ("B", "App"))

        # Instagram can do without some cookies, and the page has to know which.
        asked = {"login_id": "L", "step_id": "S", "txn_id": "T", "type": "cookies", "cookies": {
            "url": "https://www.instagram.com/accounts/login/", "fields": [{"id": "sessionid", "required": True}, {"id": "rur", "required": False}]}}
        self.settings.save({"QR_CHATS": "whatsapp,instagram"})
        with mock.patch("quickreply.admin.Bridge.start", lambda b, way: asked):
            shown = self.call("chat_start", {"name": "instagram", "way": "instagram"})[1]
        self.assertEqual([(f["id"], f["required"]) for f in shown["fields"]], [("sessionid", True), ("rur", False)])


if __name__ == "__main__":
    unittest.main()
