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


def _before_journeys(conn) -> None:
    """Zurück auf v11: Fälle je Zug statt Reisen"""
    conn.execute("DROP TABLE journeys")
    conn.execute("ALTER TABLE confirmed_cases DROP COLUMN legs")
    conn.execute("ALTER TABLE confirmed_cases DROP COLUMN planned")
    conn.execute(
        "CREATE TABLE delay_cases (id INTEGER PRIMARY KEY, "
        "run_id INTEGER NOT NULL UNIQUE REFERENCES runs(id), created_at TEXT NOT NULL)"
    )
    conn.execute("PRAGMA user_version = 11")


def _without_users(conn) -> None:
    """Schema auf v7 zurückbauen: ohne Konten-Tabellen und ohne user_id (so wie in Produktion vor v8)."""
    import re

    _before_journeys(conn)
    conn.commit()
    conn.execute("PRAGMA foreign_keys=OFF")
    for idx in ("watches_user", "confirmed_month"):
        conn.execute(f"DROP INDEX {idx}")
    for t in (
        "route_stops", "routes", "profile_keys", "profiles", "sessions", "invites", "credentials", "users",
    ):  # fmt: skip
        conn.execute(f"DROP TABLE {t}")
    for t in ("watches", "confirmed_cases", "claims", "receipts"):
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (t,)).fetchone()[0]
        sql = re.sub(r"\n\s*user_id INTEGER REFERENCES users\(id\),[^\n]*", "", sql)
        if t in ("claims", "receipts"):
            sql = re.sub(r",\s*PRIMARY KEY \(user_id, month\)", "", sql)
            sql = sql.replace("month TEXT NOT NULL,", "month TEXT PRIMARY KEY,")
        conn.execute(f"DROP TABLE {t}")
        conn.execute(sql)
    conn.execute("CREATE INDEX confirmed_month ON confirmed_cases(month)")
    conn.execute("PRAGMA user_version = 7")


def _old_schema(d, version: int) -> None:
    """Heutiges Schema auf alte Version zurückbauen (v4: mit Maximum-Spalten, v3: auch ohne coupled)."""
    d.migrate()
    with d.connect() as conn:
        _without_users(conn)
        conn.execute("ALTER TABLE runs DROP COLUMN operator")  # gibt es erst ab v6
        conn.execute("ALTER TABLE confirmed_cases DROP COLUMN operator")
        for t, cols in (
            ("runs", ("max_delay_min INTEGER NOT NULL DEFAULT 0", "max_delay_eva TEXT",
                      "max_delay_station TEXT", "max_delay_planned TEXT")),
            ("confirmed_cases", ("max_delay_min INTEGER NOT NULL DEFAULT 0", "max_delay_station TEXT",
                                 "max_delay_planned TEXT")),
        ):  # fmt: skip
            for c in cols:
                conn.execute(f"ALTER TABLE {t} ADD COLUMN {c}")
        if version == 3:
            conn.execute("ALTER TABLE runs DROP COLUMN coupled")
            conn.execute("ALTER TABLE confirmed_cases DROP COLUMN coupled")
        conn.execute(f"PRAGMA user_version = {version}")


def test_migration_from_v3_keeps_data(tmp_path):
    """Schema 3 -> 5 ohne Datenverlust: Strecken und Monatsspeicher bleiben."""
    from tracker.db import SCHEMA_VERSION, Database

    d = Database(tmp_path / "t.db")
    _old_schema(d, 3)
    with d.connect() as conn:
        conn.execute("INSERT INTO stations(eva, name, name_norm) VALUES ('1', 'Adorf', 'adorf')")
    d.migrate()
    with d.connect() as conn:
        assert conn.execute("SELECT name FROM stations").fetchall()[0][0] == "Adorf"
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        cols = {r[1] for r in conn.execute("PRAGMA table_info(runs)")}
        assert "coupled" in cols and "operator" in cols and "max_delay_min" not in cols


