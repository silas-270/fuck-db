"""Routen: Start, Umstiege, Ziel. Die Strecken dahinter legt das Backend selbst an und räumt sie auf."""

import pytest
from conftest import at

NET = [
    ("RE 1", ["Reutlingen", "Wendlingen"]),
    ("RE 2", ["Wendlingen", "Ulm"]),
    ("RE 3", ["Ulm", "München"]),
    ("RE 4", ["Ulm", "Memmingen"]),
    ("RE 5", ["Memmingen", "München"]),
    ("RE 6", ["München", "Nürnberg"]),
]


@pytest.fixture
def net(h, world):
    for i, (name, stops) in enumerate(NET):
        line = world.line(name, stops, [40])
        world.train(line, str(100 + i), at(13, 0))
        world.train(line.reversed(), str(200 + i), at(13, 0))
    one_way = world.line("RE 7", ["Nürnberg", "Hof"], [40])
    world.train(one_way, "300", at(13, 0))
    h.register_stations()
    return h


@pytest.fixture
def api(client, net):
    class Api:
        def eva(self, name):
            return net.world.station(name).eva

        def add(self, *names, both=True):
            return client.post("/api/routes", json={"stops": [self.eva(n) for n in names], "both": both})

        def routes(self, kind="routes"):
            rs = client.get("/api/routes").json()[kind]
            return [("-".join(s["name"][0:2] for s in r["stops"]), r["both"]) for r in rs]

        def legs(self):
            with net.db.connect() as conn:
                rows = conn.execute("SELECT from_name, to_name FROM watches WHERE active = 1")
                return sorted(f"{a[:2]}-{b[:2]}" for a, b in rows)

        def watch(self, a, b, both=True):  # Strecke von früher, ohne Route
            line = next(x for x in NET if x[1] == [a, b])
            net.watch(net.world.line(line[0], line[1], [40]), direction="both" if both else "fwd")

    return Api()


MUNICH = ("Reutlingen", "Wendlingen", "Ulm", "München")


def test_route_with_changes_watches_each_leg(api, client):
    assert api.add(*MUNICH).status_code == 201
    assert api.legs() == ["Mü-Ul", "Re-We", "Ul-Mü", "Ul-We", "We-Re", "We-Ul"]
    (r,) = client.get("/api/routes").json()["routes"]
    assert r["lines"] == [["RE 1"], ["RE 2"], ["RE 3"]] and r["both"] is True
    assert len(client.get("/api/watches").json()) == 3  # je Strecke eine Linie auf der Karte
    assert api.routes("suggestions") == []


def test_each_board_is_fetched_once(api, net):
    net.world.calls.clear()
    api.add(*MUNICH)
    assert len(net.world.calls) == 4
    api.add("Reutlingen", "Wendlingen", "Ulm")  # alles schon überwacht: keine Abfrage
    assert len(net.world.calls) == 4


def test_leg_without_train_creates_nothing(api):
    r = api.add("München", "Nürnberg", "Hof")
    assert r.status_code == 422 and "Hof nach Nürnberg" in r.json()["detail"]
    assert api.legs() == [] and api.routes() == []
    assert api.add("München", "Nürnberg", "Hof", both=False).status_code == 201


def test_invalid_stops(api):
    assert api.add("Ulm").status_code == 422
    assert api.add("Ulm", "Ulm").status_code == 422
    assert api.add("Ulm", "München", "Ulm").status_code == 422


def test_shared_leg_exists_once_and_survives(api, client):
    direct = api.add(*MUNICH).json()["id"]
    api.add("Reutlingen", "Wendlingen", "Ulm", "Memmingen", "München")
    assert api.legs().count("Re-We") == 1
    assert client.delete(f"/api/routes/{direct}").status_code == 204
    assert "Ul-Mü" not in api.legs() and {"Re-We", "We-Ul", "Ul-Me", "Me-Mü"} <= set(api.legs())
    assert client.delete(f"/api/routes/{direct}").status_code == 404


def test_same_route_again(api):
    rid = api.add("Ulm", "München", both=False).json()["id"]
    assert api.add("Ulm", "München", both=False).json()["id"] == rid
    assert api.add("München", "Ulm", both=False).json()["id"] != rid  # nur zurück ist eine andere
    assert api.add("Ulm", "München").json()["id"] == rid  # jetzt hin und zurück
    assert api.routes() == [("Ul-Mü", True)]  # „nur zurück“ ist darin aufgegangen


def test_reverse_of_a_round_trip_is_the_same_route(api):
    rid = api.add(*MUNICH).json()["id"]
    assert api.add(*MUNICH[::-1]).json()["id"] == rid
    assert len(api.routes()) == 1


def test_one_way_kept_when_round_trip_on_other_route_goes(api, client):
    """Hin gehört zu zwei Routen, zurück nur zu einer: Es endet nur die Rückrichtung."""
    api.add("Ulm", "München", "Nürnberg", both=False)
    rid = api.add("Ulm", "München").json()["id"]
    client.delete(f"/api/routes/{rid}")
    assert api.legs() == ["Mü-Nü", "Ul-Mü"]


def test_old_watches_are_suggested_until_taken(api):
    for a, b in zip(MUNICH, MUNICH[1:], strict=False):
        api.watch(a, b)
    assert api.routes("suggestions") == [("Re-We-Ul-Mü", True)]
    api.add(*MUNICH)
    assert api.routes("suggestions") == []


def test_rest_of_an_adjusted_suggestion(api):
    """Die Kette bis Nürnberg ist falsch: Nach Reutlingen–München bleibt nur München–Nürnberg."""
    for a, b in [*zip(MUNICH, MUNICH[1:], strict=False), ("München", "Nürnberg")]:
        api.watch(a, b)
    assert api.routes("suggestions") == [("Re-We-Ul-Mü-Nü", True)]
    api.add(*MUNICH)
    assert api.routes("suggestions") == [("Mü-Nü", True)]


def test_second_way_is_suggested_in_full(api):
    for _, (a, b) in NET[:5]:
        api.watch(a, b)
    api.add(*MUNICH)
    assert api.routes("suggestions") == [("Re-We-Ul-Me-Mü", True)]


def test_dismiss_keeps_legs_of_routes(api, client):
    for _, (a, b) in NET[:5]:
        api.watch(a, b)
    api.add(*MUNICH)
    (s,) = client.get("/api/routes").json()["suggestions"]
    body = {"stops": [x["eva"] for x in s["stops"]], "both": s["both"]}
    assert client.post("/api/routes/dismiss", json=body).status_code == 204
    assert api.routes("suggestions") == []
    assert api.legs() == ["Mü-Ul", "Re-We", "Ul-Mü", "Ul-We", "We-Re", "We-Ul"]
