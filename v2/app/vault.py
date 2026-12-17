"""Encrypts API keys and sign-in tokens before they are written to disk.

Windows: Data Protection API, so only this Windows user on this computer can read them.
Other systems: AES-256-GCM with a random key kept in a file that only this user can open.
"""
import base64
import os
import secrets

from .paths import DATA

WINDOWS = "enc1:"
AES = "enc2:"
KEY_FILE = DATA / "vault.key"


def sealed(text):
    return isinstance(text, str) and text.startswith((WINDOWS, AES))


def _dpapi(data, protect):
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    crypt, kernel = ctypes.windll.crypt32, ctypes.windll.kernel32
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    buffer = ctypes.create_string_buffer(data, len(data))
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    result = Blob()
    call = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    if not call(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise OSError("Windows could not process the saved secret")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel.LocalFree(ctypes.cast(result.data, ctypes.c_void_p))


def _key():
    if not KEY_FILE.exists():
        KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as file:
            file.write(secrets.token_bytes(32))
    return KEY_FILE.read_bytes()


def seal(text):
    if not text or sealed(text):
        return text
    data = text.encode()
    if os.name == "nt":
        return WINDOWS + base64.b64encode(_dpapi(data, True)).decode()
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = secrets.token_bytes(12)
    return AES + base64.b64encode(nonce + AESGCM(_key()).encrypt(nonce, data, None)).decode()


def reveal(text):
    """Returns the secret, or an empty string when it cannot be opened on this computer."""
    if not sealed(text):
        return text
    try:
        raw = base64.b64decode(text[len(WINDOWS):])
        if text.startswith(WINDOWS):
            return _dpapi(raw, False).decode()
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM(_key()).decrypt(raw[:12], raw[12:], None).decode()
    except Exception as error:
        print(f"A saved secret could not be opened and must be entered again: {error}")
        return ""
