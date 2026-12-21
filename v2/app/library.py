import ctypes
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

from . import helpers, jobs, paths, pipeline, store

EXPORT_NAME = re.compile(r"\d{2} .*\.(mp4|jpg)")


def source_files(project_id):
    folder = store.project_dir(project_id)
    return [f for pattern in ("source.mp4", "download.*", "voice_*.wav") for f in folder.glob(pattern)]


def export_files(project):
    folder = pipeline.output_folder(project)
    if not folder.is_dir():
        return []
    return [f for f in folder.iterdir() if f.is_file() and EXPORT_NAME.fullmatch(f.name)]


def size(files):
    return sum(f.stat().st_size for f in files if f.exists())


def shorts(project):
    files = export_files(project)
    images = {f.stem: f for f in files if f.suffix == ".jpg"}
    found = [
        {"name": f.name, "bytes": size([f]), "image": images[f.stem].name if f.stem in images else None}
        for f in sorted(files) if f.suffix == ".mp4"
    ]
    remote = project.get("remote")
    if remote:
        found += [{"name": name, "bytes": length, "image": f"{name[:-4]}.jpg" if f"{name[:-4]}.jpg" in images else None,
                   "remote": True} for name, length in remote["files"].items()]
    return found


def remote_view(project):
    remote = project.get("remote")
    if not remote:
        return None
    entry = next((d for d in helpers.devices() if d["id"] == remote["device"]), None)
    return {"device": remote["device"], "name": entry["name"] if entry else "a removed PC", "drive": remote["drive"],
            "folder": remote["folder"], "bytes": sum(remote["files"].values())}


def locate(project_id, name):
    if name is None:
        path = store.project_dir(project_id) / "source.mp4"
        return path if path.is_file() else None
    return next((f for f in export_files(store.load_project(project_id)) if f.name == name), None)


def show(project_id, name):
    path = locate(project_id, name)
    if path is None:
        raise ValueError("That file is no longer there")
    path = path.resolve()
    if os.name == "nt":
        subprocess.Popen(f'explorer /select,"{path}"')
        return {}
    if shutil.which("dbus-send"):
        result = subprocess.run(
            ["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.FileManager1",
             "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1.ShowItems",
             f"array:string:{path.as_uri().replace(',', '%2C')}", "string:"],
            capture_output=True)
        if result.returncode == 0:
            return {}
    if not shutil.which("xdg-open"):
        raise RuntimeError(f"The file is at {path}")
    subprocess.Popen(["xdg-open", str(path.parent)])
    return {}


def overview():
    items = []
    for path in sorted(paths.projects().glob("*/project.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        project = store.load_project(path.parent.name)
        items.append({
            "id": project["id"],
            "title": project["title"],
            "origin": project["source"],
            "shorts": shorts(project),
            "source_bytes": size(source_files(project["id"])),
            "export_bytes": size(export_files(project)),
            "remote": remote_view(project),
            "folder": str(pipeline.output_folder(project)),
            "published": sum(1 for c in project["clips"] if c.get("url")),
            "busy": jobs.status(project["id"])["busy"],
            "working": jobs.status(project["id"])["label"],
        })
    return items


def _windows_trash(path):
    from ctypes import wintypes

    class Operation(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p),
            ("pTo", ctypes.c_void_p), ("fFlags", wintypes.WORD), ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    source = ctypes.create_unicode_buffer(str(path.resolve()) + "\0")
    operation = Operation(
        wFunc=3, pFrom=ctypes.cast(source, ctypes.c_void_p), fFlags=0x40 | 0x10 | 0x4 | 0x400 | 0x4000)
    if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation)) or operation.fAnyOperationsAborted:
        raise RuntimeError(f"Could not move {path.name} to the Recycle Bin")


def _linux_trash(path):
    if shutil.which("gio") and subprocess.run(["gio", "trash", "--", str(path)], capture_output=True).returncode == 0:
        return
    trash = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share") / "Trash"
    (trash / "files").mkdir(parents=True, exist_ok=True)
    (trash / "info").mkdir(parents=True, exist_ok=True)
    name, number = path.name, 1
    while (trash / "files" / name).exists() or (trash / "info" / f"{name}.trashinfo").exists():
        number += 1
        name = f"{path.stem} {number}{path.suffix}"
    info = trash / "info" / f"{name}.trashinfo"
    info.write_text(
        f"[Trash Info]\nPath={quote(str(path.resolve()))}\nDeletionDate={time.strftime('%Y-%m-%dT%H:%M:%S')}\n",
        encoding="utf-8")
    shutil.move(str(path), str(trash / "files" / name))


def _discard(path, forever):
    if not path.exists():
        return
    for attempt in range(10):
        try:
            return _delete(path, forever)
        except PermissionError:
            time.sleep(0.3)
    raise RuntimeError(f"{path.name} is open in another program. Close it and try again")


def _delete(path, forever):
    if not forever:
        (_windows_trash if os.name == "nt" else _linux_trash)(path)
    elif path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


def remove(project_id, what, forever):
    if what not in ("source", "exports", "project"):
        raise ValueError("Choose what to remove")
    if jobs.status(project_id)["busy"]:
        raise ValueError("Wait for the current task on this video to finish")
    project = store.load_project(project_id)
    if what in ("source", "project"):
        for file in source_files(project_id):
            _discard(file, forever)
    if what in ("exports", "project"):
        if project.get("remote"):
            from . import transfer
            transfer.forget(project_id)
        for file in export_files(project):
            _discard(file, forever)
        folder = pipeline.output_folder(project)
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()

        def forget(current):
            for clip in current["clips"]:
                clip.pop("file", None)
                clip.pop("thumb", None)

        store.update_project(project_id, forget)
    if what == "project":
        _discard(store.project_dir(project_id), forever)
    return overview()
