import datetime
import json
import re
import threading
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import paths, store

LOCK = threading.Lock()
WORKING = {"busy": False}
RECHECK = 600
KEEP = 24
PLATFORMS = ("youtube", "twitch", "kick")


def _file():
    return paths.data() / "creators.json"


def _load():
    return store.read_json(_file(), {"people": []})


def _save(state):
    store.write_json(_file(), state)


def _tail(text):
    return text.strip().strip("/").split("/")[-1].split("?")[0]


def clean_link(platform, text):
    text = (text or "").strip()
    if not text:
        return ""
    if platform == "youtube":
        match = re.search(r"youtube\.com/(@[\w.\-]+|channel/[\w\-]+|c/[\w.\-]+|user/[\w.\-]+)", text)
        if match:
            return f"https://www.youtube.com/{match[1]}"
        if re.fullmatch(r"UC[\w\-]{20,}", text):
            return f"https://www.youtube.com/channel/{text}"
        if re.fullmatch(r"@?[\w.\-]+", text):
            return f"https://www.youtube.com/@{text.lstrip('@')}"
    elif platform == "twitch":
        match = re.search(r"twitch\.tv/([\w]+)", text)
        name = match[1] if match else text.lstrip("@")
        if re.fullmatch(r"\w{2,25}", name):
            return f"https://www.twitch.tv/{name.lower()}"
    elif platform == "kick":
        match = re.search(r"kick\.com/([\w\-]+)", text)
        name = match[1] if match else text.lstrip("@")
        if re.fullmatch(r"[\w\-]{2,40}", name):
            return f"https://kick.com/{name.lower()}"
    raise ValueError(f"That is not a {platform.capitalize()} channel link or name")


def _flat(url, count):
    import yt_dlp

    options = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist", "playlistend": count,
               "skip_download": True, "socket_timeout": 20}
    with yt_dlp.YoutubeDL(options) as downloader:
        info = downloader.extract_info(url, download=False)
    return [e for e in (info or {}).get("entries") or [] if isinstance(e, dict)]


def _youtube(base):
    found = []
    for tab, kind in (("videos", "video"), ("streams", "stream")):
        try:
            entries = _flat(f"{base}/{tab}", KEEP)
        except Exception as error:
            if tab == "videos":
                raise
            print(f"Could not read past streams of {base}: {error}")
            continue
        for entry in entries:
            video = entry.get("id")
            if not video or not re.fullmatch(r"[\w\-]{11}", video):
                continue
            found.append({"id": f"yt:{video}", "platform": "youtube", "kind": kind, "title": entry.get("title") or "Untitled",
                          "url": f"https://www.youtube.com/watch?v={video}", "thumb": f"https://i.ytimg.com/vi/{video}/mqdefault.jpg",
                          "embed": f"https://www.youtube-nocookie.com/embed/{video}", "date": entry.get("timestamp") or entry.get("release_timestamp")})
    return found


def _twitch(base):
    found = []
    for entry in _flat(f"{base}/videos?filter=archives&sort=time", KEEP):
        video = str(entry.get("id") or "").lstrip("v")
        if not video.isdigit():
            continue
        thumbs = entry.get("thumbnails") or []
        thumb = (thumbs[-1].get("url") if thumbs else entry.get("thumbnail")) or ""
        found.append({"id": f"tw:{video}", "platform": "twitch", "kind": "video", "title": entry.get("title") or "Untitled",
                      "url": f"https://www.twitch.tv/videos/{video}", "thumb": thumb.replace("%{width}", "320").replace("%{height}", "180"),
                      "embed": video, "date": entry.get("timestamp")})
    return found


def _kick_api(slug):
    request = urllib.request.Request(f"https://kick.com/api/v2/channels/{slug}/videos",
                                     headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def _kick(base):
    slug = _tail(base)
    entries = []
    try:
        entries = _flat(f"{base}/videos", KEEP)
    except Exception as error:
        print(f"yt-dlp could not list Kick videos, trying the Kick site: {error}")
    found = []
    for entry in entries:
        video = entry.get("id")
        if video:
            found.append({"id": f"kk:{video}", "platform": "kick", "kind": "video", "title": entry.get("title") or "Untitled",
                          "url": clean_url(entry.get("url")) or f"https://kick.com/{slug}/videos/{video}", "thumb": entry.get("thumbnail") or "",
                          "embed": "", "date": entry.get("timestamp")})
    if found:
        return found
    for item in _kick_api(slug)[:KEEP]:
        video = (item.get("video") or {}).get("uuid") or item.get("uuid")
        if not video:
            continue
        thumb = (item.get("thumbnail") or {}).get("src") if isinstance(item.get("thumbnail"), dict) else item.get("thumbnail")
        found.append({"id": f"kk:{video}", "platform": "kick", "kind": "video", "title": item.get("session_title") or "Untitled",
                      "url": f"https://kick.com/{slug}/videos/{video}", "thumb": thumb or "", "embed": "",
                      "date": _stamp(item.get("start_time") or item.get("created_at"))})
    return found


READERS = {"youtube": _youtube, "twitch": _twitch, "kick": _kick}


def clean_url(url):
    """yt-dlp hides notes for itself after a # in some links. People should only ever see the real address."""
    return str(url or "").split("#__youtubedl_smuggle", 1)[0]


def _merge(old, fresh):
    # A list from the site often has no dates, so a date found earlier is kept.
    dates = {v["id"]: v["date"] for v in old if v.get("date")}
    fresh = [{**v, "date": v.get("date") or dates.get(v["id"])} for v in fresh]
    known = {v["id"] for v in fresh}
    merged = fresh + [v for v in old if v["id"] not in known]
    return merged[:KEEP * 3]


def _stamp(value):
    """Turns what a site says about when something was published into seconds, or None."""
    if isinstance(value, (int, float)) and value > 0:
        return int(value)
    text = str(value or "").strip()
    try:
        if re.fullmatch(r"\d{8}", text):
            return int(datetime.datetime.strptime(text, "%Y%m%d").replace(hour=12, tzinfo=datetime.timezone.utc).timestamp())
        if text:
            return int(datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp())
    except ValueError:
        pass
    return None


def _date_of(url):
    """Asks the site for one video's publish date. The channel lists on YouTube and Twitch leave it out."""
    import yt_dlp

    options = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True,
               "ignore_no_formats_error": True, "socket_timeout": 20}
    with yt_dlp.YoutubeDL(options) as downloader:
        info = downloader.extract_info(url, download=False, process=False) or {}
    return _stamp(info.get("timestamp") or info.get("release_timestamp") or info.get("upload_date"))


