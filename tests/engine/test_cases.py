"""Fachliche Kernfälle: wann entsteht ein Fall, mit welchen Werten."""

from datetime import timedelta

from conftest import at

# Halte RE 99: Adorf, Bergheim, Celle-Süd, Dornstadt, Eschental, Feldkirch Hbf, Grünau


def test_punctual_train_creates_no_case(h, line):
    h.world.train(line, "100", at(6, 0), delays=2)
    h.watch(line)
    h.run_until(at(9, 0))
    assert h.cases() == []
    run = h.run("100")
    assert run["state"] == "closed"
    assert run["close_reason"] == "arrived"
    assert run["max_delay_min"] == 2


def test_delay_at_end_creates_case(h, line):
    h.world.train(line, "101", at(6, 0), delays=[0, 0, 5, 10, 15, 22, 25])
    h.watch(line)
    h.run_until(at(9, 0))
    c = h.case("101")
    assert c["max_delay_min"] == 25
    assert c["max_delay_station"] == "Grünau"
    assert c["arr_delay_min"] == 25
    assert c["month"] == "2026-12"
    assert (c["from_name"], c["to_name"]) == ("Adorf", "Grünau")


def test_case_appears_only_after_arrival(h, line):
    t = h.world.train(line, "150", at(6, 0), delays=[0, 30, 30, 30, 30, 30, 30])
    h.watch(line)
    h.run_until(t.true_time(6) - timedelta(minutes=2))
    assert h.run("150")["max_delay_min"] == 30  # schon bekannt ...
    assert h.cases() == []  # ... aber erst nach Ankunft an B in der Prüfliste
    h.run_until(at(9, 0))
    assert h.case("150")["max_delay_min"] == 30


def test_peak_mid_route_counts_even_if_train_catches_up(h, line):
    h.world.train(line, "102", at(6, 0), delays=[0, 12, 35, 30, 20, 15, 12])
    h.watch(line)
    h.run_until(at(9, 0))
    c = h.case("102")
    assert c["max_delay_min"] == 35
    assert c["max_delay_station"] == "Celle-Süd"
    assert c["arr_delay_min"] == 12


def test_below_threshold_is_no_case(h, line):
    h.world.train(line, "103", at(6, 0), delays=[0, 5, 19, 19, 12, 8, 3])
    h.watch(line)
    h.run_until(at(9, 0))
    assert h.cases() == []
    assert h.run("103")["max_delay_min"] == 19


def test_exactly_twenty_minutes_is_a_case(h, line):
    h.world.train(line, "104", at(6, 0), delays=[0, 0, 0, 20, 0, 0, 0])
    h.watch(line)
    h.run_until(at(9, 0))
    assert h.case("104")["max_delay_min"] == 20


def test_overstated_forecast_that_never_happens_is_no_case(h, line):
    """Prognose +30 vor Abfahrt, tatsächlich pünktlich: kein Fall."""
    h.world.train(line, "105", at(6, 0), delays=1, pre_departure_delay=30)
    h.watch(line)
    h.run_until(at(9, 0))
    assert h.cases() == []


def test_forecast_never_counts_only_real_values(h, line):
    """Prognose +25 auf allen Halten, real nur +18: Maximum 18, kein Fall."""
    h.world.train(line, "151", at(6, 0), delays=18, pre_departure_delay=25)
    h.watch(line)
    h.run_until(at(5, 55))
    assert h.run("151")["max_delay_min"] == 0  # Prognose allein setzt kein Maximum
    h.run_until(at(9, 0))
    assert h.cases() == []
    assert h.run("151")["max_delay_min"] == 18


def test_running_maximum_never_drops(h, line):
    """Eine echte Meldung wird später nach unten korrigiert: das gemerkte Maximum bleibt."""
    t = h.world.train(line, "152", at(6, 0), delays=[0, 0, 28, 5, 5, 5, 5])
    h.watch(line)
    h.run_until(t.true_time(2) + timedelta(minutes=6))
    assert h.run("152")["max_delay_min"] == 28
    t.delays[2] = 3  # Korrektur der Quelle
    h.run_until(at(9, 0))
    c = h.case("152")
    assert c["max_delay_min"] == 28 and c["max_delay_station"] == "Celle-Süd"


def test_full_cancellation_is_no_case(h, line):
    t = h.world.train(line, "106", at(6, 0), delays=30)
    t.cancelled = set(range(len(t.stops)))
    h.watch(line)
    h.run_until(at(9, 0))
    assert h.cases() == []
    assert h.run("106")["close_reason"] == "cancelled"


def test_train_ending_early_is_no_case(h, line):
    t = h.world.train(line, "107", at(6, 0), delays=[0, 25, 25, 25, 25, 25, 25])
    t.cancelled = {5, 6}  # endet vorzeitig in Eschental, B (Grünau) entfällt
    h.watch(line)
    h.run_until(at(12, 0))
    assert h.cases() == []
    assert h.run("107")["state"] == "closed"


