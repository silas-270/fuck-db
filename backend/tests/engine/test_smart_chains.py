"""Smarter Modus: Ketten über mehrere Strecken, gegen die Simulation.

Netz (Fahrzeiten mit 1 min Halt):
  MEX 12  Reutlingen → Nürtingen → Wendlingen      Ankunft W  = Abfahrt + 23
  RE 200  Wendlingen → Merklingen → Ulm            Ankunft U  = Abfahrt + 27
  RE 9    Ulm → Augsburg → München                 Ankunft Mü = Abfahrt + 86
  RE 75   Ulm → Illertissen → Memmingen            Ankunft Me = Abfahrt + 36
  RE 96   Memmingen → Buchloe → München            Ankunft Mü = Abfahrt + 66
"""

import pytest
from conftest import at

from tracker import repo
from tracker.smart.chains import smart_review


@pytest.fixture
def net(world):
    return {
        "mex": world.line("MEX 12", ["Reutlingen", "Nürtingen", "Wendlingen"], [12, 10]),
        "re200": world.line("RE 200", ["Wendlingen", "Merklingen", "Ulm"], [14, 12]),
        "re9": world.line("RE 9", ["Ulm", "Augsburg", "München"], [45, 40]),
        "re75": world.line("RE 75", ["Ulm", "Illertissen", "Memmingen"], [15, 20]),
        "re96": world.line("RE 96", ["Memmingen", "Buchloe", "München"], [30, 35]),
    }


def watch(h, net, *names):
    """Route über die Enden dieser Linien, jede Linie ein Abschnitt"""
    for n in names:
        h.watch(net[n])
    ends = [net[names[0]].stations[0], *(net[n].stations[-1] for n in names)]
    with h.db.connect() as conn:
        repo.add_route(conn, h.user_id, [(s.eva, s.name) for s in ends], False, {}, h.clock.now())


def chains(h):
    with h.db.connect() as conn:
        return smart_review(conn, h.user_id)


def trains(chain):
    return [leg["train_number"] for leg in chain["legs"]]


def direct_timetable(h, net):
    w = h.world
    w.train(net["re200"], "200", at(6, 30))
    w.train(net["re200"], "202", at(7, 0))
    w.train(net["re9"], "900", at(7, 5))
    w.train(net["re9"], "902", at(8, 5))


def test_missed_connection_counts_at_the_destination(h, net):
    """MEX 25 min zu spät: RE 200 um 6:30 weg, also 7:00, dann RE 9 erst 8:05. Ziel 60 min zu spät."""
    direct_timetable(h, net)
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))

    (c,) = chains(h)
    assert c["route"] == ["Reutlingen", "Wendlingen", "Ulm", "München"]
    assert trains(c) == ["120", "202", "902"]
    assert c["status"] == "done"
    assert c["delay_min"] == 60
    assert c["case_ids"] == [h.case("120")["id"]]
    assert [leg["planned_instead"] for leg in c["legs"]] == [None, "RE 200 200", "RE 9 900"]


def test_second_delay_in_the_same_chain_is_not_a_second_chain(h, net):
    """Auch RE 200 um 7:00 kommt 25 min zu spät: eine Kette mit zwei Fällen, keine zweite."""
    direct_timetable(h, net)
    h.world.trains = [t for t in h.world.trains if t.number != "202"]
    h.world.train(net["re200"], "202", at(7, 0), delays=[0, 10, 25])
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))

    (c,) = chains(h)
    assert trains(c) == ["120", "202", "902"]
    assert sorted(c["case_ids"]) == sorted([h.case("120")["id"], h.case("202")["id"]])
    assert c["delay_min"] == 60  # Ankunft Ulm 7:52 reicht noch für 8:05, Ziel gleich


def test_feeder_is_found_backwards(h, net):
    """Fall auf RE 9: davor der passende RE 200 und MEX, Verspätung nur am Ende."""
    w = h.world
    w.train(net["mex"], "120", at(6, 0))
    w.train(net["re200"], "200", at(6, 30))
    w.train(net["re9"], "900", at(7, 5), delays=[0, 10, 30])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))

    (c,) = chains(h)
    assert trains(c) == ["120", "200", "900"]
    assert c["delay_min"] == 30


def test_feeder_that_really_came_too_late_is_skipped(h, net):
    """RE 200 um 6:30 kam 10 min zu spät in Ulm an: damit hätte man RE 9 um 7:05 nicht erreicht."""
    w = h.world
    w.train(net["mex"], "118", at(5, 30))
    w.train(net["re200"], "198", at(6, 0))
    w.train(net["mex"], "120", at(6, 0))
    w.train(net["re200"], "200", at(6, 30), delays=[0, 5, 10])
    w.train(net["re9"], "900", at(7, 5), delays=[0, 10, 30])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))

    (c,) = chains(h)
    assert trains(c) == ["118", "198", "900"]


