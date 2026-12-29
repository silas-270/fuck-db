"""Einchecken gegen die Simulation: laufende Verbindungen, Fragen, Eintrag am Ziel.

Netz wie in test_journeys."""

import json
from datetime import timedelta

import pytest
from conftest import at
from test_journeys import net  # noqa: F401  (Fixture)

from tracker import repo
from tracker.smart import checkins, live

DAY = timedelta(days=1)


def route(h, net, *names):  # noqa: F811
    lines = [net[n] for n in names]
    with h.db.connect() as conn:
        watched = repo.watched_legs(conn, h.user_id)
    for ln in lines:
        if (ln.stations[0].eva, ln.stations[-1].eva) not in watched:
            h.watch(ln)
    ends = [lines[0].stations[0], *(ln.stations[-1] for ln in lines)]
    with h.db.connect() as conn:
        repo.add_route(conn, h.user_id, [(s.eva, s.name) for s in ends], False, {}, h.clock.now())


@pytest.fixture
def week(h, net):  # noqa: F811
    """Montag läuft der Fahrplan pünktlich durch, geprüft wird am Dienstag. `tuesday` legt dessen Züge an."""
    w = h.world
    plan = [
        ("mex", "120", 6, 0), ("re200", "200", 6, 30), ("re200", "202", 7, 30), ("re9", "900", 7, 5),
        ("re9", "902", 8, 5), ("re75", "750", 7, 10), ("re96", "960", 7, 55),
    ]  # fmt: skip
    for line, number, hour, minute in plan:
        w.train(net[line], number, at(hour, minute))
    route(h, net, "mex", "re200", "re9")

    def tuesday(delays=None, cancelled=(), missing=()):
        out = {}
        for line, number, hour, minute in plan:
            if number not in missing:
                kw = {"cancelled": {0, 1, 2}} if number in cancelled else {}
                t = w.train(net[line], number, at(hour, minute) + DAY, (delays or {}).get(number, 0), **kw)
                out[number] = t
        return out

    return tuesday


def on(hour, minute=0):
    return at(hour, minute) + DAY


def night(h):
    """Montag bis zum Abend, dann vorspulen"""
    h.run_until(at(11, 0))
    h.clock.advance(on(5, 40) - h.clock.now())


def rows(h, net):  # noqa: F811
    a, b = net["mex"].stations[0].eva, net["re9"].stations[-1].eva
    with h.db.connect() as conn:
        return live.groups(conn, h.user_id, a, b, h.clock.now())


def lines(h, net):  # noqa: F811
    return [[t["line"] for t in live.row(g, h.clock.now())["trains"]] for g in rows(h, net)]


def check_in(h, net, answers=None):  # noqa: F811
    trip = live.choose(rows(h, net)[0].trips, answers or {})
    assert trip is not None
    with h.db.connect() as conn:
        return checkins.check_in(conn, h.user_id, trip, h.clock.now())


def mine(h):
    with h.db.connect() as conn:
        return checkins.listing(conn, h.user_id, h.clock.now())


def test_follows_the_connection(h, net, week):  # noqa: F811
    """Die Zeile taucht 10 min vorher auf, zeigt den aktuellen Zug und kennt die Ankunft sofort."""
    week()
    night(h)
    h.run_until(on(5, 45))
    assert rows(h, net) == []
    h.run_until(on(5, 51))
    (g,) = rows(h, net)
    r = live.row(g, h.clock.now())
    assert (r["planned_dep"][11:16], r["planned_arr"][11:16]) == (
        "06:00",
        "08:31",
    )  # RE 9 fehlt noch auf der Tafel
    assert (r["progress"], r["delay_min"], r["ask"]) == (0, None, False)
    # je Zug bis zur Abfahrt des nächsten: 6:30 und 7:05 von 6:00 bis 8:31
    assert [(x["line"], round(x["until"] * 151)) for x in r["segments"]] == [
        ("MEX 12", 30),
        ("RE 200", 65),
        ("RE 9", 151),
    ]
    seen = {}
    for m in ((6, 10), (6, 26), (6, 40), (7, 0), (7, 30), (8, 50)):
        h.run_until(on(*m))
        seen[m] = lines(h, net)
    assert seen[6, 10] == [["MEX 12"]] and seen[6, 26] == [["MEX 12", "RE 200"]]
    assert seen[6, 40] == [["RE 200"]] and seen[7, 0] == [["RE 200", "RE 9"]]
    assert seen[7, 30] == seen[8, 50] == [["RE 9"]]
    h.run_until(on(9, 5))
    assert rows(h, net) == []


