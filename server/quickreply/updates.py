"""Finding newer versions, and installing them if that's wanted.

Once a day this asks GitHub which version is the latest, unless that's turned off. Nothing about you is sent.

The desktop app replaces itself. A server, in Docker, TrueNAS or on its own, instead keeps the new version as
one file in its data folder, and runs that in place of what it came with. So it needs no hold over Docker, and
a version that doesn't start is left again for the one before. Only files signed by this project are ever run.
"""

import base64
import hashlib
import importlib
import io
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.request
import zipfile

import certifi
from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey

from . import __version__

REPO = "https://github.com/BananaAficionado/pebble-quick-reply"
LATEST = REPO + "/releases/latest/download/"
PACKAGE = "Quick-Reply-Server-Update.zip"
# The other half signs each release and is only in the repository's secrets. The desktop app has the same one.
PUBLIC_KEY = "dW50cnVzdGVkIGNvbW1lbnQ6IG1pbmlzaWduIHB1YmxpYyBrZXk6IDE1N0FEMzg2RDMwOTI4MwpSV1NEa2pCdE9LMVhBZXAyR0ZYcFVYVEVtS21UZmlTWFZrZm83R2RmT2xMOFd6Q2xEcnlvK1lWdQo="
MODES = ("auto", "notify", "off")
SILENT = ("app", "nsis", "appimage", "self")  # Kinds of install that can be replaced without a password.
DAY, HOUR, QUIET = 86400, 3600, 600
MOST = 20_000_000
TRIES = 2  # Starts a new version gets to show that it works.
SETTLE = 30  # Seconds it has to run for that.


def parts(version):
    found = re.fullmatch(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})", str(version))
    return tuple(map(int, found.groups())) if found else ()


def newer(a, b):
    return parts(a) > parts(b)


def verify(data, signature, key=None):
    """Raises ValueError unless this project signed the data. The format is minisign's, wrapped in base64."""
    try:
        public = base64.b64decode(base64.b64decode(key or PUBLIC_KEY).decode().splitlines()[1])
        signed = base64.b64decode(base64.b64decode(signature).decode().splitlines()[1])
        if len(public) != 42 or len(signed) != 74 or signed[:2] != b"ED" or signed[2:10] != public[2:10]:
            raise ValueError
        VerifyKey(public[10:]).verify(hashlib.blake2b(data).digest(), signed[10:])
    except (ValueError, IndexError, BadSignatureError):
        raise ValueError("The download isn't signed by this project, so it wasn't used") from None


def _get(url, most=MOST):
    # Reads the address here, not in the settings, so that nothing saved on the page can change it.
    trust = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "quick-reply"}), timeout=30, context=trust) as r:
        data = r.read(most + 1)
    if len(data) > most:
        raise ValueError("The download is too big")
    return data


def _source():
    return os.environ.get("QR_UPDATE_SOURCE") or LATEST


def _needs(text):
    return sorted(line.strip() for line in text.splitlines() if line.strip())


def _ours():
    """What this version needs installed beside it."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "requirements.txt")
    try:
        return _needs(__spec__.loader.get_data(path).decode())  # Also reads from inside a package.
    except OSError:
        return None


def look_inside(data):
    """A package's version, and what it needs installed."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            version = re.search(r'__version__ = "([\d.]+)"', z.read("quickreply/__init__.py").decode())[1]
            return version, _needs(z.read("requirements.txt").decode())
    except (KeyError, TypeError, zipfile.BadZipFile, UnicodeDecodeError):
        raise ValueError("The download is damaged") from None


