import json
import subprocess
import threading

from .paths import DATA

REPOSITORY = "https://github.com/wyzowl/sfx-kit"
FOLDER = DATA / "sfx"
_lock = threading.Lock()


def installed():
    return (FOLDER / "sounds.json").is_file()


def install(report):
    with _lock:
        if installed():
            return
        report("Downloading sound effects (one time, about 120 MB)")
        subprocess.run(["git", "clone", "--depth", "1", REPOSITORY, str(FOLDER)], check=True)


def catalog():
    if not installed():
        return []
    data = json.loads((FOLDER / "sounds.json").read_text(encoding="utf-8"))
    return [
        {"id": s["id"], "name": s["name"], "file": s["file"], "sync": s["sync"]["at"],
         "category": s["file"].split("/")[1].replace("-", " ")}
        for s in data["sounds"]
    ]


def find(sound_id):
    for sound in catalog():
        if sound["id"] == sound_id:
            path = (FOLDER / sound["file"]).resolve()
            if FOLDER.resolve() in path.parents and path.is_file():
                return path, sound["sync"]
    return None


def placements(style, extra, ranges, segments):
    from .cuts import shift

    if not style["enabled"]:
        return []
    moments = []
    if style["intro"]:
        moments.append((style["intro"], 0.0))
    if style["transition"]:
        position, last = 0.0, -10.0
        for start, end in segments[:-1]:
            position += end - start
            if position - last >= 1.5:
                moments.append((style["transition"], position))
                last = position
    moments += [(item["id"], shift(float(item["at"]), ranges)) for item in extra or []]
    result = []
    for sound_id, moment in moments:
        found = find(sound_id)
        if found:
            result.append((found[0], moment - found[1]))
    return result
