import json
import os
import re
import threading
import uuid

from .paths import DATA, PROJECTS

LOCK = threading.RLock()

DEFAULT_SETTINGS = {
    "gemini_key": "",
    "gemini_model": "gemini-3.1-flash-lite",
    "whisper_model": "small",
    "youtube_client": None,
    "youtube_token": None,
    "youtube_channel": "",
}

DEFAULT_STYLE = {
    "layout": "fill",
    "split": 0.38,
    "boxes": {
        "fill": {"x": 0.342, "y": 0.0, "w": 0.316, "h": 1.0},
        "top": {"x": 0.02, "y": 0.04, "w": 0.26, "h": 0.32},
        "bottom": {"x": 0.26, "y": 0.0, "w": 0.49, "h": 1.0},
        "full": {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0},
    },
    "captions": {
        "enabled": True,
        "y": 0.68,
        "size": 96,
        "font": "Arial Black",
        "color": "#ffffff",
        "highlight": "#ffd400",
        "uppercase": True,
        "words": 3,
    },
    "cuts": {"enabled": True, "gap": 0.7},
    "sfx": {"enabled": True, "transition": "whoosh-fast-soft", "intro": "", "volume": 0},
}


def complete(style):
    if style is None:
        return None
    return {**DEFAULT_STYLE, **style,
            **{key: {**DEFAULT_STYLE[key], **style.get(key, {})} for key in ("captions", "cuts", "sfx", "boxes")}}


def read_json(path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


def settings():
    return {**DEFAULT_SETTINGS, **read_json(DATA / "settings.json", {})}


def save_settings(changes):
    with LOCK:
        write_json(DATA / "settings.json", {**settings(), **changes})


def presets():
    return {name: complete(style) for name, style in read_json(DATA / "presets.json", {}).items()}


def save_preset(name, style):
    with LOCK:
        items = presets()
        if style is None:
            items.pop(name, None)
        else:
            items[name] = style
        write_json(DATA / "presets.json", items)
        return items


def project_dir(project_id):
    if not re.fullmatch(r"[0-9a-f]{12}", project_id or ""):
        raise ValueError("Unknown project")
    return PROJECTS / project_id


def load_project(project_id):
    with LOCK:
        project = read_json(project_dir(project_id) / "project.json", None)
    if project is None:
        raise ValueError("Unknown project")
    project["style"] = complete(project["style"])
    for clip in project["clips"]:
        clip["style"] = complete(clip["style"])
    return project


def save_project(project):
    write_json(project_dir(project["id"]) / "project.json", project)


def update_project(project_id, change):
    with LOCK:
        project = load_project(project_id)
        change(project)
        save_project(project)
        return project


def new_project(source, wanted, minimum, maximum):
    project = {
        "id": uuid.uuid4().hex[:12],
        "source": source,
        "title": source,
        "wanted": wanted,
        "length": [minimum, maximum],
        "ready": False,
        "duration": 0,
        "clips": [],
        "pool": [],
        "style": json.loads(json.dumps(DEFAULT_STYLE)),
    }
    save_project(project)
    return project


def list_projects():
    if not PROJECTS.exists():
        return []
    files = sorted(PROJECTS.glob("*/project.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    items = [read_json(f, None) for f in files[:12]]
    return [{"id": p["id"], "title": p["title"]} for p in items if p]
