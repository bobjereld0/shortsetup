import os
import re
import shutil
import subprocess
from pathlib import Path

from . import captions, cuts, media, paths, picker, profiles, render, sfx, store, thumbnail, youtube
from .paths import documents_output
from .transcribe import transcribe


def transcript(project):
    return store.read_json(store.project_dir(project["id"]) / "transcript.json", [])


def active(project):
    return [c for c in project["clips"] if c["status"] != "rejected"]


def fill_slots(project):
    while len(active(project)) < project["wanted"] and project["pool"]:
        project["clips"].append(project["pool"].pop(0))


def top_up(project_id, report):
    project = store.update_project(project_id, fill_slots)
    missing = project["wanted"] - len(active(project))
    if missing <= 0:
        return
    found = picker.find(transcript(project), missing, *project["length"], project["clips"] + project["pool"], report)

    def add(current):
        current["pool"].extend(found)
        fill_slots(current)

    store.update_project(project_id, add)


def fetch_sounds(report):
    try:
        sfx.install(report)
    except Exception as error:
        print(f"Sound effects unavailable: {error}")


def prepare(project_id, report):
    fetch_sounds(report)
    folder = store.project_dir(project_id)
    project = store.load_project(project_id)
    video = folder / "source.mp4"
    if not video.exists():
        first_time = not project["duration"]
        video, title = media.fetch(project["source"], folder, report)
        info = media.probe(video)
        store.update_project(project_id, lambda p: p.update(
            title=title if first_time else p["title"],
            duration=info["duration"], width=info["width"], height=info["height"]))
    if not (folder / "transcript.json").exists():
        segments = transcribe(
            video, store.settings()["whisper_model"], report, store.load_project(project_id)["duration"])
        if not segments:
            raise RuntimeError("No speech was found in this video")
        store.write_json(folder / "transcript.json", segments)
    top_up(project_id, report)
    if not store.load_project(project_id)["clips"]:
        raise RuntimeError("No clips found. Try a shorter minimum length")
    store.update_project(project_id, lambda p: p.update(ready=True))


def words_for(project, clip):
    if clip["words"] is not None:
        return clip["words"]
    return captions.words_between(transcript(project), clip["start"], clip["end"])


def retime(project, clip, start, end):
    if clip["words"] is not None:
        old_start, old_end = clip["start"], clip["end"]
        edited = [{**w, "start": w["start"] + old_start, "end": w["end"] + old_start} for w in clip["words"]]
        fresh = [{**w, "start": w["start"] + start, "end": w["end"] + start}
                 for w in captions.words_between(transcript(project), start, end)]
        added = [w for w in fresh if not old_start <= (w["start"] + w["end"]) / 2 <= old_end]
        kept = [w for w in edited if start <= (w["start"] + w["end"]) / 2 <= end]
        clip["words"] = [
            {"start": round(max(0, w["start"] - start), 3), "end": round(min(end, w["end"]) - start, 3), "text": w["text"]}
            for w in sorted(kept + added, key=lambda w: w["start"])
        ]
    clip.update(start=start, end=end)


def output_folder(project):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", project["title"]).strip(" .")[:60] or "video"
    base = documents_output()
    if paths.user() != paths.OWNER:
        base = base / "Guests" / profiles.name_of(paths.user())
    return base / f"{name} {project['id'][:4]}"


def clip_filename(index, clip):
    name = re.sub(r"[^\w \-]+", "", clip["title"]).strip()[:50] or "clip"
    return f"{index:02d} {name}.mp4"


def cut_ranges(project, clip):
    style = clip["style"] or project["style"]
    return cuts.removed(
        words_for(project, clip), clip["end"] - clip["start"], style["cuts"], clip.get("restored") or [])


