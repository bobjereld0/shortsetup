import datetime
import os
import re
import time
import shutil
import subprocess
from pathlib import Path

from . import captions, cuts, jobs, media, paths, picker, profiles, render, sfx, store, thumbnail, work, youtube
from .paths import documents_output


def transcript(project):
    return store.read_json(store.project_dir(project["id"]) / "transcript.json", [])


def active(project):
    return [c for c in project["clips"] if c["status"] != "rejected"]


def fill_slots(project):
    while len(active(project)) < project["wanted"] and project["pool"]:
        project["clips"].append(project["pool"].pop(0))


ROUNDS = 3


def top_up(project_id, report):
    """Fills the clip slots. The AI sometimes returns fewer good moments than asked for, so ask again a few times."""
    project = store.update_project(project_id, fill_slots)
    segments = transcript(project)
    for round_number in range(ROUNDS):
        missing = project["wanted"] - len(active(project))
        if missing <= 0:
            break
        found = picker.find(segments, missing, *project["length"], project["clips"] + project["pool"], report, round_number)

        def add(current):
            current["pool"].extend(found)
            fill_slots(current)

        project = store.update_project(project_id, add)
    short = project["wanted"] - len(active(project))

    def note(current):
        current["note"] = (f"Only {len(active(current))} of {current['wanted']} good moments were found in this video. "
                           "Press Find more to look again, or try a shorter minimum length.") if short > 0 else ""

    store.update_project(project_id, note)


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
        video, title, meta = media.fetch(project["source"], folder, report)
        info = media.probe(video)
        store.update_project(project_id, lambda p: p.update(
            title=title if first_time else p["title"], channel=meta["channel"],
            duration=info["duration"], width=info["width"], height=info["height"]))
    if not (folder / "transcript.json").exists():
        segments = work.transcribe_somewhere(
            video, store.settings()["whisper_model"], store.load_project(project_id)["duration"], report)
        if not segments:
            raise RuntimeError("No speech was found in this video")
        store.write_json(folder / "transcript.json", segments)
    find_people(project_id, report)
    top_up(project_id, report)
    if not store.load_project(project_id)["clips"]:
        raise RuntimeError("No clips found. Try a shorter minimum length")
    store.update_project(project_id, lambda p: p.update(ready=True))


def find_people(project_id, report):
    """Works out who is in the video once, so the posts can name them. A failure here never stops the work."""
    project = store.load_project(project_id)
    if project.get("people"):
        return
    report("Finding out who is in the video")
    try:
        names = picker.find_people(project["title"], project.get("channel", ""), transcript(project))
    except Exception as error:
        if getattr(error, "notified", False):
            raise
        print(f"Could not find the names in the video: {error}")
        return
    store.update_project(project_id, lambda p: p.update(people=names))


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


def output_base():
    target = store.settings(paths.OWNER)["storage"]
    if not target["device"] and target["drive"]:
        from . import helpers
        try:
            return helpers.drive_root(target["drive"]) / "Shorts"
        except ValueError:
            pass
    return documents_output()


def freeze_folders():
    """Pins every project to where its files are now, so changing the default drive never loses track of them."""
    users = [paths.OWNER, *sorted(f.name for f in (paths.DATA / "users").glob("*") if f.is_dir())]
    for user in users:
        with paths.as_user(user):
            for project_id in store.project_ids():
                project = store.load_project(project_id)
                if not project.get("folder"):
                    folder = str(output_folder(project))
                    store.update_project(project_id, lambda p, folder=folder: p.setdefault("folder", folder))


def output_folder(project):
    if project.get("folder"):
        return Path(project["folder"])
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", project["title"]).strip(" .")[:60] or "video"
    base = output_base()
    if paths.user() != paths.OWNER:
        base = base / "Guests" / profiles.name_of(paths.user())
    return base / f"{name} {project['id'][:4]}"


def clip_title(clip):
    return ((clip.get("post") or {}).get("title") or clip["title"]).strip()


def clip_filename(index, clip):
    name = re.sub(r"\s+", " ", re.sub(r"[^\w \-]+", "", clip_title(clip))).strip()[:50] or "clip"
    return f"{index:02d} {name}.mp4"


