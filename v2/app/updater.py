import os
import subprocess
import sys
import threading

from . import jobs
from .paths import DATA, ROOT

REPOSITORY = ROOT.parent
RESTART = 42
SCRIPTS = "https://raw.githubusercontent.com/bobjereld0/shortsetup/v2/v2"
INSTALL = f'irm "{SCRIPTS}/install.ps1" | iex' if os.name == "nt" else f"curl -fsSL {SCRIPTS}/install.sh | bash"
server = None
restart_requested = False


def managed():
    return REPOSITORY.resolve() == (DATA.parent / "source").resolve() and (REPOSITORY / ".git").is_dir()


def _git(*arguments):
    result = subprocess.run(["git", "-C", str(REPOSITORY), *arguments], capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise RuntimeError(f"Update check failed: {result.stderr.strip()[-200:]}")
    return result.stdout.strip()


def check():
    if not managed():
        return {"available": False, "managed": False, "install": INSTALL}
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    _git("fetch", "--depth", "1", "origin", branch)
    return {
        "available": _git("rev-parse", "HEAD") != _git("rev-parse", "FETCH_HEAD"),
        "managed": True,
        "install": INSTALL,
        "version": _git("log", "-1", "--format=%h, %cd", "--date=short"),
    }


def apply():
    global restart_requested
    if jobs.any_busy():
        raise ValueError("Wait for the current task to finish, then update")
    if os.environ.get("SHORTS_CHILD") != "1":
        raise ValueError("Start the app with its launcher to update it")
    if not check()["available"]:
        return {"restarting": False}
    _git("reset", "--hard", "FETCH_HEAD")
    subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", "-r", str(ROOT / "requirements.txt")], check=True)
    restart_requested = True
    threading.Timer(0.5, server.shutdown).start()
    return {"restarting": True}


def quit():
    """Stops the app. There is no console window to close any more."""
    global restart_requested
    restart_requested = False
    print("Quit requested from the app.")
    threading.Timer(0.5, server.shutdown).start()
    return {"quitting": True}
