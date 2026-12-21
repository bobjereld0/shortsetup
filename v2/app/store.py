import json
import os
import re
import threading
import uuid

from . import paths, vault

LOCK = threading.RLock()

DEFAULT_SETTINGS = {
    "gemini_model": "gemini-3.1-flash-lite",
    "whisper_model": "small",
    "cpu_percent": 80,
    "auto_start": False,
    "auto_update": True,
    "lan": {"enabled": False, "hash": ""},
    "helper": {"enabled": False, "key": "", "name": "", "storage": True, "processing": True, "cpu": True, "ram": True, "gpu": True},
    "helpers": [],
    "storage": {"device": "", "drive": ""},
    "keys": [],
    "share_keys": True,
    "youtube_client": None,
    "accounts": [],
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
    "sfx": {"enabled": True, "intro": "", "volume": 0},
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


def _secrets(config, change):
    """Applies change (seal or reveal) to every secret inside a settings dict."""
    for item in config.get("keys") or []:
        item["key"] = change(item.get("key", ""))
    for item in config.get("accounts") or []:
        item["token"] = change(item.get("token", ""))
    if config.get("helper"):
        config["helper"]["key"] = change(config["helper"].get("key", ""))
    for item in config.get("helpers") or []:
        item["key"] = change(item.get("key", ""))
    if config.get("youtube_client"):
        config["youtube_client"]["secret"] = change(config["youtube_client"].get("secret", ""))
    return config


def _migrate(raw):
    """Moves the single Gemini key and YouTube token of older versions into the new lists."""
    raw = dict(raw)
    if raw.get("gemini_key"):
        raw.setdefault("keys", []).append({
            "id": uuid.uuid4().hex[:8], "provider": "gemini", "label": "Gemini", "key": raw["gemini_key"],
            "model": raw.get("gemini_model") or DEFAULT_SETTINGS["gemini_model"], "base_url": ""})
    if raw.get("youtube_token"):
        raw.setdefault("accounts", []).append({
            "id": "legacy", "title": raw.get("youtube_channel") or "YouTube", "token": raw["youtube_token"]})
    for old in ("gemini_key", "youtube_token", "youtube_channel"):
        raw.pop(old, None)
    return raw


def _settings_file(user_id=None):
    return paths.data(user_id) / "settings.json"


def settings(user_id=None):
    raw = read_json(_settings_file(user_id), {})
    if any(key in raw for key in ("gemini_key", "youtube_token", "youtube_channel")):
        with LOCK:
            raw = _migrate(raw)
            write_json(_settings_file(user_id), _secrets(json.loads(json.dumps({**DEFAULT_SETTINGS, **raw})), vault.seal))
    merged = json.loads(json.dumps({**DEFAULT_SETTINGS, **raw}))
    return _secrets(merged, vault.reveal)


def save_settings(changes, user_id=None):
    with LOCK:
        merged = {**settings(user_id), **changes}
        write_json(_settings_file(user_id), _secrets(json.loads(json.dumps(merged)), vault.seal))


def seal_all():
    """Encrypts anything that an older version saved in plain text."""
    for folder in [paths.DATA, *sorted((paths.DATA / "users").glob("*"))]:
        user_id = paths.OWNER if folder == paths.DATA else folder.name
        if (folder / "settings.json").exists():
            save_settings({}, user_id)


def presets():
    return {name: complete(style) for name, style in read_json(paths.data() / "presets.json", {}).items()}


def save_preset(name, style):
    with LOCK:
        items = presets()
        if style is None:
            items.pop(name, None)
        else:
            items[name] = style
        write_json(paths.data() / "presets.json", items)
        return items


def project_dir(project_id):
    if not re.fullmatch(r"[0-9a-f]{12}", project_id or ""):
        raise ValueError("Unknown project")
    return paths.projects() / project_id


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
        "channel": "",
        "people": [],
        "duration": 0,
        "clips": [],
        "pool": [],
        "style": json.loads(json.dumps(DEFAULT_STYLE)),
    }
    save_project(project)
    return project


def project_ids():
    folder = paths.projects()
    return [f.parent.name for f in folder.glob("*/project.json")] if folder.exists() else []


def list_projects():
    folder = paths.projects()
    if not folder.exists():
        return []
    files = sorted(folder.glob("*/project.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    items = [read_json(f, None) for f in files[:12]]
    return [{"id": p["id"], "title": p["title"]} for p in items if p]
