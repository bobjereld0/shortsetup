import base64
import hashlib
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from .store import save_settings, settings

SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
_pending = {}


def set_client(text):
    data = json.loads(text)
    client = data.get("installed")
    if not client or "client_id" not in client or "client_secret" not in client:
        raise ValueError("Use the JSON file of an OAuth client of type Desktop app")
    save_settings({
        "youtube_client": {"id": client["client_id"], "secret": client["client_secret"]},
        "youtube_token": None,
        "youtube_channel": "",
    })


def _request(request):
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            return response.headers, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")
        if "invalid_grant" in detail:
            save_settings({"youtube_token": None, "youtube_channel": ""})
            raise RuntimeError("Your YouTube sign-in expired. Connect again in Settings")
        raise RuntimeError(f"YouTube error {error.code}: {detail[:400]}")


def _token(fields):
    client = settings()["youtube_client"]
    body = urllib.parse.urlencode({**fields, "client_id": client["id"], "client_secret": client["secret"]})
    return _request(urllib.request.Request(TOKEN_URL, data=body.encode()))[1]


def sign_in_url(redirect):
    client = settings()["youtube_client"]
    if not client:
        raise ValueError("Load your OAuth client file first")
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    _pending[state] = (verifier, redirect)
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client["id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })


def finish_sign_in(state, code):
    if state not in _pending:
        raise ValueError("This sign-in link is no longer valid")
    verifier, redirect = _pending.pop(state)
    token = _token({"grant_type": "authorization_code", "code": code,
                    "redirect_uri": redirect, "code_verifier": verifier})
    save_settings({"youtube_token": token["refresh_token"]})
    channels = _request(urllib.request.Request(
        "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
        headers={"Authorization": f"Bearer {token['access_token']}"},
    ))[1]
    items = channels.get("items")
    save_settings({"youtube_channel": items[0]["snippet"]["title"] if items else "Connected"})


class _Reader:
    def __init__(self, file, size, progress):
        self.file, self.size, self.progress, self.sent = file, size, progress, 0

    def read(self, amount=-1):
        data = self.file.read(amount)
        self.sent += len(data)
        self.progress(self.sent / self.size)
        return data


def upload(path, post, privacy, publish_at, for_kids, progress):
    refresh = settings()["youtube_token"]
    if not refresh:
        raise RuntimeError("Connect your YouTube channel in Settings")
    access = _token({"grant_type": "refresh_token", "refresh_token": refresh})["access_token"]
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


def set_thumbnail(video_id, image, waiting):
    access = _token({"grant_type": "refresh_token", "refresh_token": settings()["youtube_token"]})["access_token"]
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
