import subprocess
from array import array

from . import store

RATE = 4000
BARS = 480
_cache = {}


def peaks(project_id, start, end):
    key = (project_id, round(start, 1), round(end, 1))
    if key in _cache:
        return _cache[key]
    source = store.project_dir(project_id) / "source.mp4"
    if not source.is_file():
        raise ValueError("The downloaded video was deleted")
    result = subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(source),
         "-map", "0:a:0", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
        capture_output=True)
    samples = array("h")
    samples.frombytes(result.stdout[:len(result.stdout) // 2 * 2])
    step = max(1, len(samples) // BARS)
    values = [max((abs(v) for v in samples[i:i + step]), default=0) / 32768 for i in range(0, len(samples), step)][:BARS]
    top = max(values, default=0) or 1
    data = [round((v / top) ** 0.6, 3) for v in values]
    if len(_cache) > 200:
        _cache.clear()
    _cache[key] = data
    return data
