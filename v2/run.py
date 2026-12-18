import os
import shutil
import json
import subprocess
import sys
import urllib.request
import webbrowser

PORT = int(os.getenv("SHORTS_PORT", "8756"))
RESTART = 42


def show_existing(address):
    request = urllib.request.Request(
        f"{address}/api/reopen", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            if not json.load(response)["open"]:
                webbrowser.open(address)
    except (OSError, ValueError, KeyError):
        webbrowser.open(address)


def serve():
    from app import logs

    logs.start()
    from app import resources, store, updater
    from app.server import serve as create, start_lan

    address = f"http://127.0.0.1:{PORT}"
    store.seal_all()
    resources.apply(store.settings()["cpu_percent"])
    try:
        server = create(PORT)
    except OSError:
        show_existing(address)
        return 0
    updater.server = server
    try:
        start_lan()
    except ValueError as error:
        print(error)
    print(f"Shorts Studio is running at {address}")
    if not os.getenv("SHORTS_NO_BROWSER"):
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()
    if updater.restart_requested and os.getenv("SHORTS_CHILD") != "1":
        subprocess.Popen([sys.executable, os.path.abspath(__file__)], env={**os.environ, "SHORTS_NO_BROWSER": "1"})
        return 0
    return RESTART if updater.restart_requested else 0


def hide_console():
    """On Windows, starts the app again with no console window and tells the caller to close this one.

    Set SHORTS_VISIBLE=1 to keep the console, for example when something needs debugging.
    The output is still available in the app, behind the Terminal button.
    """
    if os.name != "nt" or os.getenv("SHORTS_VISIBLE") or os.getenv("SHORTS_HIDDEN"):
        return False
    folder, name = os.path.split(sys.executable)
    executable = os.path.join(folder, "python.exe") if name.lower() == "pythonw.exe" else sys.executable
    no_window, new_group = 0x08000000, 0x00000200
    try:
        subprocess.Popen(
            [executable, os.path.abspath(__file__)], env={**os.environ, "SHORTS_HIDDEN": "1"},
            creationflags=no_window | new_group, close_fds=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    return True


def main():
    if os.getenv("SHORTS_CHILD") == "1":
        sys.exit(serve())
    missing = [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]
    if missing:
        sys.exit(f"Missing {', '.join(missing)}. Run the installer again.")
    if hide_console():
        sys.exit(0)
    environment = {**os.environ, "SHORTS_CHILD": "1"}
    try:
        while (code := subprocess.call([sys.executable, os.path.abspath(__file__)], env=environment)) == RESTART:
            environment["SHORTS_NO_BROWSER"] = "1"
    except KeyboardInterrupt:
        code = 0
    sys.exit(code)


if __name__ == "__main__":
    main()
