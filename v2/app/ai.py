"""Asks an AI service for JSON. Keeps a pool of keys and moves on to the next one when a key runs out."""
import base64
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from . import notify, paths, store

STATE_FILE = paths.DATA / "keystate.json"
FALLBACKS = ["gemini-flash-lite-latest", "gemini-flash-latest"]
PROVIDERS = {
    "gemini": {"label": "Google Gemini", "model": "gemini-3.1-flash-lite", "base": ""},
    "openai": {"label": "OpenAI-compatible", "model": "gpt-4o-mini", "base": "https://api.openai.com/v1"},
    "anthropic": {"label": "Anthropic Claude", "model": "claude-haiku-5-5", "base": "https://api.anthropic.com"},
}
JSON_ONLY = "\n\nReply with valid JSON only and no other text."


class KeyProblem(Exception):
    def __init__(self, status, seconds, note):
        super().__init__(note)
        self.status, self.seconds, self.note = status, seconds, note


class AllKeysUsedUp(RuntimeError):
    notified = True


def pool():
    items = [{**key, "owned": True} for key in store.settings()["keys"]]
    if paths.user() != paths.OWNER:
        owner = store.settings(paths.OWNER)
        if owner["share_keys"]:
            items += [{**key, "owned": False} for key in owner["keys"]]
    return [key for key in items if key.get("key")]


def has_keys():
    return bool(pool())


def _states():
    return store.read_json(STATE_FILE, {})


def _mark(key_id, status, seconds, note):
    with store.LOCK:
        states = _states()
        states[key_id] = {"status": status, "until": time.time() + seconds, "note": note}
        store.write_json(STATE_FILE, states)


def _clear(key_id):
    with store.LOCK:
        states = _states()
        if states.pop(key_id, None) is not None:
            store.write_json(STATE_FILE, states)


def recheck():
    for key in pool():
        _clear(key["id"])


def _state(key):
    saved = _states().get(key["id"])
    if not saved:
        return {"status": "ok", "until": 0, "note": ""}
    if saved["status"] == "limited" and saved["until"] <= time.time():
        return {"status": "ok", "until": 0, "note": ""}
    return saved


def status():
    items = []
    for key in pool():
        state = _state(key)
        items.append({
            "id": key["id"], "provider": key["provider"], "label": key.get("label") or PROVIDERS[key["provider"]]["label"],
            "tail": key["key"][-4:], "model": key.get("model", ""), "base_url": key.get("base_url", ""),
            "owned": key["owned"], "state": state["status"], "until": state["until"], "note": state["note"],
        })
    return items


def alert():
    items = status()
    if items and all(item["state"] != "ok" for item in items):
        invalid = all(item["state"] == "invalid" for item in items)
        return {"id": "keys", "text": "Every API key was rejected. Check them in Settings" if invalid
                else "All your API keys are used up. Add another key in Settings or wait for the limits to reset"}
    return None


def manage(body, owner):
    """Adds, removes, reorders or rechecks the keys of the current person."""
    action = body.get("action")
    config = store.settings()
    keys = config["keys"]
    if action == "add":
        provider = body.get("provider")
        secret = str(body.get("key", "")).strip()
        if provider not in PROVIDERS or not secret:
            raise ValueError("Choose a service and paste the key")
        preset = PROVIDERS[provider]
        base = str(body.get("base_url") or preset["base"]).strip().rstrip("/")
        if provider == "openai":
            allowed = ("https://", "http://") if owner else ("https://",)
            if not base.startswith(allowed):
                raise ValueError("The address must start with https://")
        keys.append({
            "id": uuid.uuid4().hex[:8], "provider": provider, "key": secret,
            "label": str(body.get("label") or "").strip()[:30],
            "model": str(body.get("model") or preset["model"]).strip()[:80],
            "base_url": base if provider == "openai" else ""})
        store.save_settings({"keys": keys})
    elif action == "remove":
        store.save_settings({"keys": [k for k in keys if k["id"] != body.get("id")]})
        _clear(str(body.get("id")))
    elif action == "move":
        index = next((i for i, k in enumerate(keys) if k["id"] == body.get("id")), None)
        target = (index or 0) + (-1 if body.get("direction") == "up" else 1)
        if index is not None and 0 <= target < len(keys):
            keys[index], keys[target] = keys[target], keys[index]
            store.save_settings({"keys": keys})
    elif action == "share" and owner:
        store.save_settings({"share_keys": body.get("value") is True})
    elif action == "recheck":
        recheck()
    else:
        raise ValueError("Unknown key action")


def _post(url, headers, body):
    request = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.load(response)