def test_train_not_serving_boarding_stop_is_no_case(h, line):
    """Echter Fall MEX18 19337: Zug beginnt erst später. A fällt aus -> kein Fall für A..B,
    aber ein Fall für eine Teilstrecke, die er bedient."""
    t = h.world.train(line, "131", at(6, 0), delays=[0, 0, 25, 25, 25, 25, 25])
    t.cancelled = {0, 1}
    t.cancelled_arrivals = {2}
    full = h.watch(line)
    h.watch(line, "Celle-Süd", "Grünau")
    h.run_until(at(9, 0))
    cases = h.cases()
    assert len(cases) == 1 and cases[0]["from_name"] == "Celle-Süd"
    assert full


def test_long_outage_without_real_arrival_is_no_case(h, line):
    t = h.world.train(line, "121", at(6, 0), delays=[0, 25, 25, 25, 25, 25, 25])
    h.world.outage(t.true_time(3), at(12, 0))  # +25 ist real gesehen, Ankunft an B nie
    h.watch(line)
    h.run_until(at(12, 0))
    assert h.cases() == []
    run = h.run("121")
    assert run["max_delay_min"] == 25 and run["close_reason"] == "timeout"


def test_other_direction_and_other_line_are_ignored(h, world, line, back):
    other = world.line("RB 5", ["Adorf", "Bergheim"], [10])
    world.train(back, "200", at(6, 0), delays=40)
    world.train(other, "300", at(6, 0), delays=40)
    world.train(line, "109", at(6, 0), delays=0)
    h.watch(line)
    h.run_until(at(9, 0))
    assert h.cases() == []
    assert {r["train_number"] for r in h.runs()} == {"109"}


def test_both_directions_with_one_watch(h, line, back):
    h.world.train(line, "110", at(6, 0), delays=25)
    h.world.train(back, "111", at(6, 30), delays=30)
    h.watch(line, "Bergheim", "Feldkirch Hbf", direction="both")
    h.run_until(at(9, 0))
    got = {(c["train_number"], c["from_name"], c["to_name"]) for c in h.cases()}
    assert got == {("110", "Bergheim", "Feldkirch Hbf"), ("111", "Feldkirch Hbf", "Bergheim")}


def test_only_back_direction(h, line, back):
    h.world.train(line, "112", at(6, 0), delays=25)
    h.world.train(back, "113", at(6, 30), delays=30)
    h.watch(line, "Bergheim", "Feldkirch Hbf", direction="back")
    h.run_until(at(9, 0))
    assert [c["train_number"] for c in h.cases()] == ["113"]


def test_segment_ignores_delay_outside(h, line):
    """Verspätung nur vor A und nach B: zählt nicht. Spitze innerhalb: zählt."""
    h.world.train(line, "140", at(6, 0), delays=[45, 45, 5, 5, 5, 5, 45])
    h.watch(line, "Celle-Süd", "Feldkirch Hbf")
    h.run_until(at(9, 0))
    assert h.cases() == []
    assert h.run("140")["max_delay_min"] == 5


def test_segment_counts_delay_inside(h, line):
    h.world.train(line, "141", at(6, 0), delays=[0, 0, 0, 22, 15, 0, 0])
    h.watch(line, "Celle-Süd", "Eschental")
    h.run_until(at(9, 0))
    c = h.case("141")
    assert c["max_delay_station"] == "Dornstadt"
    assert [s["name"] for s in c["stops"]] == ["Celle-Süd", "Dornstadt", "Eschental"]
    assert c["stops"][0]["arr"] is None and c["stops"][-1]["dep"] is None


def test_segment_queries_only_its_stops(h, line):
    h.world.train(line, "142", at(6, 0))
    h.watch(line, "Celle-Süd", "Eschental")
    h.run_until(at(7, 0))
    queried = {eva for _, eva in h.world.calls}
    assert queried == {h.world.station(n).eva for n in ("Celle-Süd", "Dornstadt", "Eschental")}


def test_short_runner_counts_if_it_serves_the_segment(h, line):
    h.world.train(line, "112", at(6, 0), delays=30, until="Dornstadt")
    h.watch(line, "Adorf", "Celle-Süd")  # endet hinter B: zählt
    h.watch(line, "Celle-Süd", "Grünau")  # erreicht B nicht: zählt nicht
    h.run_until(at(9, 0))
    cases = h.cases()
    assert [(c["train_number"], c["to_name"]) for c in cases] == [("112", "Celle-Süd")]
    assert cases[0]["destination"] == "Dornstadt"


def test_many_trains_full_day(h, line):
    trains = h.world.schedule(
        line,
        at(5, 0),
        at(22, 0),
        timedelta(minutes=30),
        19000,
        delays=lambda k: 25 if k % 5 == 0 else 3,
    )
    h.watch(line)
    h.run_until(at(23, 59), step=timedelta(minutes=1))
    delayed = {t.number for i, t in enumerate(trains) if i % 5 == 0}
    assert {c["train_number"] for c in h.cases()} == delayed
    assert all(r["state"] == "closed" for r in h.runs())
    assert len(h.runs()) == len(trains)


