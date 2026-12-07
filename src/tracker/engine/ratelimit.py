"""Begrenzer gegen das API-Limit (OpenBoards: 10 Anfragen/s).

Gleitendes Fenster: In *jeder* beliebigen Sekunde gehen höchstens `per_second` Anfragen raus.
(Ein Token-Bucket mit Puffer erlaubt an Fenstergrenzen bis zu doppelt so viele.)
Sitzt direkt vor jeder HTTP-Anfrage (siehe OpenBoardsSource) und ist thread-sicher, weil Engine-Takt
und Dashboard dieselbe Quelle gleichzeitig benutzen.
"""

from __future__ import annotations

import threading
from collections import deque
from datetime import datetime, timedelta

from tracker.clock import Clock

WINDOW = timedelta(seconds=1)


class RateLimiter:
    def __init__(self, clock: Clock, per_second: int) -> None:
        if per_second < 1:
            raise ValueError("per_second >= 1")
        self.clock = clock
        self.limit = int(per_second)
        self.sent: deque[datetime] = deque()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:  # wer wartet, hält die anderen auf: so bleibt die Summe unter dem Limit
            now = self.clock.now()
            while self.sent and now - self.sent[0] >= WINDOW:
                self.sent.popleft()
            if len(self.sent) >= self.limit:
                wait = (self.sent[0] + WINDOW - now).total_seconds()
                self.clock.sleep(wait)
                now = self.clock.now()
                self.sent.popleft()
            self.sent.append(now)
