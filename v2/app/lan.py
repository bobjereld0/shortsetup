"""Lets other devices on the same wifi use the app, behind a password and an encrypted connection."""
import datetime
import ipaddress
import json
import os
import secrets
import socket
import ssl
import threading
import time

from . import paths, profiles, store

SESSION_SECONDS = 12 * 3600
_sessions = {}
_failures = {}
_lock = threading.Lock()


def _config():
    return store.settings(paths.OWNER)["lan"]


def enabled():
    config = _config()
    return bool(config["enabled"] and config["hash"])


def configure(on, password=None):
    config = _config()
    if password is not None and password != "":
        if len(password) < 8:
            raise ValueError("The wifi password needs at least 8 characters")
        config = {**config, "hash": profiles.hash_password(password)}
        with _lock:
            _sessions.clear()
    if on and not config["hash"]:
        raise ValueError("Choose a password before turning this on")
    store.save_settings({"lan": {**config, "enabled": bool(on)}}, paths.OWNER)
    if not on:
        with _lock:
            _sessions.clear()


def addresses():
    found = set()
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.connect(("10.255.255.255", 1))
        found.add(probe.getsockname()[0])
        probe.close()
    except OSError:
        pass
    try:
        found.update(info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    return sorted(ip for ip in found if not ip.startswith("127."))


def host_allowed(header, port):
    """Only the computer's own addresses and name. A web page on another domain cannot reach the app."""
    host, _, given = header.rpartition(":")
    if not host or given != str(port):
        return False
    host = host.strip("[]").lower()
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return host in ("localhost", socket.gethostname().lower()) or host.endswith(".local")


def _locked(ip):
    count, until = _failures.get(ip, (0, 0))
    return max(0, int(until - time.time())) if count >= 5 else 0


def login(ip, wifi_password, name, own_password, create):
    if not enabled():
        raise ValueError("Sign-in from other devices is turned off")
    with _lock:
        wait = _locked(ip)
        if wait:
            raise ValueError(f"Too many wrong tries. Wait {wait} seconds")
    try:
        if not profiles.check_password(wifi_password, _config()["hash"]):
            raise ValueError("Wrong wifi password")
        user_id = profiles.create(name, own_password) if create else profiles.sign_in(name, own_password)
    except ValueError as error:
        with _lock:
            count = _failures.get(ip, (0, 0))[0] + 1
            _failures[ip] = (count, time.time() + min(900, 15 * 2 ** max(0, count - 5)))
        raise error
    with _lock:
        _failures.pop(ip, None)
        token = secrets.token_urlsafe(32)
        _sessions[token] = (user_id, time.time() + SESSION_SECONDS)
    return token


def user_for(token):
    with _lock:
        for old in [t for t, (_, until) in _sessions.items() if until < time.time()]:
            del _sessions[old]
        entry = _sessions.get(token)
    return entry[0] if entry else None


def logout(token):
    with _lock:
        _sessions.pop(token, None)


def certificate():
    """A self-made certificate for this computer's addresses. Browsers warn about it once; the traffic is still encrypted."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    folder = paths.DATA / "lan"
    cert_file, key_file, marker = folder / "cert.pem", folder / "key.pem", folder / "names.json"
    names = sorted({*addresses(), socket.gethostname()})
    if all(f.exists() for f in (cert_file, key_file, marker)) and store.read_json(marker, None) == names:
        return cert_file, key_file
    folder.mkdir(parents=True, exist_ok=True)
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Shorts Studio")])
    alternatives = [x509.DNSName(name) if not name.replace(".", "").isdigit() else x509.IPAddress(ipaddress.ip_address(name))
                    for name in names]
    now = datetime.datetime.now(datetime.timezone.utc)
    certificate_ = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
                    .public_key(key.public_key()).serial_number(x509.random_serial_number())
                    .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=730))
                    .add_extension(x509.SubjectAlternativeName(alternatives), critical=False)
                    .sign(key, hashes.SHA256()))
    descriptor = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as file:
        file.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()))
    cert_file.write_bytes(certificate_.public_bytes(serialization.Encoding.PEM))
    marker.write_text(json.dumps(names))
    return cert_file, key_file


def tls_context():
    cert_file, key_file = certificate()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert_file, key_file)
    return context