def rename_exports(project_id):
    """Keeps the exported video and thumbnail file names in step with the title in the post."""
    project = store.load_project(project_id)
    folder = output_folder(project)
    kept = [c for c in project["clips"] if c["status"] == "kept"]
    changes = {}
    for index, clip in enumerate(kept, 1):
        video = Path(clip["file"]) if clip.get("file") else None
        if not video or not video.is_file():
            continue
        target = folder / clip_filename(index, clip)
        if target == video:
            continue
        found = {"file": str(target)}
        os.replace(video, target)
        image = Path((clip.get("thumb") or {}).get("file", ""))
        if image.is_file():
            new_image = target.with_suffix(".jpg")
            os.replace(image, new_image)
            found["thumb"] = {**clip["thumb"], "file": str(new_image)}
        changes[clip["id"]] = found
    for clip_id, found in changes.items():
        _set_clip(project_id, clip_id, **found)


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
    title = ((clip["post"] or {}).get("title") or clip["title"]).strip()
    if text is None:
        edited = previous.get("text") and previous.get("title") and previous["text"] != previous["title"]
        text = previous["text"] if edited else title
    kept_clips = [c for c in project["clips"] if c["status"] == "kept"]
    number = next((i for i, c in enumerate(kept_clips, 1) if c["id"] == clip_id), 1)
    target = output_folder(project) / clip_filename(number, clip).replace(".mp4", ".jpg")
    thumbnail.make(source, clip, style, times[index], text, target)
    _set_clip(project_id, clip_id, thumb={
        "times": times, "index": index, "span": span, "text": text, "title": title, "file": str(target),
        "version": target.stat().st_mtime_ns})


def export_all(project_id, report):
    from . import transfer
    fetch_sounds(report)
    export(project_id, report)
    try:
        write_posts(project_id, report)
    finally:
        clips = [c for c in store.load_project(project_id)["clips"] if c["status"] == "kept"]
        for index, clip in enumerate(clips):
            report("Making thumbnails", index / len(clips))
            make_thumbnail(project_id, clip["id"])
    chosen = transfer.target()
    if chosen["device"]:
        transfer.move(project_id, chosen["device"], chosen["drive"], report)


def export(project_id, report):
    project = store.load_project(project_id)
    if not (store.project_dir(project_id) / "source.mp4").exists():
        raise RuntimeError("The downloaded video was deleted. Download it again first")
    clips = [c for c in project["clips"] if c["status"] == "kept"]
    from . import transfer
    transfer.forget(project_id)
    folder = output_folder(project)
    store.update_project(project_id, lambda p: p.setdefault("folder", str(folder)))
    targets = {folder / clip_filename(index, clip) for index, clip in enumerate(clips, 1)}
    for index, clip in enumerate(clips, 1):
        label = f"Exporting {index} of {len(clips)}"
        target = folder / clip_filename(index, clip)
        render.render(
            media.master(store.project_dir(project_id)), clip, clip["style"] or project["style"],
            words_for(project, clip), target, lambda value: report(label, value))
        _set_clip(project_id, clip["id"], file=str(target))
        old = Path(clip["file"]) if clip.get("file") else None
        if old and old not in targets and old.is_file() and old.parent == folder:
            old.unlink(missing_ok=True)


def _set_clip(project_id, clip_id, **changes):
    store.update_project(project_id, lambda p: next(c for c in p["clips"] if c["id"] == clip_id).update(changes))


def write_posts(project_id, report, force=False, only=None):
    project = store.load_project(project_id)
    clips = [c for c in project["clips"] if c["status"] == "kept" and (force or not c["post"])
             and (only is None or c["id"] in only)]
    for index, clip in enumerate(clips):
        report("Writing titles and descriptions", index / len(clips))
        text = " ".join(w["text"] for w in words_for(project, clip))
        post = picker.write_post(clip["title"], text, project["title"], project.get("channel", ""), project.get("people") or [])
        _set_clip(project_id, clip["id"], post=post)
    rename_exports(project_id)


def rewrite_posts(project_id, report):
    write_posts(project_id, report, force=True)
    if not (store.project_dir(project_id) / "source.mp4").exists():
        return
    for clip in [c for c in store.load_project(project_id)["clips"] if c["status"] == "kept" and c.get("thumb")]:
        make_thumbnail(project_id, clip["id"], text=clip["post"]["title"])


