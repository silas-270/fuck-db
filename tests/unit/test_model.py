from datetime import timedelta

import pytest
from conftest import at

from tracker.clock import FakeClock
from tracker.engine.ratelimit import RateLimiter
from tracker.model import Kind, StopEvent, StopRef, TimeType, Watch, delay_minutes, norm


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(0, 0), (59, 0), (60, 1), (19 * 60 + 59, 19), (20 * 60, 20), (-300, 0)],
)
def test_delay_minutes_floors_and_never_negative(seconds, expected):
    p = at(6, 0)
    assert delay_minutes(p, p + timedelta(seconds=seconds)) == expected


def ev(**kw):
    base = dict(
        eva="1",
        station_name="A",
        kind=Kind.DEP,
        line_name="MEX 18",
        category="MEX",
        train_number="19214",
        journey_id=None,
        origin=StopRef("1", "A"),
        destination=StopRef("9", "Osterburken"),
        planned=at(6, 0),
        actual=at(6, 25),
        time_type=TimeType.PREVIEW,
    )
    base.update(kw)
    return StopEvent(**base)


def test_schedule_only_has_no_delay():
    assert ev(time_type=TimeType.SCHEDULE).delay_min is None
    assert ev(actual=None).delay_min is None
    assert ev().delay_min == 25


def seg(*names):
    return Watch(1, [StopRef(str(i + 1), n) for i, n in enumerate(names)])


def test_watch_is_line_agnostic_but_regional_only():
    w = seg("A", "B", "C")  # evas 1, 2, 3
    to_c = StopRef("3", "C")
    assert w.matches(ev(line_name="MEX 18", destination=to_c))
    assert w.matches(ev(line_name="RB 99", destination=to_c, transport_type="REGIONAL_TRAIN"))
    assert w.matches(ev(line_name="S4", category="S", destination=to_c, transport_type="CITY_TRAIN"))
    assert w.matches(ev(destination=StopRef(None, " c ")))  # Name genügt
    assert not w.matches(
        ev(line_name="ICE 5", category="ICE", destination=to_c, transport_type="HIGH_SPEED_TRAIN")
    )
    assert not w.matches(
        ev(line_name="IC 2", category="IC", destination=to_c, transport_type="INTERCITY_TRAIN")
    )
    assert not w.matches(ev(line_name="", category="ICE", destination=to_c))  # ohne Typ: Kategorie
    wb = dict(category="WB", destination=to_c, transport_type="INTER_REGIONAL_TRAIN")
    assert not w.matches(ev(line_name="WB 969", **wb))  # WESTbahn: kein Deutschlandticket
    assert not w.matches(
        ev(line_name="FLX 1", category="FLX", destination=to_c, transport_type="REGIONAL_TRAIN")
    )


def test_watch_matching_checks_direction_and_segment():
    w = seg("A", "B", "C")
    dep = dict(kind=Kind.DEP, origin=StopRef("0", "Start"))
    # Abfahrt in A Richtung C: ja. Abfahrt in A Richtung Start (Gegenrichtung): nein.
    assert w.matches(ev(eva="1", destination=StopRef("9", "Ziel"), via=(StopRef("3", "C"),), **dep))
    assert not w.matches(ev(eva="1", destination=StopRef("0", "Start"), **dep))
    # Abfahrt in B (Ausstieg) und Halte außerhalb der Strecke zählen nicht
    assert not w.matches(ev(eva="3", destination=StopRef("9", "Ziel"), **dep))
    assert not w.matches(ev(eva="7", destination=StopRef("3", "C"), **dep))
    # Ankunft in C von A her: ja. Ankunft in B ohne A im bisherigen Laufweg: nein. Ankunft in A: nein
    arr = dict(kind=Kind.ARR, destination=StopRef("9", "Ziel"))
    via_ba = (StopRef("2", "B"), StopRef("1", "A"))
    assert w.matches(ev(eva="3", origin=StopRef("0", "Start"), via=via_ba, **arr))
    assert w.matches(ev(eva="2", origin=StopRef("1", "A"), **arr))
    assert not w.matches(ev(eva="2", origin=StopRef("3", "C"), **arr))
    assert not w.matches(ev(eva="1", origin=StopRef("0", "Start"), **arr))


def test_norm():
    assert norm("  Celle-Süd ") == norm("celle-süd")


def test_rate_limiter_spaces_requests():
    c = FakeClock(at(6, 0))
    rl = RateLimiter(c, per_second=2)
    for _ in range(6):
        rl.acquire()
    # je 2 pro Sekunde: 0 s, 0 s, 1 s, 1 s, 2 s, 2 s
    assert c.now() - at(6, 0) == timedelta(seconds=2)


def test_rate_limiter_rejects_zero():
    with pytest.raises(ValueError):
        RateLimiter(FakeClock(at(6, 0)), 0)


def test_fake_clock_needs_timezone():
    from datetime import datetime

    with pytest.raises(ValueError):
        FakeClock(datetime(2026, 1, 1))


def test_migration_from_v3_keeps_data(tmp_path):
    """Schema 3 -> 4 (Spalte `coupled`) ohne Datenverlust: Strecken und Monatsspeicher bleiben."""
    from tracker.db import SCHEMA_VERSION, Database

    d = Database(tmp_path / "t.db")
    d.migrate()
    with d.connect() as conn:
        conn.execute("ALTER TABLE runs DROP COLUMN coupled")
        conn.execute("ALTER TABLE confirmed_cases DROP COLUMN coupled")
        conn.execute("INSERT INTO stations(eva, name, name_norm) VALUES ('1', 'Adorf', 'adorf')")
        conn.execute("PRAGMA user_version = 3")
    d.migrate()
    with d.connect() as conn:
        assert conn.execute("SELECT name FROM stations").fetchall()[0][0] == "Adorf"
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        cols = {r[1] for r in conn.execute("PRAGMA table_info(runs)")}
        assert "coupled" in cols