def make_thumbnail(project_id, clip_id, another=False, text=None):
    project = store.load_project(project_id)
    clip = next(c for c in project["clips"] if c["id"] == clip_id)
    source = store.project_dir(project_id) / "source.mp4"
    if not source.exists():
        raise RuntimeError("The downloaded video was deleted. Download it again first")
    style = clip["style"] or project["style"]
    previous = clip.get("thumb") or {}
    span = [clip["start"], clip["end"]]
    times = previous.get("times") if previous.get("span") == span else None
    index = previous.get("index", 0) + int(another) if times else 0
    times = times or thumbnail.candidates(source, clip, style, words_for(project, clip))
    index %= len(times)
    if text is None:
        text = previous.get("text", (clip["post"] or {}).get("title") or clip["title"])
    kept_clips = [c for c in project["clips"] if c["status"] == "kept"]
    number = next((i for i, c in enumerate(kept_clips, 1) if c["id"] == clip_id), 1)
    target = output_folder(project) / clip_filename(number, clip).replace(".mp4", ".jpg")
    thumbnail.make(source, clip, style, times[index], text, target)
    _set_clip(project_id, clip_id, thumb={
        "times": times, "index": index, "span": span, "text": text, "file": str(target),
        "version": target.stat().st_mtime_ns})


def export_all(project_id, report):
    fetch_sounds(report)
    export(project_id, report)
    try:
        write_posts(project_id, report)
    finally:
        clips = [c for c in store.load_project(project_id)["clips"] if c["status"] == "kept"]
        for index, clip in enumerate(clips):
            report("Making thumbnails", index / len(clips))
            make_thumbnail(project_id, clip["id"])


def export(project_id, report):
    project = store.load_project(project_id)
    if not (store.project_dir(project_id) / "source.mp4").exists():
        raise RuntimeError("The downloaded video was deleted. Download it again first")
    clips = [c for c in project["clips"] if c["status"] == "kept"]
    folder = output_folder(project)
    for index, clip in enumerate(clips, 1):
        label = f"Exporting {index} of {len(clips)}"
        target = folder / clip_filename(index, clip)
        render.render(
            store.project_dir(project_id) / "source.mp4", clip, clip["style"] or project["style"],
            words_for(project, clip), target, lambda value: report(label, value))
        _set_clip(project_id, clip["id"], file=str(target))


def _set_clip(project_id, clip_id, **changes):
    store.update_project(project_id, lambda p: next(c for c in p["clips"] if c["id"] == clip_id).update(changes))


def write_posts(project_id, report):
    project = store.load_project(project_id)
    clips = [c for c in project["clips"] if c["status"] == "kept" and not c["post"]]
    for index, clip in enumerate(clips):
        report("Writing titles and descriptions", index / len(clips))
        text = " ".join(w["text"] for w in words_for(project, clip))
        _set_clip(project_id, clip["id"], post=picker.write_post(clip["title"], text))


def publish(project_id, options, report):
    project = store.load_project(project_id)
    clips = [c for c in project["clips"] if c["status"] == "kept" and c["id"] in options["clips"]]
    for index, clip in enumerate(clips):
        if clip.get("url"):
            continue
        if not clip.get("file") or not Path(clip["file"]).exists() or not clip["post"]:
            raise RuntimeError("Export the clips and write their posts before publishing")
        label = f"Uploading {index + 1} of {len(clips)}"
        url = youtube.upload(
            Path(clip["file"]), clip["post"], options["privacy"], options["schedule"].get(clip["id"]),
            options["for_kids"], lambda value: report(label, value), options.get("account"))
        _set_clip(project_id, clip["id"], url=url, thumb_note="")
        image = Path((clip.get("thumb") or {}).get("file", ""))
        if image.is_file():
            try:
                youtube.set_thumbnail(url.rsplit("/", 1)[1], image, lambda: report("Waiting for YouTube to process"),
                                      options.get("account"))
            except Exception as error:
                _set_clip(project_id, clip["id"], thumb_note=f"Thumbnail not set: {str(error)[:200]}")


def reveal(project):
    folder = output_folder(project)
    folder.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(folder)
    elif shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", str(folder)])
    return str(folder)
