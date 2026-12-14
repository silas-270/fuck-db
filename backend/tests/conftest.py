"""Ein gemeinsamer Fixture-Satz für alle Tests: Uhr, Simulation, DB, Engine, Web-Client.

Muster für neue Tests:
    def test_x(h, line):              # h = Harness, line = RE 99 Hinrichtung
        h.world.train(line, "100", at(6, 0), delays=[0, 5, 25, 25, 20, 20, 21])
        h.watch(line)
        h.run_until(at(8, 0))
        assert h.case("100")["arr_delay_min"] == 21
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
ORIGIN = "http://localhost:3000"  # Frontend-Origin (Default von CORS_ORIGINS), zugleich Passkey-Origin


@pytest.fixture
def app(h, lines, settings):
    """App gegen dieselbe Simulation wie `h` (gleiche DB, Uhr, Welt)."""
    from tracker.web.app import create_app

    h.register_stations()
    return create_app(settings, h.db, h.source, h.clock)


def login(c, db, clock, name: str = "Admin", *, is_admin: bool = True, user_id: int | None = None) -> int:
    """Meldet den Client an (ohne Passkey-Zeremonie, die testet test_accounts.py): als `user_id`,
    sonst als neuer Nutzer. Gibt die user_id zurück."""
    from tracker import accounts

    with db.connect() as conn:
        if user_id is None:
            user_id = accounts.create_user(conn, name, clock.now(), is_admin=is_admin).id
        token = accounts.create_session(conn, user_id, clock.now())
    c.headers["Authorization"] = f"Bearer {token}"
    return user_id


@pytest.fixture
def anon(app):
    """Web-Client ohne Anmeldung."""
    from fastapi.testclient import TestClient

    with TestClient(app, headers={"Origin": ORIGIN}) as c:
        yield c


@pytest.fixture
def client(anon, h):
    """Web-Client, angemeldet als der Nutzer des Harness (erster Admin, dem `h.watch` die Strecken gibt)."""
    login(anon, h.db, h.clock, user_id=h.user_id)
    return anon
