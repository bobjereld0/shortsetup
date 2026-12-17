import contextlib
import contextvars
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
DATA = Path(os.getenv("SHORTS_DATA") or Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local/share") / "ShortsStudio")
MODELS = DATA / "models"
OUTPUT = Path(os.getenv("SHORTS_OUTPUT") or Path.home() / "Documents" / "Shorts")

OWNER = "owner"
_user = contextvars.ContextVar("user", default=OWNER)


def user():
    return _user.get()


def use(user_id):
    return _user.set(user_id)


@contextlib.contextmanager
def as_user(user_id):
    token = _user.set(user_id)
    try:
        yield
    finally:
        _user.reset(token)


def data(user_id=None):
    user_id = user_id or _user.get()
    return DATA if user_id == OWNER else DATA / "users" / user_id


def projects(user_id=None):
    return data(user_id) / "projects"


def documents_output():
    if os.getenv("SHORTS_OUTPUT") or os.name != "nt":
        return OUTPUT
    import ctypes
    buffer = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer)
    return Path(buffer.value) / "Shorts" if buffer.value else OUTPUT
