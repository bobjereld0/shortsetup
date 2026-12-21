import os
import shutil
import socket
import json
import subprocess
import sys
import time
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
    from app.server import serve as create, start_lan, start_queue

    address = f"http://127.0.0.1:{PORT}"
    store.seal_all()
    resources.apply(store.settings()["cpu_percent"])
    # A copy started by an update or restart may reach the port a moment before the old one lets go of it.
    attempts = 60 if os.getenv("SHORTS_WAIT") else 1
    for attempt in range(attempts):
        try:
            server = create(PORT)
            break
        except OSError:
            if attempt + 1 == attempts:
                show_existing(address)
                return 0
            time.sleep(0.5)
    updater.server = server
    try:
        start_lan()
    except ValueError as error:
        print(error)
    start_queue()
    print(f"Shorts Studio is running at {address}")
    if not os.getenv("SHORTS_NO_BROWSER"):
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        updater.restart_requested = False
    server.server_close()
    finish(updater.restart_requested)


def relaunch():
    """Starts the next copy by itself, so a restart never depends on whatever started this one."""
    environment = {key: value for key, value in os.environ.items() if key != "SHORTS_CHILD"}
    environment.update(SHORTS_WAIT="1", SHORTS_NO_BROWSER="1")
    options = {"start_new_session": True}
    executable = sys.executable
    if os.name == "nt":
        folder, name = os.path.split(sys.executable)
        if name.lower() == "pythonw.exe":
            executable = os.path.join(folder, "python.exe")
        new_group, no_window = 0x00000200, 0x08000000
        options = {"creationflags": new_group | (0 if os.getenv("SHORTS_VISIBLE") else no_window)}
        environment["SHORTS_HIDDEN"] = "1"
    subprocess.Popen([executable, os.path.abspath(__file__)], env=environment, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)


def finish(restart):
    """Ends the app for real. Leftover connections and background threads must not keep an old copy answering."""
    if restart:
        try:
            relaunch()
        except OSError as error:
            print(f"Could not start the new copy: {error}")
    print("Shorts Studio is closing." if not restart else "Shorts Studio is restarting.")
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (OSError, ValueError, AttributeError):
            pass
    os._exit(0)


def auto_update():
    """Before the app starts, looks for a newer version and installs it, so the .vbs always opens the latest."""
    if os.getenv("SHORTS_NO_UPDATE") or os.getenv("SHORTS_CHILD") == "1":
        return
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=1):
            return  # The app is already open. Replacing its files now would only confuse it.
    except OSError:
        pass
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from app import store, updater

        if not store.settings().get("auto_update", True) or not updater.managed():
            return
        if updater.check(timeout=15)["available"]:
            print("A new version is available. Installing it before starting.")
            updater.install()
            print("Updated.")
    except Exception as error:
        # No internet, or git is missing. The app that is here still starts.
        print(f"Skipped the update check: {error}")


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
    auto_update()
    environment = {**os.environ, "SHORTS_CHILD": "1"}
    try:
        while (code := subprocess.call([sys.executable, os.path.abspath(__file__)], env=environment)) == RESTART:
            environment["SHORTS_NO_BROWSER"] = "1"
    except KeyboardInterrupt:
        code = 0
    sys.exit(code)


if __name__ == "__main__":
    main()