def test_through_train_needs_no_transfer_time(h, net, world):
    """Derselbe Zug fährt von Wendlingen über Ulm nach Memmingen weiter: sitzen bleiben, obwohl der Halt
    in Ulm nur 1 min dauert."""
    re57 = world.line(
        "RE 57", ["Wendlingen", "Merklingen", "Ulm", "Illertissen", "Memmingen"], [14, 12, 15, 20]
    )
    world.train(re57, "570", at(6, 30), delays=[0, 10, 25, 25, 25])
    watch(h, net, "re200", "re75")
    h.run_until(at(10, 0))

    (c,) = chains(h)
    assert trains(c) == ["570", "570"]
    assert [leg["through"] for leg in c["legs"]] == [False, True]
    assert c["delay_min"] == 25


def test_shared_start_gives_one_chain_per_route(h, net):
    """Reutlingen → München direkt und über Memmingen: beide Ketten beginnen mit demselben MEX."""
    direct_timetable(h, net)
    w = h.world
    w.train(net["re75"], "750", at(7, 5))
    w.train(net["re75"], "752", at(8, 5))
    w.train(net["re96"], "960", at(7, 50))
    w.train(net["re96"], "962", at(8, 50))
    w.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    watch(h, net, "mex", "re200", "re9")
    watch(h, net, "mex", "re200", "re75", "re96")
    h.run_until(at(11, 0))

    found = {tuple(c["route"]): c for c in chains(h)}
    direct = found[("Reutlingen", "Wendlingen", "Ulm", "München")]
    via = found[("Reutlingen", "Wendlingen", "Ulm", "Memmingen", "München")]
    assert direct["legs"][0]["run_id"] == via["legs"][0]["run_id"]
    assert trains(via) == ["120", "202", "752", "962"]
    assert via["delay_min"] == 60  # Soll: 200 → 750 → 960 (Ankunft 8:56), echt 9:56


def test_chain_is_open_while_the_last_train_is_running(h, net):
    direct_timetable(h, net)
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(8, 30))

    (c,) = chains(h)
    assert c["status"] == "open"
    assert trains(c) == ["120", "202", "902"]
    # Ankunft in München steht noch nicht auf der Tafel: geschätzt aus der Fahrzeit (86 min), nicht
    # der letzte bekannte Zwischenhalt
    assert c["legs"][-1]["planned_arr"].startswith("2026-12-07T09:31")


def test_lonely_watch_gives_a_one_leg_chain(h, net):
    h.world.train(net["re9"], "900", at(7, 5), delays=30)
    watch(h, net, "re9")
    h.run_until(at(10, 0))

    (c,) = chains(h)
    assert c["route"] == ["Ulm", "München"] and trains(c) == ["900"]
    assert c["delay_min"] == 30


def test_routes_are_never_joined(h, net):
    """Reutlingen → Ulm und Ulm → München sind zwei Routen: keine Kette bis München."""
    direct_timetable(h, net)
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    watch(h, net, "mex", "re200")
    watch(h, net, "re9")
    h.run_until(at(10, 0))

    (c,) = chains(h)
    assert c["route"] == ["Reutlingen", "Wendlingen", "Ulm"] and trains(c) == ["120", "202"]
    assert c["delay_min"] == 30


def test_old_watches_without_route_stand_alone(h, net):
    direct_timetable(h, net)
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    for n in ("mex", "re200", "re9"):
        h.watch(net[n])
    h.run_until(at(10, 0))

    (c,) = chains(h)
    assert c["route"] == ["Reutlingen", "Wendlingen"] and c["delay_min"] == 25


def test_round_trip_works_on_the_way_back(h, net):
    """Hin und zurück: Ulm → Wendlingen → Reutlingen mit verpasstem Anschluss"""
    back1, back2 = net["re200"].reversed(), net["mex"].reversed()
    h.world.train(back1, "201", at(6, 0), delays=[0, 10, 25])
    h.world.train(back2, "121", at(6, 35))
    h.world.train(back2, "123", at(7, 5))
    for n in ("mex", "re200"):
        h.watch(net[n], direction="both")
    stops = [net["mex"].stations[0], net["mex"].stations[-1], net["re200"].stations[-1]]
    with h.db.connect() as conn:
        repo.add_route(conn, h.user_id, [(s.eva, s.name) for s in stops], True, {}, h.clock.now())
    h.run_until(at(10, 0))

    (c,) = chains(h)
    assert c["route"] == ["Ulm", "Wendlingen", "Reutlingen"] and trains(c) == ["201", "123"]
    assert c["delay_min"] == 30


def test_no_cases_no_chains(h, net):
    direct_timetable(h, net)
    watch(h, net, "re200", "re9")
    h.run_until(at(10, 0))
    assert chains(h) == []


def test_trains_serving_only_part_of_a_watch_do_not_skew_travel_times(h, net, world):
    """Echte Daten: Züge, die erst unterwegs einsetzen (oder in München unter einer Unter-EVA ankommen),
    haben keine Abfahrt an A bzw. Ankunft an B. Sie dürfen weder Fahrzeit noch Anschluss sein."""
    from tracker.smart.chains import edges_from, load_runs

    shuttle = world.line("RB 33", ["Merklingen", "Ulm"], [12])
    for k in range(4):
        world.train(shuttle, f"33{k}", at(6, 10 + 15 * k))
    world.train(net["re200"], "200", at(6, 30))
    h.watch(net["re200"])
    h.run_until(at(10, 0))

    with h.db.connect() as conn:
        (edge,) = edges_from(conn, h.user_id, load_runs(conn, h.user_id, at(0, 0)))
    assert edge.minutes == 27