def test_train_over_midnight_belongs_to_start_month(h, line):
    h.clock.set(at(22, 0, day=31))
    h.world.train(line, "115", at(23, 30, day=31), delays=[0, 10, 20, 30, 30, 30, 30])
    h.watch(line)
    h.run_until(at(2, 0, day=1, month=1).replace(year=2027))
    c = h.case("115")
    assert c["month"] == "2026-12"
    assert c["service_date"] == "2026-12-31"


def test_every_regional_line_serving_both_stations_counts(h, world, line):
    """Die Strecke ist linienunabhängig: auch eine andere Nahverkehrslinie über A und B zählt."""
    rb = world.line("RB 5", ["Bergheim", "Celle-Süd", "Dornstadt"], [10, 12])
    world.train(rb, "700", at(6, 0), delays=[0, 25, 25])
    world.train(line, "701", at(6, 30), delays=0)
    h.watch(line, "Bergheim", "Dornstadt")
    h.run_until(at(9, 0))
    c = h.case("700")
    assert c["line"] == "RB 5" and c["max_delay_min"] == 25
    assert {r["train_number"] for r in h.runs()} == {"700", "701"}


def test_long_distance_trains_are_ignored(h, world, line):
    """ICE/IC gelten nicht mit dem Deutschlandticket: keine Fahrt, kein Fall."""
    ice = world.line("ICE 5", ["Bergheim", "Dornstadt"], [15])
    s = world.line("S 1", ["Bergheim", "Celle-Süd", "Dornstadt"], [9, 9])
    world.train(ice, "500", at(6, 0), delays=40)
    world.train(s, "600", at(6, 0), delays=30)
    h.watch(line, "Bergheim", "Dornstadt")
    h.run_until(at(9, 0))
    assert [c["train_number"] for c in h.cases()] == ["600"]  # S-Bahn ist Nahverkehr
    assert "500" not in {r["train_number"] for r in h.runs()}


def test_train_serving_only_boarding_station_is_ignored(h, world, line):
    """Hält in A, fährt aber nicht nach B (logisches Und): keine Fahrt."""
    spur = world.line("RB 7", ["Adorf", "Bergheim", "Xheim"], [10, 10])
    world.train(spur, "800", at(6, 0), delays=40)
    h.watch(line, "Bergheim", "Dornstadt")
    h.run_until(at(9, 0))
    assert h.runs() == []


# --- Flügelzug: zwei Zugteile, ein Zug ------------------------------------------------------------
def wing_line(h, line):
    """Flügel, der mit RE 99 bis Dornstadt gekuppelt fährt und dann nach Hainbach abzweigt."""
    return h.world.line("RB 10", ["Adorf", "Bergheim", "Celle-Süd", "Dornstadt", "Hainbach"], [8, 6, 10, 11])


def test_coupled_wing_train_is_one_case(h, line):
    """Wie MEX18 + RB10a: Beide Teile stehen mit eigener journeyId auf der Tafel. Auf Adorf ->
    Celle-Süd sitzt man in einem einzigen Zug, also genau ein Fall (kein doppelter Antrag)."""
    delays = [0, 25, 30, 30]
    main = h.world.train(line, "100", at(6, 0), delays=delays + [30, 30, 30])
    wing = h.world.train(wing_line(h, line), "200", at(6, 0), delays=delays + [30])
    h.world.couple(main, wing, split_at="Dornstadt")
    h.watch(line, "Adorf", "Celle-Süd")
    h.run_until(at(9, 0))
    (c,) = h.cases()
    assert c["max_delay_min"] == 30
    other = {"100": "200", "200": "100"}[c["train_number"]]
    assert [p["train_number"] for p in c["coupled"]] == [other]
    h.accept(c["train_number"])
    (conf,) = h.confirmed("2026-12")
    assert [p["train_number"] for p in conf["coupled"]] == [other]  # auch im Schnappschuss


def test_coupled_until_b_is_one_case(h, line):
    """Trennung genau in B: bis zur Ankunft in B ein Zug."""
    main = h.world.train(line, "101", at(6, 0), delays=[0, 25, 30, 30, 30, 30, 30])
    wing = h.world.train(wing_line(h, line), "201", at(6, 0), delays=[0, 25, 30, 30, 30])
    h.world.couple(main, wing, split_at="Dornstadt")
    h.watch(line, "Bergheim", "Dornstadt")
    h.run_until(at(9, 0))
    assert len(h.cases()) == 1


def test_wing_beyond_split_is_its_own_train(h, line):
    """Hinter der Trennung fährt nur noch ein Teil nach Eschental: dessen Fall, ohne Partner."""
    main = h.world.train(line, "102", at(6, 0), delays=[0, 25, 30, 30, 30, 30, 30])
    wing = h.world.train(wing_line(h, line), "202", at(6, 0), delays=[0, 25, 30, 30, 30])
    h.world.couple(main, wing, split_at="Dornstadt")
    h.watch(line, "Adorf", "Eschental")
    h.run_until(at(9, 0))
    c = h.case("102")
    assert c["coupled"] == []
