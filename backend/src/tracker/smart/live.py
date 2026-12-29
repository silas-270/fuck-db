"""Verbindungen, die gerade unterwegs sind: Auswahl beim Einchecken.

Eine Verbindung ist die ganze Reise vom Start bis zum Ziel, wie in der Auskunft: ab jedem ersten Zug immer
der nächste Anschluss. Wer später losfährt und nicht später ankommt, hat die bessere. Die andere steht erst
zur Wahl, wenn sie abgefahren ist (es kann ja jemand drinsitzen), und dann nachrangig (`minor`).

Die Tafeln reichen nur etwa eine Stunde voraus. Was danach fährt, wird vom letzten Tag derselben Art
(Werktag, Samstag, Sonntag) übernommen. Solche angenommenen Züge haben eine negative id. Steht der
echte Zug auf der Tafel, ersetzt er die Annahme; fehlt er dort, gibt es ihn heute nicht. In einen Antrag
kommen nur echte Fahrten.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from tracker.clock import to_berlin
from tracker.db import dt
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
def _easter(year: int) -> date:
    """Ostersonntag (Gauß/Butcher)"""
    a, b, c = year % 19, year // 100, year % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    month, day = divmod(h + k - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _kind(day: date) -> int:
    """Mo–Fr 0, Sa 1, So 2. An bundesweiten Feiertagen fährt der Sonntagsfahrplan."""
    if (day.month, day.day) in ((1, 1), (5, 1), (10, 3), (12, 25), (12, 26)):
        return 2
    if (day - _easter(day.year)).days in (
        -2,
        1,
        39,
        50,
    ):  # Karfreitag, Ostermontag, Himmelfahrt, Pfingstmontag
        return 2
    return max(0, day.weekday() - 4)


def _sources(day: date) -> list[date]:
    """Tage, deren Fahrplan für `day` gelten dürfte, der beste zuerst: der jüngste derselben Art. Mit echten
    Daten gemessen besser als derselbe Wochentag der Vorwoche, weil Baustellen den Fahrplan laufend ändern."""
    before = [day - timedelta(days=n) for n in range(1, 15)]
    return sorted(before, key=lambda d: _kind(d) != _kind(day))


def _assumed(
    conn: sqlite3.Connection, user_id: int, days: Iterable[date], now: datetime, only: set[int] | None = None
) -> list[Run]:
    """Fahrplan dieser Tage aus früheren Fahrten, je Strecke von einem einzigen Tag.
    `only`: nur diese Strecken"""
    watches = {
        r[0] for r in conn.execute("SELECT id FROM watches WHERE active = 1 AND user_id = ?", (user_id,))
    }
    if only is not None:
        watches &= only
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


def _match(r: Run, others: list[Run]) -> Run | None:
    """Derselbe Zug auf derselben Strecke, einmal echt und einmal angenommen"""
    near = [o for o in others if abs(o.planned_dep - r.planned_dep) <= SAME]
    return next((o for o in near if o.numbers & r.numbers), None) or next(
        (o for o in near if o.planned_dep == r.planned_dep and o.line == r.line), None
    )


def _by_watch(runs: list[Run]) -> dict[int, list[Run]]:
    out: dict[int, list[Run]] = defaultdict(list)
    for r in runs:
        out[r.watch_id].append(r)
    return out


def timetable(
    conn: sqlite3.Connection,
    user_id: int,
    since: datetime,
    now: datetime,
    span: timedelta = S.longest,
) -> Timetable:
    """Echte Fahrten ab `since` (höchstens `span` lang), dahinter der angenommene Fahrplan"""
    until = min(now + AHEAD, since + span)
    real = load_runs(conn, user_id, since, until)
    first, last = to_berlin(since).date(), to_berlin(until).date()
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    # Liegt alles in der Vergangenheit, braucht nur eine fehlende Ankunft den angenommenen Fahrplan. Ihn zu
    # laden ist mit Abstand das Teuerste hier.
    only = None if until > now + BOARD else {r.watch_id for r in real if r.has_dep and not r.has_arr}
    assumed = _assumed(conn, user_id, days, now, only)
    plan, there, runs = _by_watch(assumed), _by_watch(real), []
    for r in real:
        if r.has_dep and not r.has_arr:
            # Die Ankunft steht noch nicht auf der Tafel: planned_arr ist dann nur der letzte bekannte Halt
            a = _match(r, plan[r.watch_id])
            if a is not None:
                planned = r.planned_dep + (a.planned_arr - a.planned_dep)
                late = max(timedelta(), r.dep - r.planned_dep)
                r = replace(r, has_arr=True, planned_arr=planned, actual_arr=planned + late, arr_type=None)
        runs.append(r)
    ahead = [
        a for a in assumed if now + BOARD < a.planned_dep <= until and _match(a, there[a.watch_id]) is None
    ]
    return Timetable(runs + ahead)


# --- Verbindungen ------------------------------------------------------------------------------------------
def ways(conn: sqlite3.Connection, user_id: int, a: str, b: str) -> list[Route]:
    """Alle Wege vom Start `a` zum Ziel `b`"""
    routes = saved_routes(conn, user_id, edges_from(conn, user_id, []))
    return [r for r in routes if r.edges[0].from_eva == a and r.edges[-1].to_eva == b]


def _full(trip: Trip) -> bool:
    return len(trip.planned) == len(trip.route.edges)


def _known(trip: Trip) -> bool:
    """Alle Ankünfte laut Fahrplan bekannt? Sonst ist planned_arr nur der letzte Halt, der schon auf der Tafel
    steht, schlimmstenfalls die Abfahrt selbst. Die Verbindung erscheint, sobald die Ankunft da ist."""
    return all(r.has_arr for r in trip.planned)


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


def _train(trip: Trip, i: int) -> dict:
    """Zug auf Abschnitt i: der tatsächliche, wenn er schon feststeht; fällt der geplante aus, dieser"""
    plan = trip.planned[i]
    gone = plan.dep_cancelled or plan.arr_cancelled
    run = plan if gone or i >= len(trip.actual) else trip.actual[i]
    return {"line": run.line, "cancelled": gone}


def _share(at: datetime, dep: datetime, arr: datetime) -> float:
    """Wie weit `at` zwischen Abfahrt und Ankunft liegt, 0 bis 1"""
    if arr <= dep:  # eingecheckte Fahrt, deren Ankunft von der Tafel verschwunden ist
        return 0.0
    return min(1.0, max(0.0, (at - dep) / (arr - dep)))


def _segments(trip: Trip, dep: datetime, arr: datetime) -> list[dict]:
    """Alle Züge der Verbindung mit ihrem Ende auf dem Balken (0 bis 1). Der nächste beginnt, wo er abfährt,
    die Umsteigezeit gehört also zum Zug davor."""
    out: list[dict] = []
    at = 0.0
    for i, plan in enumerate(trip.planned):
        run = trip.actual[i] if i < len(trip.actual) else plan
        if i:
            at = max(at, _share(run.dep, dep, arr))
            if same_train(trip.planned[i - 1], plan):
                continue
            out[-1]["until"] = at
        out.append({**_train(trip, i), "until": 1.0})
    return out


def view(trip: Trip, now: datetime) -> dict:
    """Eine Zeile der Auswahl (LiveTrip im Frontend), noch ohne id und ohne Frage"""
    trains = [_train(trip, i) for i in _position(trip, now)]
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
        "progress": _share(now, dep, arr),
        "segments": _segments(trip, dep, arr),
    }


@dataclass
class Group:
    """Ein erster Zug mit allen Wegen, die von ihm aus noch möglich sind"""

    trips: list[Trip]
    depth: int  # so viele Abschnitte haben alle gemeinsam
    minor: bool = False  # wer später losfuhr, war auch nicht später da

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


Late = Callable[[Trip], bool]


def _split(trips: list[Trip], now: datetime, late: Late) -> list[Group]:
    """Solange man auf dem gemeinsamen Stück ist, eine Zeile; danach sitzt man je Weg in einem anderen Zug"""
    n = _common(trips)
    if len(trips) == 1 or all(max(_position(t, now)) < n for t in trips):
        return [Group(trips, n, all(late(t) for t in trips))]
    by_next: dict[int, list[Trip]] = {}
    for t in trips:
        by_next.setdefault(t.route.key[n], []).append(t)
    return [g for part in by_next.values() for g in _split(part, now, late)]


def groups(conn: sqlite3.Connection, user_id: int, a: str, b: str, now: datetime) -> list[Group]:
    """Was gerade unterwegs ist oder gleich losfährt"""
    routes = ways(conn, user_id, a, b)
    if not routes:
        return []
    tt = timetable(conn, user_id, now - BACK, now)
    starts, late = _starts(tt, routes, now - BACK, now + BEFORE)
    out = []
    for trips in starts:
        under_way = [t for t in trips if now <= _end(t) + AFTER]
        if under_way:
            out += _split(under_way, now, late)
    return _sorted([g for g in out if not (g.minor and g.trips[0].first.dep > now)])


def trips_on(
    conn: sqlite3.Connection, user_id: int, a: str, b: str, day: date, now: datetime
) -> tuple[Timetable, list[Group]]:
    """Alles, was an diesem Tag losfuhr, je Weg einzeln"""
    routes = ways(conn, user_id, a, b)
    start = to_berlin(now).replace(year=day.year, month=day.month, day=day.day, hour=0, minute=0, second=0)
    start = start.replace(microsecond=0)
    until = min(now, start + timedelta(days=1) - timedelta(seconds=1))
    tt = timetable(conn, user_id, start, now, timedelta(days=1) + BACK)
    starts, late = _starts(tt, routes, start, until)
    return tt, _sorted([Group([t], len(t.route.key), late(t)) for trips in starts for t in trips])


def _sorted(out: list[Group]) -> list[Group]:
    return sorted(out, key=lambda g: (g.trips[0].first.planned_dep, min(_arr(t) for t in g.trips)))


def _starts(tt: Timetable, routes: list[Route], lo: datetime, hi: datetime) -> tuple[list[list[Trip]], Late]:
    """Je erstem Zug alle Wege, dazu die Frage, ob ein späterer Zug mindestens so gut war"""
    trips = []
    for route in routes:
        for first in tt.window(route.edges[0].watch_id, lo, hi):
            if first.id > 0 and first.serves and not first.dropped:
                trip = plan_trip(tt, route, first)
                if _full(trip) and _known(trip):
                    trips.append(trip)

    def late(t: Trip) -> bool:
        return any(
            not _same_start(t, o) and o.first.planned_dep > t.first.planned_dep and _arr(o) <= _arr(t)
            for o in trips
        )

    by_first: list[list[Trip]] = []
    for t in trips:
        for g in by_first:
            if _same_start(g[0], t):
                g.append(t)
                break
        else:
            by_first.append([t])
    return by_first, late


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
    out = {"id": g.id, **view(best, now), "ask": ask, "minor": g.minor}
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
    """Zeile zu einer id aus der Auswahl oder der Suche. Inzwischen kann man am Abzweig vorbei sein: dann alle
    Wege, die zur alten Zeile gehören."""
    a, _, rest = trip_id.partition("-")
    b, _, rest = rest.partition("-")
    run, _, prefix = rest.partition("-")
    key = prefix.split("_")

    def pick(found: list[Group]) -> Group | None:
        trips = [
            t
            for g in found
            for t in g.trips
            if str(g.trips[0].first.id) == run and [str(w) for w in t.route.key[: len(key)]] == key
        ]
        return Group(trips, _common(trips)) if trips else None

    if g := pick(groups(conn, user_id, a, b, now)):
        return g
    r = conn.execute("SELECT planned_start FROM runs WHERE id = ?", (run,)).fetchone()
    if r is None or r["planned_start"] is None:
        return None
    return pick(trips_on(conn, user_id, a, b, to_berlin(dt(r["planned_start"])).date(), now)[1])
