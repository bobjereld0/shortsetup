"""Events for the browser (tab light, notifications) and for desktop toasts on the host computer."""
import itertools
import os
import shutil
import subprocess
import threading
import time
from collections import defaultdict, deque

from . import paths

_lock = threading.Lock()
_counter = itertools.count(1)
_events = defaultdict(lambda: deque(maxlen=60))
_visible = {}
_recent = {}

TOAST = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$text = $xml.GetElementsByTagName('text')
$text.Item(0).AppendChild($xml.CreateTextNode($env:SHORTS_TITLE)) | Out-Null
$text.Item(1).AppendChild($xml.CreateTextNode($env:SHORTS_MESSAGE)) | Out-Null
$id = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show([Windows.UI.Notifications.ToastNotification]::new($xml))
"""


def seen(user_id, visible):
    """Called on every poll. A visible page shows its own notice, so the desktop toast is skipped."""
    if visible:
        _visible[user_id] = time.time()


def _desktop(title, message):
    try:
        if os.name == "nt":
            environment = {**os.environ, "SHORTS_TITLE": title, "SHORTS_MESSAGE": message}
            subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", TOAST],
                             env=environment, creationflags=0x08000000,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif shutil.which("notify-send"):
            subprocess.Popen(["notify-send", "--", title, message], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as error:
        print(f"Could not show a desktop notice: {error}")


def push(kind, title, message="", project=None, dedupe=None, user_id=None):
    """kind is "done" for finished work, "input" when the person has to do something, "error" for failures."""
    user_id = user_id or paths.user()
    now = time.time()
    with _lock:
        if dedupe and now - _recent.get((user_id, dedupe), 0) < 600:
            return
        if dedupe:
            _recent[(user_id, dedupe)] = now
        event = {"id": next(_counter), "kind": kind, "title": title, "message": message,
                 "project": project, "time": now}
        _events[user_id].append(event)
        hidden = now - _visible.get(user_id, 0) > 6
    if user_id == paths.OWNER and hidden:
        _desktop(title, message)


def since(user_id, after):
    with _lock:
        return [e for e in _events[user_id] if e["id"] > after]


def latest(user_id):
    with _lock:
        return _events[user_id][-1]["id"] if _events[user_id] else 0
