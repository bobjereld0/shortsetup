import re
import subprocess
import tempfile
from pathlib import Path

from .captions import ass

WIDTH, HEIGHT = 1080, 1920


def _crop(box):
    w = min(1, max(0.02, float(box["w"])))
    h = min(1, max(0.02, float(box["h"])))
    x = min(1 - w, max(0, float(box["x"])))
    y = min(1 - h, max(0, float(box["y"])))
    return f"crop=iw*{w:.5f}:ih*{h:.5f}:iw*{x:.5f}:ih*{y:.5f}"


def _cover(width, height):
    return f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1"


def filtergraph(style):
    boxes = style["boxes"]
    if style["layout"] == "split":
        top = round(HEIGHT * min(0.7, max(0.2, style["split"])) / 2) * 2
        return (
            f"[0:v]split=2[a][b];[a]{_crop(boxes['top'])},{_cover(WIDTH, top)}[t];"
            f"[b]{_crop(boxes['bottom'])},{_cover(WIDTH, HEIGHT - top)}[u];[t][u]vstack"
        )
    if style["layout"] == "full":
        return (
            f"[0:v]split=2[a][b];[a]{_cover(270, 480)},gblur=sigma=8,scale={WIDTH}:{HEIGHT},setsar=1[back];"
            f"[b]{_crop(boxes['full'])},scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease:"
            "force_divisible_by=2,setsar=1[front];[back][front]overlay=(W-w)/2:(H-h)/2"
        )
    return f"[0:v]{_crop(boxes['fill'])},{_cover(WIDTH, HEIGHT)}"


def render(source, clip, style, words, target, progress):
    duration = clip["end"] - clip["start"]
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        graph = filtergraph(style)
        if style["captions"]["enabled"] and words:
            Path(folder, "captions.ass").write_text(ass(words, style["captions"]), encoding="utf-8")
            graph += ",ass=captions.ass"
        process = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error", "-nostats", "-progress", "pipe:1",
             "-ss", f"{clip['start']:.3f}", "-t", f"{duration:.3f}", "-i", str(Path(source).resolve()),
             "-filter_complex", graph + "[out]", "-map", "[out]", "-map", "0:a:0?",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(Path(target).resolve())],
            cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace",
        )
        for line in process.stdout:
            match = re.match(r"out_time_us=(\d+)", line)
            if match:
                progress(min(1, int(match.group(1)) / 1e6 / duration))
        errors = process.stderr.read()
        if process.wait():
            raise RuntimeError(f"Export failed: {errors.strip()[-400:]}")