DATE_OF = _date_of
DATES_PER_CHECK = 40


def _fill_dates(videos):
    """Looks up the missing dates a few at a time, newest first. Once found, a date is kept for good."""
    missing = [v for v in videos if not v.get("date")][:DATES_PER_CHECK]
    if not missing:
        return videos

    def look(video):
        try:
            return DATE_OF(video["url"])
        except Exception as error:
            print(f"Could not find the date of {video['url']}: {str(error).splitlines()[0][:120] if str(error) else 'unknown error'}")
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        for video, date in zip(missing, pool.map(look, missing)):
            if date:
                video["date"] = date
    return videos


def _refresh_person(person, force, readers):
    now = time.time()
    if not force and now - person.get("checked", 0) < RECHECK:
        # Not time to look at the channels again, but dates that are still missing can be found now.
        if any(not v.get("date") for v in person.get("videos", [])):
            person["videos"] = _fill_dates(person["videos"])
        return
    person.setdefault("errors", {})
    person.setdefault("seen", [])
    person.setdefault("baselined", [])
    for platform, link in (person.get("links") or {}).items():
        if not link:
            continue
        try:
            fresh = readers[platform](link)
        except Exception as error:
            person["errors"][platform] = str(error).splitlines()[0][:160] if str(error) else "Could not be checked"
            continue
        person["errors"].pop(platform, None)
        person["videos"] = _fill_dates(_merge(person.get("videos", []), fresh))
        if platform not in person["baselined"]:
            person["seen"] = list({*person["seen"], *(v["id"] for v in fresh)})
            person["baselined"].append(platform)
    person["checked"] = now


def refresh(force=False, readers=None, person_id=None):
    readers = readers or READERS
    with LOCK:
        state = _load()
        targets = [p for p in state["people"] if person_id in (None, p["id"])]
    for person in targets:
        copy = json.loads(json.dumps(person))
        _refresh_person(copy, force, readers)
        with LOCK:
            state = _load()
            for index, current in enumerate(state["people"]):
                if current["id"] == person["id"]:
                    copy["seen"] = list({*copy.get("seen", []), *current.get("seen", [])})
                    copy["links"], copy["name"] = current["links"], current["name"]
                    state["people"][index] = copy
            _save(state)


def start_refresh(force=False, person_id=None, readers=None):
    if WORKING["busy"]:
        return

    def work():
        try:
            refresh(force, readers, person_id)
        except Exception as error:
            print(f"Could not check creators: {error}")
        finally:
            WORKING["busy"] = False

    WORKING["busy"] = True
    threading.Thread(target=work, daemon=True).start()


def view():
    people = []
    for person in _load()["people"]:
        seen = set(person.get("seen", []))
        stored = person.get("videos", [])
        if any(v.get("date") for v in stored):
            stored = sorted(stored, key=lambda v: -(v.get("date") or 0))
        videos = [{**v, "url": clean_url(v.get("url")), "new": v["id"] not in seen} for v in stored]
        people.append({"id": person["id"], "name": person["name"], "links": person["links"], "videos": videos,
                       "new": sum(1 for v in videos if v["new"]), "errors": person.get("errors", {}),
                       "checked": person.get("checked", 0)})
    return {"people": people, "refreshing": WORKING["busy"]}


def save(body):
    name = re.sub(r"\s+", " ", str(body.get("name") or "")).strip()[:60]
    if not name:
        raise ValueError("Give this person a name")
    links = {p: clean_link(p, (body.get("links") or {}).get(p)) for p in PLATFORMS}
    if not any(links.values()):
        raise ValueError("Add at least one channel: YouTube, Twitch or Kick")
    with LOCK:
        state = _load()
        person = next((p for p in state["people"] if p["id"] == body.get("id")), None)
        if not person:
            person = {"id": uuid.uuid4().hex[:10], "name": name, "links": links, "videos": [], "seen": [], "baselined": [], "checked": 0}
            state["people"].append(person)
        else:
            for platform in PLATFORMS:
                if links[platform] != person["links"].get(platform):
                    person["videos"] = [v for v in person["videos"] if v["platform"] != platform]
                    person["baselined"] = [b for b in person.get("baselined", []) if b != platform]
            person["name"], person["links"], person["checked"] = name, links, 0
        _save(state)
    start_refresh(True, person["id"])


def remove(person_id):
    with LOCK:
        state = _load()
        state["people"] = [p for p in state["people"] if p["id"] != person_id]
        _save(state)


def mark_seen(person_id, video_id):
    with LOCK:
        state = _load()
        for person in state["people"]:
            if person["id"] == person_id and video_id not in person.setdefault("seen", []):
                person["seen"].append(video_id)
        _save(state)
