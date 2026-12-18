import subprocess
import threading

from . import store

_locks = {}
_guard = threading.Lock()


def clip_file(project_id, start, end):
    folder = store.project_dir(project_id)
    source = folder / "source.mp4"
    if not source.is_file():
        raise ValueError("The downloaded video was deleted")
    start, end = max(0.0, start), max(start + 0.5, end)
    target = folder / "previews" / f"{round(start * 1000)}-{round(end * 1000)}.mp4"
    with _guard:
        lock = _locks.setdefault(target, threading.Lock())
    with lock:
        if not target.is_file():
            target.parent.mkdir(exist_ok=True)
            partial = target.with_suffix(".part.mp4")
            result = subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-i", str(source), "-t", f"{end - start:.3f}",
                 "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", "-avoid_negative_ts", "make_zero",
                 "-movflags", "+faststart", str(partial)],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            if result.returncode:
                partial.unlink(missing_ok=True)
                raise RuntimeError(f"Could not prepare the preview: {result.stderr.strip()[-200:]}")
            partial.replace(target)
    return target, _lead(target, end - start)


def _lead(path, length):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration", "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True)
    try:
        return round(max(0.0, float(result.stdout) - length), 3)
    except ValueError:
        return 0.0
