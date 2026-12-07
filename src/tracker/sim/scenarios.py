"""Benannte Welten für Tests und Demo. Bahnhöfe sind fiktiv (EVA 99xxxxx)."""

from __future__ import annotations

import random
from datetime import datetime, timedelta

from tracker.sim.world import SimLine, World

STATIONS = ["Adorf", "Bergheim", "Celle-Süd", "Dornstadt", "Eschental", "Feldkirch Hbf", "Grünau"]
MINUTES = [8, 6, 10, 7, 9, 12]


def corridor(world: World, name: str = "RE 99") -> tuple[SimLine, SimLine]:
    """Eine Linie mit sieben Halten, Hin- und Rückrichtung."""
    fwd = world.line(name, STATIONS, MINUTES)
    return fwd, fwd.reversed()


def demo_world(world: World, start: datetime, days: int = 3, seed: int = 7) -> None:
    """Demo: zwei Linien im Halbstundentakt mit zufälligen, realistisch verteilten Verspätungen."""
    rng = random.Random(seed)
    re99, re99_back = corridor(world, "RE 99")
    rb98 = world.line("RB 98", ["Grünau", "Hainbach", "Ilmsee", "Jakobsdorf"], [9, 11, 8])
    rb98_back = rb98.reversed()

    def profile(k: int):
        r = rng.random()
        if r < 0.70:
            base = rng.randint(0, 4)
            return lambda i, n: base
        if r < 0.85:
            peak = rng.randint(8, 18)
            return lambda i, n: min(peak, i * 3)
        if r < 0.96:
            peak = rng.randint(20, 75)
            mid = rng.randint(1, 4)
            return lambda i, n: peak if i >= mid else 0
        return 0  # wird unten als Ausfall markiert

    day0 = start.replace(hour=5, minute=0, second=0, microsecond=0)
    number = 19000
    for d in range(days):
        first = day0 + timedelta(days=d)
        last = first.replace(hour=22)
        for line in (re99, re99_back, rb98, rb98_back):
            trains = world.schedule(line, first, last, timedelta(minutes=30), number, profile)
            number += 200
            for t in trains:
                if rng.random() < 0.02:
                    t.cancelled = set(range(len(t.stops)))
