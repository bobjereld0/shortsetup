import os
import shutil
import subprocess
import sys
import webbrowser

PORT = int(os.getenv("SHORTS_PORT", "8756"))
RESTART = 42


def serve():
    from app import updater
    from app.server import serve as create

    address = f"http://127.0.0.1:{PORT}"
    try:
        server = create(PORT)
    except OSError:
        webbrowser.open(address)
        return 0
    updater.server = server
    print(f"Shorts Studio is running at {address}\nClose this window to quit.")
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


def main():
    if os.getenv("SHORTS_CHILD") == "1":
        sys.exit(serve())
    missing = [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]
    if missing:
        sys.exit(f"Missing {', '.join(missing)}. Run the installer again.")
    environment = {**os.environ, "SHORTS_CHILD": "1"}
    try:
        while (code := subprocess.call([sys.executable, os.path.abspath(__file__)], env=environment)) == RESTART:
            environment["SHORTS_NO_BROWSER"] = "1"
    except KeyboardInterrupt:
        code = 0
    sys.exit(code)


if __name__ == "__main__":
    main()
