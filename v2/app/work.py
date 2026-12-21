"""Sends heavy steps to a helper PC and does them there, using only what that PC allows."""
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

from . import helpers, jobs, paths, resources, store, transcribe

WORK = paths.DATA / "helper_work"
KEEP = 24 * 3600
_running = {}
_lock = threading.Lock()


def _folder(job):
    if not job.isalnum():
        raise ValueError("Unknown job")
    return WORK / job


def work_path(job, name):
    if not helpers.enabled() or not helpers.self_config()["processing"]:
        raise ValueError("Processing is turned off on that PC")
    if name != "audio.m4a":
        raise ValueError("That name is not allowed")
    return _folder(job) / name


def _tidy():
    if WORK.is_dir():
        for old in WORK.iterdir():
            if old.is_dir() and time.time() - old.stat().st_mtime > KEEP and old.name not in _running:
                shutil.rmtree(old, ignore_errors=True)


def _limits():
    config = helpers.self_config()
    if not (config["cpu"] or config["gpu"]):
        raise ValueError("That PC has both CPU and GPU switched off for helping")
    return config


def _start(body):
    config = _limits()
    if not config["processing"]:
        raise ValueError("Processing is turned off on that PC")
    job = str(body["job"])
    audio = work_path(job, "audio.m4a")
    if not audio.is_file():
        raise ValueError("The audio has not arrived yet")
    model = body.get("model") if body.get("model") in ("base", "small", "medium") else "small"
    if not config["ram"] and model != "base":
        model = "base"
    state = {"state": "running", "label": "Waiting for this PC to be free", "progress": 0, "cancel": False}
    with _lock:
        _running[job] = state

    def report(label, progress=None):
        if state["cancel"]:
            raise RuntimeError("Cancelled")
        state.update(label=label, progress=progress)

    def run():
        try:
            while not resources.slots.acquire(timeout=0.5):
                report("Waiting for this PC to be free")
            try:
                segments = transcribe.transcribe(
                    audio, model, report, float(body.get("duration") or 0),
                    allow_gpu=bool(config["gpu"]), allow_cpu=bool(config["cpu"]))
            finally:
                resources.slots.release()
            store.write_json(_folder(job) / "transcript.json", segments)
            state.update(state="done", label="", progress=1)
        except BaseException as error:
            state.update(state="error", label="", error=str(error) or "Transcribing failed")

    threading.Thread(target=run, daemon=True).start()
    _tidy()
    return {"started": True}


def serve(body):
    action = body.get("action", "status")
    if action == "start":
        return _start(body)
    job = str(body.get("job", ""))
    state = _running.get(job)
    if action == "cancel":
        if state:
            state["cancel"] = True
        return {}
    if action == "clean":
        _running.pop(job, None)
        shutil.rmtree(_folder(job), ignore_errors=True)
        return {}
    if action == "result":
        return {"segments": store.read_json(_folder(job) / "transcript.json", [])}
    if not state:
        raise ValueError("That job is not running on this PC")
    return {k: v for k, v in state.items() if k != "cancel"}


def available():
    """Helper PCs that are on, reachable and willing to do processing."""
    return [d for d in helpers.view() if d.get("online") and d.get("processing") and (d.get("cpu") or d.get("gpu"))]


def transcribe_on(entry, video, model, duration, report):
    job = uuid.uuid4().hex[:12]
    folder = Path(video).parent
    audio = folder / "audio-for-helper.m4a"
    try:
        report(f"Preparing the audio for {entry['name']}")
        jobs.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                  "-c:a", "aac", "-b:a", "48k", str(audio)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        label = f"Sending the audio to {entry['name']}"
        helpers.upload(entry, "", job, audio, lambda value: report(label, value), kind="work", name="audio.m4a")
        helpers.call(entry, "POST", "/api/helper/job", {"action": "start", "job": job, "model": model, "duration": duration})
        try:
            while True:
                time.sleep(2)
                report(f"Transcribing on {entry['name']}", None)
                state = helpers.call(entry, "POST", "/api/helper/job", {"action": "status", "job": job})
                if state.get("progress") is not None:
                    report(f"Transcribing on {entry['name']}", state["progress"])
                if state["state"] == "error":
                    raise RuntimeError(state.get("error") or "Transcribing failed")
                if state["state"] == "done":
                    break
        except BaseException:
            try:
                helpers.call(entry, "POST", "/api/helper/job", {"action": "cancel", "job": job})
            except ValueError:
                pass
            raise
        return helpers.call(entry, "POST", "/api/helper/job", {"action": "result", "job": job}, timeout=300)["segments"]
    finally:
        audio.unlink(missing_ok=True)
        try:
            helpers.call(entry, "POST", "/api/helper/job", {"action": "clean", "job": job})
        except ValueError:
            pass


def transcribe_somewhere(video, model, duration, report):
    """Uses a helper PC when there is one. Any trouble there falls back to this PC."""
    try:
        found = available()
    except Exception:
        found = []
    for entry in found:
        try:
            return transcribe_on(helpers.device(entry["id"]), video, model, duration, report)
        except jobs.Cancelled:
            raise
        except Exception as error:
            print(f"Helper PC {entry['name']} could not transcribe, doing it here: {error}")
            report(f"{entry['name']} could not do it. Doing it on this PC")
    return transcribe.transcribe(video, model, report, duration)
