"""Lets one computer lend its disks and processing power to another one that runs Shorts Studio."""
import base64
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import string
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode

from . import lan, paths, resources, store

TIMEOUT = 4
FLAGS = ("storage", "processing", "cpu", "ram", "gpu")
PSEUDO = {"tmpfs", "devtmpfs", "squashfs", "overlay", "proc", "sysfs", "cgroup", "cgroup2", "autofs", "efivarfs",
          "devpts", "securityfs", "pstore", "bpf", "tracefs", "debugfs", "configfs", "fusectl", "mqueue", "hugetlbs",
          "ramfs", "binfmt_misc", "nsfs", "fuse.portal", "fuse.gvfsd-fuse"}
FOLDER = "Shorts"
SAFE = re.compile(r'[^\\/:*?"<>|\x00-\x1f]+')


def _own():
    return store.settings(paths.OWNER)["helper"]


def self_config():
    config = _own()
    if not config["key"]:
        config = {**config, "key": secrets.token_urlsafe(32)}
        store.save_settings({"helper": config}, paths.OWNER)
    return config


def enabled():
    return bool(_own()["enabled"])


def name():
    return _own()["name"] or socket.gethostname()


def gigabytes():
    try:
        if os.name == "nt":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("free", ctypes.c_ulonglong), ("pt", ctypes.c_ulonglong), ("pf", ctypes.c_ulonglong),
                            ("vt", ctypes.c_ulonglong), ("vf", ctypes.c_ulonglong), ("ve", ctypes.c_ulonglong)]

            status = Status(ctypes.sizeof(Status))
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            return round(status.total / 2 ** 30, 1)
        with open("/proc/meminfo", encoding="utf-8") as file:
            return round(int(file.readline().split()[1]) / 2 ** 20, 1)
    except (OSError, ValueError, AttributeError):
        return 0


def has_gpu():
    try:
        import ctranslate2
        return bool(ctranslate2.get_cuda_device_count())
    except Exception:
        return False


def drives():
    """Every place files can be kept. Windows has letters; Linux and Mac have mounted folders."""
    found = []
    if os.name == "nt":
        import ctypes

        kernel = ctypes.windll.kernel32
        mask = kernel.GetLogicalDrives()
        for index, letter in enumerate(string.ascii_uppercase):
            root = f"{letter}:\\"
            if not mask >> index & 1 or kernel.GetDriveTypeW(root) not in (2, 3, 4):
                continue
            label = ctypes.create_unicode_buffer(261)
            kernel.GetVolumeInformationW(root, label, 261, None, None, None, None, 0)
            found.append((f"{letter}:", label.value, Path(root)))
    else:
        found.append(("home", "Home folder", Path.home()))
        prefixes = ("/mnt", "/media", "/run/media", "/Volumes")
        try:
            lines = Path("/proc/mounts").read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        seen = set()
        for line in lines:
            fields = line.split()
            if len(fields) < 3 or fields[2] in PSEUDO:
                continue
            mount = fields[1].replace("\\040", " ")
            if mount.startswith(prefixes) and mount not in seen:
                seen.add(mount)
                found.append((mount, Path(mount).name, Path(mount)))
        if sys.platform == "darwin" and Path("/Volumes").is_dir():
            for entry in Path("/Volumes").iterdir():
                if str(entry) not in seen and entry.is_dir():
                    found.append((str(entry), entry.name, entry))
    result = []
    for drive_id, label, root in found:
        try:
            usage = shutil.disk_usage(root)
        except OSError:
            continue
        result.append({"id": drive_id, "label": label, "path": str(root), "total": usage.total, "free": usage.free,
                       "writable": os.access(root, os.W_OK)})
    return result


def drive_root(drive_id):
    match = next((d for d in drives() if d["id"] == drive_id), None)
    if not match:
        raise ValueError("That drive is not available on this computer")
    return Path(match["path"])


def fingerprint():
    cert_file, _ = lan.certificate()
    der = ssl.PEM_cert_to_DER_cert(cert_file.read_text(encoding="ascii"))
    return hashlib.sha256(der).hexdigest()


def pairing_code(port):
    config = self_config()
    names = [*lan.addresses(), socket.gethostname()]
    payload = {"n": name(), "a": names, "p": port, "k": config["key"], "f": fingerprint()}
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")


def authorized(key):
    return enabled() and hmac.compare_digest(str(key), self_config()["key"])


