"""Eingecheckte Fahrten: Der Nutzer sagt, womit er unterwegs ist, den Rest macht der Takt der Engine.

Beim Einchecken steht die geplante Verbindung fest, gegen ihre Ankunft zählt die Verspätung. Am Ziel:
  * alles nach Plan gefahren und jeder Umstieg klar geklappt: ab 20 min in den Monat, sonst vergessen
  * unklar (Zug ausgefallen, Anschluss verpasst oder knapp, keine Meldung vom Ziel): fragen, nie raten. Aber
    nur, wenn die Antwort etwas ändert (`_worth_asking`)

Wer das Einchecken vergessen hat, sucht die Fahrt hinterher (`past`) und checkt nachträglich ein:
derselbe Weg, nur steht das Ergebnis sofort fest (`settle`).
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Iterable
from datetime import date, datetime, timedelta

from tracker import repo
from tracker.claim import MIN_CASE_MIN, span
from tracker.clock import to_berlin
from tracker.db import dt, ts
from tracker.model import delay_minutes
from tracker.smart import live
from tracker.smart.journeys import Run, S, Timetable, Trip, plan_trip, same_train, snapshot
from tracker.smart.routes import Route

log = logging.getLogger(__name__)

GIVE_UP = timedelta(hours=3)  # so lange nach der geplanten Ankunft ohne Ergebnis: fragen
MAX_ARRIVALS = 4
TIGHT = timedelta(minutes=3)  # so ein Umstieg klappt meistens
FORECAST = timedelta(minutes=5)  # so ungenau kann eine Prognose sein


class Overlap(Exception):
    """Mehrere Fahrten dürfen laufen (hin und zurück), aber nicht zur selben Zeit."""


# --- Speichern ------------------------------------------------------------------------------------
def _rows(conn: sqlite3.Connection, user_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM checkins WHERE user_id = ? ORDER BY id", (user_id,)).fetchall()


def _get(conn: sqlite3.Connection, user_id: int, checkin_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM checkins WHERE id = ? AND user_id = ?", (checkin_id, user_id)
    ).fetchone()


def _real(trip: Trip) -> list[int | None]:
    return [r.id if r.id > 0 else None for r in trip.planned]


def check_in(conn: sqlite3.Connection, user_id: int, trip: Trip, now: datetime) -> int:
    shown = live.view(trip, now)
    for r in _rows(conn, user_id):
        other = json.loads(r["shown"])
        if (
            r["state"] == "active"
            and trip.first.planned_dep < datetime.fromisoformat(other["planned_arr"])
            and datetime.fromisoformat(other["planned_dep"]) < trip.planned[-1].planned_arr
        ):
            raise Overlap("Für diese Zeit läuft schon eine Fahrt")
    first, last = trip.route.edges[0], trip.route.edges[-1]
    stations = [{"eva": first.from_eva, "name": first.from_name}, {"eva": last.to_eva, "name": last.to_name}]
    return conn.execute(
        "INSERT INTO checkins(user_id, route, first_run, planned, planned_dep, stations, shown, state, "
        "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)",
        (
            user_id,
            json.dumps(trip.route.key),
            trip.first.id,
            json.dumps(_real(trip)),
            ts(trip.first.planned_dep),
            json.dumps(stations, ensure_ascii=False),
            json.dumps(shown, ensure_ascii=False),
            ts(now),
        ),
    ).lastrowid


def remove(conn: sqlite3.Connection, user_id: int, checkin_id: int) -> bool:
    return (
        conn.execute("DELETE FROM checkins WHERE id = ? AND user_id = ?", (checkin_id, user_id)).rowcount > 0
    )


# --- Durchrechnen ---------------------------------------------------------------------------------
def _timetable(conn: sqlite3.Connection, row: sqlite3.Row, now: datetime) -> Timetable:
    return live.timetable(conn, row["user_id"], dt(row["planned_dep"]) - S.late_window, now)


def _routes(conn: sqlite3.Connection, row: sqlite3.Row) -> list[Route]:
    a, b = json.loads(row["stations"])
    return live.ways(conn, row["user_id"], a["eva"], b["eva"])


def _trip(conn: sqlite3.Connection, row: sqlite3.Row, tt: Timetable) -> Trip | None:
    """Die eingecheckte Verbindung auf dem heutigen Stand. None: Route oder Zugdaten gibt es nicht mehr."""
    key = tuple(json.loads(row["route"]))
    route = next((r for r in _routes(conn, row) if r.key == key), None)
    if route is None:
        return None
    dep = dt(row["planned_dep"])
    near = tt.window(key[0], dep - S.first_window, dep + S.first_window)
    first = next((r for r in near if r.id == row["first_run"]), None)
    if first is None:
        return None
    trip = plan_trip(tt, route, first, planned=_still_planned(tt, key, json.loads(row["planned"])))
    return trip if len(trip.planned) == len(route.edges) else None


def _still_planned(tt: Timetable, key: tuple[int, ...], ids: list[int | None]) -> list[int | None]:
    """Fällt ein Zug seit Tagen aus (Baustelle), war er nie der Plan: ab dort neu planen. Sonst stünde eine
    Ankunft im Antrag, die es laut Auskunft gar nicht mehr gab."""
    for i, (watch_id, run_id) in enumerate(zip(key, ids, strict=False)):
        run = next((r for r in tt.by_watch[watch_id] if r.id == run_id), None)
        if run is not None and run.dropped:
            return ids[:i]
    return ids


def _smooth(trip: Trip, transfer: timedelta) -> bool:
    """Bis ans Ziel gekommen, und an jedem Umstieg blieb wirklich so viel Zeit"""
    if len(trip.actual) != len(trip.planned) or not trip.actual[-1].arrived:
        return False
    for before, after in zip(trip.actual, trip.actual[1:], strict=False):
        if same_train(before, after):
            continue
        # Manche Bahnhöfe melden nur eine Prognose: Die reicht, wenn reichlich Zeit war
        need = transfer if before.arrived else transfer + FORECAST
        # Ohne gemeldete Abfahrt gilt der Fahrplan: Früher fährt kein Zug los
        if before.actual_arr is None or after.dep - before.arr < need:
            return False
    return True


def _clear(trip: Trip) -> bool:
    """Genau wie geplant gefahren, ohne dass man es anders hätte erleben können"""
    same = [r.id for r in trip.actual] == [r.id for r in trip.planned]
    return same and _smooth(trip, S.min_transfer)


def _over(trip: Trip, now: datetime) -> bool:
    return trip.complete or now >= trip.planned[-1].planned_arr + GIVE_UP


def _worth_asking(trip: Trip, chains: Iterable[list[Run]]) -> bool:
    """Nur fragen, wenn die Antwort etwas ändert: Irgendeine muss 20 min bringen. War man mit dem jeweils
    nächsten Zug vermutlich pünktlich, auch nicht; wer doch hängen blieb, findet die Fahrt in der Suche."""
    if _smooth(trip, TIGHT) and trip.delay_min < MIN_CASE_MIN:
        return False
    due = trip.planned[-1].planned_arr
    late = [delay_minutes(due, c[-1].arr) >= MIN_CASE_MIN for c in chains]
    # Ohne Auswahl nur fragen, wenn auch die Ankunft fehlt: Dann hilft „Anders“
    return any(late) or (not late and not trip.complete)


def settle(conn: sqlite3.Connection, user_id: int, checkin_id: int, now: datetime) -> dict | None:
    """Nachträglich eingecheckt: gleich auswerten. None: Die Fahrt läuft noch oder hat eine Frage offen,
    sonst die Verspätung und ob sie zählt. Geht das Eintragen nicht, erfährt es der Nutzer."""
    row = _get(conn, user_id, checkin_id)
    trip = _trip(conn, row, _timetable(conn, row, now))
    if trip is None or not _over(trip, now):
        return None
    if not _clear(trip):
        _set(conn, checkin_id, state="ask")
        return None
    journey = snapshot(trip)
    delay = journey["arr_delay_min"]
    if delay >= MIN_CASE_MIN:
        repo.confirm_journey(conn, user_id, journey, now)
    remove(conn, user_id, checkin_id)
    return {"delay_min": delay, "counts": delay >= MIN_CASE_MIN}


def advance(conn: sqlite3.Connection, now: datetime) -> int:
    """Alle laufenden Fahrten fortschreiben. Gibt zurück, wie viele am Ziel sind. Ein Fehler bei einer
    Fahrt hält den Tracker nicht auf."""
    done = 0
    for row in conn.execute("SELECT * FROM checkins WHERE state = 'active'").fetchall():
        conn.execute("SAVEPOINT checkin")
        try:
            done += _advance(conn, row, now)
        except Exception:
            log.exception("Eingecheckte Fahrt %s nicht fortgeschrieben", row["id"])
            conn.execute("ROLLBACK TO checkin")
        conn.execute("RELEASE checkin")
    return done


def _advance(conn: sqlite3.Connection, row: sqlite3.Row, now: datetime) -> bool:
    trip = _trip(conn, row, _timetable(conn, row, now))
    planned_arr = datetime.fromisoformat(json.loads(row["shown"])["planned_arr"])
    if trip is None:
        if now < planned_arr + GIVE_UP:
            return False  # kann wiederkommen, z. B. sobald der Anschluss auf der Tafel steht
        _set(conn, row["id"], state="ask")
        return True
    shown = live.view(trip, now)
    # Züge, die inzwischen wirklich auf der Tafel stehen, sind ab jetzt Teil des Plans
    _set(conn, row["id"], planned=json.dumps(_real(trip)), shown=json.dumps(shown, ensure_ascii=False))
    if _clear(trip):
        _finish(conn, row, snapshot(trip), now)
        return True
    if _over(trip, now):
        if _worth_asking(trip, _arrivals(conn, row, now)[1].values()):
            _set(conn, row["id"], state="ask")
        else:
            remove(conn, row["user_id"], row["id"])
        return True
    return False


def _set(conn: sqlite3.Connection, checkin_id: int, **fields: str) -> None:
    cols = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE checkins SET {cols} WHERE id = ?", (*fields.values(), checkin_id))


def _finish(conn: sqlite3.Connection, row: sqlite3.Row, journey: dict, now: datetime) -> bool:
    """Ab 20 min in den Monat. Zählt die Fahrt nicht oder ist sie schon eingetragen, bleibt nichts übrig."""
    delay = journey["arr_delay_min"]
    if delay >= MIN_CASE_MIN:
        try:
            repo.confirm_journey(conn, row["user_id"], journey, now)
        except (repo.DuplicateCase, repo.ClaimSent):
            pass
        else:
            shown = {**json.loads(row["shown"]), "planned_arr": journey["planned_arr"], "delay_min": delay}
            _set(conn, row["id"], state="done", shown=json.dumps(shown, ensure_ascii=False))
            return True
    remove(conn, row["user_id"], row["id"])
    return False


# --- Frage am Ziel --------------------------------------------------------------------------------
def _arrivals(
    conn: sqlite3.Connection, row: sqlite3.Row, now: datetime
) -> tuple[Trip | None, dict[int, list[Run]]]:
    """Züge, mit denen man angekommen sein kann, je mit der ganzen Kette ab dem Start. Auch über andere Wege
    zum selben Ziel. Was früher ankam als geplant oder viel zu spät, steht nicht zur Wahl."""
    tt = _timetable(conn, row, now)
    trip = _trip(conn, row, tt)
    return trip, _reached(tt, _routes(conn, row), trip) if trip else {}


def _reached(tt: Timetable, routes: list[Route], trip: Trip) -> dict[int, list[Run]]:
    due = trip.planned[-1].planned_arr
    found: dict[int, list[Run]] = {}
    for route in sorted(routes, key=lambda r: r.key != trip.route.key):
        own = route.key == trip.route.key
        dep = trip.first.planned_dep
        starts = tt.window(route.key[0], dep, dep)
        first = next((r for r in starts if r.id == trip.first.id or same_train(r, trip.first)), None)
        if first is None:
            continue
        ids = [r.id for r in trip.planned] if own else None
        base = plan_trip(tt, route, first, planned=ids)
        n = len(route.edges)
        if len(base.actual) != n:
            continue
        for last in base.actual_options[-1]:
            if not last.arrived or last.id in found:
                continue
            if not due <= last.arr <= due + timedelta(minutes=S.max_delay_min):
                continue
            chain = plan_trip(tt, route, first, planned=ids, actual=[None] * (n - 1) + [last.id]).actual
            if len(chain) == n and chain[-1].id == last.id and all(r.id > 0 for r in chain):
                found[last.id] = chain
    return dict(sorted(found.items(), key=lambda kv: kv[1][-1].arr)[:MAX_ARRIVALS])


def answer(
    conn: sqlite3.Connection, user_id: int, checkin_id: int, run_id: int, now: datetime
) -> dict | None:
    """Mit diesem Zug angekommen. None: Die Frage oder der Zug steht nicht (mehr) zur Wahl."""
    row = _get(conn, user_id, checkin_id)
    if row is None or row["state"] != "ask":
        return None
    trip, found = _arrivals(conn, row, now)
    if trip is None or run_id not in found:
        return None
    chain = found[run_id]
    journey = snapshot(trip, chain)
    counts = _finish(conn, row, journey, now)
    remove(conn, user_id, checkin_id)  # beantwortet: keine Meldung mehr nötig
    return {"delay_min": delay_minutes(trip.planned[-1].planned_arr, chain[-1].arr), "counts": counts}


# --- Suche ----------------------------------------------------------------------------------------
def past(conn: sqlite3.Connection, user_id: int, a: str, b: str, day: date, now: datetime) -> list[dict]:
    """Vergessene Fahrten eines Tages: Verbindungen, mit denen man 20 min oder mehr zu spät gewesen sein kann,
    je Weg eine. `minor`: nur vielleicht (knappen Anschluss verpasst), oder kurz danach fuhr eine bessere."""
    routes = live.ways(conn, user_id, a, b)
    confirmed = [span(c) for c in repo.list_confirmed(conn, user_id)]
    tt, found = live.trips_on(conn, user_id, a, b, day, now)
    out = []
    for g in found:
        (t,) = g.trips
        dep, due = t.first.planned_dep, t.planned[-1].planned_arr
        if not _over(t, now) or any(dep < hi and lo < due for lo, hi in confirmed):
            continue
        likely = t.delay_min if t.complete and t.delay_min <= S.max_delay_min else 0
        late = [likely]
        if not _clear(t):
            late += [delay_minutes(due, c[-1].arr) for c in _reached(tt, routes, t).values()]
        if max(late) < MIN_CASE_MIN:
            continue
        trains = [r for i, r in enumerate(t.planned) if not i or not same_train(t.planned[i - 1], r)]
        out.append(
            {
                "id": g.id,
                "planned_dep": to_berlin(dep).isoformat(),
                "planned_arr": to_berlin(due).isoformat(),
                "trains": [{"line": r.line, "cancelled": r.dep_cancelled or r.arr_cancelled} for r in trains],
                "delay_min": likely if likely >= MIN_CASE_MIN else None,
                "minor": g.minor or likely < MIN_CASE_MIN,
            }
        )
    return out


# --- Anzeige --------------------------------------------------------------------------------------
def listing(conn: sqlite3.Connection, user_id: int, now: datetime) -> list[dict]:
    out = []
    for row in _rows(conn, user_id):
        shown, arrivals = json.loads(row["shown"]), []
        if row["state"] == "active":
            trip = _trip(conn, row, _timetable(conn, row, now))
            shown = live.view(trip, now) if trip else shown
        elif row["state"] == "ask":
            trip, found = _arrivals(conn, row, now)
            if trip:  # der Plan kann sich noch geändert haben (`_still_planned`), gerechnet wird mit diesem
                shown["planned_arr"] = to_berlin(trip.planned[-1].planned_arr).isoformat()
            for run_id, chain in found.items():
                lines = [r.line for i, r in enumerate(chain) if not i or not same_train(chain[i - 1], r)]
                arrivals.append(
                    {"id": str(run_id), "lines": lines, "actual_arr": to_berlin(chain[-1].arr).isoformat()}
                )
        a, b = json.loads(row["stations"])
        out.append(
            {
                "id": row["id"],
                "from": a,
                "to": b,
                "trip": {"id": str(row["id"]), "ask": False, "minor": False, **shown},
                "state": row["state"],
                "arrivals": arrivals,
            }
        )
    return out
