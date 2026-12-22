import email.policy
import hashlib
import json
import os
import tempfile
from pathlib import Path
import threading
import time
import unittest
from collections import OrderedDict
from unittest import mock
from zoneinfo import ZoneInfo
from datetime import datetime, timedelta, timezone
import urllib.error
import urllib.request
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from nacl.bindings import crypto_secretbox, crypto_secretbox_open

from quickreply.__main__ import handler, run, begin
from quickreply.demo import Demo
from quickreply import admin, chats
from quickreply.matrix import Bridge, Chats, Matrix
from quickreply.gmail import Gmail, body_text
from quickreply.host import Host
from quickreply.settings import Settings
from quickreply.imessage import IMessage
from quickreply.model import Message, Offline, Thread, Uncertain
from quickreply.secure import Channel, _derive
from quickreply.service import Service
from quickreply.context import Context, Event, Forecast, ICalendars, Known
from quickreply.suggest import Ollama, Waiting, clean, kind_of

KEY = "a1" * 32


def serve(handler_class):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_class)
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


class ChatRooms(unittest.TestCase):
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

    def test_messages_from_before_linking_are_not_unread(self):
        made = lambda ts: dict(self.state("m.room.create", "", {}), origin_server_ts=1000 * ts)
        self.take(made(1700000100), self.said("$1", "Old news"))
        self.matrix._rooms[self.ROOM].unread = 1
        self.assertFalse(self.chats.threads()[0].unread)
        self.take(dict(self.said("$2", "New"), origin_server_ts=1000 * 1700000200))
        self.matrix._rooms[self.ROOM].unread = 2
        self.assertTrue(self.chats.threads()[0].unread)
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
            self.assertEqual({p.stat().st_mode & 0o777 for p in files}, {0o600})
            before = {p: p.read_bytes() for p in files}
            self.assertFalse(chats.set_up(os.path.join(folder, "chats"), settings))
            self.assertEqual(before, {p: p.read_bytes() for p in files})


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
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)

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
                            "QR_CALENDARS": "https://cal.example/private-abc/basic.ics"})
        shown = json.dumps(self.call("state")[1])
        for secret in ("app-secret", "bb-secret", "private-abc", KEY, "ramen", "Sam Lee"):
            self.assertNotIn(secret, shown)
        self.assertIn("cal.example", shown)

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
        picture = (here / "quickreply/static/shortcut.svg").read_text().strip()
        with urllib.request.urlopen(self.url + "/shortcut.svg", timeout=5) as r:
            self.assertEqual((r.headers["Content-Type"], r.read().decode().strip()), ("image/svg+xml", picture))
        if (here / "../config.html").exists():
            self.assertIn(picture, (here / "../config.html").read_text())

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


if __name__ == "__main__":
    unittest.main()