def status():
    config = self_config()
    percent = store.settings(paths.OWNER)["cpu_percent"]
    return {
        "name": name(), "os": "Windows" if os.name == "nt" else ("Mac" if sys.platform == "darwin" else "Linux"),
        "cores": os.cpu_count() or 1, "ram": gigabytes(), "gpu": has_gpu(), "percent": percent,
        **{flag: bool(config[flag]) for flag in FLAGS},
        "drives": drives() if config["storage"] else [],
    }


def configure_self(changes):
    config = self_config()
    update = {}
    if "name" in changes:
        update["name"] = str(changes["name"]).strip()[:40]
    if "enabled" in changes:
        update["enabled"] = changes["enabled"] is True
    for flag in FLAGS:
        if flag in changes:
            update[flag] = changes[flag] is True
    if update.get("processing") is True and not any(update.get(f, config[f]) for f in ("cpu", "ram", "gpu")):
        update.update(cpu=True, ram=True, gpu=True)
    store.save_settings({"helper": {**config, **update}}, paths.OWNER)
    if "percent" in changes:
        percent = max(30, min(100, int(changes["percent"])))
        store.save_settings({"cpu_percent": percent}, paths.OWNER)
        resources.apply(percent)
    return status()


def self_view(port):
    config = self_config()
    return {**status(), "enabled": bool(config["enabled"]), "code": pairing_code(port) if config["enabled"] else ""}


def devices():
    return store.settings(paths.OWNER)["helpers"]


def device(device_id):
    found = next((d for d in devices() if d["id"] == device_id), None)
    if not found:
        raise ValueError("That helper PC is not in the list any more")
    return found


class Pinned(http.client.HTTPSConnection):
    def __init__(self, host, port, fingerprint, timeout):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        super().__init__(host, port, timeout=timeout, context=context)
        self.fingerprint = fingerprint

    def connect(self):
        super().connect()
        der = self.sock.getpeercert(binary_form=True)
        if not der or not hmac.compare_digest(hashlib.sha256(der).hexdigest(), self.fingerprint):
            self.close()
            raise ValueError("The security certificate of that PC changed. Remove it and add it again with a new code")


def connect(entry, timeout=TIMEOUT):
    """Tries each known address of the helper until one answers."""
    last = None
    for address in entry["addresses"]:
        connection = Pinned(address, entry["port"], entry["fingerprint"], timeout)
        try:
            connection.connect()
            return connection
        except ValueError:
            raise
        except OSError as error:
            last = error
    raise ValueError(f"Could not reach {entry['name']}. Is it on, on the same network, and running Shorts Studio? ({last})")


def call(entry, method, path, body=None, timeout=TIMEOUT):
    connection = connect(entry, timeout)
    try:
        data = json.dumps(body).encode() if body is not None else None
        headers = {"X-Helper-Key": entry["key"], "Content-Type": "application/json"}
        connection.request(method, path, data, headers)
        response = connection.getresponse()
        text = response.read()
    finally:
        connection.close()
    try:
        result = json.loads(text or b"{}")
    except ValueError:
        result = {}
    if response.status == 403:
        raise ValueError(f"{entry['name']} says this PC is not allowed. Turn helper mode on there and add it again")
    if response.status >= 400:
        raise ValueError(result.get("error") or f"{entry['name']} could not do that")
    return result


def add(code):
    try:
        padded = code.strip() + "=" * (-len(code.strip()) % 4)
        info = json.loads(base64.urlsafe_b64decode(padded))
        entry = {"id": uuid.uuid4().hex[:8], "name": str(info["n"]), "addresses": [str(a) for a in info["a"]],
                 "port": int(info["p"]), "key": str(info["k"]), "fingerprint": str(info["f"])}
    except (ValueError, KeyError, TypeError):
        raise ValueError("That code is not right. Copy it again from the other PC")
    found = call(entry, "GET", "/api/helper/status")
    entry["name"] = found.get("name") or entry["name"]
    current = [d for d in devices() if d["fingerprint"] != entry["fingerprint"]]
    store.save_settings({"helpers": [*current, entry]}, paths.OWNER)
    return entry


def remove(device_id):
    store.save_settings({"helpers": [d for d in devices() if d["id"] != device_id]}, paths.OWNER)


def configure_device(device_id, changes):
    entry = device(device_id)
    return call(entry, "POST", "/api/helper/config", changes)


def view():
    entries = devices()

    def look(entry):
        shown = {"id": entry["id"], "name": entry["name"]}
        try:
            return {**shown, "online": True, **call(entry, "GET", "/api/helper/status")}
        except ValueError as error:
            return {**shown, "online": False, "error": str(error)}

    with ThreadPoolExecutor(max_workers=max(1, len(entries))) as pool:
        return list(pool.map(look, entries))


