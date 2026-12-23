"""Reisen über ganze Routen, gegen die Simulation: Es zählt die Ankunft am Ziel.

Netz (Fahrzeiten mit 1 min Halt):
  MEX 12  Reutlingen → Nürtingen → Wendlingen      Ankunft W  = Abfahrt + 23
  RE 200  Wendlingen → Merklingen → Ulm            Ankunft U  = Abfahrt + 27
  RE 9    Ulm → Augsburg → München                 Ankunft Mü = Abfahrt + 86
  RE 75   Ulm → Illertissen → Memmingen            Ankunft Me = Abfahrt + 36
  RE 96   Memmingen → Buchloe → München            Ankunft Mü = Abfahrt + 66
"""

from datetime import timedelta

import pytest
from conftest import at

from tracker import repo
from tracker.smart import journeys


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


def every(h):
    with h.db.connect() as conn:
        return repo.list_review(conn, h.user_id)


def trips(h):
    """Die wahrscheinlichsten Reisen, ohne „Weitere“"""
    return [t for t in every(h) if not t["hint"]]


def more(h):
    return {(t["hint"], *used(t)): t["arr_delay_min"] for t in every(h) if t["hint"]}


def edit(h, key, **choice):
    with h.db.connect() as conn:
        return journeys.edit(conn, h.user_id, key, **choice)


def used(trip):
    return [leg["train_number"] for leg in trip["legs"]]


def planned(trip):
    return [leg["train_number"] for leg in trip["planned"]]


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

    (t,) = trips(h)
    assert (t["from_name"], t["to_name"], t["goal"]) == ("Reutlingen", "München", "München")
    assert used(t) == ["120", "202", "902"] and planned(t) == ["120", "200", "900"]
    assert t["arr_delay_min"] == 60


def test_small_delay_with_missed_connection_is_found(h, net):
    """Kein Zug ist 20 min zu spät: MEX +10 verpasst RE 200 um 6:30, am Ziel sind es trotzdem 60."""
    direct_timetable(h, net)
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 5, 10])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))

    (t,) = trips(h)
    assert used(t) == ["120", "202", "902"] and t["arr_delay_min"] == 60


@pytest.mark.parametrize("late", [3, 5])
def test_tight_connection_is_still_reached(h, net, late):
    """MEX kommt 3 bis 5 min zu spät, der Umstieg schrumpft von 7 auf 2 bis 4 min: wohl erreicht. Wer ihn
    doch verpasst hat, findet die Reise unter „Weitere“."""
    direct_timetable(h, net)
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 0, late])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))
    assert trips(h) == []
    assert more(h)["missed", "120", "202", "902"] == 60
    (t,) = (t for t in every(h) if t["hint"] == "missed")
    assert used(edit(h, t["id"], **t["choice"])["journey"]) == used(t)  # Ändern beginnt bei dem, was da steht


def test_late_train_that_costs_nothing_is_no_case(h, net):
    """MEX +25, aber RE 200 fährt erst um 7:00: am Ziel pünktlich, also nichts zu holen. Dass jemand schon
    in Wendlingen ausgestiegen ist, wird nicht angeboten."""
    w = h.world
    w.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    w.train(net["re200"], "202", at(7, 0))
    watch(h, net, "mex", "re200")
    h.run_until(at(10, 0))
    assert every(h) == []


def test_waiting_for_the_late_train(h, net):
    """RE 200 um 6:30 kommt 40 min später; der um 6:40 ist schneller. Wer gewartet hat, war 40 zu spät."""
    w = h.world
    w.train(net["mex"], "120", at(6, 0))
    w.train(net["re200"], "200", at(6, 30), delays=40)
    w.train(net["re200"], "202", at(6, 40))
    watch(h, net, "mex", "re200")
    h.run_until(at(10, 0))
    assert trips(h) == []
    assert more(h)["waited", "120", "200"] == 40


def test_later_connection_planned(h, net):
    """Gemütlich umsteigen: der übernächste RE 200 war geplant und 30 min zu spät."""
    w = h.world
    w.train(net["mex"], "120", at(6, 0))
    w.train(net["re200"], "200", at(6, 30))
    w.train(net["re200"], "202", at(7, 0), delays=30)
    watch(h, net, "mex", "re200")
    h.run_until(at(10, 0))
    assert trips(h) == []
    assert more(h)["later", "120", "202"] == 30


