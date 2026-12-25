"""Ausfälle der Datenquelle, Neustarts, Abfragevolumen, Prüfliste und Aufräumen."""

from dataclasses import replace
from datetime import timedelta

from conftest import at

from tracker import repo


def test_case_survives_api_outage_around_arrival(h, line):
    t = h.world.train(line, "120", at(6, 0), delays=[0, 0, 10, 15, 20, 25, 28])
    h.world.outage(t.true_time(5) - timedelta(minutes=5), t.true_time(6) + timedelta(minutes=10))
    h.watch(line)
    h.run_until(at(9, 0))
    c = h.case("120")
    assert c["arr_delay_min"] == 28


def test_outage_is_recorded_in_heartbeat(h, line):
    h.world.train(line, "122", at(6, 0))
    h.world.outage(at(6, 0), at(6, 30))
    h.watch(line)
    h.run_until(at(6, 15))
    with h.db.connect() as conn:
        hb = {r["job"]: r for r in conn.execute("SELECT * FROM heartbeat")}
    assert "503" in hb["source"]["last_error"]


def test_restart_mid_run_continues(h, line):
    h.world.train(line, "123", at(6, 0), delays=[0, 15, 22, 30, 33, 31, 30])
    h.watch(line)
    h.run_until(at(6, 35))
    assert h.run("123")["state"] == "open"
    h.restart()
    h.run_until(at(9, 0))
    c = h.case("123")
    assert c["arr_delay_min"] == 30


def test_gap_in_ticks_is_caught_up(h, line):
    """Prozess war 20 min weg: die nächste Runde fragt sofort, alle Fälligkeiten liegen in der DB."""
    h.world.train(line, "124", at(6, 0), delays=[0, 15, 25, 25, 25, 25, 25])
    h.watch(line)
    h.run_until(at(6, 20))
    h.clock.advance(timedelta(minutes=20))
    h.restart()
    h.run_until(at(9, 0))
    assert h.case("124")["arr_delay_min"] == 25


def test_auth_error_stops_querying_in_same_tick(h, line):
    h.world.train(line, "125", at(6, 0))
    h.watch(line)
    h.run_until(at(6, 0))
    h.world.auth_broken = True
    before = len(h.world.calls)
    rep = h.tick()
    assert rep.auth_error or not rep.queried
    assert len(h.world.calls) - before <= 1


def test_fixed_interval(h, line):
    h.world.train(line, "126", at(6, 0), delays=[0, 15, 30, 30, 30, 30, 30])
    h.watch(line)
    h.run_until(at(7, 30))
    quiet = h.calls_between(at(4, 30), at(5, 30))  # ohne die Sofortabfrage beim Anlegen
    busy = h.calls_between(at(6, 20), at(7, 20))
    assert quiet == busy == 12 * 7  # alle 5 min jeder der 7 Halte


def test_two_watches_sharing_stations_query_each_station_once_per_tick(h, world, line):
    other = world.line("RE 98", ["Adorf", "Bergheim", "Celle-Süd"], [8, 6])
    world.train(line, "127", at(6, 0))
    world.train(other, "500", at(6, 0))
    h.watch(line)
    h.watch(other)
    h.run_until(at(6, 30))
    for rep in h.reports:
        assert len(rep.queried) == len(set(rep.queried))


def test_removed_watch_stops_polling_but_keeps_cases(h, line):
    h.world.train(line, "128", at(6, 0), delays=30)
    h.world.train(line, "129", at(8, 30), delays=30)
    pid = h.watch(line)
    h.run_until(at(9, 0))
    assert h.run("129")["state"] == "open"
    h.unwatch(pid)
    assert [r["train_number"] for r in h.runs()] == ["128"]  # offene Fahrt sofort weg
    n = len(h.world.calls)
    h.run_for(timedelta(hours=2))
    assert len(h.world.calls) == n
    assert h.case("128")
    h.reject("128")
    h.run_for(timedelta(days=3), step=timedelta(minutes=30))
    with h.db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM watches").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM watch_stops").fetchone()[0] == 0


def test_train_without_journey_id_is_matched_by_number(h, line):
    h.world.train(line, "129", at(6, 0), delays=[0, 0, 25, 25, 25, 25, 25], journey_id=None)
    h.world.train(line, "129", at(6, 0, day=8), delays=0, journey_id=None)
    h.watch(line)
    h.run_until(at(9, 0, day=8), step=timedelta(minutes=1))
    assert len([r for r in h.runs() if r["train_number"] == "129"]) == 2
    assert h.case("129")["service_date"] == "2026-12-07"


def test_dst_change_day(h, line, clock):
    from tracker.clock import berlin

    clock.set(berlin(2027, 3, 28, 0, 0))
    h.world.train(line, "130", berlin(2027, 3, 28, 1, 30), delays=25)
    h.watch(line)
    h.run_until(berlin(2027, 3, 28, 6, 0))
    c = h.case("130")
    assert c["month"] == "2027-03"
    assert c["arr_delay_min"] == 25