def test_late_trip_is_entered_by_itself(h, net, week):  # noqa: F811
    week({"900": [0, 10, 25]})
    night(h)
    h.run_until(on(6, 10))
    check_in(h, net)
    h.run_until(on(8, 0))
    (c,) = mine(h)
    assert c["state"] == "active" and c["trip"]["delay_min"] == 10  # Prognose von der Tafel
    h.run_until(on(9, 10))
    (c,) = mine(h)
    assert (c["state"], c["trip"]["delay_min"]) == ("done", 25)
    (k,) = h.confirmed()
    assert k["arr_delay_min"] == 25
    assert (
        [x["train_number"] for x in k["legs"]]
        == [x["train_number"] for x in k["planned"]]
        == ["120", "200", "900"]
    )


def test_punctual_trip_disappears(h, net, week):  # noqa: F811
    week({"900": [0, 0, 19]})
    night(h)
    h.run_until(on(6, 10))
    check_in(h, net)
    h.run_until(on(9, 10))
    assert mine(h) == [] and h.confirmed() == []


@pytest.mark.parametrize(
    "tuesday",
    [{"delays": {"200": [0, 10, 15]}}, {"cancelled": ["900"]}],
    ids=["verpasst", "ausgefallen"],
)
def test_disruption_asks_instead_of_guessing(h, net, week, tuesday):  # noqa: F811
    week(**tuesday)
    night(h)
    h.run_until(on(6, 10))
    check_in(h, net)
    h.run_until(on(9, 0))
    assert mine(h)[0]["state"] == "active" and h.confirmed() == []
    h.run_until(on(9, 45))
    (c,) = mine(h)
    assert c["state"] == "ask" and h.confirmed() == []
    late = c["arrivals"][-1]
    assert late["lines"] == ["MEX 12", "RE 200", "RE 9"] and late["actual_arr"][11:16] == "09:31"
    with h.db.connect() as conn:
        assert checkins.answer(conn, h.user_id, c["id"], 999999, h.clock.now()) is None
        r = checkins.answer(conn, h.user_id, c["id"], int(late["id"]), h.clock.now())
    assert r == {"delay_min": 60, "counts": True} and mine(h) == []
    (k,) = h.confirmed()
    assert (k["arr_delay_min"], k["planned_arr"][11:16]) == (60, "08:31")
    assert [x["train_number"] for x in k["legs"]] == ["120", "200", "902"]


def test_tight_transfer_asks(h, net, week):  # noqa: F811
    """7 min Umstieg schrumpfen auf 3: Ob es geklappt hat, weiß nur der Nutzer."""
    week({"120": [0, 0, 4], "900": [0, 0, 30]})
    night(h)
    h.run_until(on(6, 10))
    check_in(h, net)
    h.run_until(on(9, 45))
    (c,) = mine(h)
    assert c["state"] == "ask" and [a["actual_arr"][11:16] for a in c["arrivals"]] == ["09:01", "09:31"]