def test_no_late_train_is_ever_missing(h, net, mex18):
    """Wer den verspäteten MEX 12 genommen hat, obwohl der MEX 18 schneller war, findet ihn trotzdem."""
    direct_timetable(h, net)
    h.world.train(net["mex"], "120", at(6, 0), delays=[25, 25, 25])
    h.world.train(mex18, "180", at(6, 5))
    h.watch(mex18)
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))
    assert "120" in {n for t in every(h) for n in used(t)}


def test_boarded_on_the_way(h, net):
    """Erst in Wendlingen eingestiegen: eigene Zeile, wenn kein Zubringer dazu passt, sonst über „Ändern“."""
    direct_timetable(h, net)
    h.world.train(net["re200"], "198", at(5, 30), delays=30)
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    watch(h, net, "mex", "re200")
    h.run_until(at(10, 0))
    assert more(h)["part", "198"] == 30
    (t,) = trips(h)
    e = edit(h, t["id"], start=1)
    assert e["journey"]["from_name"] == "Wendlingen" and used(e["journey"]) == ["202"]
    assert [x["name"] for x in e["starts"]] == ["Reutlingen", "Wendlingen"]


def test_permanently_cancelled_train_is_not_planned(h, net):
    """RE 200 um 6:30 fällt jeden Tag aus: Niemand plant ihn ein, die Reise steht nur unter „Weitere“."""
    w = h.world
    for d in (7, 8, 9):
        w.train(net["mex"], "120", at(6, 0, day=d))
        w.train(net["re200"], "200", at(6, 30, day=d), cancelled={0, 1, 2})
        w.train(net["re200"], "202", at(7, 0, day=d))
    watch(h, net, "mex", "re200")
    h.run_until(at(10, 0, day=9), step=timedelta(minutes=2))
    last = [t for t in every(h) if t["planned_dep"].startswith("2026-12-09")]
    assert [(t["hint"], used(t), t["arr_delay_min"]) for t in last] == [("cancelled", ["120", "202"], 30)]


def test_delays_are_not_added(h, net):
    direct_timetable(h, net)
    h.world.trains = [t for t in h.world.trains if t.number != "202"]
    h.world.train(net["re200"], "202", at(7, 0), delays=[0, 10, 25])
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))

    (t,) = trips(h)
    assert used(t) == ["120", "202", "902"]
    assert t["arr_delay_min"] == 60  # Ankunft Ulm 7:52 reicht noch für 8:05


def test_cancelled_connection_counts(h, net):
    """RE 200 um 6:30 fällt aus: weiter mit dem um 7:00, am Ziel 30 min zu spät."""
    h.world.train(net["mex"], "120", at(6, 0))
    t = h.world.train(net["re200"], "200", at(6, 30))
    t.cancelled = set(range(len(t.stops)))
    h.world.train(net["re200"], "202", at(7, 0))
    watch(h, net, "mex", "re200")
    h.run_until(at(11, 0))

    (t,) = trips(h)
    assert planned(t) == ["120", "200"] and used(t) == ["120", "202"]
    assert t["planned"][1]["cancelled"] and t["arr_delay_min"] == 30


def test_cancelled_first_train_counts(h, net):
    t = h.world.train(net["re9"], "900", at(6, 0))
    t.cancelled = set(range(len(t.stops)))
    h.world.train(net["re9"], "902", at(7, 0))
    watch(h, net, "re9")
    h.run_until(at(10, 0))

    (t,) = trips(h)
    assert planned(t) == ["900"] and used(t) == ["902"] and t["arr_delay_min"] == 60


def test_very_late_connection_is_replaced_by_what_leaves_first(h, net):
    """RE 200 um 6:30 fährt erst 7:20 ab: Man nimmt den um 7:00."""
    h.world.train(net["mex"], "120", at(6, 0))
    h.world.train(net["re200"], "200", at(6, 30), delays=50)
    h.world.train(net["re200"], "202", at(7, 0))
    watch(h, net, "mex", "re200")
    h.run_until(at(10, 0))

    (t,) = trips(h)
    assert used(t) == ["120", "202"] and t["arr_delay_min"] == 30


