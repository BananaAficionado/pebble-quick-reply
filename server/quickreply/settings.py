"""The server's settings: a file of NAME=value lines that the management page can change."""

import os
import threading


class Settings:
    """What the file says, over what the environment says. The file may hold passwords: keep it private."""

    def __init__(self, path=None, env=None):
        self._path, self._env = path, dict(env or {})
        self._lock = threading.Lock()
        self._memory = {}  # Stands in for the file when there isn't one.

    @property
    def folder(self):
        """Where anything else worth keeping goes. None if nothing is kept."""
        return os.path.dirname(os.path.abspath(self._path)) if self._path else None

    def _file(self):
        if not self._path:
            return dict(self._memory)
        try:
            with open(self._path, encoding="utf-8") as f:
                rows = [line.rstrip("\r\n").partition("=") for line in f if not line.lstrip().startswith("#")]
        except FileNotFoundError:
            return {}
        return {name.strip(): value for name, equals, value in rows if equals}

    def all(self):
        return {**self._env, **self._file()}

    def save(self, changes):
        """Sets each name to its value. An empty value is kept, so it still overrides the environment."""
        if any("\n" in str(v) or "\r" in str(v) for v in changes.values()):
            raise ValueError("A setting can't span lines")
        with self._lock:
            values = {**self._file(), **{k: str(v) for k, v in changes.items()}}
            if not self._path:
                self._memory = values
                return
            new = self._path + ".new"
            with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                f.write("# Changed by the management page. Anyone who can read this can read the messages.\n")
                f.writelines("%s=%s\n" % row for row in sorted(values.items()))
            os.replace(new, self._path)  # Whole or not at all, even if the power goes.
