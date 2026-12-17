import json
import re
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import jobs, library, pipeline, sfx, store, updater, voice, youtube
from .paths import WEB

MAX_BODY = 5_000_000
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".mp4": "video/mp4",
         ".jpg": "image/jpeg", ".wav": "audio/wav"}


def public_settings():
    config = store.settings()
    return {
        "has_key": bool(config["gemini_key"]),
        "gemini_model": config["gemini_model"],
        "whisper_model": config["whisper_model"],
        "has_client": bool(config["youtube_client"]),
        "channel": config["youtube_channel"] if config["youtube_token"] else "",
    }


def project_view(project_id):
    project = store.load_project(project_id)
    for clip in project["clips"]:
        if clip["status"] == "kept":
            clip["lines"] = pipeline.words_for(project, clip)
            clip["cuts"] = pipeline.cut_ranges(project, clip)
    has_source = (store.project_dir(project_id) / "source.mp4").exists()
    return {**project, "has_source": has_source, "job": jobs.status(project_id)}


def clamp(value, low, high):
    return max(low, min(high, int(value)))


def create(body):
    source = str(body["source"]).strip()
    if not source:
        raise ValueError("Paste a video link first")
    if not store.settings()["gemini_key"]:
        raise ValueError("Add your Gemini API key in Settings first")
    minimum = clamp(body.get("min", 20), 5, 170)
    maximum = clamp(body.get("max", 60), minimum + 5, 180)
    project = store.new_project(source, clamp(body.get("wanted", 3), 1, 30), minimum, maximum)
    jobs.start(project["id"], lambda report: pipeline.prepare(project["id"], report))
    return project_view(project["id"])


def change_clip(project_id, clip_id, body):
    def apply(project):
        clip = next(c for c in project["clips"] if c["id"] == clip_id)
        if body.get("status") in ("pending", "kept", "rejected"):
            clip["status"] = body["status"]
        if "start" in body or "end" in body:
            start = max(0, float(body.get("start", clip["start"])))
            end = min(project["duration"], float(body.get("end", clip["end"])))
            if 3 <= end - start <= 180:
                moved = start - clip["start"]
                clip["sounds"] = [{**s, "at": s["at"] - moved} for s in clip.get("sounds") or []
                                  if 0 <= s["at"] - moved <= end - start]
                clip["restored"] = [point - moved for point in clip.get("restored") or []]
                clip["voice"] = voice.merge([[a - moved, b - moved] for a, b in clip.get("voice") or []], end - start)
                pipeline.retime(project, clip, round(start, 2), round(end, 2))
        if "voice" in body:
            clip["voice"] = voice.merge(body["voice"], clip["end"] - clip["start"])
        for key in ("style", "words", "post", "sounds", "restored"):
            if key in body:
                clip[key] = store.complete(body[key]) if key == "style" else body[key]
        if {"start", "end", "style", "words", "sounds", "restored", "voice"} & body.keys():
            clip.pop("file", None)
        pipeline.fill_slots(project)

    project = store.update_project(project_id, apply)
    if body.get("status") == "rejected" and len(pipeline.active(project)) < project["wanted"]:
        if not jobs.status(project_id)["busy"]:
            jobs.start(project_id, lambda report: pipeline.top_up(project_id, report))
    return project_view(project_id)


