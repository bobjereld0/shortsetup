import base64
import hashlib
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from . import paths
from .store import save_settings, settings

SCOPES = "https://www.googleapis.com/auth/youtube https://www.googleapis.com/auth/youtube.upload"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
BUNDLED = paths.ROOT / "google_client.json"
_pending = {}


class Expired(RuntimeError):
    pass


def _read_client(text):
    data = json.loads(text)
    client = data.get("installed") or data.get("web") or data
    if "client_id" not in client or "client_secret" not in client:
        raise ValueError("Use the JSON file of an OAuth client of type Desktop app")
    return {"id": client["client_id"], "secret": client["client_secret"]}


def bundled():
    """A Google sign-in client shipped with the app (or set by SHORTS_GOOGLE_CLIENT) makes connecting one click."""
    try:
        return _read_client(os.getenv("SHORTS_GOOGLE_CLIENT") or BUNDLED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def client():
    return settings()["youtube_client"] or bundled()


def set_client(text):
    new = _read_client(text)
    old = settings()["youtube_client"]
    save_settings({"youtube_client": new, **({"accounts": []} if old and old["id"] != new["id"] else {})})


def accounts():
    return [{"id": a["id"], "title": a["title"], "expired": bool(a.get("expired"))} for a in settings()["accounts"]]


def find_account(account_id=None):
    items = settings()["accounts"]
    chosen = next((a for a in items if a["id"] == account_id), None) if account_id else \
        next((a for a in items if not a.get("expired")), None)
    if not chosen:
        raise RuntimeError("Connect your YouTube channel in Settings")
    return chosen


def remove_account(account_id):
    save_settings({"accounts": [a for a in settings()["accounts"] if a["id"] != account_id]})


def _save_account(channel_id, title, refresh):
    items = [a for a in settings()["accounts"] if a["id"] != channel_id]
    save_settings({"accounts": [*items, {"id": channel_id, "title": title, "token": refresh}]})


class LimitReached(RuntimeError):
    """YouTube refuses more uploads until its daily limit resets."""


def _request(request):
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            return response.headers, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")
        if "invalid_grant" in detail:
            raise Expired("invalid_grant")
        if error.code == 403 and ("insufficientPermissions" in detail or "SCOPE_INSUFFICIENT" in detail):
            raise RuntimeError("This channel was connected before editing was allowed. "
                               "Remove it in Settings and connect it again, then try again")
        if "uploadLimitExceeded" in detail or "quotaExceeded" in detail:
            raise LimitReached("YouTube's daily upload limit was reached")
        raise RuntimeError(f"YouTube error {error.code}: {detail[:400]}")


def _token(fields):
    credentials = client()
    if not credentials:
        raise ValueError("Google sign-in is not set up. Load your OAuth client file in Settings")
    body = urllib.parse.urlencode({**fields, "client_id": credentials["id"], "client_secret": credentials["secret"]})
    return _request(urllib.request.Request(TOKEN_URL, data=body.encode()))[1]


def _access(account):
    try:
        return _token({"grant_type": "refresh_token", "refresh_token": account["token"]})["access_token"]
    except Expired:
        items = [{**a, "expired": True} if a["id"] == account["id"] else a for a in settings()["accounts"]]
        save_settings({"accounts": items})
        raise RuntimeError(f"Your YouTube sign-in for {account['title']} expired. Connect it again in Settings")


def sign_in_url(redirect):
    """Always asks Google which account and which channel to use, so every channel can be added."""
    credentials = client()
    if not credentials:
        raise ValueError("Google sign-in is not set up. Load your OAuth client file in Settings")
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    _pending[state] = (verifier, redirect, paths.user(), time.time())
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": credentials["id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "select_account consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })


def finish_sign_in(state, code):
    pending = _pending.pop(state, None)
    if not pending or time.time() - pending[3] > 900:
        raise ValueError("This sign-in link is no longer valid. Press Connect again")
    verifier, redirect, user, _ = pending
    with paths.as_user(user):
        token = _token({"grant_type": "authorization_code", "code": code,
                        "redirect_uri": redirect, "code_verifier": verifier})
        if not token.get("refresh_token"):
            raise ValueError("Google did not allow lasting access. Connect again and accept every permission")
        channels = _request(urllib.request.Request(
            "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
            headers={"Authorization": f"Bearer {token['access_token']}"}))[1].get("items")
        if not channels:
            raise ValueError("That Google account has no YouTube channel. Pick the channel or brand account when Google asks")
        _save_account(channels[0]["id"], channels[0]["snippet"]["title"], token["refresh_token"])
        return channels[0]["snippet"]["title"]


def finish_from_address(address):
    """For devices that are not the host: the person pastes the address their browser ended up on."""
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(address.strip()).query)
    if "code" not in query or "state" not in query:
        raise ValueError("That address has no sign-in code. Copy the whole address from the browser")
    if _pending.get(query["state"][0], (0, 0, None))[2] != paths.user():
        raise ValueError("This sign-in was started by someone else")
    return finish_sign_in(query["state"][0], query["code"][0])


