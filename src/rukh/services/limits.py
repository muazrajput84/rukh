"""Simple in-memory rate limits, so one visitor cannot flood sign-in, sign-up, guest sessions or messages.

Limits are kept per key (usually the visitor's address) in a sliding window. Old entries are pruned as the limiter
is used, so memory stays small. Counts reset when Rukh restarts, which is fine for a single-computer app.
"""

from __future__ import annotations

import threading
import time


class Limiter:
    """At most ``limit`` events per key in any ``window`` seconds."""

    def __init__(self, limit: int, window: float) -> None:
        self.limit = limit
        self.window = window
        self._events: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        self._last_prune = 0.0

    def _recent(self, key: str, now: float) -> list[float]:
        events = [t for t in self._events.get(key, []) if now - t < self.window]
        if events:
            self._events[key] = events
        else:
            self._events.pop(key, None)
        return events

    def _prune(self, now: float) -> None:
        if now - self._last_prune < 60:
            return
        self._last_prune = now
        for key in list(self._events):
            self._recent(key, now)

    def allowed(self, key: str, now: float | None = None) -> bool:
        """True while the key is under its limit. Does not record anything."""
        now = time.monotonic() if now is None else now
        with self._lock:
            return len(self._recent(key, now)) < self.limit

    def hit(self, key: str, now: float | None = None) -> bool:
        """Record one event and say whether it was within the limit."""
        now = time.monotonic() if now is None else now
        with self._lock:
            self._prune(now)
            events = self._recent(key, now)
            if len(events) >= self.limit:
                return False
            self._events[key] = [*events, now]
            return True

    def wait(self, key: str, now: float | None = None) -> float:
        """Seconds until the key may act again (0 when it may act now)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            events = self._recent(key, now)
            if len(events) < self.limit:
                return 0.0
            return max(0.0, self.window - (now - events[0]))

    def clear(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._events.clear()
            else:
                self._events.pop(key, None)


# The numbers leave room for a class of students who share one internet connection (one address).
# Failed sign-ins from one address, across all emails: stops password guessing and slowing the server down.
sign_in_failures = Limiter(limit=50, window=900)
# New accounts and guest sessions from one address.
new_accounts = Limiter(limit=30, window=3600)
new_guests = Limiter(limit=40, window=3600)
# Messages to the team: per address and for the whole site.
contact_per_address = Limiter(limit=10, window=3600)
contact_per_email = Limiter(limit=5, window=3600)
contact_everyone = Limiter(limit=60, window=3600)
# Ask Rukh questions per person, which also protects the free cloud AI quota.
questions_per_person = Limiter(limit=60, window=3600)
# CV uploads read per person (reading a PDF is the slowest thing Rukh does).
cv_reads_per_person = Limiter(limit=30, window=3600)
# Talk to Rukh recordings: per person, and for the whole site per day, which keeps well inside Groq's free
# speech-to-text quota (2,000 requests a day at the time of writing; a recording can take two requests).
voice_per_person = Limiter(limit=30, window=3600)
voice_everyone = Limiter(limit=800, window=86400)


def reset_all() -> None:
    """Forget every count (used by tests)."""
    for limiter in (sign_in_failures, new_accounts, new_guests, contact_per_address, contact_per_email,
                    contact_everyone, questions_per_person, cv_reads_per_person, voice_per_person, voice_everyone):
        limiter.clear()


def minutes(seconds: float) -> str:
    value = max(1, round(seconds / 60))
    return f'{value} minute{"s" if value != 1 else ""}'