def _storage_on():
    if not (enabled() and self_config()["storage"]):
        raise ValueError("Storing videos is turned off on that PC")


def stored_path(drive, folder, name=None):
    _storage_on()
    for part in (folder, name):
        if part is not None and (part in ("", ".", "..") or not SAFE.fullmatch(part)):
            raise ValueError("That name is not allowed")
    path = drive_root(drive) / FOLDER / folder
    return path / name if name is not None else path


def stored():
    _storage_on()
    found = []
    for drive in drives():
        root = Path(drive["path"]) / FOLDER
        if not root.is_dir():
            continue
        for folder in sorted(root.iterdir()):
            if folder.is_dir():
                files = [{"name": f.name, "bytes": f.stat().st_size} for f in sorted(folder.iterdir())
                         if f.is_file() and not f.name.endswith(".part")]
                found.append({"drive": drive["id"], "folder": folder.name, "files": files})
    return found


def receive(drive, folder, name, length, stream):
    return receive_to(stored_path(drive, folder, name), length, stream)


def receive_to(target, length, stream):
    target.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(target.parent).free < length + 50_000_000:
        raise ValueError("There is not enough free space on that drive")
    partial = target.with_name(target.name + ".part")
    left = length
    try:
        with partial.open("wb") as file:
            while left:
                chunk = stream.read(min(1 << 20, left))
                if not chunk:
                    raise ConnectionError("The transfer was cut off")
                file.write(chunk)
                left -= len(chunk)
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    return {"bytes": target.stat().st_size}


def discard(drive, folder, name, forever):
    from . import library

    path = stored_path(drive, folder, name)
    library._discard(path, forever)
    if name is not None and path.parent.is_dir() and not any(path.parent.iterdir()):
        path.parent.rmdir()
    return {}


def upload(entry, drive, folder, path, progress=None, kind="file", name=None):
    size = path.stat().st_size
    connection = connect(entry, 600)
    query = urlencode({"drive": drive, "folder": folder, "name": name or path.name})
    try:
        with path.open("rb") as file:
            body = _Counting(file, size, progress)
            connection.request("PUT", f"/api/helper/{kind}?{query}", body,
                               {"X-Helper-Key": entry["key"], "Content-Length": str(size),
                                "Content-Type": "application/octet-stream"})
            response = connection.getresponse()
            result = json.loads(response.read() or b"{}")
    finally:
        connection.close()
    if response.status >= 400:
        raise ValueError(result.get("error") or f"{entry['name']} could not store the file")
    if result.get("bytes") != size:
        raise ValueError(f"{entry['name']} did not receive all of {path.name}")


class _Counting:
    def __init__(self, file, size, progress):
        self.file, self.size, self.progress, self.sent = file, size, progress, 0

    def read(self, amount=-1):
        data = self.file.read(amount)
        self.sent += len(data)
        if self.progress and self.size:
            self.progress(self.sent / self.size)
        return data


def open_file(entry, drive, folder, name, range_header=None):
    connection = connect(entry, 60)
    headers = {"X-Helper-Key": entry["key"]}
    if range_header:
        headers["Range"] = range_header
    connection.request("GET", "/api/helper/file?" + urlencode({"drive": drive, "folder": folder, "name": name}), headers=headers)
    return connection, connection.getresponse()


def download(entry, drive, folder, name, target, progress=None):
    connection, response = open_file(entry, drive, folder, name)
    partial = target.with_name(target.name + ".part")
    try:
        if response.status != 200:
            raise ValueError(f"{entry['name']} no longer has {name}")
        total = int(response.getheader("Content-Length") or 0)
        got = 0
        target.parent.mkdir(parents=True, exist_ok=True)
        with partial.open("wb") as file:
            while True:
                chunk = response.read(1 << 20)
                if not chunk:
                    break
                file.write(chunk)
                got += len(chunk)
                if progress and total:
                    progress(got / total)
        if total and got != total:
            raise ValueError(f"The transfer of {name} was cut off")
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
        connection.close()


def serve(parts, body):
    """What another computer may ask of this one once it has the key."""
    action = parts[2] if len(parts) > 2 else ""
    if action == "status":
        return status()
    if action == "job":
        from . import work
        return work.serve(body)
    if action == "stored":
        return {"items": stored()}
    if action == "delete":
        return discard(str(body.get("drive")), str(body.get("folder")), body.get("name"), body.get("forever") is True)
    if action == "config":
        return configure_self({k: v for k, v in body.items() if k in (*FLAGS, "percent")})
    raise ValueError("Unknown request")

