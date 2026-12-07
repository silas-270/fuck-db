"""Die einzige Grenze nach außen: eine Bahnhofstafel abfragen."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from tracker.model import Kind, StopEvent


class SourceError(Exception):
    """Datenquelle nicht erreichbar oder Antwort unbrauchbar (vorübergehend)."""


class AuthError(SourceError):
    """Zugangsdaten ungültig. Retries sind zwecklos."""


class Source(Protocol):
    def board(
        self, eva: str, start: datetime, minutes: int, kinds: tuple[Kind, ...] = (Kind.ARR, Kind.DEP)
    ) -> list[StopEvent]:
        """Ankünfte und/oder Abfahrten an `eva` im Fenster [start, start + minutes] (höchstens 8 h)."""
        ...