class _Reader:
    def __init__(self, file, size, progress):
        self.file, self.size, self.progress, self.sent = file, size, progress, 0

    def read(self, amount=-1):
        data = self.file.read(amount)
        self.sent += len(data)
        self.progress(self.sent / self.size)
        return data


def upload(path, post, privacy, publish_at, for_kids, progress, account_id=None):
    access = _access(find_account(account_id))
    status = {"privacyStatus": privacy, "selfDeclaredMadeForKids": for_kids}
    if publish_at:
        status.update(privacyStatus="private", publishAt=publish_at)
    clean = lambda text: text.replace("<", "").replace(">", "")
    metadata = {
        "snippet": {"title": clean(post["title"])[:100] or "Short",
                    "description": clean(post["description"])[:4900], "categoryId": "20"},
        "status": status,
    }
    size = path.stat().st_size
    headers, _ = _request(urllib.request.Request(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        data=json.dumps(metadata).encode(),
        headers={"Authorization": f"Bearer {access}", "Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)},
    ))
    with path.open("rb") as file:
        _, video = _request(urllib.request.Request(
            headers["Location"], data=_Reader(file, size, progress), method="PUT",
            headers={"Content-Type": "video/mp4", "Content-Length": str(size)},
        ))
    return f"https://youtube.com/shorts/{video['id']}"


def update_video(video_id, post, account_id=None):
    """Changes the title and description of a video that is already on YouTube."""
    access = _access(find_account(account_id))
    headers = {"Authorization": f"Bearer {access}"}
    items = _request(urllib.request.Request(
        f"https://www.googleapis.com/youtube/v3/videos?part=snippet&id={video_id}", headers=headers))[1].get("items")
    if not items:
        raise RuntimeError("That video was not found on this channel. It may have been deleted or belongs to another channel")
    snippet = items[0]["snippet"]
    clean = lambda text: text.replace("<", "").replace(">", "")
    body = {"id": video_id, "snippet": {
        "title": clean(post["title"])[:100] or snippet["title"], "description": clean(post["description"])[:4900],
        "categoryId": snippet.get("categoryId", "20"),
        **({"tags": snippet["tags"]} if snippet.get("tags") else {})}}
    _request(urllib.request.Request(
        "https://www.googleapis.com/youtube/v3/videos?part=snippet", data=json.dumps(body).encode(), method="PUT",
        headers={**headers, "Content-Type": "application/json; charset=UTF-8"}))


def set_thumbnail(video_id, image, waiting, account_id=None):
    access = _access(find_account(account_id))
    headers = {"Authorization": f"Bearer {access}"}
    for _ in range(36):
        waiting()
        data = _request(urllib.request.Request(
            f"https://www.googleapis.com/youtube/v3/videos?part=processingDetails&id={video_id}", headers=headers))[1]
        items = data.get("items") or [{}]
        state = items[0].get("processingDetails", {}).get("processingStatus")
        if state == "succeeded":
            break
        if state in ("failed", "terminated"):
            raise RuntimeError("YouTube could not process the video")
        time.sleep(5)
    else:
        raise RuntimeError("YouTube is still processing. Set it later in Studio")
    _request(urllib.request.Request(
        f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={video_id}",
        data=image.read_bytes(), headers={**headers, "Content-Type": "image/jpeg"}))
