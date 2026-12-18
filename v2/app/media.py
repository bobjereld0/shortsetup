import json
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from . import resources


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
        "format": "bv*[height<=1080][vcodec^=avc1]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b",
        "outtmpl": str(folder / "download.%(ext)s"),
        "merge_output_format": "mp4",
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
    info = probe(source)
    video = ["-c:v", "copy"] if info["video"] == "h264" else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
    audio = ["-c:a", "copy"] if info["audio"] == "aac" else ["-c:a", "aac", "-b:a", "160k"]
    report("Preparing video for preview")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(source), "-map", "0:v:0", "-map", "0:a:0?",
         "-threads", str(resources.threads()), *video, *audio, "-movflags", "+faststart", str(target)],
        check=True,
    )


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
    make_playable(raw, target, report)
    if raw.parent == folder:
        raw.unlink()
    return target, title, meta
