"""Moves exported videos between this PC's drives and the drives of helper PCs."""
import shutil
from pathlib import Path

from . import helpers, library, paths, pipeline, store


def target():
    return store.settings(paths.OWNER)["storage"]


def remote_of(project):
    return project.get("remote") or None


def _videos(project):
    return sorted(f for f in library.export_files(project) if f.suffix == ".mp4")


def _entry(remote):
    return helpers.device(remote["device"])


def send(project_id, device_id, drive, report):
    project = store.load_project(project_id)
    entry = helpers.device(device_id)
    folder = pipeline.output_folder(project)
    files = _videos(project)
    if not files:
        raise ValueError("There are no exported videos to move yet")
    current = remote_of(project)
    if current and (current["device"], current["drive"]) != (device_id, drive):
        forget(project_id)
    sent = {}
    for index, file in enumerate(files):
        label = f"Sending {index + 1} of {len(files)} to {entry['name']}"
        helpers.upload(entry, drive, folder.name, file, lambda value, label=label, index=index: report(label, (index + value) / len(files)))
        sent[file.name] = file.stat().st_size
    store.update_project(project_id, lambda p: p.update(remote={
        "device": device_id, "drive": drive, "folder": folder.name, "files": sent}))
    for file in files:
        library._discard(file, True)


def bring_back(project_id, report=None):
    project = store.load_project(project_id)
    remote = remote_of(project)
    if not remote:
        return
    entry = _entry(remote)
    folder = pipeline.output_folder(project)
    names = list(remote["files"])
    for index, name in enumerate(names):
        label = f"Getting {index + 1} of {len(names)} from {entry['name']}"
        helpers.download(entry, remote["drive"], remote["folder"], name, folder / name,
                         (lambda value, label=label, index=index: report(label, (index + value) / len(names))) if report else None)
    store.update_project(project_id, lambda p: p.pop("remote", None))
    try:
        helpers.call(entry, "POST", "/api/helper/delete", {"drive": remote["drive"], "folder": remote["folder"], "forever": True})
    except ValueError as error:
        print(f"Could not clean up on {entry['name']}: {error}")


def forget(project_id):
    remote = remote_of(store.load_project(project_id))
    if not remote:
        return
    try:
        helpers.call(_entry(remote), "POST", "/api/helper/delete",
                     {"drive": remote["drive"], "folder": remote["folder"], "forever": True})
    except ValueError as error:
        print(f"Could not remove the old copies from the helper PC: {error}")
    store.update_project(project_id, lambda p: p.pop("remote", None))


def move(project_id, device_id, drive, report):
    """Puts a project's exported videos on the chosen drive of this PC or of a helper PC."""
    project = store.load_project(project_id)
    if device_id:
        return send(project_id, device_id, drive, report)
    if remote_of(project):
        bring_back(project_id, report)
    if not drive:
        return
    root = helpers.drive_root(drive) / "Shorts"
    current = pipeline.output_folder(project)
    destination = root / current.name
    if destination == current:
        return
    destination.mkdir(parents=True, exist_ok=True)
    files = [f for f in library.export_files(project)]
    for index, file in enumerate(files):
        report(f"Moving {index + 1} of {len(files)}", index / max(1, len(files)))
        shutil.move(str(file), str(destination / file.name))

    def change(p):
        p["folder"] = str(destination)
        for clip in p["clips"]:
            if clip.get("file"):
                clip["file"] = str(destination / Path(clip["file"]).name)
            if (clip.get("thumb") or {}).get("file"):
                clip["thumb"]["file"] = str(destination / Path(clip["thumb"]["file"]).name)

    store.update_project(project_id, change)
    if current.is_dir() and not any(current.iterdir()):
        current.rmdir()