def project_action(project_id, action, body):
    if action == "style":
        def apply(project):
            project["style"] = store.complete(body["style"])
            for clip in project["clips"]:
                clip.pop("file", None)
        store.update_project(project_id, apply)
    elif action == "retry":
        ready = store.load_project(project_id)["ready"]
        has_source = (store.project_dir(project_id) / "source.mp4").exists()
        work = pipeline.top_up if ready and has_source else pipeline.prepare
        jobs.start(project_id, lambda report: work(project_id, report))
    elif action == "export":
        jobs.start(project_id, lambda report: pipeline.export_all(project_id, report))
    elif action == "thumbnail":
        if jobs.status(project_id)["busy"]:
            raise ValueError("Wait for the current task to finish")
        pipeline.make_thumbnail(project_id, body["clip"], body.get("another") is True, body.get("text"))
    elif action == "publish":
        if body.get("privacy") not in ("private", "unlisted", "public"):
            raise ValueError("Choose who can see the videos")
        jobs.start(project_id, lambda report: pipeline.publish(project_id, body, report))
    elif action == "reveal":
        return {"folder": pipeline.reveal(store.load_project(project_id))}
    else:
        raise ValueError("Unknown action")
    return project_view(project_id)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def local_host(self):
        port = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def reply(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_file(self, path):
        size = path.stat().st_size
        start, end = 0, size - 1
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if match and any(match.groups()):
            if match[1]:
                start = int(match[1])
                end = min(int(match[2]), end) if match[2] else end
            else:
                start = max(0, size - int(match[2]))
            if start > end:
                return self.reply(416, {"error": "Bad range"})
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", TYPES.get(path.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        position = start
        while position <= end:
            try:
                with path.open("rb") as file:
                    file.seek(position)
                    chunk = file.read(min(262144, end - position + 1))
            except OSError:
                chunk = b""
            if not chunk:
                self.close_connection = True
                break
            self.wfile.write(chunk)
            position += len(chunk)

    def do_GET(self):
        if not self.local_host():
            return self.reply(403, {"error": "Forbidden"})
        url = urlsplit(self.path)
        parts = url.path.strip("/").split("/")
        try:
            if url.path == "/oauth/callback":
                query = parse_qs(url.query)
                if "code" not in query:
                    raise ValueError("Sign-in was cancelled")
                youtube.finish_sign_in(query["state"][0], query["code"][0])
                page = b"<!doctype html><meta charset=utf-8><p>YouTube connected. You can close this tab."
                return self.reply(200, page, "text/html; charset=utf-8")
            if url.path == "/api/home":
                return self.reply(200, {"settings": public_settings(), "projects": store.list_projects(),
                                        "presets": store.presets()})
            if url.path == "/api/sfx":
                return self.reply(200, {"sounds": sfx.catalog(), "job": jobs.status("sfx")})
            if url.path == "/api/update":
                return self.reply(200, updater.check())
            if parts[0] == "sfx" and len(parts) == 2:
                found = sfx.find(parts[1])
                return self.send_file(found[0]) if found else self.reply(404, {"error": "Not found"})
            if parts[0] == "voice" and len(parts) == 3:
                folder = store.project_dir(parts[1])
                clip = next((c for c in store.load_project(parts[1])["clips"] if c["id"] == parts[2]), None)
                if not clip:
                    return self.reply(404, {"error": "Not found"})
                return self.send_file(voice.preview(folder / "source.mp4", clip, folder))
            if parts[0] == "thumb" and len(parts) == 3:
                clips = store.load_project(parts[1])["clips"]
                image = next((c.get("thumb") for c in clips if c["id"] == parts[2]), None)
                if not image or not Path(image["file"]).is_file():
                    return self.reply(404, {"error": "Not found"})
                return self.send_file(Path(image["file"]))
            if parts[0] == "files" and len(parts) == 3:
                path = library.locate(parts[1], unquote(parts[2]))
                return self.send_file(path) if path else self.reply(404, {"error": "Not found"})
            if url.path == "/api/library":
                return self.reply(200, library.overview())
            if parts[:2] == ["api", "projects"] and len(parts) == 3:
                return self.reply(200, project_view(parts[2]))
            if parts[0] == "media" and len(parts) == 2:
                return self.send_file(store.project_dir(parts[1]) / "source.mp4")
            path = (WEB / (url.path.lstrip("/") or "index.html")).resolve()
            if WEB.resolve() in path.parents and path.is_file():
                return self.send_file(path)
            self.reply(404, {"error": "Not found"})
        except (ConnectionError, TimeoutError):
            pass
        except (ValueError, KeyError, RuntimeError, OSError, subprocess.SubprocessError) as error:
            self.reply(400, {"error": str(error)})

    def do_POST(self):
        origin = self.headers.get("Origin")
        length = int(self.headers.get("Content-Length") or 0)
        if (not self.local_host() or self.headers.get("Content-Type") != "application/json"
                or (origin and urlsplit(origin).netloc != self.headers.get("Host")) or length > MAX_BODY):
            self.close_connection = True
            return self.reply(403, {"error": "Forbidden"})
        parts = urlsplit(self.path).path.strip("/").split("/")
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            self.reply(200, self.route(parts, body))
        except StopIteration:
            self.reply(400, {"error": "That clip no longer exists"})
        except (ValueError, KeyError, TypeError, RuntimeError, OSError) as error:
            self.reply(400, {"error": str(error)})

    def route(self, parts, body):
        if parts == ["api", "settings"]:
            changes = {k: str(body[k]).strip() for k in ("gemini_key", "gemini_model", "whisper_model") if body.get(k)}
            if changes.get("whisper_model") not in (None, "base", "small", "medium"):
                raise ValueError("Unknown speech model")
            store.save_settings(changes)
            if body.get("client_file"):
                youtube.set_client(body["client_file"])
            return public_settings()
        if parts == ["api", "youtube", "connect"]:
            port = self.server.server_address[1]
            return {"url": youtube.sign_in_url(f"http://127.0.0.1:{port}/oauth/callback")}
        if parts == ["api", "presets"]:
            name = str(body["name"]).strip()[:40]
            if not name:
                raise ValueError("Name the preset")
            return store.save_preset(name, body.get("style"))
        if parts == ["api", "update"]:
            return updater.apply()
        if parts == ["api", "sfx"]:
            if not jobs.status("sfx")["busy"]:
                jobs.start("sfx", sfx.install)
            return {"job": jobs.status("sfx")}
        if parts == ["api", "projects"]:
            return create(body)
        if len(parts) == 4 and parts[:2] == ["api", "library"] and parts[3] == "show":
            return library.show(parts[2], body.get("name"))
        if len(parts) == 3 and parts[:2] == ["api", "library"]:
            return library.remove(parts[2], body.get("what"), body.get("forever") is True)
        if len(parts) == 4 and parts[:2] == ["api", "projects"]:
            return project_action(parts[2], parts[3], body)
        if len(parts) == 5 and parts[3] == "clips":
            return change_clip(parts[2], parts[4], body)
        raise ValueError("Unknown request")


def serve(port):
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
