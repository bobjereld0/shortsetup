"""The app's own log. It is what the in-app Terminal shows, so no console window is needed."""
import datetime
import sys

from . import paths, store

FILE = paths.DATA / "logs" / "app.log"
KEEP = 400_000
LIMIT = 2_000_000
CHUNK = 60_000


class Tee:
    """Sends everything the program prints to the log file as well as to the console, if there is one."""

    def __init__(self, stream, log):
        self.stream, self.log = stream, log
        self.encoding = "utf-8"

    def write(self, text):
        if self.stream:
            try:
                self.stream.write(text)
            except (OSError, ValueError, UnicodeError):
                pass
        try:
            self.log.write(text)
            self.log.flush()
        except (OSError, ValueError):
            pass
        return len(text)

    def flush(self):
        if self.stream:
            try:
                self.stream.flush()
            except (OSError, ValueError):
                pass

    def isatty(self):
        return False


def start():
    """Starts the log file and mirrors the program's output into it. Safe to call when no console exists."""
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        if FILE.exists() and FILE.stat().st_size > LIMIT:
            tail = FILE.read_bytes()[-KEEP:]
            FILE.write_bytes(tail[tail.find(b"\n") + 1:])
        log = open(FILE, "a", encoding="utf-8", errors="replace", buffering=1)
    except OSError:
        return
    sys.stdout, sys.stderr = Tee(sys.stdout, log), Tee(sys.stderr, log)
    print(f"--- Shorts Studio started {datetime.datetime.now():%Y-%m-%d %H:%M:%S} ---")


def _hidden():
    """Everything that must never be shown: keys, tokens and passwords of every person."""
    found = set()
    folders = [paths.DATA, *sorted((paths.DATA / "users").glob("*"))]
    for folder in folders:
        user = paths.OWNER if folder == paths.DATA else folder.name
        try:
            config = store.settings(user)
        except Exception:
            continue
        found.update(k.get("key", "") for k in config["keys"])
        found.update(a.get("token", "") for a in config["accounts"])
        found.add((config["youtube_client"] or {}).get("secret", ""))
    return sorted((s for s in found if len(s) >= 8), key=len, reverse=True)


def read(after):
    """Returns the log text after the given position, and the new position. A negative position means the latest part."""
    size = FILE.stat().st_size if FILE.exists() else 0
    start = after if 0 <= after <= size else max(0, size - CHUNK)
    if size - start > CHUNK * 4:
        start = size - CHUNK
    data = b""
    if size > start:
        with FILE.open("rb") as file:
            file.seek(start)
            data = file.read(size - start)
    text = data.decode("utf-8", errors="replace")
    if start and (after < 0 or after > size) and "\n" in text:
        text = text[text.index("\n") + 1:]
    for secret in _hidden():
        text = text.replace(secret, "••••")
    return {"text": text, "next": size, "reset": not 0 <= after <= size}