def test_two_ways_ask_only_while_open(h, net, week):  # noqa: F811
    week({"960": [0, 0, 30]})
    route(h, net, "mex", "re200", "re75", "re96")
    h.run_until(at(11, 0))
    h.clock.advance(on(5, 40) - h.clock.now())
    h.run_until(on(6, 10))
    (g,) = rows(h, net)
    assert live.row(g, h.clock.now())["ask"]
    (q,) = live.questions(g.trips)
    assert q["text"] == "Wie weiter ab Ulm?"
    assert [(o["label"], o["lines"], o["planned_arr"][11:16]) for o in q["options"]] == [
        ("direkt", ["RE 9"], "08:31"),
        ("über Memmingen", ["RE 75", "RE 96"], "09:01"),
    ]
    assert live.choose(g.trips, {}) is None and live.choose(g.trips, {q["id"]: "x"}) is None
    with h.db.connect() as conn:
        assert live.find(conn, h.user_id, g.id, h.clock.now()).id == g.id
    check_in(h, net, {q["id"]: q["options"][1]["id"]})
    h.run_until(on(7, 30))  # hinter Ulm sitzt man je Weg in einem anderen Zug
    assert sorted(lines(h, net)) == [["RE 75"], ["RE 9"]]
    h.run_until(on(9, 45))
    (k,) = h.confirmed()
    assert [x["train_number"] for x in k["legs"]] == ["120", "200", "750", "960"] and k["arr_delay_min"] == 30


def test_assumed_train_that_does_not_run_today(h, net, week):  # noqa: F811
    """Der RE 9 um 7:05 fährt dienstags gar nicht: Geplant war dann der nächste, nicht 60 min Verspätung."""
    week(missing=["900"])
    night(h)
    h.run_until(on(5, 55))
    check_in(h, net)
    h.run_until(on(9, 45))
    assert mine(h) == [] and h.confirmed() == []


def test_search_loads_past_days_only_once(h, net, week, monkeypatch):  # noqa: F811
    """Ein vergangener Tag braucht keinen angenommenen Fahrplan. Den zu laden, machte die Suche zäh."""
    week()
    night(h)
    h.run_until(on(11, 0))
    h.clock.advance(2 * DAY)
    loads, load = [], live.load_runs
    monkeypatch.setattr(live, "load_runs", lambda *a: loads.append(a) or load(*a))
    a, b = net["mex"].stations[0].eva, net["re9"].stations[-1].eva
    with h.db.connect() as conn:
        _, found = live.trips_on(conn, h.user_id, a, b, on(0).date(), h.clock.now())
    assert [g.trips[0].first.train_number for g in found] == ["120"] and len(loads) == 1


def test_better_later_start_wins(h, net, week):  # noqa: F811
    """Zwei MEX erreichen denselben RE 200: Sobald der spätere fährt, zählt nur er."""
    week()
    for d in (0, 1):
        h.world.train(net["mex"], "118", at(5, 45) + d * DAY)
    night(h)
    h.run_until(on(5, 48))
    assert [g.trips[0].first.train_number for g in rows(h, net)] == ["118"]
    h.run_until(on(6, 5))
    assert [(g.trips[0].first.train_number, g.minor) for g in rows(h, net)] == [("118", True), ("120", False)]


def test_no_two_trips_at_the_same_time(h, net, week):  # noqa: F811
    week()
    night(h)
    h.run_until(on(6, 10))
    first = check_in(h, net)
    with pytest.raises(checkins.Overlap):
        check_in(h, net)
    with h.db.connect() as conn:
        assert not checkins.remove(conn, h.user_id + 1, first)
        assert checkins.remove(conn, h.user_id, first)
    check_in(h, net)


def test_tight_but_punctual_is_not_worth_a_question(h, net, week):  # noqa: F811
    """7 min Umstieg schrumpfen auf 3 und der Anschluss ist pünktlich: vermutlich geklappt, also Ruhe."""
    week({"120": [0, 0, 4]})
    night(h)
    h.run_until(on(6, 10))
    check_in(h, net)
    h.run_until(on(9, 45))
    assert mine(h) == [] and h.confirmed() == []
    # Wer doch hängen blieb, findet sie in der Suche
    (r,) = [r for r in past(h, net) if r["planned_dep"][11:16] == "06:00"]
    assert r["minor"] and r["delay_min"] is None


def test_next_train_still_punctual_is_not_worth_a_question(h, net, week):  # noqa: F811
    """Der RE 9 fällt aus, ein Ersatz fährt 10 min später: 10 min zu spät, egal womit man fuhr."""
    week(cancelled=["900"])
    h.world.train(net["re9"], "9001", on(7, 15))
    night(h)
    h.run_until(on(6, 10))
    check_in(h, net)
    h.run_until(on(9, 0))
    assert mine(h) == [] and h.confirmed() == []