class Kept:
    """The versions in the data folder: which to run, and whether it has been seen to work."""

    def __init__(self, folder):
        self.folder = os.path.join(folder, "update")
        self._about = os.path.join(self.folder, "installed.json")

    def read(self):
        try:
            with open(self._about, encoding="utf-8") as f:
                found = json.load(f)
            return found if isinstance(found, dict) else {}
        except (OSError, ValueError):
            return {}

    def write(self, about):
        os.makedirs(self.folder, mode=0o700, exist_ok=True)
        with open(self._about + ".new", "w", encoding="utf-8") as f:
            json.dump(about, f)
        os.replace(self._about + ".new", self._about)
        wanted = {about.get("version"), (about.get("before") or {}).get("version")}
        for name in os.listdir(self.folder):
            found = re.fullmatch(r"([\d.]+)\.zip(\.sig)?", name)
            if found and found[1] not in wanted:
                os.remove(os.path.join(self.folder, name))

    def path(self, version):
        return os.path.join(self.folder, "%s.zip" % version)

    def add(self, version, data, signature):
        os.makedirs(self.folder, mode=0o700, exist_ok=True)
        for path, what in ((self.path(version), data), (self.path(version) + ".sig", signature)):
            with open(path + ".new", "wb") as f:
                f.write(what)
                f.flush()
                os.fsync(f.fileno())
            os.replace(path + ".new", path)
        now = self.read()
        before = {"version": now["version"]} if now.get("good") and now.get("version") else None
        self.write({"version": version, "tries": 0, "good": False, "before": before, "bad": now.get("bad", "")})

    def good(self):
        self.write(dict(self.read(), good=True))

    def drop(self):
        """Goes back to the version before, which is the one this came with if there's no other."""
        now = self.read()
        before = now.get("before") or {}
        self.write({"version": before.get("version"), "good": bool(before), "tries": 0, "bad": now.get("version", "")})


def restart():
    os.environ.pop("QR_RUNNING", None)
    sys.stdout.flush()
    os.execv(sys.executable, [sys.executable, "-m", "quickreply", *sys.argv[1:]])


def boot(folder):
    """Runs the version in the data folder, if it's newer than this one. Only returns if there's none to run."""
    if os.environ.get("QR_RUNNING") or not folder:
        return
    kept = Kept(folder)
    while True:
        now = kept.read()
        version = now.get("version")
        if not version:
            return
        try:
            if not newer(version, __version__):  # The program itself was updated since.
                kept.write({"bad": now.get("bad", "")})
                return
            if not now.get("good"):
                if now.get("tries", 0) >= TRIES:
                    raise ValueError("it didn't start")
                kept.write(dict(now, tries=now.get("tries", 0) + 1))
            with open(kept.path(version), "rb") as f, open(kept.path(version) + ".sig", "rb") as s:
                data = f.read()
                verify(data, s.read())
            inside, needs = look_inside(data)
            if inside != version or needs != _ours():
                raise ValueError("it doesn't fit this installation")
            break
        except (OSError, ValueError) as e:
            print("Not using version %s: %s" % (version, e), flush=True)
            try:
                kept.drop()
            except OSError:
                return
    print("Running version %s from the data folder" % version, flush=True)
    os.environ["QR_RUNNING"] = version
    for name in [n for n in sys.modules if n.partition(".")[0] == "quickreply"]:
        del sys.modules[name]
    sys.path.insert(0, kept.path(version))
    importlib.invalidate_caches()
    try:
        importlib.import_module("quickreply.__main__").main()
    except (Exception, SystemExit) as e:
        if kept.read().get("good"):
            raise
        print("Version %s stopped: %s" % (version, e), flush=True)
    restart()


def settle(folder, host, port):
    """After an update, checks that this version answers, and goes back if it doesn't."""
    kept = Kept(folder) if folder else None
    if not kept or os.environ.get("QR_RUNNING") != kept.read().get("version") or kept.read().get("good"):
        return

    def look():
        time.sleep(SETTLE)
        try:
            with urllib.request.urlopen("http://%s:%d/health" % ("127.0.0.1" if host == "0.0.0.0" else host, port), timeout=10) as r:
                r.read()
            kept.good()
        except OSError:
            restart()
    threading.Thread(target=look, daemon=True).start()


