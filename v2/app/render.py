import re
import subprocess
import tempfile
from pathlib import Path

from . import cuts, motion, resources, sfx, voice
from .captions import ass
from .media import probe

WIDTH, HEIGHT = 1080, 1920
MAX_WIDTH = 2160


def output_size(style, width, height):
    """1080 by 1920 at the least. A sharper original is exported larger, up to 2160 by 3840, so no detail is thrown away."""
    boxes = style["boxes"]
    names = {"split": ("top", "bottom"), "full": ("full",)}.get(style["layout"], ("fill",))
    native = max(min(1, max(0.02, float(boxes[name]["w"]))) * width for name in names)
    # Standard sizes, so every player offers the matching quality: 1080 by 1920, 1440 by 2560 or 2160 by 3840.
    out_w = next((tier for tier in (1080, 1440, 2160) if tier >= native * 0.9), MAX_WIDTH)
    return out_w, out_w * 16 // 9


def _crop(box, style=None, moves=None, name=None):
    w = min(1, max(0.02, float(box["w"])))
    h = min(1, max(0.02, float(box["h"])))
    x = min(1 - w, max(0, float(box["x"])))
    y = min(1 - h, max(0, float(box["y"])))
    if moves and name and any(name in move["pos"] for move in moves):
        # The box moves, so the position is worked out again for every frame.
        style = {"boxes": {name: {**box, "w": w, "h": h, "x": x, "y": y}}}
        fx, fy = motion.expression(style, moves, name, "x"), motion.expression(style, moves, name, "y")
        return f"crop=iw*{w:.5f}:ih*{h:.5f}:x='iw*({fx})':y='ih*({fy})'"
    return f"crop=iw*{w:.5f}:ih*{h:.5f}:iw*{x:.5f}:ih*{y:.5f}"


def _cover(width, height):
    return f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,crop={width}:{height},setsar=1"


def filtergraph(style, label="0:v", moves=None, size=(WIDTH, HEIGHT)):
    WIDTH, HEIGHT = size
    boxes = style["boxes"]
    if style["layout"] == "split":
        top = round(HEIGHT * min(0.7, max(0.2, style["split"])) / 2) * 2
        return (
            f"[{label}]split=2[a][b];[a]{_crop(boxes['top'], style, moves, 'top')},{_cover(WIDTH, top)}[t];"
            f"[b]{_crop(boxes['bottom'], style, moves, 'bottom')},{_cover(WIDTH, HEIGHT - top)}[u];[t][u]vstack"
        )
    if style["layout"] == "full":
        return (
            f"[{label}]split=2[a][b];[a]{_cover(270, 480)},gblur=sigma=8,scale={WIDTH}:{HEIGHT}:flags=bicubic,setsar=1[back];"
            f"[b]{_crop(boxes['full'], style, moves, 'full')},scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease:"
            "force_divisible_by=2:flags=lanczos,setsar=1[front];[back][front]overlay=(W-w)/2:(H-h)/2"
        )
    return f"[{label}]{_crop(boxes['fill'], style, moves, 'fill')},{_cover(WIDTH, HEIGHT)}"


def run(arguments, folder, duration=None, progress=None):
    process = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-nostats", "-progress", "pipe:1",
         "-filter_threads", str(resources.threads()), "-filter_complex_threads", str(resources.threads()), *arguments],
        cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        encoding="utf-8", errors="replace",
    )
    try:
        for line in process.stdout:
            match = re.match(r"out_time_us=(\d+)", line)
            if match and progress:
                progress(min(1, int(match.group(1)) / 1e6 / duration))
        errors = process.stderr.read()
        if process.wait():
            raise RuntimeError(f"Export failed: {errors.strip()[-400:]}")
    except BaseException:
        # Also when the person pressed Cancel: the encoder must not keep running behind the scenes.
        process.kill()
        process.wait()
        raise


def render(source, clip, style, words, target, progress):
    length = clip["end"] - clip["start"]
    ranges = cuts.removed(words, length, style["cuts"], clip.get("restored") or [])
    segments = cuts.kept(ranges, length)
    duration = sum(end - start for start, end in segments)
    info = probe(source)
    has_audio = info["audio"] is not None
    size = output_size(style, info["width"], info["height"])
    target.parent.mkdir(parents=True, exist_ok=True)
    parts, video, audio = [], "0:v", "0:a" if has_audio else None
    high = voice.merge(clip.get("voice"), length) if has_audio else []
    original = audio
    if high:
        parts += voice.filters(audio, high, "voiced")
        original = audio = "voiced"
    if ranges:
        if high and len(segments) > 1:
            parts.append(f"[voiced]asplit={len(segments)}" + "".join(f"[in{i}]" for i in range(len(segments))))
        joined = ""
        for index, (start, end) in enumerate(segments):
            parts.append(f"[0:v]trim=start={start:.3f}:end={end:.3f},setpts=PTS-STARTPTS[v{index}]")
            joined += f"[v{index}]"
            if has_audio:
                fade = max(0, end - start - 0.02)
                feed = f"in{index}" if high and len(segments) > 1 else original
                parts.append(f"[{feed}]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS,"
                             f"afade=t=in:d=0.02,afade=t=out:st={fade:.3f}:d=0.02[a{index}]")
                joined += f"[a{index}]"
        parts.append(f"{joined}concat=n={len(segments)}:v=1:a={int(has_audio)}[cv]" + ("[ca]" if has_audio else ""))
        video, audio = "cv", "ca" if has_audio else None
    with tempfile.TemporaryDirectory() as folder:
        graph = filtergraph(style, video, motion.shifted(clip.get("moves"), length, ranges), size)
        if style["captions"]["enabled"] and words:
            Path(folder, "captions.ass").write_text(ass(cuts.remap(words, ranges), style["captions"]), encoding="utf-8")
            graph += ",ass=captions.ass"
        parts.append(graph + "[out]")
        inputs = ["-ss", f"{clip['start']:.3f}", "-t", f"{length:.3f}", "-i", str(Path(source).resolve())]
        sounds = sfx.placements(style["sfx"], clip.get("sounds"), ranges, segments)
        mapped = audio
        if sounds:
            labels = ""
            for number, (path, start) in enumerate(sounds, 1):
                inputs += ["-i", str(path)]
                trim = f"atrim=start={-start:.3f},asetpts=PTS-STARTPTS," if start < 0 else ""
                parts.append(f"[{number}:a]{trim}aformat=sample_rates=48000:channel_layouts=stereo,"
                             f"volume={float(style['sfx']['volume'])}dB,adelay={round(max(0, start) * 1000)}:all=1[s{number}]")
                labels += f"[s{number}]"
            if audio:
                parts.append(f"[{audio}]aformat=sample_rates=48000:channel_layouts=stereo[base]")
            else:
                parts.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={duration:.3f}[base]")
            parts.append(f"[base]{labels}amix=inputs={len(sounds) + 1}:duration=first:normalize=0,alimiter=limit=0.97[mix]")
            mapped = "mix"
        sound_map = [] if mapped is None else ["-map", mapped if mapped == "0:a" else f"[{mapped}]"]
        try:
            run([*inputs, "-filter_complex", ";".join(parts), "-map", "[out]", *sound_map,
             "-threads", str(resources.threads()),
             "-c:v", "libx264", "-preset", "medium", "-crf", "15", "-profile:v", "high", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", str(Path(target).resolve())],
            folder, duration, progress)
        except BaseException:
            # Stopped or failed half way: do not leave a partly written video under the final name.
            Path(target).unlink(missing_ok=True)
            raise
