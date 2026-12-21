import html
import json
import os
import re
import ssl
import subprocess
import sys
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import ai, ai_edit, creators, helpers, jobs, lan, library, logs, motion, notify, paths, pipeline, preview, profiles, resources, sfx, store, transfer, updater, voice, waveform, work, youtube
from .paths import WEB

MAX_BODY = 5_000_000
SLICE = 8_000_000
PRESENT = 70
presence = {"heard": 0.0, "reopen": 0}
LOCAL_PORT = 8756
LAN_PORT = int(os.getenv("SHORTS_LAN_PORT", "8757"))
COOKIE = "ss_session"
PUBLIC = {"/login.html", "/js/login.js", "/style.css", "/favicon.svg"}
_lan_server = None
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".mp4": "video/mp4",
         ".jpg": "image/jpeg", ".wav": "audio/wav"}


def lan_view():
    config = store.settings(paths.OWNER)["lan"]
    return {"enabled": config["enabled"], "has_password": bool(config["hash"]), "running": _lan_server is not None,
            "urls": [f"https://{ip}:{LAN_PORT}" for ip in lan.addresses()], "people": profiles.names()}


def public_settings():
    config = store.settings()
    owner = paths.user() == paths.OWNER
    return {
        "user": {"name": profiles.name_of(paths.user()), "owner": owner},
        "keys": ai.status(),
        "providers": ai.PROVIDERS,
        "has_keys": ai.has_keys(),
        "share_keys": config["share_keys"] if owner else None,
        "whisper_model": config["whisper_model"],
        "auto_start": bool(config["auto_start"]),
        "auto_update": bool(config.get("auto_update", True)),
        "stale": updater.stale(),
        "has_client": bool(youtube.client()),
        "client_bundled": youtube.bundled() is not None and not config["youtube_client"],
        "accounts": youtube.accounts(),
        "limits": {**resources.info(), "percent": config["cpu_percent"]} if owner else None,
        "lan": lan_view() if owner else None,
    }


def project_view(project_id):
    project = store.load_project(project_id)
    for clip in project["clips"]:
        if clip["status"] == "kept":
            clip["lines"] = pipeline.words_for(project, clip)
            clip["cuts"] = pipeline.cut_ranges(project, clip)
            clip["moves"] = motion.clean(clip.get("moves"), clip["end"] - clip["start"])
            clip["post_dirty"] = bool(clip.get("url") and clip.get("post") and not pipeline.same_post(clip))
            clip["post_unknown"] = bool(clip.get("url") and "published" not in clip)
    has_source = (store.project_dir(project_id) / "source.mp4").exists()
    return {**project, "has_source": has_source, "job": jobs.status(project_id)}


READY = ("input", "Your clips are ready", "review them and keep the ones you like")


def clamp(value, low, high):
    return max(low, min(high, int(value)))


def discard_unfinished(project_id):
    """A video that was cancelled before it was ready has nothing worth keeping."""
    if not store.load_project(project_id)["ready"]:
        library.remove(project_id, "project", True)


