"""In-memory sign-in throttle. Enough for a single worker process (see Procfile / render.yaml)."""
import threading
import time

from flask import current_app, request

WINDOW_SECONDS = 15 * 60
MAX_PER_ACCOUNT = 5   # failures for one email from one address
MAX_PER_ADDRESS = 30  # failures from one address across all emails

_lock = threading.Lock()


def _store() -> dict:
    return current_app.extensions.setdefault("login_failures", {})


def _keys(email: str):
    ip = request.remote_addr or "?"
    return (("account", ip, email), MAX_PER_ACCOUNT), (("address", ip), MAX_PER_ADDRESS)


def _recent(key) -> list:
    cutoff = time.monotonic() - WINDOW_SECONDS
    hits = [t for t in _store().get(key, []) if t > cutoff]
    if hits:
        _store()[key] = hits
    else:
        _store().pop(key, None)
    return hits


def is_blocked(email: str) -> bool:
    with _lock:
        return any(len(_recent(key)) >= limit for key, limit in _keys(email))


def record_failure(email: str) -> None:
    with _lock:
        for key, _ in _keys(email):
            _store()[key] = _recent(key) + [time.monotonic()]


def clear(email: str) -> None:
    with _lock:
        _store().pop(_keys(email)[0][0], None)