def test_migration_from_v4_drops_cases_of_old_rule(tmp_path):
    """v4 -> v5: offene Fälle ohne echte Ankunft >= 20 min fliegen raus, bestätigte bleiben."""
    from tracker.db import Database

    d = Database(tmp_path / "t.db")
    _old_schema(d, 4)
    with d.connect() as conn:
        conn.execute(
            "INSERT INTO watches(id, from_eva, from_name, to_eva, to_name, created_at, next_collect_at) "
            "VALUES (1, 'a', 'A', 'b', 'B', 'x', 'x')"
        )
        for rid, end in ((1, 25), (2, 12)):
            conn.execute(
                "INSERT INTO runs(id, watch_id, run_key, line_name, train_number, origin, destination, "
                "from_eva, from_name, to_eva, to_name, state, max_delay_min, end_delay_min, end_type, "
                "first_seen_at, last_seen_at) VALUES (?, 1, ?, 'RE 1', ?, 'A', 'B', 'a', 'A', 'b', 'B', "
                "'closed', 30, ?, 'REAL', 'x', 'x')",
                (rid, f"k{rid}", str(rid), end),
            )
            conn.execute("INSERT INTO delay_cases(run_id, created_at) VALUES (?, 'x')", (rid,))
        conn.execute(
            "INSERT INTO confirmed_cases(month, confirmed_at, line, train_number, origin, destination, "
            "from_eva, from_name, to_eva, to_name, planned_dep, planned_arr, max_delay_min, arr_delay_min) "
            "VALUES ('2026-12', 'x', 'RE 1', '9', 'A', 'B', 'a', 'A', 'b', 'B', 'p', 'p', 30, 12)"
        )
    d.migrate()
    with d.connect() as conn:
        assert [r[0] for r in conn.execute("SELECT run_id FROM delay_cases")] == [1]
        assert conn.execute("SELECT arr_delay_min FROM confirmed_cases").fetchone()[0] == 12


def test_migration_from_v7_keeps_data_without_owner(tmp_path):
    """v7 -> v9 (Konten): Strecken, Monatsspeicher, Anträge und Rechnungen bleiben, zunächst ohne Besitzer;
    der erste Admin übernimmt sie."""
    from tracker import accounts
    from tracker.clock import berlin
    from tracker.db import SCHEMA_VERSION, Database

    d = Database(tmp_path / "t.db")
    d.migrate()
    with d.connect() as conn:
        _without_users(conn)
        conn.execute(
            "INSERT INTO watches(id, from_eva, from_name, to_eva, to_name, created_at, next_collect_at) "
            "VALUES (1, 'a', 'A', 'b', 'B', 'x', 'x')"
        )
        conn.execute(
            "INSERT INTO claims(month, reason, prepared_at, sent_at) VALUES ('2026-11', 'cap', 'x', 'y')"
        )
        conn.execute(
            "INSERT INTO receipts(month, price_cents, filename, content_type, data, uploaded_at) "
            "VALUES ('2026-11', 6300, 'r.pdf', 'application/pdf', x'25', 'x')"
        )
    d.migrate()
    with d.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert conn.execute("SELECT user_id, sent_at FROM claims").fetchone()[:] == (None, "y")
        assert conn.execute("SELECT user_id, data FROM receipts").fetchone()[:] == (None, b"%")
        admin = accounts.create_user(conn, "Silas", berlin(2026, 12, 14, 12), is_admin=True)
        assert accounts.adopt_orphans(conn) == 3
        assert {
            r[0] for r in conn.execute("SELECT user_id FROM watches UNION SELECT user_id FROM claims")
        } == {admin.id}


def test_migration_from_v10_keeps_watches(tmp_path):
    """v10 -> v11 (Routen): Strecken bleiben und werden als Route vorgeschlagen."""
    from tracker import accounts
    from tracker.clock import berlin
    from tracker.db import SCHEMA_VERSION, Database
    from tracker.smart.suggest import suggest_routes

    d = Database(tmp_path / "t.db")
    d.migrate()
    with d.connect() as conn:
        uid = accounts.create_user(conn, "Silas", berlin(2026, 12, 14, 12), is_admin=True).id
        _before_journeys(conn)
        conn.execute("DROP TABLE route_stops")
        conn.execute("DROP TABLE routes")
        conn.execute(
            "INSERT INTO watches(user_id, pair_id, from_eva, from_name, to_eva, to_name, created_at, "
            "next_collect_at) VALUES (?, 1, 'a', 'A', 'b', 'B', 'x', 'x')",
            (uid,),
        )
        conn.execute("PRAGMA user_version = 10")
    d.migrate()
    with d.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        (s,) = suggest_routes(conn, uid)
        assert [x["name"] for x in s["stops"]] == ["A", "B"] and s["both"] is False
