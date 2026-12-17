import json
import time
import urllib.error
import urllib.request

from .store import settings

FALLBACKS = ["gemini-flash-lite-latest", "gemini-flash-latest"]


def ask(prompt):
    config = settings()
    if not config["gemini_key"]:
        raise RuntimeError("Add your Gemini API key in Settings")
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.4},
    }).encode()
    models = list(dict.fromkeys([config["gemini_model"], *FALLBACKS]))
    last = "no response"
    for model in models:
        for attempt in range(4):
            request = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                data=body,
                headers={"Content-Type": "application/json", "x-goog-api-key": config["gemini_key"]},
            )
            try:
                with urllib.request.urlopen(request, timeout=180) as response:
                    data = json.load(response)
                parts = data["candidates"][0]["content"]["parts"]
                return json.loads("".join(p.get("text", "") for p in parts))
            except urllib.error.HTTPError as error:
                last = error.read().decode(errors="replace")[:300]
                if error.code == 404:
                    break
                if error.code not in (429, 500, 503):
                    raise RuntimeError(f"Gemini rejected the request ({error.code}): {last}")
            except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError) as error:
                last = str(error)
            time.sleep(8 * (attempt + 1))
    raise RuntimeError(f"Gemini did not answer. Wait a minute and retry. {last}")
