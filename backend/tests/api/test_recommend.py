"""KI-Knopf: Wrapper um `recommend` und gesammeltes Übernehmen."""

import pytest
from conftest import at

from tracker.smart import recommend


@pytest.fixture
def trips(client, h, line):
    """Drei verspätete Reisen, die erste ist schon bestätigt"""
    for number, hour in (("101", 6), ("102", 8), ("103", 10)):
        h.world.train(line, number, at(hour, 0), delays=25)
    h.watch(line)
    h.run_until(at(13, 0))
    late, mid, early = client.get("/api/review").json()
    assert client.post("/api/review/accept", json={"id": early["id"]}).status_code == 200
    return mid, late


def _get(client, **params):
    r = client.get("/api/review/recommend", params=params)
    assert r.status_code == 200
    return r.json()


def test_empty_by_default(client, trips, monkeypatch):
    monkeypatch.setattr(recommend, "recommend", lambda confirmed, proposed: [])
    assert _get(client) == []


def test_gets_both_lists_in_one_type(client, trips, monkeypatch):
    seen = {}

    def fake(confirmed, proposed):
        seen.update(confirmed=confirmed, proposed=proposed)
        # Fremdes und Doppeltes fällt weg, auch wenn die Funktion es zurückgibt
        return [*proposed[1:], *proposed, *proposed[1:], *confirmed]

    monkeypatch.setattr(recommend, "recommend", fake)
    mid, late = trips
    assert _get(client) == [late, mid]  # neueste zuerst, volle Reise, wie in der Prüfliste
    (c,) = seen["confirmed"]
    assert [p.id for p in seen["proposed"]] == [mid["id"], late["id"]]
    assert {type(r) for r in (c, *seen["proposed"])} == {recommend.Ride}
    assert (c.planned_dep.hour, c.planned_dep.weekday(), c.delay_min, c.lines) == (6, 0, 25, ("RE 99",))
    # Vorgeschlagen wird nur aus dem Monat, bestätigt zählen alle
    assert _get(client, month="2026-11") == []
    assert seen["proposed"] == [] and len(seen["confirmed"]) == 1


def test_accept_many_is_all_or_nothing(client, trips):
    ids = [t["id"] for t in trips]

    def accept(ids):
        return client.post("/api/review/accept-many", json={"ids": ids}).status_code

    assert accept([]) == 422
    assert accept([ids[0], "weg"]) == 409
    assert len(client.get("/api/delays").json()["cases"]) == 1
    assert accept([ids[0], ids[0]]) == 409  # zur selben Zeit nur eine
    assert len(client.get("/api/delays").json()["cases"]) == 1
    assert accept(ids) == 204
    assert len(client.get("/api/delays").json()["cases"]) == 3
    assert client.get("/api/review").json() == []


def test_needs_login(anon):
    assert anon.get("/api/review/recommend").status_code == 401
    assert anon.post("/api/review/accept-many", json={"ids": ["x"]}).status_code == 401