def test_incomplete_routes_are_left_out(h, net):
    """Kein RE 9 mehr nach Ulm: Reutlingen → Ulm ist nicht die Route, der Fall bleibt in der Einzelliste."""
    w = h.world
    w.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    w.train(net["re200"], "202", at(7, 0))
    w.train(net["re9"], "900", at(5, 0))
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))

    assert chains(h) == []
    assert h.case("120")


def test_two_hourly_connection_is_reached(h, net):
    """Ankunft Ulm 7:27, nächster RE 9 erst 9:20 (113 min)."""
    w = h.world
    w.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    w.train(net["re200"], "202", at(7, 0))
    w.train(net["re9"], "904", at(9, 20))
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(12, 0))

    (c,) = chains(h)
    assert trains(c) == ["120", "202", "904"]


def test_unknown_planned_connection_keeps_the_destination(h, net):
    """Soll-Anschluss in Wendlingen läge 127 min später, echt (25 min zu spät) passt er: Ziel bleibt
    München, nur die Verspätung dort ist unbekannt."""
    w = h.world
    w.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    w.train(net["re200"], "204", at(8, 30))
    w.train(net["re9"], "904", at(9, 20))
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(12, 0))

    (c,) = chains(h)
    assert trains(c) == ["120", "204", "904"]
    assert c["to_name"] == "München"
    assert c["planned_arr"] is None and c["delay_min"] is None


@pytest.fixture
def mex18(world):
    return world.line("MEX 18", ["Reutlingen", "Metzingen", "Wendlingen"], [8, 10])


def test_no_variant_when_it_makes_no_difference(h, net, mex18):
    """RE 9 zu spät, MEX 12 (an 6:23) und MEX 18 (an 6:09) pünktlich und beide rechtzeitig für RE 200 um
    6:30: ✓ übernähme beide Male nur RE 9. Es bleibt der Zug, der knapper vor dem Anschluss ankommt."""
    w = h.world
    w.train(net["mex"], "120", at(6, 0))
    w.train(mex18, "180", at(5, 50))
    w.train(net["re200"], "200", at(6, 30))
    w.train(net["re9"], "900", at(7, 5), delays=[0, 10, 30])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))

    (c,) = chains(h)
    assert trains(c) == ["120", "200", "900"] and c["delay_min"] == 30


def test_variants_also_when_the_first_train_was_late_too(h, net, mex18):
    """MEX 12 ist selbst ein Fall und RE 9 auch: mit MEX 18 bleibt nur der Fall auf RE 9."""
    w = h.world
    w.train(net["mex"], "120", at(5, 40), delays=[0, 10, 21])  # an 6:24 statt 6:03
    w.train(mex18, "180", at(5, 50))
    w.train(net["re200"], "200", at(6, 30))
    w.train(net["re9"], "900", at(7, 5), delays=[0, 10, 30])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))

    found = {trains(c)[0]: c["case_ids"] for c in chains(h)}
    late = h.case("900")["id"]
    assert found == {"120": [h.case("120")["id"], late], "180": [late]}


def test_variant_takes_its_own_earlier_connection(h, net, mex18):
    """MEX 12 zu spät, erreicht RE 200 um 6:30. MEX 18 (an 6:09) hätte schon den um 6:15 bekommen: Seine
    Kette läuft über den, nicht über den Anschluss des MEX 12."""
    w = h.world
    w.train(net["mex"], "120", at(5, 40), delays=[0, 10, 21])  # an 6:24 statt 6:03
    w.train(mex18, "180", at(5, 50))
    w.train(net["re200"], "198", at(6, 15))
    w.train(net["re200"], "200", at(6, 30))
    w.train(net["re9"], "900", at(7, 5), delays=[0, 10, 30])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))

    assert sorted(trains(c) for c in chains(h)) == [["120", "200", "900"], ["180", "198", "900"]]


def test_different_connections_only_the_late_one_counts(h, net, mex18):
    """Beide MEX pünktlich: MEX 18 führt in den pünktlichen RE 200, MEX 12 in den verspäteten. Zu
    entschädigen gibt es nur auf der zweiten Fahrt etwas."""
    w = h.world
    w.train(mex18, "180", at(5, 50))  # an 6:09
    w.train(net["mex"], "120", at(6, 0))  # an 6:23
    w.train(net["re200"], "198", at(6, 15))
    w.train(net["re200"], "200", at(6, 30), delays=[0, 10, 25])
    w.train(net["re9"], "900", at(6, 50))
    w.train(net["re9"], "902", at(7, 50))
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))

    (c,) = chains(h)
    assert trains(c) == ["120", "200", "902"]


def test_on_time_first_line_without_any_delay_is_no_variant(h, net, mex18):
    direct_timetable(h, net)
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    h.world.train(mex18, "180", at(6, 30))
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))

    (c,) = chains(h)
    assert trains(c) == ["120", "202", "902"]
