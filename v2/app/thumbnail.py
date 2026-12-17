import subprocess
import tempfile
from pathlib import Path

from . import cuts
from .captions import title
from .render import filtergraph, run

SMALL_W, SMALL_H = 90, 160


def _score(pixels):
    if len(pixels) < SMALL_W * SMALL_H:
        return 0
    brightness = sum(pixels) / len(pixels)
    detail = sum(abs(pixels[i] - pixels[i - 1]) for i in range(1, len(pixels))) / len(pixels)
    return detail * (1 - abs(brightness - 120) / 160)


def candidates(source, clip, style, words, count=9):
    length = clip["end"] - clip["start"]
    segments = cuts.kept(cuts.removed(words, length, style["cuts"], clip.get("restored") or []), length)
    total = sum(end - start for start, end in segments)
    times = []
    for index in range(count):
        wanted = total * (index + 0.5) / count
        for start, end in segments:
            if wanted <= end - start:
                times.append(start + wanted)
                break
            wanted -= end - start
    scored = []
    for time in times:
        pixels = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", f"{clip['start'] + time:.3f}", "-i", str(source), "-filter_complex",
             f"{filtergraph(style)},scale={SMALL_W}:{SMALL_H},format=gray[out]", "-map", "[out]",
             "-frames:v", "1", "-f", "rawvideo", "-"],
            capture_output=True, check=True,
        ).stdout
        scored.append((_score(pixels), round(time, 2)))
    return [time for _, time in sorted(scored, reverse=True)]


def make(source, clip, style, time, text, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        graph = filtergraph(style)
        if text.strip():
            captions = style["captions"]
            Path(folder, "title.ass").write_text(title(text, captions["font"], captions["highlight"]), encoding="utf-8")
            graph += ",ass=title.ass"
        run(["-ss", f"{clip['start'] + time:.3f}", "-i", str(Path(source).resolve()), "-filter_complex",
             graph + "[out]", "-map", "[out]", "-frames:v", "1", "-q:v", "3", "-update", "1",
             str(Path(target).resolve())], folder)
