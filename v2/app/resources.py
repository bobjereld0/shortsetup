"""Keeps part of the computer free so the rest of the machine stays responsive."""
import os
import threading

percent = 80
_job = None
_niced = False
slots = threading.BoundedSemaphore(2 if (os.cpu_count() or 1) >= 4 else 1)


def threads():
    return max(1, int((os.cpu_count() or 1) * percent / 100))


def _cap_windows():
    """Windows job object: the app and every program it starts share one CPU limit."""
    global _job
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.windll.kernel32
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]

    class RateControl(ctypes.Structure):
        _fields_ = [("ControlFlags", wintypes.DWORD), ("CpuRate", wintypes.DWORD)]

    kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x4000)
    if _job is None:
        _job = kernel.CreateJobObjectW(None, None)
        if not _job or not kernel.AssignProcessToJobObject(_job, kernel.GetCurrentProcess()):
            _job = None
            return False
    info = RateControl(0x1 | 0x4, percent * 100)
    return bool(kernel.SetInformationJobObject(_job, 15, ctypes.byref(info), ctypes.sizeof(info)))


def apply(value=None):
    """Sets the share of the computer the app may use. Returns True when a hard limit is active."""
    global percent, _niced
    if value is not None:
        percent = max(30, min(100, int(value)))
    try:
        if os.name == "nt":
            return _cap_windows()
        if not _niced:
            os.nice(5)
            _niced = True
    except Exception as error:
        print(f"Could not limit CPU use: {error}")
    return False


def info():
    return {"percent": percent, "threads": threads(), "cores": os.cpu_count() or 1}
