import os
import subprocess
import sys
import threading

from . import jobs
from .paths import ROOT

REPOSITORY = ROOT.parent
BRANCH = "v2"
RESTART = 42
SCRIPTS = "https://raw.githubusercontent.com/bobjereld0/shortsetup/v2/v2"
INSTALL = f'irm "{SCRIPTS}/install.ps1" | iex' if os.name == "nt" else f"curl -fsSL {SCRIPTS}/install.sh | bash"
server = None
restart_requested = False


def managed():
    return (REPOSITORY / ".git").exists()


def _git(*arguments, timeout=120):
    result = subprocess.run(["git", "-C", str(REPOSITORY), *arguments], capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"Update check failed: {result.stderr.strip()[-200:]}")
    return result.stdout.strip()


def _branch():
    name = _git("rev-parse", "--abbrev-ref", "HEAD")
    return BRANCH if name == "HEAD" else name


def check(timeout=120):
    if not managed():
        return {"available": False, "managed": False, "install": INSTALL}
    _git("fetch", "--depth", "1", "origin", _branch(), timeout=timeout)
    return {
        "available": _git("rev-parse", "HEAD") != _git("rev-parse", "FETCH_HEAD"),
        "managed": True,
        "install": INSTALL,
        "version": _git("log", "-1", "--format=%h, %cd", "--date=short"),
    }


def install():
    """Puts the newest files and libraries in place. The app must be restarted afterwards."""
    _git("reset", "--hard", "FETCH_HEAD")
    packages = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--upgrade", "-r", str(ROOT / "requirements.txt")],
        capture_output=True, text=True)
    if packages.returncode:
        raise RuntimeError(f"Updated the app but not its packages: {packages.stderr.strip()[-200:]}")


def apply():
    global restart_requested
    if jobs.any_busy():
        raise ValueError("Wait for the current task to finish, then update")
    if not check()["available"]:
        return {"restarting": False}
    install()
    restart_requested = True
    threading.Timer(0.5, server.shutdown).start()
    return {"restarting": True}


def _fingerprint():
    files = [*ROOT.glob("app/*.py"), ROOT / "run.py"]
    return max((f.stat().st_mtime for f in files if f.exists()), default=0)


STARTED = _fingerprint()


def stale():
    return _fingerprint() != STARTED


def restart():
    global restart_requested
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