def test_accept_moves_case_to_month_store(h, line):
    h.world.train(line, "160", at(6, 0), delays=[0, 0, 5, 10, 15, 22, 25], cause_codes=("43 Bauarbeiten",))
    h.world.train(line, "161", at(7, 0), delays=30)
    h.watch(line)
    h.run_until(at(9, 0))
    h.accept("160")
    h.reject("161")
    assert h.cases() == []
    (c,) = h.confirmed("2026-12")
    assert c["train_number"] == "160" and c["line"] == "RE 99"
    assert c["planned_dep"].startswith("2026-12-07T06:00") and c["actual_dep"].startswith("2026-12-07T06:00")
    assert c["arr_delay_min"] == 25 and c["cause_codes"] == ["43 Bauarbeiten"]
    assert [x["train_number"] for x in c["legs"]] == [x["train_number"] for x in c["planned"]] == ["160"]
    assert h.confirmed("2027-01") == []


def test_purge_removes_old_runs_but_keeps_confirmed(h, line):
    h.engine.s = replace(h.engine.s, purge_after=timedelta(days=2))
    h.world.train(line, "170", at(6, 0), delays=30)
    h.world.train(line, "171", at(7, 0), delays=30)
    h.world.train(line, "172", at(8, 0), delays=1)
    h.watch(line)
    h.run_until(at(10, 0))
    h.accept("170")
    h.run_until(at(10, 0, day=10), step=timedelta(minutes=30))
    assert h.runs() == []
    assert h.case("171")["arr_delay_min"] == 30  # die offene Reise braucht ihre Fahrt nicht mehr
    h.reject("171")
    h.run_for(timedelta(hours=1), step=timedelta(minutes=30))
    assert h.cases() == []
    with h.db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM run_stops").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM stop_obs").fetchone()[0] == 0
    assert [c["train_number"] for c in h.confirmed()] == ["170"]


def test_punctual_runs_are_kept_trimmed_to_a_and_b(h, line):
    """Pünktliche Fahrten bleiben 40 Tage als Anschlüsse, aber nur mit A und B."""
    h.world.train(line, "175", at(6, 0), delays=2)
    h.world.train(line, "176", at(7, 0), delays=30)
    h.watch(line)
    h.run_until(at(10, 0, day=10), step=timedelta(minutes=30))
    assert [r["train_number"] for r in h.runs()] == ["175", "176"]
    with h.db.connect() as conn:
        kept = {
            r["train_number"]: sorted(
                (s["eva"], s["kind"])
                for s in conn.execute("SELECT eva, kind FROM run_stops WHERE run_id = ?", (r["id"],))
            )
            for r in conn.execute("SELECT id, train_number FROM runs")
        }
        sql = "SELECT count(*) FROM stop_obs WHERE run_id = (SELECT id FROM runs WHERE train_number = '175')"
        assert conn.execute(sql).fetchone()[0] > 0  # Verlauf der Prognosen bleibt 14 Tage zum Nachspielen
        now, s = h.clock.now(), h.engine.s
        repo.purge(conn, now - s.purge_after, now + timedelta(days=14) - s.history_after)
        assert conn.execute(sql).fetchone()[0] == 0
    a, b = line.stations[0].eva, line.stations[-1].eva
    assert kept["175"] == sorted([(a, "dep"), (b, "arr")])
    assert kept["176"] == kept["175"]


def test_closed_run_is_not_recreated_within_lookback(h, line):
    h.world.train(line, "180", at(6, 0), delays=25)
    h.watch(line)
    h.run_until(at(9, 0))
    h.reject("180")
    h.run_until(at(12, 0))
    assert len(h.runs()) == 1 and h.cases() == []


def test_routes_are_queried_with_an_offset(h, world, line):
    """Mehrere Strecken gehen nicht im selben Takt raus, sondern verteilt über die 5 Minuten."""
    other = world.line("RB 7", ["Xdorf", "Yberg", "Zstadt"], [8, 6])
    h.watch(line, "Adorf", "Celle-Süd", direction="both")
    h.watch(other)
    h.run_until(at(5, 0))  # erste Abfrage sofort nach dem Anlegen, danach Raster
    h.world.calls.clear()
    h.run_until(at(5, 30))
    a = {h.world.station(n).eva for n in ("Adorf", "Bergheim", "Celle-Süd")}
    b = {h.world.station(n).eva for n in ("Xdorf", "Yberg", "Zstadt")}
    times_a = {t for t, eva in h.world.calls if eva in a}
    times_b = {t for t, eva in h.world.calls if eva in b}
    assert len(times_a) == len(times_b) == 6  # jede Strecke genau alle 5 min ...
    assert times_a.isdisjoint(times_b)  # ... aber zu verschiedenen Zeitpunkten
    # Hin- und Rückrichtung teilen den Versatz: jede Station nur einmal pro Abfragezeitpunkt
    assert len([1 for _, eva in h.world.calls if eva in a]) == 6 * 3
