import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
DATA = Path(os.getenv("SHORTS_DATA") or Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local/share") / "ShortsStudio")
PROJECTS = DATA / "projects"
MODELS = DATA / "models"
OUTPUT = Path(os.getenv("SHORTS_OUTPUT") or Path.home() / "Documents" / "Shorts")


def documents_output():
    if os.getenv("SHORTS_OUTPUT") or os.name != "nt":
        return OUTPUT
    import ctypes
    buffer = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer)
    return Path(buffer.value) / "Shorts" if buffer.value else OUTPUT
