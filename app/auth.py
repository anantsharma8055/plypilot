"""Team logins: who is using PlyPilot, and what they may do.

* Each team member has a username and a password. Passwords are stored only as salted scrypt hashes.
* A login sets a signed, HttpOnly session cookie. Changing or resetting a password, or turning a
  member off, ends their open sessions (the cookie carries a session version that must still match).
* Roles: an **owner** manages the team, prices, customers and settings and can approve quotes.
  **Staff** read orders, edit and draft them, ask customers questions and adjust stock; they approve
  quotes only if the owner allows it.
* There is no default password. A fresh install shows a one-time setup screen that creates the
  first owner; after that the setup endpoint refuses.

Users live in the database (plypilot_kv "users") when DATABASE_URL is set, else in users.json.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

from .catalogue import DATA_DIR

USERS_FILE = DATA_DIR / "users.json"
SECRET_FILE = DATA_DIR / "session_secret"
COOKIE = "pp_session"
SESSION_DAYS = 14
USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,32}$")
MIN_PASSWORD = 8

_lock = threading.RLock()
_cache: dict = {}


class AuthError(Exception):
    """Wrong input for a team or login action; the message is safe to show."""


# ---------------------------------------------------------------- storage
def _load() -> list[dict]:
    from . import db
    if db.enabled():  # read every time, so a reset on one server instance applies on all of them
        return db.kv_get("users") or []
    if USERS_FILE.exists():
        try:
            return json.loads(USERS_FILE.read_text())
        except json.JSONDecodeError:
            return []
    return []


def _save(users: list[dict]) -> None:
    from . import db
    if db.enabled():
        db.kv_set("users", users)
        return
    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    USERS_FILE.write_text(json.dumps(users, indent=2, ensure_ascii=False))
    try:
        os.chmod(USERS_FILE, 0o600)
    except OSError:
        pass


def reset_cache() -> None:
    _cache.clear()


def _secret() -> bytes:
    """Key that signs session cookies: PLYPILOT_SECRET if set, else one generated and kept with the data."""
    if env := os.environ.get("PLYPILOT_SECRET"):
        return env.encode()
    with _lock:
        if "secret" in _cache:
            return _cache["secret"]
        from . import db
        if db.enabled():
            s = db.kv_get("session_secret")
            if not s:
                s = secrets.token_hex(32)
                db.kv_set("session_secret", s)
        elif SECRET_FILE.exists():
            s = SECRET_FILE.read_text().strip()
        else:
            s = secrets.token_hex(32)
            SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
            SECRET_FILE.write_text(s)
            try:
                os.chmod(SECRET_FILE, 0o600)
            except OSError:
                pass
        _cache["secret"] = s.encode()
        return _cache["secret"]


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${h.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, h = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=len(h) // 2)
        return hmac.compare_digest(got.hex(), h)
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = hash_password(secrets.token_hex(8))  # equal work for unknown usernames


def _check_new_password(pw: str) -> None:
    if len(pw or "") < MIN_PASSWORD:
        raise AuthError(f"password must be at least {MIN_PASSWORD} characters")


# ---------------------------------------------------------------- users
def public(u: dict) -> dict:
    return {"username": u["username"], "name": u["name"], "role": u["role"], "title": u.get("title") or "",
            "can_approve": u["role"] == "owner" or bool(u.get("can_approve")), "active": u.get("active", True)}


def setup_needed() -> bool:
    return not _load()


def users() -> list[dict]:
    return [public(u) for u in _load()]


def get_user(username: str) -> dict | None:
    return next((u for u in _load() if u["username"] == username), None)


def _active_owners(us: list[dict]) -> int:
    return sum(1 for u in us if u["role"] == "owner" and u.get("active", True))


def create_user(*, username: str, name: str, password: str, role: str = "staff", can_approve: bool = False,
                title: str = "") -> dict:
    username = (username or "").strip().lower()
    if not USERNAME_RE.match(username):
        raise AuthError("username: 3 to 32 characters, letters, numbers, dot, dash or underscore")
    if not (name or "").strip():
        raise AuthError("name is required")
    if role not in ("owner", "staff"):
        raise AuthError("role must be owner or staff")
    _check_new_password(password)
    with _lock:
        us = list(_load())
        if any(u["username"] == username for u in us):
            raise AuthError(f"username {username} is taken")
        u = {"username": username, "name": name.strip(), "title": (title or "").strip(), "role": role,
             "can_approve": role == "owner" or bool(can_approve), "active": True,
             "pw": hash_password(password), "sv": 1, "created_at": int(time.time())}
        _save(us + [u])
        return u


def setup_owner(*, username: str, name: str, password: str) -> dict:
    with _lock:
        if not setup_needed():
            raise AuthError("setup is already done; sign in instead")
        return create_user(username=username, name=name, password=password, role="owner", title="Owner")


def update_user(username: str, *, by: dict, name: str | None = None, title: str | None = None, role: str | None = None,
                can_approve: bool | None = None, active: bool | None = None, password: str | None = None) -> dict:
    with _lock:
        us = [dict(u) for u in _load()]
        u = next((x for x in us if x["username"] == username), None)
        if u is None:
            raise KeyError(username)
        if name is not None:
            if not name.strip():
                raise AuthError("name is required")
            u["name"] = name.strip()
        if title is not None:
            u["title"] = title.strip()
        if role is not None:
            if role not in ("owner", "staff"):
                raise AuthError("role must be owner or staff")
            u["role"] = role
        if can_approve is not None:
            u["can_approve"] = bool(can_approve)
        if u["role"] == "owner":
            u["can_approve"] = True
        if active is not None:
            if not active and username == by["username"]:
                raise AuthError("you can't turn off your own login")
            u["active"] = bool(active)
            if not active:
                u["sv"] = u.get("sv", 1) + 1
        if password is not None:
            _check_new_password(password)
            u["pw"] = hash_password(password)
            u["sv"] = u.get("sv", 1) + 1
        if _active_owners(us) == 0:
            raise AuthError("the shop needs at least one active owner")
        _save(us)
        return u


def delete_user(username: str, *, by: dict) -> None:
    with _lock:
        us = _load()
        if username == by["username"]:
            raise AuthError("you can't remove yourself")
        if not any(u["username"] == username for u in us):
            raise KeyError(username)
        rest = [u for u in us if u["username"] != username]
        if _active_owners(rest) == 0:
            raise AuthError("the shop needs at least one active owner")
        _save(rest)


def change_own_password(username: str, current: str, new: str) -> dict:
    u = get_user(username)
    if u is None or not check_password(current or "", u["pw"]):
        raise AuthError("current password is wrong")
    return update_user(username, by=u, password=new)


# ---------------------------------------------------------------- login and sessions
_fails: dict[str, list[float]] = {}
MAX_FAILS, WINDOW = 5, 300


def _throttled(key: str) -> bool:
    now = time.time()
    _fails[key] = [t for t in _fails.get(key, []) if now - t < WINDOW]
    return len(_fails[key]) >= MAX_FAILS


def login(username: str, password: str, client: str = "") -> dict:
    username = (username or "").strip().lower()
    key = f"{username}|{client}"
    if _throttled(key) or _throttled(f"*|{client}"):
        raise PermissionError("too many failed sign-ins; wait a few minutes and try again")
    u = get_user(username)
    ok = check_password(password or "", u["pw"] if u else _DUMMY_HASH)
    if not (u and ok and u.get("active", True)):
        for k in (key, f"*|{client}"):
            _fails.setdefault(k, []).append(time.time())
        raise AuthError("wrong username or password")
    _fails.pop(key, None)
    return u


def make_token(u: dict) -> str:
    payload = json.dumps({"u": u["username"], "v": u.get("sv", 1), "exp": int(time.time()) + SESSION_DAYS * 86400},
                         separators=(",", ":")).encode()
    body = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    sig = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def user_from_token(token: str | None) -> dict | None:
    if not token or "." not in token:
        return None
    body, sig = token.rsplit(".", 1)
    if not hmac.compare_digest(hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest(), sig):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except ValueError:
        return None
    if data.get("exp", 0) < time.time():
        return None
    u = get_user(data.get("u", ""))
    if u is None or not u.get("active", True) or u.get("sv", 1) != data.get("v"):
        return None
    return u
