"""Limits repeated failed sign-ins.

Counts are kept in memory, so they cover one API process and reset when it restarts. That fits
the single-server deployment; running several processes would need a shared store.
"""

from __future__ import annotations

import threading
import time

from app.errors import AppError

WINDOW_SECONDS = 15 * 60
MAX_PER_USER = 5  # failures for one username from one address
MAX_PER_ADDRESS = 30  # failures from one address, whatever the username
_MAX_KEYS = 10_000

_failures: dict[tuple[str, ...], list[float]] = {}
_lock = threading.Lock()


def _limits(address: str, username: str) -> list[tuple[tuple[str, ...], int]]:
    return [((address, username.lower()[:200]), MAX_PER_USER), ((address,), MAX_PER_ADDRESS)]


def attempt(address: str, username: str) -> None:
    """Count a sign-in attempt, or refuse it when there have been too many failures.

    Counting before the password is checked means parallel guesses can't slip past the limit.
    """
    now = time.monotonic()
    with _lock:
        if len(_failures) > _MAX_KEYS:
            for key in [k for k, v in _failures.items() if now - v[-1] >= WINDOW_SECONDS]:
                del _failures[key]
        limits = _limits(address, username)
        for key, limit in limits:
            recent = [t for t in _failures.get(key, []) if now - t < WINDOW_SECONDS]
            if len(recent) >= limit:
                minutes = max(1, round((WINDOW_SECONDS - (now - recent[0])) / 60))
                raise AppError(429, "too_many_attempts", f"Too many failed sign-ins. Try again in {minutes} minutes.")
            if recent:
                _failures[key] = recent
            else:
                _failures.pop(key, None)
        for key, _ in limits:
            _failures.setdefault(key, []).append(now)


def succeeded(address: str, username: str) -> None:
    """Forget the failures for this user, and take the successful attempt off the address's count."""
    with _lock:
        user_key, address_key = (key for key, _ in _limits(address, username))
        _failures.pop(user_key, None)
        times = _failures.get(address_key)
        if times:
            times.pop()
            if not times:
                del _failures[address_key]


def reset() -> None:
    with _lock:
        _failures.clear()