def test_through_train_needs_no_transfer_time(h, net, world):
    """Derselbe Zug fährt von Wendlingen über Ulm nach Memmingen weiter: sitzen bleiben."""
    re57 = world.line(
        "RE 57", ["Wendlingen", "Merklingen", "Ulm", "Illertissen", "Memmingen"], [14, 12, 15, 20]
    )
    world.train(re57, "570", at(6, 30), delays=[0, 10, 25, 25, 25])
    watch(h, net, "re200", "re75")
    h.run_until(at(10, 0))

    (t,) = trips(h)
    assert used(t) == ["570", "570"] and [leg["through"] for leg in t["legs"]] == [False, True]
    assert t["arr_delay_min"] == 25


def test_shared_start_gives_one_journey_per_route_and_only_one_counts(h, net):
    """Reutlingen → München direkt und über Memmingen: Nach ✓ an einer ist die andere erledigt."""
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

    direct, via = sorted(trips(h), key=lambda t: len(t["legs"]))
    assert used(direct) == ["120", "202", "902"] and used(via) == ["120", "202", "752", "962"]
    assert via["arr_delay_min"] == 60
    with h.db.connect() as conn:
        cid = repo.confirm_journey(conn, h.user_id, via, h.clock.now())
        with pytest.raises(repo.DuplicateCase):
            repo.confirm_journey(conn, h.user_id, direct, h.clock.now())
    assert trips(h) == []
    with h.db.connect() as conn:  # wieder gelöscht: beide stehen erneut zur Wahl
        repo.delete_confirmed(conn, h.user_id, cid)
    assert len(trips(h)) == 2


def test_nothing_to_check_while_travelling(h, net):
    direct_timetable(h, net)
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(8, 30))
    assert trips(h) == []


def test_routes_are_never_joined(h, net):
    direct_timetable(h, net)
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    watch(h, net, "mex", "re200")
    watch(h, net, "re9")
    h.run_until(at(10, 0))

    (t,) = trips(h)
    assert t["to_name"] == "Ulm" and t["arr_delay_min"] == 30


def test_old_watches_without_route_stand_alone(h, net):
    direct_timetable(h, net)
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    for n in ("mex", "re200", "re9"):
        h.watch(net[n])
    h.run_until(at(10, 0))

    (t,) = trips(h)
    assert (t["from_name"], t["to_name"], t["arr_delay_min"]) == ("Reutlingen", "Wendlingen", 25)


def test_round_trip_works_on_the_way_back(h, net):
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

    (t,) = trips(h)
    assert t["from_name"] == "Ulm" and used(t) == ["201", "123"] and t["arr_delay_min"] == 30


def test_trains_serving_only_part_of_a_watch_do_not_skew_travel_times(h, net, world):
    """Züge, die erst unterwegs einsetzen, haben keine Abfahrt an A: weder Fahrzeit noch Anschluss."""
    shuttle = world.line("RB 33", ["Merklingen", "Ulm"], [12])
    for k in range(4):
        world.train(shuttle, f"33{k}", at(6, 10 + 15 * k))
    world.train(net["re200"], "200", at(6, 30))
    h.watch(net["re200"])
    h.run_until(at(10, 0))

    with h.db.connect() as conn:
        runs = journeys.load_runs(conn, h.user_id, at(0, 0))
        (edge,) = journeys.edges_from(conn, h.user_id, runs)
    assert edge.minutes == 27


def stored(h):
    with h.db.connect() as conn:
        return conn.execute("SELECT count(*) FROM journeys").fetchone()[0]


def test_journey_without_connection_to_the_goal_is_not_stored(h, net):
    """Nach Ulm fährt kein RE 9 mehr: Bis Ulm wären es 30 min, gespeichert wird trotzdem nichts, auch nicht
    der verspätete MEX allein."""
    w = h.world
    w.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    w.train(net["re200"], "200", at(6, 30))
    w.train(net["re200"], "202", at(7, 0))
    w.train(net["re9"], "900", at(7, 5))
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(18, 0), step=timedelta(minutes=2))
    assert stored(h) == 0


