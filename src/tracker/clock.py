"""Injizierbare Uhr. Die Engine fragt nie selbst nach der Systemzeit."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")


class Clock(Protocol):
    def now(self) -> datetime: ...
    def sleep(self, seconds: float) -> None: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


class FakeClock:
    """Manuell gesteuerte Uhr für Tests. sleep() lässt die Zeit sofort vergehen."""

    def __init__(self, start: datetime) -> None:
        if start.tzinfo is None:
            raise ValueError("FakeClock braucht eine zeitzonenbehaftete Startzeit")
        self._now = start.astimezone(UTC)

    def now(self) -> datetime:
        return self._now

    def sleep(self, seconds: float) -> None:
        self.advance(timedelta(seconds=seconds))

    def advance(self, delta: timedelta) -> datetime:
        self._now += delta
        return self._now

    def set(self, when: datetime) -> None:
        self._now = when.astimezone(UTC)


class ScaledClock:
    """Zeitraffer für den Demo-Modus: `factor` simulierte Sekunden pro echter Sekunde."""

    def __init__(self, sim_start: datetime, factor: float) -> None:
        self._sim_start = sim_start.astimezone(UTC)
        self._real_start = time.monotonic()
        self._factor = factor

    def now(self) -> datetime:
        elapsed = (time.monotonic() - self._real_start) * self._factor
        return self._sim_start + timedelta(seconds=elapsed)

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds / self._factor)


def to_berlin(dt: datetime) -> datetime:
    return dt.astimezone(BERLIN)


def berlin(y: int, mo: int, d: int, h: int = 0, mi: int = 0) -> datetime:
    """Bequemer Konstruktor für Ortszeit (Tests, Szenarien)."""
    return datetime(y, mo, d, h, mi, tzinfo=BERLIN)
