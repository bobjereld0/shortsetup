import contextvars
import subprocess
import threading
import traceback

from . import notify, resources, store

_jobs = {}
_lock = threading.Lock()
_flags = {}
_done = {}
current = contextvars.ContextVar("job", default=None)


class Cancelled(BaseException):
    """Raised inside a job when the person pressed Cancel.

    It is deliberately not an Exception, so the "carry on if this fails" handlers in the work do not swallow it.
    """


def status(key):
    return dict(_jobs.get(key, {"busy": False, "label": "", "progress": 0, "error": ""}))


def any_busy():
    return any(job["busy"] for job in list(_jobs.values()))


def report(key, label, progress=None):
    if _flags.get(key):
        raise Cancelled()
    _jobs[key].update(label=label, progress=progress)


def cancel(key, wait=10):
    """Asks the running work to stop and waits for it to let go. Returns False when nothing was running."""
    job = _jobs.get(key)
    if not job or not job["busy"]:
        return False
    if not job.get("cancellable", True):
        raise ValueError("This cannot be cancelled once it has started")
    _flags[key] = True
    done = _done.get(key)
    if done:
        done.wait(wait)
    return True


def run(args, check=True, **options):
    """Like subprocess.run, but Cancel stops the program straight away."""
    key = current.get()
    process = subprocess.Popen(args, **options)
    while True:
        try:
            out, err = process.communicate(timeout=0.3)
            break
        except subprocess.TimeoutExpired:
            if key and _flags.get(key):
                process.kill()
                process.communicate()
                raise Cancelled() from None
    if check and process.returncode:
        raise subprocess.CalledProcessError(process.returncode, args, out, err)
    return subprocess.CompletedProcess(args, process.returncode, out, err)


def _title(key):
    try:
        return store.load_project(key)["title"]
    except (ValueError, KeyError, OSError):
        return ""


def start(key, work, heavy=False, finished=None, cancellable=True, on_cancel=None):
    """Runs work in the background. Heavy work waits its turn so several people do not slow each other down.

    finished is (kind, headline, hint) for the notice shown when the work ends well.
    """
    with _lock:
        if _jobs.get(key, {}).get("busy"):
            raise ValueError("Something is already running for this video")
        _jobs[key] = {"busy": True, "label": "Starting", "progress": None, "error": "", "cancellable": cancellable}
        _flags[key] = False
        _done[key] = threading.Event()
    context = contextvars.copy_context()

    def run():
        queued = False
        current.set(key)
        try:
            if heavy:
                while not resources.slots.acquire(timeout=0.5):
                    report(key, "Waiting for other work to finish")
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
        except Cancelled:
            print("Cancelled by the person.")
            _jobs[key].update(busy=False, label="", progress=0, error="")
            if on_cancel:
                try:
                    on_cancel()
                except Exception as error:
                    print(f"Could not clean up after cancelling: {error}")
        except Exception as error:
            traceback.print_exc()
            _jobs[key].update(busy=False, error=str(error))
            if not getattr(error, "notified", False):
                title = _title(key)
                notify.push("error", "Something needs your attention", f"{title}: {error}" if title else str(error), project=key)
        finally:
            _done[key].set()

    threading.Thread(target=lambda: context.run(run), daemon=True).start()