def test_journey_without_real_arrival_at_the_goal_is_not_stored(h, net):
    """Der letzte Zug meldet am Ziel nie eine echte Ankunft: Auch bis Ulm wird nichts gespeichert, und was
    schon in der Liste stand, verschwindet beim nächsten Rechnen."""
    direct_timetable(h, net)
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))
    assert stored(h) > 0
    with h.db.connect() as conn:
        conn.execute(
            "UPDATE run_stops SET time_type = 'PREVIEW' WHERE kind = 'arr' AND run_id IN "
            "(SELECT id FROM runs WHERE line_name LIKE 'RE%9') AND eva = "
            "(SELECT to_eva FROM runs WHERE runs.id = run_id)"
        )
        journeys.refresh(conn, h.user_id, h.clock.now())
    assert stored(h) == 0


def test_nobody_waits_overnight(h, net):
    """Letzter RE 9 verpasst, der nächste fährt am Morgen: keine Reise mit acht Stunden Verspätung."""
    w = h.world
    w.train(net["mex"], "120", at(20, 0), delays=[0, 10, 25])
    w.train(net["re200"], "200", at(20, 30))
    w.train(net["re200"], "202", at(21, 0))
    w.train(net["re9"], "900", at(21, 5))
    w.train(net["re9"], "902", at(5, 5, day=8))
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0, day=8), step=timedelta(minutes=2))
    assert stored(h) == 0


@pytest.mark.parametrize(("dep", "kept"), [((9, 27), 1), ((9, 28), 0)])
def test_transfer_wait_is_capped(h, net, dep, kept):
    """RE 200 ist um 7:27 in Ulm: Bis 9:27 (120 min) wartet man, länger nicht."""
    w = h.world
    w.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    w.train(net["re200"], "200", at(6, 30))
    w.train(net["re200"], "202", at(7, 0))
    w.train(net["re9"], "900", at(7, 5))
    w.train(net["re9"], "904", at(*dep))
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(13, 0))
    assert len(trips(h)) == kept


@pytest.mark.parametrize(("late", "kept"), [(180, 1), (181, 0)])
def test_delay_at_the_goal_is_capped(h, net, late, kept):
    w = h.world
    w.train(net["re9"], "900", at(7, 5), delays=[0, 0, late])
    watch(h, net, "re9")
    h.run_until(at(14, 0))
    assert stored(h) == kept


def test_two_hourly_connection_is_reached(h, net):
    w = h.world
    w.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    w.train(net["re200"], "200", at(6, 30))
    w.train(net["re200"], "202", at(7, 0))
    w.train(net["re9"], "900", at(7, 5))
    w.train(net["re9"], "904", at(9, 20))
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(12, 0))

    (t,) = trips(h)
    assert used(t) == ["120", "202", "904"] and t["arr_delay_min"] == 135


@pytest.fixture
def mex18(world):
    return world.line("MEX 18", ["Reutlingen", "Metzingen", "Wendlingen"], [8, 10])


def test_feeders_into_the_same_connection_are_one_entry(h, net, mex18):
    """MEX 12 (an 6:23) und MEX 18 (an 6:09) führen in denselben RE 200: einmal fragen, mit dem späteren.
    Der andere steht unter „Weitere“."""
    w = h.world
    w.train(net["mex"], "120", at(6, 0))
    w.train(mex18, "180", at(5, 50))
    w.train(net["re200"], "200", at(6, 30))
    w.train(net["re9"], "900", at(7, 5), delays=[0, 10, 30])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))

    (t,) = trips(h)
    assert used(t) == ["120", "200", "900"] and t["arr_delay_min"] == 30
    assert more(h)["feeder", "180", "200", "900"] == 30
    e = edit(h, t["id"])
    mex = next(o["run_id"] for o in e["legs"][0]["actual"] if o["train_number"] == "180")
    changed = edit(h, t["id"], planned=[mex], actual=[mex])["journey"]
    assert used(changed) == planned(changed) == ["180", "200", "900"]
    assert changed["planned_dep"].startswith("2026-12-07T05:50")