def _gemini(entry, prompt, images=()):
    parts = [{"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(image).decode()}} for image in images]
    body = {"contents": [{"parts": [*parts, {"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.4}}
    for model in dict.fromkeys([entry.get("model") or PROVIDERS["gemini"]["model"], *FALLBACKS]):
        try:
            data = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                         {"x-goog-api-key": entry["key"]}, body)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                continue
            raise
        return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
    raise KeyProblem("limited", 60, "No Gemini model was available")


def _openai(entry, prompt, images=()):
    base = entry.get("base_url") or PROVIDERS["openai"]["base"]
    content = prompt + JSON_ONLY
    if images:
        content = [*({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(i).decode()}}
                     for i in images), {"type": "text", "text": content}]
    data = _post(f"{base}/chat/completions", {"Authorization": f"Bearer {entry['key']}"},
                 {"model": entry.get("model") or PROVIDERS["openai"]["model"], "temperature": 0.4,
                  "messages": [{"role": "user", "content": content}]})
    return data["choices"][0]["message"]["content"]


def _anthropic(entry, prompt, images=()):
    content = [*({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                              "data": base64.b64encode(i).decode()}} for i in images),
                {"type": "text", "text": prompt + JSON_ONLY}]
    data = _post("https://api.anthropic.com/v1/messages",
                 {"x-api-key": entry["key"], "anthropic-version": "2023-06-01"},
                 {"model": entry.get("model") or PROVIDERS["anthropic"]["model"], "max_tokens": 8000,
                  "messages": [{"role": "user", "content": content}]})
    return "".join(block.get("text", "") for block in data["content"])


CALLS = {"gemini": _gemini, "openai": _openai, "anthropic": _anthropic}


def _parse(text):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        return json.loads(text)
    except ValueError:
        match = re.search(r"[\[{].*[\]}]", text, re.S)
        if not match:
            raise
        return json.loads(match.group(0))


def _delay(detail, headers):
    header = headers.get("Retry-After") if headers else None
    if header and header.isdigit():
        return int(header) + 1
    match = re.search(r'retryDelay"?\s*:\s*"?(\d+)', detail)
    return int(match.group(1)) + 2 if match else None


def _classify(provider, code, detail, headers):
    text = detail.lower()
    squeezed = text.replace(" ", "")
    if code in (401, 403) or "api_key_invalid" in text or "api key not valid" in text or "invalid x-api-key" in text:
        return KeyProblem("invalid", 0, "The service rejected this key")
    if code == 402 or "insufficient_quota" in text or "credit balance is too low" in text:
        return KeyProblem("limited", 3600, "Out of credit")
    if code == 429:
        if "perday" in squeezed or "daily" in text:
            return KeyProblem("limited", 3600, "Daily limit reached")
        return KeyProblem("limited", _delay(detail, headers) or 65, "Rate limit reached")
    if code in (500, 502, 503, 504, 529):
        return KeyProblem("transient", 0, f"The service had a problem ({code})")
    raise RuntimeError(f"{PROVIDERS[provider]['label']} rejected the request ({code}): {detail[:300]}")


def _call(entry, prompt, images=()):
    last = ""
    for attempt in range(3):
        try:
            return _parse(CALLS[entry["provider"]](entry, prompt, images))
        except urllib.error.HTTPError as error:
            problem = _classify(entry["provider"], error.code, error.read().decode(errors="replace")[:800], error.headers)
            if problem.status != "transient":
                raise problem
            last = problem.note
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            last = str(error)
        except (KeyError, IndexError, ValueError, TypeError) as error:
            last = f"The answer could not be read ({error})"
        time.sleep(4 * (attempt + 1))
    raise KeyProblem("limited", 30, last or "No answer")


def _give_up(entries):
    problem = alert()
    states = [_state(key) for key in entries]
    if all(state["status"] == "limited" and state["note"] not in ("Rate limit reached", "Daily limit reached", "Out of credit")
           for state in states):
        raise RuntimeError("The AI service is not answering. Wait a minute and retry. " + "; ".join(s["note"] for s in states))
    message = problem["text"] if problem else "No API key could answer"
    notify.push("input", "Your API keys need attention", message, dedupe="keys")
    raise AllKeysUsedUp(message)


def ask(prompt, images=()):
    waited = 0
    while True:
        entries = pool()
        if not entries:
            raise RuntimeError("Add an API key in Settings")
        ready = [key for key in entries if _state(key)["status"] == "ok"]
        if not ready:
            soon = [s["until"] - time.time() for s in map(_state, entries) if s["status"] == "limited"]
            if soon and min(soon) <= 90 and waited < 240:
                pause = max(1, min(soon)) + 1
                time.sleep(pause)
                waited += pause
                continue
            _give_up(entries)
        for entry in ready:
            try:
                answer = _call(entry, prompt, images)
            except KeyProblem as problem:
                _mark(entry["id"], problem.status if problem.status == "invalid" else "limited", problem.seconds, problem.note)
                continue
            _clear(entry["id"])
            return answer
