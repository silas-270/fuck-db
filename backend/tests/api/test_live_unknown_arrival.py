"""Die Ankunft am Ziel steht noch nicht auf der Tafel, und es gibt keinen früheren Tag zum Vergleichen"""

import pytest
from conftest import ORIGIN, at, login
from fastapi.testclient import TestClient

from tracker.smart import live


@pytest.fixture
def long(h, app, world):
    """Fährt 80 min ohne Halt: Kurz nach der Abfahrt kennt die Tafel nur die Abfahrt."""
    ln = world.line("RE 5", ["Aalen", "Singen"], [80])
    world.train(ln, "500", at(6, 0))
    h.watch(ln)
    return ln


def test_trip_waits_for_its_arrival(client, h, long):
    ends = {"from": long.stations[0].eva, "to": long.stations[-1].eva}
    h.run_until(at(6, 5))
    r = client.get("/api/live", params=ends)
    assert (r.status_code, r.json()) == (200, [])
    h.run_until(at(6, 40))
    (t,) = client.get("/api/live", params=ends).json()
    assert t["planned_arr"][11:16] == "07:20" and 0 < t["progress"] < 1


def test_crash_reaches_the_browser(app, h, monkeypatch):
    """Ohne CORS-Header sähe ein Absturz im Browser aus wie „Backend nicht erreichbar“."""
    monkeypatch.setattr(live, "groups", lambda *a: 1 / 0)
    with TestClient(app, headers={"Origin": ORIGIN}) as c:
        login(c, h.db, h.clock, user_id=h.user_id)
        r = c.get("/api/live", params={"from": "1", "to": "2"})
    assert r.status_code == 500 and r.headers["access-control-allow-origin"] == ORIGIN
    assert r.json() == {"detail": "Interner Fehler"}
