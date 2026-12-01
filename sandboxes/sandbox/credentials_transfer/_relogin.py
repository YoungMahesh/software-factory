"""Re-entering the dashboard login before a Credentials Transfer, with a throttle on wrong answers.

The dashboard's same-origin proxy adds the Basic Auth header itself, so this check cannot rely on the header: the
request carries the password again and it is compared here with ``WEB_UI_PASSWORD``. The throttle is global because
every request reaches the backend from the proxy, so there is no useful client address, and it counts only wrong
answers. While it is locked the password is not even compared, so a lockout cannot be used to tell a right guess from
a wrong one.
"""

import hashlib
import hmac
import os
import threading
import time
from collections.abc import Callable

MAX_FAILURES = 5
WINDOW_SECONDS = 600


class WrongPassword(Exception):
    """The dashboard password was not right."""


class LockedOut(Exception):
    """Too many wrong answers; ``retry_after`` is the whole seconds until another try is allowed."""

    def __init__(self, retry_after: int):
        super().__init__("locked")
        self.retry_after = retry_after


class NotConfigured(Exception):
    """The backend has no dashboard password, so no transfer can be authorized."""


def _digest(value: str) -> bytes:
    # Hashing first makes the comparison independent of the length of either password.
    return hashlib.sha256(value.encode("utf-8")).digest()


class LoginGate:
    def __init__(self, expected: Callable[[], str | None] | None = None, clock: Callable[[], float] = time.monotonic,
                 max_failures: int = MAX_FAILURES, window: float = WINDOW_SECONDS):
        self._expected = expected or (lambda: os.environ.get("WEB_UI_PASSWORD"))
        self._clock = clock
        self._max = max_failures
        self._window = window
        self._failures: list[float] = []
        self._lock = threading.Lock()

    def check(self, password: object) -> None:
        """Return when ``password`` is the dashboard password; raise ``LockedOut``, ``NotConfigured``, or ``WrongPassword``."""
        with self._lock:
            now = self._clock()
            self._failures = [stamp for stamp in self._failures if now - stamp < self._window]
            if len(self._failures) >= self._max:
                raise LockedOut(max(1, int(self._window - (now - self._failures[0])) + 1))
            expected = self._expected()
            if not expected:
                raise NotConfigured()
            if isinstance(password, str) and hmac.compare_digest(_digest(password), _digest(expected)):
                self._failures.clear()
                return
            self._failures.append(now)
        raise WrongPassword()

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()


# One gate for the process, shared by export and import, so the two routes cannot each be tried five times.
LOGIN_GATE = LoginGate()
