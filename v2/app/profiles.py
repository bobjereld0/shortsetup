"""People who join over the wifi. Each has a name and a password and gets a workspace of their own."""
import hashlib
import hmac
import re
import secrets

from . import paths, store

FILE = paths.DATA / "users.json"
NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 _.-]{0,22}[A-Za-z0-9])?")
RESERVED = {"host", "owner", "guests"}
ROUNDS = 200_000


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ROUNDS)
    return f"pbkdf2${ROUNDS}${salt.hex()}${digest.hex()}"


def check_password(password, stored):
    try:
        _, rounds, salt, digest = stored.split("$")
        attempt = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(attempt, bytes.fromhex(digest))
    except (ValueError, AttributeError):
        return False


def _all():
    return store.read_json(FILE, {})


def names():
    return sorted(person["name"] for person in _all().values())


def name_of(user_id):
    return "Host" if user_id == paths.OWNER else _all().get(user_id, {}).get("name", "Guest")


def _find(name):
    return next((uid for uid, person in _all().items() if person["name"].lower() == name.strip().lower()), None)


def create(name, password):
    name = name.strip()
    if not NAME.fullmatch(name) or name.lower() in RESERVED:
        raise ValueError("Use 1 to 24 letters, numbers or spaces for your name")
    if len(password) < 6:
        raise ValueError("Your own password needs at least 6 characters")
    with store.LOCK:
        if _find(name):
            raise ValueError("That name is taken. Sign in with it, or pick another name")
        people, user_id = _all(), secrets.token_hex(6)
        people[user_id] = {"name": name, "hash": hash_password(password)}
        store.write_json(FILE, people)
    return user_id


def sign_in(name, password):
    user_id = _find(name)
    if user_id is None:
        raise ValueError("No one has that name yet. Tick \"I'm new here\" to create it")
    if not check_password(password, _all()[user_id]["hash"]):
        raise ValueError("Wrong name or password")
    return user_id
