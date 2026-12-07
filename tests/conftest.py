"""Ein gemeinsamer Fixture-Satz für alle Tests: Uhr, Simulation, DB, Engine, Web-Client.

Muster für neue Tests:
    def test_x(h, line):              # h = Harness, line = RE 99 Hinrichtung
        h.world.train(line, "100", at(6, 0), delays=[0, 5, 25, 25, 20, 20, 21])
        h.watch(line)
        h.run_until(at(8, 0))
        assert h.case("100")["max_delay_min"] == 25
"""

from __future__ import annotations

from datetime import datetime

import pytest

from tracker.clock import FakeClock, berlin
from tracker.config import Settings
from tracker.db import Database
from tracker.sim.harness import Harness
from tracker.sim.scenarios import corridor
from tracker.sim.world import World

START = berlin(2026, 12, 7, 4, 0)  # Montag, 04:00


def at(h: int, m: int = 0, day: int = 7, month: int = 12) -> datetime:
    return berlin(2026, month, day, h, m)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(START)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(data_dir=tmp_path, source="sim", max_requests_per_second=1000)


@pytest.fixture
def db(settings) -> Database:
    d = Database(settings.db_path)
    d.migrate()
    return d


@pytest.fixture
def world(clock) -> World:
    return World(clock)


@pytest.fixture
def h(db, clock, world, settings) -> Harness:
    return Harness(db, clock, world, settings)


@pytest.fixture
def lines(world):
    return corridor(world)


@pytest.fixture
def line(lines):
    return lines[0]


@pytest.fixture
def back(lines):
    return lines[1]


# --- Web ---------------------------------------------------------------------
PASSWORD = "geheim"


@pytest.fixture
def web_settings(settings) -> Settings:
    from tracker.web.auth import hash_password

    return settings.with_(dashboard_password_hash=hash_password(PASSWORD, salt=b"0" * 16))


@pytest.fixture
def client(h, lines, web_settings):
    """Web-Client gegen dieselbe Simulation wie `h` (gleiche DB, Uhr, Welt)."""
    from fastapi.testclient import TestClient

    from tracker.web.app import create_app

    h.register_stations()
    app = create_app(web_settings, h.db, h.source, h.clock)
    with TestClient(app) as c:
        c.auth = ("admin", PASSWORD)
        yield c
