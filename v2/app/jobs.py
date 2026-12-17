import threading
import traceback

_jobs = {}
_lock = threading.Lock()


def status(key):
    return dict(_jobs.get(key, {"busy": False, "label": "", "progress": 0, "error": ""}))


def any_busy():
    return any(job["busy"] for job in list(_jobs.values()))


def report(key, label, progress=None):
    _jobs[key].update(label=label, progress=progress)


def start(key, work):
    with _lock:
        if _jobs.get(key, {}).get("busy"):
            raise ValueError("Something is already running for this video")
        _jobs[key] = {"busy": True, "label": "Starting", "progress": None, "error": ""}

    def run():
        try:
            work(lambda label, progress=None: report(key, label, progress))
            _jobs[key].update(busy=False, label="", progress=1)
        except Exception as error:
            traceback.print_exc()
            _jobs[key].update(busy=False, error=str(error))

    threading.Thread(target=run, daemon=True).start()