def test_question_shows_the_plan_it_counts_with(h, net, week):  # noqa: F811
    week(cancelled=["900"])
    night(h)
    h.run_until(on(6, 10))
    cid = check_in(h, net)
    h.run_until(on(9, 45))
    with h.db.connect() as conn:
        old = json.loads(conn.execute("SELECT shown FROM checkins").fetchone()[0])
        conn.execute("UPDATE checkins SET shown = ?", (json.dumps({**old, "planned_arr": "x"}),))
    (c,) = mine(h)
    assert c["id"] == cid and c["trip"]["planned_arr"][11:16] == "08:31"


def past(h, net, day=1):  # noqa: F811
    a, b = net["mex"].stations[0].eva, net["re9"].stations[-1].eva
    with h.db.connect() as conn:
        return checkins.past(conn, h.user_id, a, b, (at(0, 0) + day * DAY).date(), h.clock.now())


def late_check_in(h, r, answers=None):
    with h.db.connect() as conn:
        g = live.find(conn, h.user_id, r["id"], h.clock.now())
        cid = checkins.check_in(conn, h.user_id, live.choose(g.trips, answers or {}), h.clock.now())
        return checkins.settle(conn, h.user_id, cid, h.clock.now())


def test_search_finds_only_late_trips(h, net, week):  # noqa: F811
    week({"900": [0, 10, 25]})
    night(h)
    h.run_until(on(9, 45))
    assert past(h, net, day=0) == []  # Montag war alles pünktlich
    (r,) = past(h, net)
    assert (r["planned_dep"][11:16], r["planned_arr"][11:16], r["delay_min"]) == ("06:00", "08:31", 25)
    assert [x["line"] for x in r["trains"]] == ["MEX 12", "RE 200", "RE 9"] and not r["minor"]
    assert late_check_in(h, r) == {"delay_min": 25, "counts": True}
    assert mine(h) == [] and past(h, net) == []  # steht jetzt im Monat
    assert h.confirmed()[0]["arr_delay_min"] == 25


def test_search_asks_what_nobody_can_know(h, net, week):  # noqa: F811
    week(cancelled=["900"])
    night(h)
    h.run_until(on(9, 45))
    (r,) = past(h, net)
    assert r["delay_min"] == 60 and [x["cancelled"] for x in r["trains"]] == [False, False, True]
    assert late_check_in(h, r) is None
    (c,) = mine(h)
    assert c["state"] == "ask" and h.confirmed() == []


def test_easter_and_holidays():
    from datetime import date

    assert live._easter(2027) == date(2027, 3, 28) and live._easter(2026) == date(2026, 4, 5)
    assert [live._kind(date(2026, 12, d)) for d in (23, 25, 26, 27)] == [0, 2, 2, 2]
    # Am 25.12. zuerst der letzte Sonntag, am 28.12. (Mo) der letzte Werktag
    assert live._sources(date(2026, 12, 25))[0] == date(2026, 12, 20)
    assert live._sources(date(2026, 12, 28))[0] == date(2026, 12, 24)


def test_survives_removed_route(h, net, week):  # noqa: F811
    week()
    night(h)
    h.run_until(on(6, 10))
    check_in(h, net)
    with h.db.connect() as conn:
        for r in repo.list_routes(conn, h.user_id):
            repo.remove_route(conn, h.user_id, r["id"])
    h.run_until(on(8, 0))
    (c,) = mine(h)
    assert c["trip"]["planned_arr"][11:16] == "08:31"


def test_error_in_one_trip_does_not_stop_the_tracker(h, net, week, monkeypatch):  # noqa: F811
    week()
    night(h)
    h.run_until(on(6, 10))
    check_in(h, net)
    monkeypatch.setattr(checkins, "_advance", lambda *a: 1 / 0)
    h.run_until(on(6, 20))
    assert mine(h)[0]["state"] == "active"
