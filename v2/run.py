import os
import shutil
import sys
import webbrowser

from app.server import serve

PORT = int(os.getenv("SHORTS_PORT", "8756"))


def main():
    missing = [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]
    if missing:
        sys.exit(f"Missing {', '.join(missing)}. Run the installer again.")
    address = f"http://127.0.0.1:{PORT}"
    try:
        server = serve(PORT)
    except OSError:
        webbrowser.open(address)
        return
    print(f"Shorts Studio is running at {address}\nClose this window to quit.")
    if not os.getenv("SHORTS_NO_BROWSER"):
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
