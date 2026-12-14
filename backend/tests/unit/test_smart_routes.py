"""Routen aus Strecken: dein Netz Reutlingen – Wendlingen – Ulm – (Memmingen) – München."""

from tracker.smart.routes import Edge, find_routes

# Soll-Fahrzeiten in Minuten, je Richtung eine Strecke
NET = {
    ("Reutlingen", "Wendlingen"): 24,
    ("Wendlingen", "Ulm"): 27,
    ("Ulm", "München"): 120,
    ("Ulm", "Memmingen"): 37,
    ("Memmingen", "München"): 68,
}


def edges(net=NET, both=True, minutes=True):
    out, wid = [], 0
    for (a, b), m in net.items():
        for x, y in ((a, b), (b, a)) if both else ((a, b),):
            wid += 1
            out.append(Edge(wid, x, y, x, y, m if minutes else None))
    return out


def names(routes):
    return sorted(" → ".join(r.stations) for r in routes)


def test_two_ways_to_munich_share_the_start():
    assert names(find_routes(edges())) == [
        "München → Memmingen → Ulm → Wendlingen → Reutlingen",
        "München → Ulm → Wendlingen → Reutlingen",
        "Reutlingen → Wendlingen → Ulm → Memmingen → München",
        "Reutlingen → Wendlingen → Ulm → München",
    ]


def test_shared_start_uses_the_same_edges():
    routes = [r for r in find_routes(edges()) if r.stations[0] == "Reutlingen"]
    assert len(routes) == 2
    assert routes[0].key[:2] == routes[1].key[:2]


def test_detour_is_dropped_even_as_a_middle_part():
    """Ulm → München → Memmingen braucht 188 statt 37 min: kein Weg darf das enthalten."""
    for r in find_routes(edges()):
        path = " → ".join(r.stations)
        assert "Ulm → München → Memmingen" not in path and "Memmingen → München → Ulm" not in path


def test_without_known_times_nothing_is_dropped_as_detour():
    """Neue Strecken ohne gemessene Fahrzeit: lieber eine Route zu viel als eine fehlende."""
    found = names(find_routes(edges(minutes=False)))
    assert "Reutlingen → Wendlingen → Ulm → München → Memmingen" in found


def test_single_direction_and_isolated_edge():
    net = {("A", "B"): 10, ("B", "C"): 10, ("X", "Y"): 5}
    assert names(find_routes(edges(net, both=False))) == ["A → B → C", "X → Y"]


def test_every_edge_is_in_some_route():
    es = edges()
    covered = {e.watch_id for r in find_routes(es) for e in r.edges}
    assert covered == {e.watch_id for e in es}
