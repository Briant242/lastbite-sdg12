"""Slows down password guessing.

Failures are kept in memory, which is fine while the app runs as one process (see Procfile).
"""
import threading
import time

from flask import current_app, request

WINDOW_SECONDS = 15 * 60
MAX_PER_ACCOUNT = 5  # failures for one email from one address
MAX_PER_ADDRESS = 30  # failures from one address, any email
MAX_TRACKED = 10_000

_lock = threading.Lock()


def _failures() -> dict:
    return current_app.extensions.setdefault("login_failures", {})


def _account_key(email: str) -> tuple:
    return "account", request.remote_addr, email


def _address_key() -> tuple:
    return "address", request.remote_addr


def _recent(key: tuple) -> list:
    cutoff = time.monotonic() - WINDOW_SECONDS
    return [t for t in _failures().get(key, []) if t > cutoff]


def is_blocked(email: str) -> bool:
    with _lock:
        return (
            len(_recent(_account_key(email))) >= MAX_PER_ACCOUNT
            or len(_recent(_address_key())) >= MAX_PER_ADDRESS
        )


def record_failure(email: str) -> None:
    with _lock:
        failures = _failures()
        if len(failures) > MAX_TRACKED:
            for key in list(failures):
                if not _recent(key):
                    del failures[key]
        for key in (_account_key(email), _address_key()):
            failures[key] = _recent(key) + [time.monotonic()]


def clear(email: str) -> None:
    with _lock:
        _failures().pop(_account_key(email), None)
