"""Verbindungen, die gerade unterwegs sind: Auswahl beim Einchecken.

Eine Verbindung ist die ganze Reise vom Start bis zum Ziel, wie in der Auskunft: ab jedem ersten Zug immer
der nächste Anschluss. Wer später losfährt und nicht später ankommt, hat die bessere; die andere fällt weg.

Die Tafeln reichen nur etwa eine Stunde voraus. Was danach fährt, wird aus den letzten Wochen übernommen
(gleicher Wochentag, sonst ein Tag derselben Art). Solche angenommenen Züge haben eine negative id. Steht der
echte Zug auf der Tafel, ersetzt er die Annahme; fehlt er dort, gibt es ihn heute nicht. In einen Antrag
kommen nur echte Fahrten.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from tracker.clock import to_berlin
from tracker.smart.journeys import (
    Run,
    S,
    Timetable,
    Trip,
    edges_from,
    load_runs,
    plan_trip,
    same_train,
    saved_routes,
)
from tracker.smart.routes import Route

BOARD = timedelta(minutes=50)  # so weit voraus kennt die Tafel jeden Zug (60 min, Abfrage alle 5)
AHEAD = timedelta(hours=10)  # so weit wird ein Fahrplan angenommen
BACK = timedelta(hours=12)  # so lange kann eine Verbindung schon unterwegs sein
BEFORE = timedelta(minutes=10)  # so früh vor der Abfahrt taucht sie auf
AFTER = timedelta(minutes=30)  # so lange nach der Ankunft bleibt sie stehen
SAME = timedelta(minutes=30)  # derselbe Zug kann an verschiedenen Tagen etwas anders fahren


# --- Fahrplan --------------------------------------------------------------------------------------------
def _sources(day: date) -> list[date]:
    """Tage, deren Fahrplan für `day` gelten dürfte, der beste zuerst"""

    def kind(d: date) -> int:
        return max(0, d.weekday() - 4)  # Mo–Fr, Sa, So

    week = [day - timedelta(days=n) for n in range(1, 8)]
    return [
        *(day - timedelta(weeks=n) for n in range(1, 5)),
        *(d for d in week if kind(d) == kind(day)),
        *(d for d in week if kind(d) != kind(day)),
    ]


def _assumed(conn: sqlite3.Connection, user_id: int, days: Iterable[date], now: datetime) -> list[Run]:
    """Fahrplan dieser Tage aus früheren Fahrten, je Strecke von einem einzigen Tag"""
    watches = {
        r[0] for r in conn.execute("SELECT id FROM watches WHERE active = 1 AND user_id = ?", (user_id,))
    }
    cache: dict[date, list[Run]] = {}
    today = to_berlin(now).date()

    def runs_on(d: date) -> list[Run]:
        if d not in cache:
            noon = to_berlin(now).replace(year=d.year, month=d.month, day=d.day, hour=0, minute=0, second=0)
            found = load_runs(conn, user_id, noon, noon + timedelta(days=1) - timedelta(seconds=1))
            cache[d] = [r for r in found if r.has_dep and r.has_arr and not r.dropped]
        return cache[d]

    out = []
    for n, day in enumerate(sorted(days)):
        open_ = set(watches)
        for source in _sources(day):
            if not open_:
                break
            if source >= today:
                continue
            shift = day - source
            found = [r for r in runs_on(source) if r.watch_id in open_]
            open_ -= {r.watch_id for r in found}
            for r in found:
                out.append(
                    replace(
                        r,
                        id=-(r.id * 4 + n),
                        state="open",
                        close_reason=None,
                        journey_id=None,
                        # Ortszeit verschieben, damit 7:42 auch nach der Zeitumstellung 7:42 bleibt
                        planned_dep=to_berlin(r.planned_dep) + shift,
                        planned_arr=to_berlin(r.planned_arr) + shift,
                        actual_dep=None,
                        actual_arr=None,
                        arr_type=None,
                        dep_cancelled=False,
                        arr_cancelled=False,
                        cause_codes=(),
                    )
                )
    return out


def _match(r: Run, assumed: list[Run]) -> Run | None:
    near = [a for a in assumed if a.watch_id == r.watch_id and abs(a.planned_dep - r.planned_dep) <= SAME]
    return next((a for a in near if a.numbers & r.numbers), None) or next(
        (a for a in near if a.planned_dep == r.planned_dep and a.line == r.line), None
    )


def timetable(conn: sqlite3.Connection, user_id: int, since: datetime, now: datetime) -> Timetable:
    """Echte Fahrten ab `since` (höchstens einen Tag lang), dahinter der angenommene Fahrplan"""
    until = min(now + AHEAD, since + S.longest)
    real = load_runs(conn, user_id, since, until)
    first, last = to_berlin(since).date(), to_berlin(until).date()
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    assumed = _assumed(conn, user_id, days, now)
    runs = []
    for r in real:
        if r.has_dep and not r.has_arr:
            # Die Ankunft steht noch nicht auf der Tafel: planned_arr ist dann nur der letzte bekannte Halt
            a = _match(r, assumed)
            if a is not None:
                planned = r.planned_dep + (a.planned_arr - a.planned_dep)
                late = max(timedelta(), r.dep - r.planned_dep)
                r = replace(r, has_arr=True, planned_arr=planned, actual_arr=planned + late, arr_type=None)
        runs.append(r)
    ahead = [
        a for a in assumed if now + BOARD < a.planned_dep <= until and not any(_match(r, [a]) for r in real)
    ]
    return Timetable(runs + ahead)


# --- Verbindungen ------------------------------------------------------------------------------------------
def ways(conn: sqlite3.Connection, user_id: int, a: str, b: str) -> list[Route]:
    """Alle Wege vom Start `a` zum Ziel `b`"""
    routes = saved_routes(conn, user_id, edges_from(conn, user_id, []))
    return [r for r in routes if r.edges[0].from_eva == a and r.edges[-1].to_eva == b]


def _full(trip: Trip) -> bool:
    return len(trip.planned) == len(trip.route.edges)


def _arr(trip: Trip) -> datetime:
    return trip.planned[-1].planned_arr


def _position(trip: Trip, now: datetime) -> list[int]:
    """Abschnitt, auf dem man gerade ist; am Umstieg der davor und der danach"""
    for i, r in enumerate(trip.actual):
        if now < r.dep and i and not same_train(trip.actual[i - 1], r):
            return [i - 1, i]
        if now < r.arr:
            return [i]
    return [max(0, len(trip.actual) - 1)]


def view(trip: Trip, now: datetime) -> dict:
    """Eine Zeile der Auswahl (LiveTrip im Frontend), noch ohne id und ohne Frage"""
    trains = []
    for i in _position(trip, now):
        plan = trip.planned[i]
        gone = plan.dep_cancelled or plan.arr_cancelled
        run = plan if gone or i >= len(trip.actual) else trip.actual[i]
        trains.append({"line": run.line, "cancelled": gone})
    last = trip.actual[-1] if len(trip.actual) == len(trip.planned) else None
    # Prognose am Ziel nur, wenn sie wirklich auf der Tafel steht
    known = last is not None and last.id > 0 and last.arr_type in ("REAL", "PREVIEW") and last.actual_arr
    delay = trip.delay(len(trip.actual) - 1) if known else None
    dep, arr = trip.planned[0].planned_dep, _arr(trip) + timedelta(minutes=delay or 0)
    return {
        "planned_dep": to_berlin(dep).isoformat(),
        "planned_arr": to_berlin(_arr(trip)).isoformat(),
        "trains": trains,
        "delay_min": delay,
        "progress": min(1.0, max(0.0, (now - dep) / (arr - dep))),
    }


@dataclass
class Group:
    """Ein erster Zug mit allen Wegen, die von ihm aus noch möglich sind"""

    trips: list[Trip]
    depth: int  # so viele Abschnitte haben alle gemeinsam

    @property
    def id(self) -> str:
        t = self.trips[0]
        prefix = "_".join(str(w) for w in t.route.key[: self.depth])
        return f"{t.route.edges[0].from_eva}-{t.route.edges[-1].to_eva}-{t.first.id}-{prefix}"


def _common(trips: list[Trip]) -> int:
    keys = [t.route.key for t in trips]
    n = 0
    while all(len(k) > n for k in keys) and len({k[n] for k in keys}) == 1:
        n += 1
    return n


def _split(trips: list[Trip], now: datetime) -> list[Group]:
    """Solange man auf dem gemeinsamen Stück ist, eine Zeile; danach sitzt man je Weg in einem anderen Zug"""
    n = _common(trips)
    if len(trips) == 1 or all(max(_position(t, now)) < n for t in trips):
        return [Group(trips, n)]
    by_next: dict[int, list[Trip]] = {}
    for t in trips:
        by_next.setdefault(t.route.key[n], []).append(t)
    return [g for part in by_next.values() for g in _split(part, now)]


def groups(conn: sqlite3.Connection, user_id: int, a: str, b: str, now: datetime) -> list[Group]:
    routes = ways(conn, user_id, a, b)
    if not routes:
        return []
    tt = timetable(conn, user_id, now - BACK, now)
    trips = []
    for route in routes:
        for first in tt.window(route.edges[0].watch_id, now - BACK, now + BEFORE):
            if first.id > 0 and first.serves and not first.dropped:
                trip = plan_trip(tt, route, first)
                if _full(trip):
                    trips.append(trip)

    def worse(t: Trip) -> bool:
        return any(
            not _same_start(t, o) and o.first.planned_dep > t.first.planned_dep and _arr(o) <= _arr(t)
            for o in trips
        )

    by_first: list[list[Trip]] = []
    for t in trips:
        if worse(t) or now > _end(t) + AFTER:
            continue
        for g in by_first:
            if _same_start(g[0], t):
                g.append(t)
                break
        else:
            by_first.append([t])
    out = [g for trips_ in by_first for g in _split(trips_, now)]
    return sorted(out, key=lambda g: (g.trips[0].first.planned_dep, min(_arr(t) for t in g.trips)))


def _same_start(a: Trip, b: Trip) -> bool:
    return a.first.id == b.first.id or (
        a.first.planned_dep == b.first.planned_dep and same_train(a.first, b.first)
    )


def _end(trip: Trip) -> datetime:
    done = len(trip.actual) == len(trip.planned)
    return max(_arr(trip), trip.actual[-1].arr) if done else _arr(trip)


def row(g: Group, now: datetime) -> dict:
    best = min(g.trips, key=_arr)
    ask = len(g.trips) > 1
    out = {"id": g.id, **view(best, now), "ask": ask}
    return out | {"delay_min": None} if ask else out  # hängt noch am Weg


def questions(trips: list[Trip]) -> list[dict]:
    """Wo sich die Wege trennen. Trennen sie sich dahinter noch einmal, hängt die Frage an der Antwort."""
    if len(trips) < 2:
        return []
    n = _common(trips)
    by_next: dict[int, list[Trip]] = {}
    for t in trips:
        by_next.setdefault(t.route.key[n], []).append(t)
    options = []
    for watch_id, part in by_next.items():
        t, end = part[0], _common(part)
        via = t.route.stations[n + 1 : end if len(part) == 1 else end + 1]
        option = {
            "id": str(watch_id),
            "label": f"über {', '.join(short(s) for s in via)}" if via else "direkt",
            "lines": list(dict.fromkeys(r.line for r in t.planned[n:end])),
        }
        if len(part) == 1:
            option["planned_arr"] = to_berlin(_arr(t)).isoformat()
        else:
            option["next"] = questions(part)
        options.append(option)
    prefix = "_".join(str(w) for w in trips[0].route.key[:n])
    text = f"Wie weiter ab {short(trips[0].route.stations[n])}?"
    return [{"id": f"weg{prefix}", "text": text, "options": options}]


def short(name: str) -> str:
    return name.removesuffix(" Hbf")


def choose(trips: list[Trip], answers: dict[str, str]) -> Trip | None:
    """Der Weg zu den Antworten; None, wenn noch etwas offen ist"""
    while len(trips) > 1:
        n = _common(trips)
        prefix = "_".join(str(w) for w in trips[0].route.key[:n])
        want = answers.get(f"weg{prefix}")
        trips = [t for t in trips if str(t.route.key[n]) == want]
    return trips[0] if trips else None


def find(conn: sqlite3.Connection, user_id: int, trip_id: str, now: datetime) -> Group | None:
    """Zeile zu einer id aus der Auswahl. Inzwischen kann man am Abzweig vorbei sein: dann alle Wege, die
    zur alten Zeile gehören."""
    a, _, rest = trip_id.partition("-")
    b, _, rest = rest.partition("-")
    run, _, prefix = rest.partition("-")
    key = prefix.split("_")
    trips = [
        t
        for g in groups(conn, user_id, a, b, now)
        for t in g.trips
        if str(g.trips[0].first.id) == run and [str(w) for w in t.route.key[: len(key)]] == key
    ]
    return Group(trips, _common(trips)) if trips else None