class Updates:
    def __init__(self, host, version=__version__, how="", tell=None):
        self._host, self.version, self._tell = host, version, tell
        self.how = how or ("self" if host.settings.folder and not host.desktop else "")
        self.latest, self.checked, self.problem = "", 0, ""
        self.installing = False
        self._told, self._next, self._wait = "", 0, 0
        self._lock = threading.Lock()

    @property
    def mode(self):
        mode = self._host.settings.all().get("QR_UPDATES")
        return mode if mode in MODES else "notify"

    @property
    def available(self):
        return newer(self.latest, self.version)

    @property
    def silent(self):
        return self.how in SILENT and not self._fresh()

    def _fresh(self):
        """Whether the latest version needs more than its own files, so the program or image itself must be replaced."""
        return self.how == "self" and bool(self.latest) and self._host.settings.all().get("QR_UPDATE_NEEDS") == self.latest

    def state(self):
        return {"mode": self.mode, "how": self.how, "latest": self.latest, "available": self.available, "checked": int(self.checked),
                "silent": self.how in SILENT, "by_hand": not self.how or self._fresh(), "installing": self.installing, "problem": self.problem}

    def choose(self, mode):
        if mode not in MODES:
            raise ValueError("Choose one of the three")
        self._host.settings.save({"QR_UPDATES": mode})
        self._next = self._wait = 0
        self._told = ""

    def check(self):
        """Asks which version is the latest. Raises ValueError with why it couldn't."""
        self._next = time.time() + HOUR
        try:
            found = json.loads(_get(_source() + "latest.json", 200_000))
            if not parts(found["version"]):
                raise KeyError
        except OSError:
            self.problem = "Couldn't reach GitHub to look for updates"
        except (ValueError, KeyError, TypeError):
            self.problem = "GitHub gave an answer this version doesn't understand"
        else:
            self.latest, self.checked, self.problem = found["version"].removeprefix("v"), time.time(), ""
            self._next = time.time() + DAY
            return
        raise ValueError(self.problem)

    def install(self, auto=False):
        """Starts installing the latest version. The program restarts when that's done."""
        with self._lock:
            if self.installing:
                return
            if not self.available:
                raise ValueError("This is already the latest version")
            if not self.how or self._fresh():
                raise ValueError("This version has to be installed by hand")
            self.installing, self.problem = True, ""
        if self.how == "self":
            threading.Thread(target=self._replace, daemon=True).start()
        else:
            self._tell(update="install", version=self.latest, auto=auto)

    def finished(self, problem="", later=False):
        """The desktop app says that it couldn't, or that now isn't a good time."""
        self.installing = False
        self._wait = time.time() + (QUIET if later else DAY)
        if not later:
            self.problem = problem[:200] or "The update didn't work"
            self._host.note("Couldn't install version %s" % self.latest, bad=True)

    def _replace(self):
        try:
            data = _get(_source() + PACKAGE)
            signature = _get(_source() + PACKAGE + ".sig", 5000)
            verify(data, signature)
            version, needs = look_inside(data)
            if not newer(version, self.version):
                raise ValueError("The download isn't a newer version")
            if needs != _ours():
                self._host.settings.save({"QR_UPDATE_NEEDS": version})
                self.latest = version
                raise ValueError("This version has to be installed by hand")
            Kept(self._host.settings.folder).add(version, data, signature)
        except (OSError, ValueError) as e:
            return self.finished(str(e) if isinstance(e, ValueError) else "Couldn't download it (%s)" % (getattr(e, "strerror", None) or type(e).__name__))
        restart()

    def _bad(self):
        return Kept(self._host.settings.folder).read().get("bad") if self.how == "self" else ""

    def step(self):
        """What to do now, looked at each minute."""
        mode, now = self.mode, time.time()
        if mode == "off" or self.installing:
            return
        if now >= self._next:
            try:
                self.check()
            except ValueError:
                return
        if not self.available:
            return
        failed = self._bad() == self.latest
        if self._told != self.latest and (mode == "notify" or not self.silent or failed):
            self._told = self.latest
            self._host.note("Version %s is out" % self.latest)
            if self._tell:
                self._tell(update="found", version=self.latest)
            else:
                print("Version %s is out. This is %s. See Settings on the management page." % (self.latest, self.version), flush=True)
        if mode == "auto" and self.silent and not failed and now >= self._wait and now - (self._host.phone_seen or 0) > QUIET:
            self.install(auto=True)

    def start(self):
        env = self._host.settings.all()
        if env.get("QR_VERSION") != self.version:
            if env.get("QR_VERSION"):
                self._host.note("Updated from version %s to %s" % (env["QR_VERSION"], self.version) if newer(self.version, env["QR_VERSION"])
                                else "Went back to version %s" % self.version, bad=newer(env["QR_VERSION"], self.version))
            self._host.settings.save({"QR_VERSION": self.version})

        def run():
            while True:
                time.sleep(60)
                try:
                    self.step()
                except Exception as e:  # Whatever happens here, messages still have to get through.
                    self.problem = "Looking for updates failed (%s)" % type(e).__name__
        threading.Thread(target=run, daemon=True).start()