def same_post(clip):
    published = clip.get("published") or {}
    post = clip.get("post") or {}
    return published.get("title") == post.get("title") and published.get("description") == post.get("description")


def next_try(first=True):
    """YouTube's upload limit resets at midnight Pacific time. After a miss, try again every few hours."""
    now = time.time()
    if not first:
        return now + 3 * 3600
    try:
        from zoneinfo import ZoneInfo
        zone = ZoneInfo("America/Los_Angeles")
    except Exception:
        zone = datetime.timezone(datetime.timedelta(hours=-8))
    local = datetime.datetime.now(zone)
    midnight = (local + datetime.timedelta(days=1)).replace(hour=0, minute=10, second=0, microsecond=0)
    return midnight.timestamp()


def queue_left(project_id, options, clips, retried):
    remaining = [c["id"] for c in clips if not c.get("url")]
    when = next_try(not retried)
    queue = {"clips": remaining, "privacy": options["privacy"], "for_kids": options["for_kids"],
             "account": options.get("account") or "", "retry_at": when,
             "schedule": {k: v for k, v in options["schedule"].items() if k in remaining}}
    store.update_project(project_id, lambda p: p.update(queue=queue))
    at = datetime.datetime.fromtimestamp(when).strftime("%b %d, %I:%M %p").replace(" 0", " ")
    return (f"YouTube's daily upload limit was reached. {len(remaining)} video{'s' if len(remaining) != 1 else ''} "
            f"saved and will upload by themselves after {at} while the app is open.")


def run_queues(force_for=None):
    """Starts any saved uploads whose time has come. Called every minute while the app is open."""
    users = [paths.OWNER, *sorted(f.name for f in (paths.DATA / "users").glob("*") if f.is_dir())]
    for user in users:
        with paths.as_user(user):
            for project_id in store.project_ids():
                queue = store.load_project(project_id).get("queue")
                if not queue or (force_for and force_for != project_id):
                    continue
                if not force_for and queue["retry_at"] > time.time():
                    continue
                if jobs.status(project_id)["busy"]:
                    continue
                now = datetime.datetime.now(datetime.timezone.utc)
                schedule = {k: v for k, v in queue["schedule"].items()
                            if datetime.datetime.fromisoformat(v.replace("Z", "+00:00")) > now}
                options = {"clips": queue["clips"], "privacy": queue["privacy"], "for_kids": queue["for_kids"],
                           "account": queue["account"], "schedule": schedule, "retried": True}
                jobs.start(project_id, lambda report, pid=project_id, o=options: publish(pid, o, report), cancellable=False,
                           finished=("done", "Saved uploads finished", "the waiting videos are on YouTube"))


def publish(project_id, options, report):
    from . import transfer
    store.update_project(project_id, lambda p: p.pop("queue", None))
    transfer.bring_back(project_id, report)
    rename_exports(project_id)
    project = store.load_project(project_id)
    clips = [c for c in project["clips"] if c["status"] == "kept" and c["id"] in options["clips"]]
    for index, clip in enumerate(clips):
        account = options.get("account") or clip.get("account")
        if clip.get("url"):
            changed = "published" in clip and not same_post(clip)
            if clip.get("post") and (changed or options.get("update")):
                report(f"Updating {index + 1} of {len(clips)} on YouTube")
                youtube.update_video(clip["url"].rsplit("/", 1)[1], clip["post"], clip.get("account") or account)
                _set_clip(project_id, clip["id"], published=dict(clip["post"]))
            continue
        if not clip.get("file") or not Path(clip["file"]).exists() or not clip["post"]:
            raise RuntimeError("Export the clips and write their posts before publishing")
        label = f"Uploading {index + 1} of {len(clips)}"
        try:
            url = youtube.upload(
                Path(clip["file"]), clip["post"], options["privacy"], options["schedule"].get(clip["id"]),
                options["for_kids"], lambda value: report(label, value), account)
        except youtube.LimitReached:
            raise RuntimeError(queue_left(project_id, {**options, "account": account}, clips[index:], options.get("retried")))
        _set_clip(project_id, clip["id"], url=url, thumb_note="", published=dict(clip["post"]), account=account)
        image = Path((clip.get("thumb") or {}).get("file", ""))
        if image.is_file():
            try:
                youtube.set_thumbnail(url.rsplit("/", 1)[1], image, lambda: report("Waiting for YouTube to process"), account)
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
