import contextvars
import threading
import traceback

from . import notify, resources, store

_jobs = {}
_lock = threading.Lock()


def status(key):
    return dict(_jobs.get(key, {"busy": False, "label": "", "progress": 0, "error": ""}))


def any_busy():
    return any(job["busy"] for job in list(_jobs.values()))


def report(key, label, progress=None):
    _jobs[key].update(label=label, progress=progress)


def _title(key):
    try:
        return store.load_project(key)["title"]
    except (ValueError, KeyError, OSError):
        return ""


def start(key, work, heavy=False, finished=None):
    """Runs work in the background. Heavy work waits its turn so several people do not slow each other down.

    finished is (kind, headline, hint) for the notice shown when the work ends well.
    """
    with _lock:
        if _jobs.get(key, {}).get("busy"):
            raise ValueError("Something is already running for this video")
        _jobs[key] = {"busy": True, "label": "Starting", "progress": None, "error": ""}
    context = contextvars.copy_context()

    def run():
        queued = False
        try:
            if heavy:
                if not resources.slots.acquire(blocking=False):
                    report(key, "Waiting for other work to finish")
                    resources.slots.acquire()
                queued = True
                report(key, "Starting")
            try:
                work(lambda label, progress=None: report(key, label, progress))
            finally:
                if queued:
                    resources.slots.release()
            _jobs[key].update(busy=False, label="", progress=1)
            if finished:
                kind, headline, hint = finished
                title = _title(key)
                notify.push(kind, headline, f"{title}: {hint}" if title else hint, project=key)
        except Exception as error:
            traceback.print_exc()
            _jobs[key].update(busy=False, error=str(error))
            if not getattr(error, "notified", False):
                title = _title(key)
                notify.push("error", "Something needs your attention", f"{title}: {error}" if title else str(error), project=key)

    threading.Thread(target=lambda: context.run(run), daemon=True).start()
