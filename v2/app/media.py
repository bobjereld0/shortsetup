import json
import os
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from . import jobs, resources


def probe(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode:
        raise RuntimeError("That file is not a readable video")
    data = json.loads(result.stdout)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    if video is None:
        raise RuntimeError("That file has no video")
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    return {
        "width": video["width"],
        "height": video["height"],
        "duration": float(data["format"]["duration"]),
        "video": video["codec_name"],
        "audio": audio["codec_name"] if audio else None,
    }


def download(url, folder, report):
    import yt_dlp

    def progress(data):
        if data["status"] == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate")
            report("Downloading video", data.get("downloaded_bytes", 0) / total if total else None)

    options = {
        # The best picture and sound YouTube has, at any size. Normal colour is preferred over HDR, which looks washed out
        # after editing, and VP9 over AV1 because every computer can decode it.
        "format": "bv*[dynamic_range=?SDR]+ba/bv*+ba/b",
        "format_sort": ["res", "fps", "vcodec:vp9", "acodec:opus"],
        "outtmpl": str(folder / "download.%(ext)s"),
        "merge_output_format": "mkv",
        "noplaylist": True,
        "quiet": True,
        "noprogress": True,
        "progress_hooks": [progress],
    }
    with yt_dlp.YoutubeDL(options) as downloader:
        info = downloader.extract_info(url, download=True)
    files = [f for f in folder.glob("download.*") if f.suffix != ".part"]
    if not files:
        raise RuntimeError("The download produced no file")
    meta = {"channel": str(info.get("channel") or info.get("uploader") or "")[:80]}
    return max(files, key=lambda f: f.stat().st_size), info.get("title") or url, meta


def make_playable(source, target, report):
    """Makes the copy the browser plays while editing. Returns True when it is a lower quality stand-in.

    A video the browser already understands is copied as it is. Anything else becomes a smooth 1080p copy for editing,
    and the exports are cut from the original file, so nothing is lost.
    """
    info = probe(source)
    small = min(info["width"], info["height"]) <= 1080
    same_video = info["video"] == "h264" and small
    same_audio = info["audio"] in ("aac", None)
    video = ["-c:v", "copy"] if same_video else [
        "-vf", "scale='if(gt(iw,ih),-2,min(1080,iw))':'if(gt(iw,ih),min(1080,ih),-2)':flags=lanczos",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    audio = ["-c:a", "copy"] if same_audio else ["-c:a", "aac", "-b:a", "256k"]
    report("Preparing video for preview")
    # Written under another name first, so a stopped job never leaves a half-finished video that looks complete.
    partial = Path(target).with_name("source.partial.mp4")
    try:
        jobs.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(source), "-map", "0:v:0", "-map", "0:a:0?",
             "-threads", str(resources.threads()), *video, *audio, "-movflags", "+faststart", "-f", "mp4", str(partial)],
        )
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    return not (same_video and same_audio)


def master(folder):
    """The untouched original, when the editing copy is only a stand-in. Exports are made from this."""
    for file in sorted(Path(folder).glob("download.*")):
        if file.suffix != ".part":
            return file
    pointer = Path(folder) / "master.txt"
    if pointer.is_file():
        original = Path(pointer.read_text(encoding="utf-8").strip())
        if original.is_file():
            return original
    return Path(folder) / "source.mp4"


def fetch(source, folder, report):
    target = folder / "source.mp4"
    title, meta = None, {"channel": ""}
    if urlsplit(source).scheme in ("http", "https"):
        raw, title, meta = download(source, folder, report)
    else:
        raw = Path(source.strip().strip('"')).expanduser()
        if not raw.is_file():
            raise RuntimeError("Paste a video link or the full path of a video file")
        title = raw.stem
    stand_in = make_playable(raw, target, report)
    if raw.parent == folder and not stand_in:
        raw.unlink()
    elif raw.parent != folder and stand_in:
        (folder / "master.txt").write_text(str(raw.resolve()), encoding="utf-8")
    return target, title, meta