def create(body):
    source = str(body["source"]).strip()
    source = source.split("#__youtubedl_smuggle", 1)[0]
    if not source:
        raise ValueError("Paste a video link first")
    if paths.user() != paths.OWNER and urlsplit(source).scheme not in ("http", "https"):
        raise ValueError("Paste a video link. File paths only work on the host computer")
    if not ai.has_keys():
        raise ValueError("Add an API key in Settings first")
    minimum = clamp(body.get("min", 20), 5, 170)
    maximum = clamp(body.get("max", 60), minimum + 5, 180)
    project = store.new_project(source, clamp(body.get("wanted", 3), 1, 30), minimum, maximum)
    jobs.start(project["id"], lambda report: pipeline.prepare(project["id"], report), heavy=True, finished=READY,
               on_cancel=lambda: discard_unfinished(project["id"]))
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
                clip["moves"] = motion.clean([{**m, "at": m["at"] - moved, "end": m["end"] - moved}
                                              for m in clip.get("moves") or [] if m["end"] - moved > 0], end - start)
                pipeline.retime(project, clip, round(start, 2), round(end, 2))
        if "voice" in body:
            clip["voice"] = voice.merge(body["voice"], clip["end"] - clip["start"])
        if "moves" in body:
            clip["moves"] = motion.clean(body["moves"], clip["end"] - clip["start"])
        for key in ("style", "words", "post", "sounds", "restored"):
            if key in body:
                clip[key] = store.complete(body[key]) if key == "style" else body[key]
        if {"start", "end", "style", "words", "sounds", "restored", "voice", "moves"} & body.keys():
            clip.pop("file", None)
        pipeline.fill_slots(project)

    project = store.update_project(project_id, apply)
    if "post" in body:
        try:
            pipeline.rename_exports(project_id)
        except OSError as error:
            print(f"Could not rename the exported files yet: {error}")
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
        if ready and has_source:
            jobs.start(project_id, lambda report: pipeline.top_up(project_id, report))
        else:
            jobs.start(project_id, lambda report: pipeline.prepare(project_id, report), heavy=True, finished=READY,
                       on_cancel=lambda: discard_unfinished(project_id))
    elif action == "wanted":
        wanted = clamp(body.get("wanted", 3), 1, 30)

        def change(current):
            current["wanted"], current["note"] = wanted, ""
            pipeline.fill_slots(current)

        project = store.update_project(project_id, change)
        # Clips already found are never thrown away. The new number decides how many more to look for.
        if (len(pipeline.active(project)) < wanted and project["ready"] and not jobs.status(project_id)["busy"]
                and (store.project_dir(project_id) / "source.mp4").exists()):
            jobs.start(project_id, lambda report: pipeline.top_up(project_id, report))
    elif action == "export":
        jobs.start(project_id, lambda report: pipeline.export_all(project_id, report), heavy=True,
                   finished=("input", "Your clips are exported", "check the thumbnails and posts, then publish"))
    elif action == "thumbnail":
        if jobs.status(project_id)["busy"]:
            raise ValueError("Wait for the current task to finish")
        pipeline.make_thumbnail(project_id, body["clip"], body.get("another") is True, body.get("text"))
    elif action == "publish":
        if body.get("privacy") not in ("private", "unlisted", "public"):
            raise ValueError("Choose who can see the videos")
        jobs.start(project_id, lambda report: pipeline.publish(project_id, body, report), cancellable=False,
                   finished=("done", "Published to YouTube", "all selected clips are uploaded"))
    elif action == "publish-queue":
        pipeline.run_queues(project_id)
    elif action == "queue-cancel":
        store.update_project(project_id, lambda p: p.pop("queue", None))
    elif action == "ai-edit":
        ids = [str(i) for i in body["clips"]] if isinstance(body.get("clips"), list) else None
        jobs.start(project_id, lambda report: ai_edit.edit(project_id, ids, report), heavy=True,
                   finished=("input", "AI edit finished", "check the camera moves and sounds, then export"))
    elif action == "people":
        names = []
        for name in body.get("people") or []:
            name = re.sub(r"\s+", " ", str(name)).strip(" @#,")[:40]
            if name and name.lower() not in (n.lower() for n in names):
                names.append(name)
        store.update_project(project_id, lambda p: p.update(people=names[:8]))
    elif action == "rewrite-posts":
        jobs.start(project_id, lambda report: pipeline.rewrite_posts(project_id, report),
                   finished=("input", "New titles and descriptions are ready", "read them before you publish"))
    elif action == "update-posts":
        ids = [str(i) for i in body.get("clips") or []]
        jobs.start(project_id, lambda report: pipeline.publish(
            project_id, {"clips": ids, "update": True, "schedule": {}, "for_kids": False, "privacy": "private",
                         "account": body.get("account")}, report), cancellable=False,
                   finished=("done", "YouTube updated", "the titles and descriptions now match"))
    elif action == "cancel":
        if not jobs.cancel(project_id):
            raise ValueError("Nothing is running")
        if not (store.project_dir(project_id) / "project.json").exists():
            return {"gone": True}
    elif action == "reveal":
        if paths.user() != paths.OWNER:
            raise PermissionError("Only the host computer can open its folders")
        return {"folder": pipeline.reveal(store.load_project(project_id))}
    else:
        raise ValueError("Unknown action")
    return project_view(project_id)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 120

    def log_message(self, *args):
        pass

    def secure(self):
        return getattr(self.server, "secure", False)

    def host_ok(self):
        header = self.headers.get("Host", "")
        port = self.server.server_address[1]
        if self.secure():
            return lan.host_allowed(header, port)
        return header in (f"127.0.0.1:{port}", f"localhost:{port}")

    def session_token(self):
        try:
            morsel = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
        except Exception:
            return ""
        return morsel.value if morsel else ""

    def identify(self, path):
        """Chooses whose data this request may touch. Returns False when it has already been answered."""
        if not self.secure():
            paths.use(paths.OWNER)
            return True
        key = self.headers.get("X-Helper-Key")
        if key and path.startswith("/api/helper/"):
            if helpers.authorized(key):
                paths.use(paths.OWNER)
                return True
            self.reply(403, {"error": "Not allowed"})
            return False
        user = lan.user_for(self.session_token())
        if user:
            paths.use(user)
            return True
        paths.use("anonymous")
        if path in PUBLIC or path == "/api/login":
            return True
        if path.startswith("/api/"):
            self.reply(401, {"error": "Sign in first", "login": True})
        else:
            self.send_response(302)
            self.send_header("Location", "/login.html")
            self.send_header("Content-Length", "0")
            self.end_headers()
        return False

    def helper_only(self):
        if not helpers.authorized(self.headers.get("X-Helper-Key", "")):
            raise PermissionError("Not allowed")

    def owner_only(self):
        if paths.user() != paths.OWNER:
            raise PermissionError("Only the host can do this")

    def reply(self, status, body, kind="application/json", headers=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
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
            end = min(end, start + SLICE - 1)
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
        if not self.host_ok():
            return self.reply(403, {"error": "Forbidden"})
        url = urlsplit(self.path)
        if not self.identify(url.path):
            return
        parts = url.path.strip("/").split("/")
        try:
            if url.path == "/oauth/callback" and not self.secure():
                query = parse_qs(url.query)
                if "code" not in query or "state" not in query:
                    raise ValueError("Sign-in was cancelled")
                title = youtube.finish_sign_in(query["state"][0], query["code"][0])
                page = (f"<!doctype html><meta charset=utf-8><title>Connected</title>"
                        f"<p>YouTube connected to {html.escape(title)}. You can close this tab.").encode()
                return self.reply(200, page, "text/html; charset=utf-8")
            if url.path == "/api/pulse":
                return self.reply(200, self.pulse(parse_qs(url.query)))
            if url.path == "/api/logs":
                self.owner_only()
                return self.reply(200, logs.read(int(parse_qs(url.query).get("after", ["-1"])[0])))
            if url.path == "/api/home":
                return self.reply(200, {"settings": public_settings(), "projects": store.list_projects(),
                                        "presets": store.presets()})
            if parts == ["api", "helper", "file"]:
                self.helper_only()
                query = parse_qs(url.query)
                return self.send_file(helpers.stored_path(query["drive"][0], query["folder"][0], query["name"][0]))
            if parts[:2] == ["api", "helper"]:
                self.helper_only()
                return self.reply(200, helpers.serve(parts, {k: v[0] for k, v in parse_qs(url.query).items()}))
            if url.path == "/api/drives":
                self.owner_only()
                return self.reply(200, self.drive_view())
            if url.path == "/api/remote/file":
                self.owner_only()
                return self.relay(parse_qs(url.query))
            if url.path == "/api/helpers":
                self.owner_only()
                return self.reply(200, self.helper_view())
            if url.path == "/api/creators":
                return self.reply(200, creators.view())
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
            if parts[0] == "preview" and len(parts) == 3:
                start, end = (int(v) / 1000 for v in parts[2].removesuffix(".mp4").split("-"))
                return self.send_file(preview.clip_file(parts[1], start, end)[0])
            if parts[:2] == ["api", "waveform"] and len(parts) == 4:
                start, end = (float(v) for v in parts[3].split("-"))
                return self.reply(200, {"peaks": waveform.peaks(parts[2], start, end)})
            if parts[:2] == ["api", "preview"] and len(parts) == 4:
                start, end = (float(v) for v in parts[3].split("-"))
                path, lead = preview.clip_file(parts[2], start, end)
                return self.reply(200, {"url": f"/preview/{parts[2]}/{path.name}", "lead": lead})
            if parts[0] == "media" and len(parts) == 2:
                return self.send_file(store.project_dir(parts[1]) / "source.mp4")
            path = (WEB / (url.path.lstrip("/") or "index.html")).resolve()
            if WEB.resolve() in path.parents and path.is_file():
                return self.send_file(path)
            self.reply(404, {"error": "Not found"})
        except (ConnectionError, TimeoutError):
            pass
        except PermissionError as error:
            self.reply(403, {"error": str(error)})
        except (ValueError, KeyError, RuntimeError, OSError, subprocess.SubprocessError) as error:
            self.reply(400, {"error": str(error)})

    def drive_view(self):
        mine = {"id": "", "name": "This PC", "online": True, "storage": True, "drives": helpers.drives()}
        others = [{"id": d["id"], "name": d["name"], "online": d["online"], "storage": d.get("storage", False),
                   "drives": d.get("drives", []), "error": d.get("error", "")} for d in helpers.view()]
        return {"pcs": [mine, *others], "target": store.settings(paths.OWNER)["storage"]}

    def relay(self, query):
        entry = helpers.device(query["device"][0])
        connection, response = helpers.open_file(entry, query["drive"][0], query["folder"][0], query["name"][0],
                                                 self.headers.get("Range"))
        try:
            self.send_response(response.status)
            for name in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
                if response.getheader(name):
                    self.send_header(name, response.getheader(name))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            while True:
                chunk = response.read(262144)
                if not chunk:
                    break
                self.wfile.write(chunk)
        finally:
            connection.close()

    def do_PUT(self):
        try:
            if not self.host_ok() or not self.identify(urlsplit(self.path).path):
                return
            url = urlsplit(self.path)
            if url.path not in ("/api/helper/file", "/api/helper/work"):
                self.close_connection = True
                return self.reply(404, {"error": "Not found"})
            self.helper_only()
            query = parse_qs(url.query)
            length = int(self.headers.get("Content-Length") or 0)
            if url.path == "/api/helper/work":
                target = work.work_path(query["folder"][0], query["name"][0])
                result = helpers.receive_to(target, length, self.rfile)
            else:
                result = helpers.receive(query["drive"][0], query["folder"][0], query["name"][0], length, self.rfile)
            self.reply(200, result)
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except PermissionError as error:
            self.close_connection = True
            self.reply(403, {"error": str(error)})
        except (ValueError, KeyError, OSError) as error:
            self.close_connection = True
            self.reply(400, {"error": str(error)})

    def helper_view(self):
        return {"self": helpers.self_view(LAN_PORT), "devices": helpers.view()}

    def pulse(self, query):
        if not self.secure():
            presence["heard"] = time.time()
        user = paths.user()
        after = int(query.get("after", ["-1"])[0])
        notify.seen(user, query.get("visible") == ["1"])
        alert = ai.alert()
        return {"reopen": presence["reopen"], "busy": any(jobs.status(pid)["busy"] for pid in store.project_ids()),
                "latest": notify.latest(user), "events": notify.since(user, after) if after >= 0 else [],
                "alerts": [alert] if alert else []}

    def do_POST(self):
        origin = self.headers.get("Origin")
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = MAX_BODY + 1
        if (not self.host_ok() or self.headers.get("Content-Type") != "application/json"
                or (origin and urlsplit(origin).netloc != self.headers.get("Host")) or length > MAX_BODY):
            self.close_connection = True
            return self.reply(403, {"error": "Forbidden"})
        path = urlsplit(self.path).path
        if not self.identify(path):
            return
        parts = path.strip("/").split("/")
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if path == "/api/gone" and not self.secure():
                presence["heard"] = 0.0
                return self.reply(200, {})
            if path == "/api/reopen" and not self.secure():
                presence["reopen"] += 1
                return self.reply(200, {"open": time.time() - presence["heard"] > PRESENT})
            if path == "/api/login":
                return self.login(body)
            if path == "/api/logout":
                lan.logout(self.session_token())
                return self.reply(200, {}, headers={"Set-Cookie": f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Strict"})
            self.reply(200, self.route(parts, body))
        except StopIteration:
            self.reply(400, {"error": "That clip no longer exists"})
        except PermissionError as error:
            self.reply(403, {"error": str(error)})
        except (ValueError, KeyError, TypeError, RuntimeError, OSError) as error:
            self.reply(400, {"error": str(error)})

    def login(self, body):
        if not self.secure():
            raise ValueError("Signing in is only needed on other devices")
        token = lan.login(self.client_address[0], str(body.get("wifi_password", "")), str(body.get("name", "")),
                          str(body.get("password", "")), body.get("create") is True)
        cookie = f"{COOKIE}={token}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age={lan.SESSION_SECONDS}"
        self.reply(200, {"ok": True}, headers={"Set-Cookie": cookie})

    def route(self, parts, body):
        owner = paths.user() == paths.OWNER
        if parts[:2] == ["api", "helper"]:
            self.helper_only()
            return helpers.serve(parts, body)
        if parts == ["api", "storage"]:
            self.owner_only()
            device, drive = str(body.get("device", "")), str(body.get("drive", ""))
            if device:
                helpers.device(device)
            elif drive:
                helpers.drive_root(drive)
            pipeline.freeze_folders()
            store.save_settings({"storage": {"device": device, "drive": drive}}, paths.OWNER)
            return self.drive_view()
        if parts == ["api", "helpers"]:
            self.owner_only()
            action = body.get("action")
            if action == "self":
                helpers.configure_self(body.get("changes") or {})
                start_lan() if (lan.enabled() or helpers.enabled()) else stop_lan()
            elif action == "add":
                helpers.add(str(body.get("code", "")))
            elif action == "remove":
                helpers.remove(str(body.get("id")))
            elif action == "configure":
                helpers.configure_device(str(body.get("id")), body.get("changes") or {})
            else:
                raise ValueError("Unknown action")
            return self.helper_view()
        if parts == ["api", "creators"]:
            action = body.get("action")
            if action == "save":
                creators.save(body)
            elif action == "remove":
                creators.remove(str(body.get("id")))
            elif action == "seen":
                creators.mark_seen(str(body.get("id")), str(body.get("video")))
            elif action == "refresh":
                creators.start_refresh(body.get("force") is True)
            else:
                raise ValueError("Unknown action")
            return self.reply(200, creators.view())
        if parts == ["api", "settings"]:
            changes = {}
            if body.get("whisper_model"):
                self.owner_only()
                if body["whisper_model"] not in ("base", "small", "medium"):
                    raise ValueError("Unknown speech model")
                changes["whisper_model"] = body["whisper_model"]
            if body.get("cpu_percent") is not None:
                self.owner_only()
                changes["cpu_percent"] = clamp(body["cpu_percent"], 30, 100)
            if body.get("auto_start") is not None:
                changes["auto_start"] = body["auto_start"] is True
            if body.get("auto_update") is not None:
                self.owner_only()
                changes["auto_update"] = body["auto_update"] is True
            store.save_settings(changes)
            if "cpu_percent" in changes:
                resources.apply(changes["cpu_percent"])
            if body.get("client_file"):
                youtube.set_client(body["client_file"])
            return public_settings()
        if parts == ["api", "keys"]:
            ai.manage(body, owner)
            return public_settings()
        if parts == ["api", "youtube", "connect"]:
            return {"url": youtube.sign_in_url(f"http://127.0.0.1:{LOCAL_PORT}/oauth/callback"), "paste": self.secure()}
        if parts == ["api", "youtube", "finish"]:
            title = youtube.finish_from_address(str(body.get("address", "")))
            return {**public_settings(), "connected": title}
        if parts == ["api", "youtube", "remove"]:
            youtube.remove_account(str(body.get("id", "")))
            return public_settings()
        if parts == ["api", "lan"]:
            self.owner_only()
            lan.configure(body.get("enabled") is True, body.get("password"))
            start_lan() if (lan.enabled() or helpers.enabled()) else stop_lan()
            return public_settings()
        if parts == ["api", "presets"]:
            name = str(body["name"]).strip()[:40]
            if not name:
                raise ValueError("Name the preset")
            return store.save_preset(name, body.get("style"))
        if parts == ["api", "update"]:
            self.owner_only()
            return updater.apply()
        if parts == ["api", "restart"]:
            self.owner_only()
            return updater.restart()
        if parts == ["api", "quit"]:
            self.owner_only()
            return updater.quit()
        if parts == ["api", "sfx"]:
            if not jobs.status("sfx")["busy"]:
                jobs.start("sfx", sfx.install)
            return {"job": jobs.status("sfx")}
        if parts == ["api", "projects"]:
            return create(body)
        if len(parts) == 4 and parts[:2] == ["api", "library"] and parts[3] == "show":
            self.owner_only()
            return library.show(parts[2], body.get("name"))
        if len(parts) == 4 and parts[:2] == ["api", "library"] and parts[3] == "move":
            self.owner_only()
            if jobs.status(parts[2])["busy"]:
                raise ValueError("Wait for the current task on this video to finish")
            device, drive = str(body.get("device", "")), str(body.get("drive", ""))
            jobs.start(parts[2], lambda report: transfer.move(parts[2], device, drive, report), heavy=False,
                       finished=("done", "Videos moved", "they are on the drive you chose"))
            return library.overview()
        if len(parts) == 3 and parts[:2] == ["api", "library"]:
            return library.remove(parts[2], body.get("what"), body.get("forever") is True)
        if len(parts) == 4 and parts[:2] == ["api", "projects"]:
            return project_action(parts[2], parts[3], body)
        if len(parts) == 5 and parts[3] == "clips":
            return change_clip(parts[2], parts[4], body)
        raise ValueError("Unknown request")


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows this option lets a second copy share the port, and the old copy keeps getting the visits.
    allow_reuse_address = os.name != "nt"
    request_queue_size = 64

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


class LanServer(QuietServer):
    def handle_error(self, request, client_address):
        # Browsers that do not trust the self-made certificate hang up during the handshake. That is expected.
        if not isinstance(sys.exc_info()[1], (ssl.SSLError, ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


def start_queue():
    def loop():
        while True:
            time.sleep(60)
            try:
                pipeline.run_queues()
            except Exception as error:
                print(f"Could not check the saved uploads: {error}")

    threading.Thread(target=loop, daemon=True).start()


def start_lan():
    global _lan_server
    if _lan_server or not (lan.enabled() or helpers.enabled()):
        return
    try:
        context = lan.tls_context()
        server = LanServer(("0.0.0.0", LAN_PORT), Handler)
        server.secure = True
        server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    except (OSError, ImportError) as error:
        raise ValueError(f"Could not open the wifi connection: {error}")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _lan_server = server


def stop_lan():
    global _lan_server
    server, _lan_server = _lan_server, None
    if server:
        threading.Thread(target=lambda: (server.shutdown(), server.server_close()), daemon=True).start()


def serve(port):
    global LOCAL_PORT
    LOCAL_PORT = port
    return QuietServer(("127.0.0.1", port), Handler)