def test_edit_connection_and_exit(h, net):
    direct_timetable(h, net)
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))
    (t,) = trips(h)

    e = edit(h, t["id"])
    assert e["journey"] == {k: v for k, v in t.items() if k != "exclusion_hints"}
    assert [(x["name"], x["arr_delay_min"]) for x in e["ends"]] == [
        ("Wendlingen", 25), ("Ulm", 30), ("München", 60)
    ]  # fmt: skip
    ulm = edit(h, t["id"], end=1)["journey"]
    assert ulm["to_name"] == "Ulm" and used(ulm) == ["120", "202"] and ulm["arr_delay_min"] == 30
    # von vornherein den RE 200 um 7:00 geplant: dann ist man pünktlich
    late = next(o["run_id"] for o in e["legs"][1]["planned"] if o["train_number"] == "202")
    calm = edit(h, t["id"], planned=[None, late])["journey"]
    assert planned(calm) == ["120", "202", "902"] and calm["arr_delay_min"] == 0


# --- Umstieg von Fällen je Zug ---------------------------------------------------------------------------
def test_backfill_turns_open_cases_into_journeys(h, net):
    """Offene Fälle werden Reisen, nie gefragte Reisen kommen dazu, Verworfenes bleibt weg."""
    direct_timetable(h, net)
    w = h.world
    w.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])  # offen
    for day, delay in ((8, 10), (9, 25)):  # am 8. nie gefragt, am 9. verworfen
        w.train(net["mex"], f"12{day}", at(6, 0, day=day), delays=[0, 5, delay])
        w.train(net["re200"], f"20{day}0", at(6, 30, day=day))
        w.train(net["re200"], f"20{day}2", at(7, 0, day=day))
        w.train(net["re9"], f"90{day}0", at(7, 5, day=day))
        w.train(net["re9"], f"90{day}2", at(8, 5, day=day))
    rb = w.line("RB 5", ["Xstadt", "Ydorf"], [20])
    gone = h.watch(rb)  # später entfernte Strecke mit offenem Fall
    w.train(rb, "50", at(6, 10), delays=30)
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(12, 0, day=9), step=timedelta(minutes=2))
    with h.db.connect() as conn:
        conn.execute("DELETE FROM journeys")
        conn.execute("CREATE TABLE delay_cases (id INTEGER PRIMARY KEY, run_id INTEGER, created_at TEXT)")
        conn.execute(
            "INSERT INTO delay_cases(run_id, created_at) SELECT id, 'x' FROM runs "
            "WHERE train_number IN ('120', '50')"
        )
        conn.execute("UPDATE watches SET active = 0 WHERE pair_id = ?", (gone,))
        journeys.backfill(conn, h.clock.now())
        assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'delay_cases'").fetchone()
    assert [(used(t)[0], t["arr_delay_min"]) for t in trips(h)] == [("120", 60), ("50", 30), ("128", 60)]


def test_corrections_replace_single_trains_by_the_journey(h, net):
    direct_timetable(h, net)
    h.world.train(net["mex"], "120", at(6, 0), delays=[0, 10, 25])
    watch(h, net, "mex", "re200", "re9")
    h.run_until(at(10, 0))
    (t,) = trips(h)
    with h.db.connect() as conn:  # wie früher: nur der MEX, mit seinen 25 min
        first = {**t, "legs": t["legs"][:1], "arr_delay_min": 25, "actual_arr": t["legs"][0]["actual_arr"]}
        first |= {"to_eva": conn.execute("SELECT to_eva FROM runs WHERE train_number='120'").fetchone()[0]}
        cid = repo.confirm_journey(conn, h.user_id, first, h.clock.now())
        conn.execute("UPDATE confirmed_cases SET legs = NULL, planned = '[]'")
        (c,) = journeys.corrections(conn, h.user_id, h.clock.now())
        assert [r["id"] for r in c["replaces"]] == [cid] and c["journey"]["arr_delay_min"] == 60
        repo.replace_confirmed(conn, h.user_id, [cid], c["journey"], h.clock.now())
        (now,) = repo.list_confirmed(conn, h.user_id)
        assert now["arr_delay_min"] == 60 and len(now["legs"]) == 3
        assert journeys.corrections(conn, h.user_id, h.clock.now()) == []
