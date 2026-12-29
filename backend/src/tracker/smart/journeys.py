"""Reisen: Was ein Verspätungsfall ist, entscheidet die Ankunft am Ziel der ganzen Reise.

Auskunft der DB vom 23.12.2026: Bei Umstiegen zählt die Reisekette, nicht der einzelne Zug, und zwar gegen
die ursprünglich geplante Ankunft am Ziel.

Für jede Abfahrt am Anfang einer Route:
  * Soll: die Verbindung laut Fahrplan, ab diesem Zug immer der erste Anschluss mit genug Umstiegszeit
  * Ist: der geplante Zug, solange man ihn mit den echten Zeiten erreicht, sonst der nächste, den man
    erreicht. Fällt ein Zug aus, geht es ebenso mit dem nächsten weiter.
  * Verspätung = echte Ankunft der Ist-Verbindung - Ankunft der Soll-Verbindung am selben Bahnhof
Ab 20 min kommt die Reise in die Prüfliste (Tabelle journeys, vollständiger Schnappschuss). Einzelne Züge
werden nie addiert.

Was jemand wirklich getan hat, weiß die App nicht. Ist die wahrscheinlichste Reise pünktlich, prüft
`variant` deshalb, ob eine andere realistische es nicht war (knappen Anschluss verpasst, auf den verspäteten
Zug gewartet), immer nur eine Abweichung auf einmal. Es bleibt bei einer Zeile je
Abfahrt und Route, sie trägt dann einen Hinweis (`hint`). Wer unterwegs eingestiegen ist, findet seine Fahrt
als Teilstrecke, aber nur, wenn sie nicht schon in einer ganzen Reise steckt.

Züge, die über Tage immer wieder ausfallen (Bauarbeiten, Ersatzbus mit eigener Nummer), plant kaum jemand
ein. Reisen damit kommen vor, aber nur mit Hinweis.

In die Liste kommen nur Reisen bis zum Ziel der Route. Findet sich unterwegs kein Anschluss mehr oder fehlt
am Ziel die echte Ankunft, wird die Reise gar nicht erst gespeichert. Dasselbe gilt, wenn man an einem Umstieg
länger als `max_transfer` warten müsste (letzter Zug weg) oder über `max_delay_min` zu spät ans Ziel käme.

Beim Prüfen lässt sich jeder Zug (Soll und Ist) und der Ausstieg ändern (`edit`). Alles kommt aus der
eigenen DB, kein Aufruf nach außen.
"""

from __future__ import annotations

import json
import sqlite3
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from statistics import median

from tracker import repo
from tracker.claim import MIN_CASE_MIN
from tracker.clock import to_berlin
from tracker.db import dt, ts
from tracker.model import delay_minutes
from tracker.smart.routes import Edge, Route


@dataclass(frozen=True)
class SmartSettings:
    min_transfer: timedelta = timedelta(minutes=5)  # Umstieg, mit dem man plant
    # Umstieg, der in echt gerade noch klappt. Kürzer als geplant, sonst gälte ein Anschluss schon bei
    # kleinen Verspätungen als verpasst und die Reise als eine Stunde zu spät.
    min_catch: timedelta = timedelta(minutes=2)
    max_transfer: timedelta = timedelta(minutes=120)  # länger wartet niemand; Zweistundentakt (RE9 in Ulm)
    through_window: timedelta = timedelta(minutes=30)  # derselbe Zug fährt so lange nach Ankunft weiter
    late_window: timedelta = timedelta(hours=4)  # so verspätet kann ein früher geplanter Zug noch kommen
    max_delay_min: int = 180  # noch später am Ziel: So eine Reise macht niemand, sie wird verworfen
    # Fährt der geplante Zug so viel später ab, nimmt man, was vorher fährt
    wait_for: timedelta = timedelta(minutes=10)
    first_window: timedelta = timedelta(minutes=60)  # Auswahl beim Ändern des ersten Zugs
    recent: timedelta = timedelta(hours=36)  # so lange werden Reisen nachgerechnet
    dropped_days: int = 3  # an so vielen Tagen einer Woche ausgefallen: dauerhaft gestrichen
    longest: timedelta = timedelta(hours=24)  # eine Reise dauert höchstens so lange


S = SmartSettings()


@dataclass
class Run:
    id: int
    watch_id: int
    state: str
    close_reason: str | None
    journey_id: str | None
    line: str
    train_number: str
    numbers: frozenset[str]
    from_name: str
    to_name: str
    planned_dep: datetime
    actual_dep: datetime | None
    has_dep: bool
    dep_cancelled: bool
    has_arr: bool
    planned_arr: datetime
    actual_arr: datetime | None
    arr_type: str | None
    arr_cancelled: bool
    operator: str | None = None
    origin: str = ""
    destination: str = ""
    from_eva: str = ""
    to_eva: str = ""
    cause_codes: tuple[str, ...] = ()
    coupled: tuple[dict, ...] = ()
    dropped: bool = False  # fällt immer wieder aus, siehe dropped_trains

    @property
    def dep(self) -> datetime:
        return self.actual_dep or self.planned_dep

    @property
    def arr(self) -> datetime:
        return self.actual_arr or self.planned_arr

    @property
    def serves(self) -> bool:
        """Fährt wirklich von A ab und kommt in B an (nicht nur Zwischenhalte der Strecke). Solange die
        Fahrt offen ist, steht die Ankunft in B oft noch nicht auf der Tafel: dann reicht die Abfahrt."""
        return self.has_dep and (self.has_arr or self.state == "open")

    @property
    def usable(self) -> bool:
        return self.serves and not self.dep_cancelled and not self.arr_cancelled

    @property
    def arrived(self) -> bool:
        return self.arr_type == "REAL"


def same_train(a: Run, b: Run) -> bool:
    return bool(a.journey_id and a.journey_id == b.journey_id) or bool(a.numbers & b.numbers)


_LOAD_SQL = """
SELECT r.id, r.watch_id, r.state, r.close_reason, r.journey_id, r.line_name, r.train_number, r.coupled,
       r.from_name, r.to_name, r.planned_start, r.planned_end,
       d.actual AS dep_actual, d.cancelled AS dep_cancelled, d.run_id IS NOT NULL AS has_dep,
       a.run_id IS NOT NULL AS has_arr, a.planned AS arr_planned, a.actual AS arr_actual,
       a.time_type AS arr_type,
       a.cancelled AS arr_cancelled,
       r.operator, r.origin, r.destination, r.from_eva, r.to_eva, r.cause_codes
FROM runs r
LEFT JOIN run_stops d ON d.run_id = r.id AND d.eva = r.from_eva AND d.kind = 'dep'
LEFT JOIN run_stops a ON a.run_id = r.id AND a.eva = r.to_eva AND a.kind = 'arr'
WHERE r.planned_start IS NOT NULL AND r.planned_end IS NOT NULL AND r.planned_start >= ?
  AND r.planned_start <= ? AND r.watch_id IN (SELECT id FROM watches WHERE user_id = ?)
"""


def dropped_trains(
    conn: sqlite3.Connection, user_id: int, since: datetime, until: datetime | None = None
) -> dict[tuple[int, str], list]:
    """Ausfälle je Strecke und Zugnummer: an welchen Tagen"""
    out: dict[tuple[int, str], list] = defaultdict(list)
    for r in conn.execute(
        "SELECT DISTINCT r.watch_id, r.train_number, r.service_date FROM runs r "
        "JOIN run_stops s ON s.run_id = r.id AND s.cancelled = 1 "
        "AND ((s.eva = r.from_eva AND s.kind = 'dep') OR (s.eva = r.to_eva AND s.kind = 'arr')) "
        "WHERE r.planned_start >= ? AND r.planned_start <= ? "
        "AND r.watch_id IN (SELECT id FROM watches WHERE user_id = ?)",
        (ts(since), ts(until) if until else "9999", user_id),
    ):
        out[r["watch_id"], r["train_number"]].append(date.fromisoformat(r["service_date"]))
    return out


def load_runs(
    conn: sqlite3.Connection, user_id: int, since: datetime, until: datetime | None = None
) -> list[Run]:
    out = []
    for r in conn.execute(_LOAD_SQL, (ts(since), ts(until) if until else "9999", user_id)):
        coupled = json.loads(r["coupled"])
        out.append(
            Run(
                id=r["id"],
                watch_id=r["watch_id"],
                state=r["state"],
                close_reason=r["close_reason"],
                journey_id=r["journey_id"],
                line=r["line_name"],
                train_number=r["train_number"],
                numbers=frozenset({r["train_number"], *(p["train_number"] for p in coupled)}),
                from_name=r["from_name"],
                to_name=r["to_name"],
                planned_dep=dt(r["planned_start"]),
                actual_dep=dt(r["dep_actual"]),
                has_dep=bool(r["has_dep"]),
                dep_cancelled=bool(r["dep_cancelled"]),
                has_arr=bool(r["has_arr"]),
                planned_arr=dt(r["arr_planned"] or r["planned_end"]),
                actual_arr=dt(r["arr_actual"]),
                arr_type=r["arr_type"],
                arr_cancelled=bool(r["arr_cancelled"]),
                operator=r["operator"],
                origin=r["origin"],
                destination=r["destination"],
                from_eva=r["from_eva"],
                to_eva=r["to_eva"],
                cause_codes=tuple(json.loads(r["cause_codes"])),
                coupled=tuple(coupled),
            )
        )
    if not any(r.dep_cancelled or r.arr_cancelled for r in out):
        return out
    week = timedelta(days=7)
    cancelled = dropped_trains(conn, user_id, since - week, until + week if until else None)
    for r in out:
        if r.dep_cancelled or r.arr_cancelled:
            day = to_berlin(r.planned_dep).date()
            near = [d for d in cancelled[r.watch_id, r.train_number] if abs((d - day).days) < 7]
            r.dropped = len(near) >= S.dropped_days
    return out


class Timetable:
    """Fahrten je Strecke, nach Soll-Abfahrt sortiert (Fenstersuche per bisect)."""

    def __init__(self, runs: list[Run]) -> None:
        self.by_watch: dict[int, list[Run]] = defaultdict(list)
        for r in sorted(runs, key=lambda r: r.planned_dep):
            self.by_watch[r.watch_id].append(r)
        self._keys = {w: [r.planned_dep for r in rs] for w, rs in self.by_watch.items()}

    def window(self, watch_id: int, lo: datetime, hi: datetime) -> list[Run]:
        rs, keys = self.by_watch.get(watch_id, []), self._keys.get(watch_id, [])
        out = []
        for r in rs[bisect_left(keys, lo) :]:
            if r.planned_dep > hi:
                break
            out.append(r)
        return out

    def through(self, cur: Run, watch_id: int) -> Run | None:
        """Derselbe Zug auf dem nächsten Abschnitt: sitzen bleiben, keine Umstiegszeit"""
        for c in self.window(watch_id, cur.planned_arr, cur.planned_arr + S.through_window):
            if same_train(cur, c):
                return c
        return None

    # --- Soll ---------------------------------------------------------------
    def planned_options(self, cur: Run, watch_id: int) -> list[Run]:
        t = self.through(cur, watch_id)
        latest = cur.planned_arr + S.max_transfer
        return [c for c in self.window(watch_id, cur.planned_arr, latest) if c.serves or c is t]

    def planned_default(self, cur: Run, watch_id: int) -> Run | None:
        t = self.through(cur, watch_id)
        if t is not None and t.serves and not t.dropped:
            return t
        earliest = cur.planned_arr + S.min_transfer
        ok = (c for c in self.planned_options(cur, watch_id) if c.planned_dep >= earliest and not c.dropped)
        return next(ok, None)

    # --- Ist ----------------------------------------------------------------
    def reachable(self, watch_id: int, earliest: datetime, wait: timedelta = S.max_transfer) -> list[Run]:
        """Züge, die ab `earliest` wirklich abgefahren sind, in dieser Reihenfolge"""
        latest = earliest + wait
        ok = [
            c
            for c in self.window(watch_id, earliest - S.late_window, latest)
            if c.usable and earliest <= c.dep <= latest
        ]
        return sorted(ok, key=lambda c: (c.dep, c.planned_dep))

    def actual_default(self, cur: Run | None, watch_id: int, plan: Run | None) -> Run | None:
        """`cur`: Zug, in dem man sitzt (None am Start), `plan`: geplanter Zug auf diesem Abschnitt"""
        if cur is not None:
            t = self.through(cur, watch_id)
            if t is not None and t.usable:
                return t
            earliest = cur.arr + S.min_catch
            wait = S.max_transfer - S.min_catch  # gezählt ab der Ankunft
        elif plan is not None:
            earliest = plan.planned_dep
            wait = S.max_transfer
        else:
            return None
        ok = self.reachable(watch_id, earliest, wait)
        if plan in ok and plan.dep - plan.planned_dep < S.wait_for:
            return plan
        return ok[0] if ok else None


@dataclass
class Trip:
    """Eine Reise, durchgerechnet. `planned`/`actual` können kürzer sein als die Route."""

    route: Route
    first: Run
    planned: list[Run] = field(default_factory=list)
    actual: list[Run] = field(default_factory=list)
    planned_options: list[list[Run]] = field(default_factory=list)
    actual_options: list[list[Run]] = field(default_factory=list)
    end: int | None = None  # letzter Abschnitt, der zählt
    # Nicht die wahrscheinlichste Reise: missed | waited | later | cancelled | part | feeder | single
    hint: str | None = None
    choice: dict[str, list[int | None]] = field(default_factory=dict)  # gewählte Züge dazu, für `edit`

    @property
    def key(self) -> str:
        return trip_key(self.route, self.first) + ("-single" if self.hint == "single" else "")

    @property
    def ends(self) -> list[int]:
        """Abschnitte, an deren Ende man echt angekommen ist und die Soll-Ankunft kennt"""
        return [i for i, (_, a) in enumerate(zip(self.planned, self.actual, strict=False)) if a.arrived]

    def delay(self, i: int) -> int:
        return delay_minutes(self.planned[i].planned_arr, self.actual[i].actual_arr)

    @property
    def complete(self) -> bool:
        """Echt am Ziel der Route angekommen, nicht nur bis zu einem Umstieg"""
        return self.end == len(self.route.edges) - 1

    @property
    def delay_min(self) -> int | None:
        return None if self.end is None else self.delay(self.end)

    def settled(self, now: datetime) -> bool:
        """Steht die Reise fest, oder kann noch ein Zug dazukommen?"""
        if any(r.state == "open" and not r.has_arr for r in self.planned):
            return False
        n = len(self.planned)
        if n < len(self.route.edges) and now < self.planned[-1].planned_arr + S.max_transfer:
            return False
        if len(self.actual) == n and self.actual[-1].arrived:
            return True
        if any(r.state == "open" for r in self.actual):
            return False
        since = self.actual[-1].arr if self.actual else self.first.planned_dep
        return len(self.actual) == n or now >= since + S.max_transfer


Choice = Sequence[int | None]


def _pick(options: Iterable[Run], choice: Choice | None, i: int) -> Run | None:
    want = choice[i] if choice and i < len(choice) else None
    return next((o for o in options if o.id == want), None) if want is not None else None


def plan_trip(
    tt: Timetable,
    route: Route,
    first: Run,
    planned: Choice | None = None,
    actual: Choice | None = None,
    end: int | None = None,
) -> Trip:
    """Reise ab `first`. `planned`/`actual`: gewählte Züge je Abschnitt (Fahrt-ids); was fehlt oder nicht
    mehr passt, wird wie sonst auch bestimmt."""
    trip = Trip(route, first)
    for i, e in enumerate(route.edges):
        if i == 0:
            opts = [
                r
                for r in tt.window(
                    e.watch_id, first.planned_dep - S.first_window, first.planned_dep + S.first_window
                )
                if r.serves
            ]
            run = _pick(opts, planned, 0) or first
        else:
            opts = tt.planned_options(trip.planned[-1], e.watch_id)
            run = _pick(opts, planned, i) or tt.planned_default(trip.planned[-1], e.watch_id)
        if run is None:
            break
        trip.planned_options.append(opts)
        trip.planned.append(run)
    for i, plan in enumerate(trip.planned):  # nur so weit das Soll reicht
        e = route.edges[i]
        cur = trip.actual[-1] if i else None
        if cur is None:
            opts = tt.reachable(e.watch_id, trip.planned[0].planned_dep - S.first_window)
            if first.usable and first not in opts:  # sehr spät abgefahren, trotzdem wählbar
                opts = [*opts, first]
        else:
            opts = tt.reachable(e.watch_id, cur.arr)
            t = tt.through(cur, e.watch_id)
            if t is not None and t.usable and t not in opts:
                opts = [t, *opts]
        run = _pick(opts, actual, i) or tt.actual_default(cur, e.watch_id, plan)
        if run is None:
            break
        if run not in opts:
            opts = [*opts, run]
        trip.actual_options.append(opts)
        trip.actual.append(run)
    ends = trip.ends
    trip.end = end if end in ends else (ends[-1] if ends else None)
    return trip


def variant(tt: Timetable, trip: Trip) -> Trip | None:
    """Reise bis zum Ziel, mindestens 20 min zu spät: die wahrscheinlichste, sonst eine realistische andere"""

    def late(t: Trip) -> bool:
        return t.complete and MIN_CASE_MIN <= t.delay(t.end) <= S.max_delay_min

    if late(trip):
        return trip
    if trip.complete and trip.delay(trip.end) > S.max_delay_min:
        return None
    swaps: list[tuple[str, dict[str, list[int | None]]]] = []
    for i, (plan, run) in enumerate(zip(trip.planned, trip.actual, strict=False)):
        skip: list[int | None] = [None] * i
        before = trip.actual[i - 1] if i else None
        if plan is not run and plan in trip.actual_options[i]:
            swaps.append(("waited", {"actual": [*skip, plan.id]}))
        if before is None:
            continue
        if not same_train(before, run) and run.dep - before.arr < S.min_transfer:
            after = [r for r in trip.actual_options[i] if r.dep > run.dep]
            if after:
                swaps.append(("missed", {"actual": [*skip, after[0].id]}))
        for r in trip.planned_options[i]:
            if r.dropped and r.planned_dep < plan.planned_dep:
                swaps.append(("cancelled", {"planned": [*skip, r.id]}))
        later = [r for r in trip.planned_options[i] if r.planned_dep > plan.planned_dep and not r.dropped]
        if later and later[0] in trip.actual_options[i]:
            swaps.append(("later", {"planned": [*skip, later[0].id], "actual": [*skip, later[0].id]}))
    for hint, choice in swaps:
        t = plan_trip(tt, trip.route, trip.first, **choice)
        if late(t):
            t.hint, t.choice = hint, choice
            return t
    return None


# --- Schnappschuss ----------------------------------------------------------------------------------
def _local(d: datetime | None) -> str | None:
    return to_berlin(d).isoformat() if d else None


def _brief(r: Run) -> dict:
    return {
        "run_id": r.id,
        "line": r.line,
        "train_number": r.train_number,
        "planned_dep": _local(r.planned_dep),
        "planned_arr": _local(r.planned_arr),
    }


def _leg(r: Run) -> dict:
    return {
        **_brief(r),
        "journey_id": r.journey_id,
        "operator": r.operator,
        "origin": r.origin,
        "destination": r.destination,
        "from_name": r.from_name,
        "to_name": r.to_name,
        "coupled": list(r.coupled),
    }


def trip_key(route: Route, first: Run) -> str:
    return "-".join(map(str, route.key)) + f".{first.id}"


def snapshot(trip: Trip, used: list[Run] | None = None) -> dict:
    """Alles, was Prüfliste, Monat und Antrag brauchen, ohne Verweise auf Fahrten. `used`: die Züge, mit denen
    man nach eigener Angabe bis zum Ziel kam, auch über einen anderen Weg."""
    if used is None:
        assert trip.end is not None
        n = trip.end + 1
        planned, actual = trip.planned[:n], trip.actual[:n]
    else:
        planned, actual = trip.planned, used
    legs = []
    for i, r in enumerate(actual):
        legs.append(
            {
                **_leg(r),
                "actual_dep": _local(r.actual_dep),
                "actual_arr": _local(r.actual_arr),
                "arr_delay_min": delay_minutes(r.planned_arr, r.actual_arr) if r.actual_arr else None,
                "through": i > 0 and same_train(actual[i - 1], r),
            }
        )
    return {
        "id": trip.key,
        "from_eva": planned[0].from_eva,
        "from_name": planned[0].from_name,
        "to_eva": planned[-1].to_eva,
        "to_name": planned[-1].to_name,
        "goal": trip.route.stations[-1],  # Ziel der Route; weicht ab, wenn man vorher ausgestiegen ist
        "planned_dep": _local(planned[0].planned_dep),
        "actual_dep": _local(actual[0].actual_dep),
        "planned_arr": _local(planned[-1].planned_arr),
        "actual_arr": _local(actual[-1].actual_arr),
        "arr_delay_min": delay_minutes(planned[-1].planned_arr, actual[-1].actual_arr),
        "cause_codes": sorted({c for r in [*planned, *actual] for c in r.cause_codes}),
        "planned": [
            {
                **_leg(r),
                "actual_dep": _local(r.actual_dep),
                "cancelled": r.dep_cancelled or r.arr_cancelled,
            }
            for r in planned
        ],
        "legs": legs,
        "hint": trip.hint,
        # Ausgangspunkt fürs Ändern: dieselbe Reise, die in der Liste steht
        "choice": {"planned": [], "actual": [], "end": None} | trip.choice,
    }


def edges_from(conn: sqlite3.Connection, user_id: int, runs: list[Run]) -> list[Edge]:
    minutes: dict[int, list[float]] = defaultdict(list)
    for r in runs:
        if not (r.has_dep and r.has_arr):
            continue  # nur Zwischenhalte bedient oder noch unterwegs: Fahrzeit A–B unbekannt
        minutes[r.watch_id].append((r.planned_arr - r.planned_dep).total_seconds() / 60)
    return [
        Edge(
            w["id"],
            w["from_eva"],
            w["to_eva"],
            w["from_name"],
            w["to_name"],
            median(minutes[w["id"]]) if minutes[w["id"]] else None,
        )
        for w in conn.execute(
            "SELECT id, from_eva, to_eva, from_name, to_name FROM watches WHERE active = 1 AND user_id = ?",
            (user_id,),
        )
    ]


def saved_routes(conn: sqlite3.Connection, user_id: int, edges: list[Edge]) -> list[Route]:
    """Die Routen, die der Nutzer angelegt hat, je Richtung eine. Eine Strecke von früher ohne Route steht
    für sich allein; verkettet wird nur, was der Nutzer selbst verbunden hat."""
    by_leg = {(e.from_eva, e.to_eva): e for e in edges}
    out: list[Route] = []
    for r in repo.list_routes(conn, user_id):
        evas = [s["eva"] for s in r["stops"]]
        for way in (evas, evas[::-1]) if r["both"] else (evas,):
            out.append(Route(tuple(by_leg[leg] for leg in repo.route_legs(way, both=False))))
    used = {e.watch_id for r in out for e in r.edges}
    return out + [Route((e,)) for e in edges if e.watch_id not in used]


# --- Prüfliste füllen ---------------------------------------------------------------------------------
def _trips(tt: Timetable, routes: list[Route], now: datetime, since: datetime) -> tuple[set[str], list[Trip]]:
    """Alle Reisen mit erster Abfahrt ab `since`, die feststehen: ihre Schlüssel und die mit Verspätung.

    Führen zwei Züge am Anfang (MEX12 und MEX18) in dieselbe Verbindung, ist der spätere die Reise, der
    frühere kommt mit Hinweis dazu."""
    seen: set[str] = set()
    late: list[Trip] = []
    listed: set[tuple] = set()
    whole = {r.key for r in routes}
    parts = {r.key: r for full in routes for r in sub_routes(full) if r.key not in whole}
    for route in [*routes, *sorted(parts.values(), key=lambda r: -len(r.edges))]:
        best: dict[tuple, Trip] = {}
        for first in tt.window(route.edges[0].watch_id, since, now):
            if not first.serves:
                continue
            trip = plan_trip(tt, route, first)
            if not trip.settled(now):
                continue
            seen.add(trip_key(route, first))
            trip = variant(tt, trip)
            if trip is None:
                continue
            if trip.hint is None:
                trip.hint = "cancelled" if first.dropped else "part" if route.key in parts else None
            n = trip.end + 1
            rest = tuple(r.id for r in [*trip.planned[1:n], *trip.actual[1:n]]) or (first.id,)
            # Nach Abfahrt sortiert: Der spätere Zubringer gewinnt, aber nie gegen eine sichere Reise
            old = best.get(rest)
            if old is None or trip.hint is None or old.hint is not None:
                best[rest] = trip
            else:
                old = trip
            if old is not None and (old.hint is None or _late(old.actual[0])):
                old.hint = "feeder"
                best[*rest, "feeder", old.first.id] = old
        if route.key in parts:  # Teilstrecke: nur, was in keiner längeren Reise steckt
            shown = [{r.id for r in t.actual[: t.end + 1]} for t in late]
            best = {
                k: t
                for k, t in best.items()
                if not any({r.id for r in t.actual[: t.end + 1]} <= x for x in shown)
            }
        for t in best.values():  # zwei Routen mit demselben Anfang, unterwegs ausgestiegen: einmal reicht
            n = t.end + 1
            trains = tuple(r.id for r in [*t.planned[:n], *t.actual[:n]])
            if trains not in listed:
                listed.add(trains)
                late.append(t)
    # Sicherheitsnetz: Ein verspäteter Zug ans Ziel, der in keiner Reise steckt, steht für sich.
    # Züge, die nur bis zu einem Umstieg fahren, kommen nicht in die Liste.
    last = {route.edges[-1].watch_id for route in routes}
    used = {r.id for t in late for r in t.actual[: t.end + 1]}
    for e in {e.watch_id: e for route in routes for e in route.edges}.values():
        for r in tt.window(e.watch_id, since, now):
            if r.state == "open" or not r.usable:
                continue
            trip = Trip(Route((e,)), r, [r], [r], end=0, hint="single", choice={"actual": [r.id]})
            seen.add(trip.key)
            if _plausible(r) and r.id not in used and e.watch_id in last:
                late.append(trip)
    return seen, late


def _late(r: Run) -> bool:
    return r.arrived and delay_minutes(r.planned_arr, r.arr) >= MIN_CASE_MIN


def _plausible(r: Run) -> bool:
    return _late(r) and delay_minutes(r.planned_arr, r.arr) <= S.max_delay_min


def sub_routes(route: Route) -> list[Route]:
    """Unterwegs eingestiegen: dieselbe Route ab jedem Umstieg"""
    return [Route(route.edges[i:]) for i in range(1, len(route.edges))]


def refresh(conn: sqlite3.Connection, user_id: int, now: datetime) -> int:
    """Prüfliste fortschreiben: Reisen der letzten Stunden neu rechnen. Gibt die Zahl der neuen zurück."""
    since = now - S.recent
    runs = load_runs(conn, user_id, since - S.late_window)
    if not runs:
        return 0
    routes = saved_routes(conn, user_id, edges_from(conn, user_id, runs))
    seen, late = _trips(Timetable(runs), routes, now, since)
    snaps = [snapshot(t) for t in late]
    repo.drop_open_journeys(conn, user_id, seen - {s["id"] for s in snaps})
    return sum(repo.save_journey(conn, user_id, s, now) for s in snaps)


def backfill(conn: sqlite3.Connection, now: datetime) -> None:
    """Einmalig nach dem Umstieg von Fällen je Zug (Schema v11, Tabelle delay_cases) auf Reisen.

    Offene Fälle werden zu Reisen. Dazu kommen Reisen, die es vorher nie in die Liste geschafft haben, weil
    kein einzelner Zug 20 min zu spät war. Hatte eine Reise einen solchen Zug, der nicht mehr offen ist,
    wurde sie schon entschieden (✗) und bleibt weg."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'delay_cases'").fetchone():
        return
    open_runs = {r[0] for r in conn.execute("SELECT run_id FROM delay_cases")}
    for (uid,) in conn.execute("SELECT id FROM users").fetchall():
        runs = load_runs(conn, uid, now - timedelta(days=400))
        if not runs:
            continue
        routes = saved_routes(conn, uid, edges_from(conn, uid, runs))
        tt = Timetable(runs)
        covered: set[int] = set()
        for trip in _trips(tt, routes, now, runs_start(runs))[1]:
            legs = trip.actual[: trip.end + 1]
            asked = {r.id for r in legs if _late(r)}
            if asked and not asked & open_runs:
                continue
            covered |= {r.id for r in trip.actual} & open_runs
            repo.save_journey(conn, uid, snapshot(trip), now)
        on_route = {w for route in routes for w in route.key}
        for r in runs:  # offene Fälle ohne Reise, weil die Strecke entfernt ist: der Zug allein
            if r.id in open_runs - covered and r.watch_id not in on_route:
                edge = Edge(r.watch_id, r.from_eva, r.to_eva, r.from_name, r.to_name)
                trip = Trip(Route((edge,)), r, [r], [r], end=0)
                if r.arrived:
                    repo.save_journey(conn, uid, snapshot(trip), now)
    conn.execute("DROP TABLE delay_cases")


def runs_start(runs: list[Run]) -> datetime:
    return min(r.planned_dep for r in runs)


# --- Prüfen: ändern --------------------------------------------------------------------------------------
def edit(
    conn: sqlite3.Connection,
    user_id: int,
    key: str,
    planned: Choice | None = None,
    actual: Choice | None = None,
    end: int | None = None,
    start: int = 0,
) -> dict | None:
    """Reise mit gewählten Zügen, dazu die Auswahl je Abschnitt. None: Zugdaten gibt es nicht mehr.
    `start`: erst am so vielten Umstieg eingestiegen, in den Zug, der dort in der Reise steht; `planned`,
    `actual` und `end` zählen dann ab dort."""
    watch_ids, _, run_id = key.removesuffix("-single").partition(".")
    row = conn.execute(
        "SELECT r.planned_start FROM runs r JOIN watches w ON w.id = r.watch_id "
        "WHERE r.id = ? AND w.user_id = ?",
        (run_id, user_id),
    ).fetchone()
    if row is None:
        return None
    dep = dt(row["planned_start"])
    runs = load_runs(conn, user_id, dep - S.late_window - S.first_window, dep + S.longest)
    edges = edges_from(conn, user_id, runs)
    routes = saved_routes(conn, user_id, edges)
    routes += [s for r in routes for s in sub_routes(r)] + [Route((e,)) for e in edges]
    route = next((r for r in routes if "-".join(map(str, r.key)) == watch_ids), None)
    first = next((r for r in runs if str(r.id) == run_id), None)
    if route is None or first is None:
        return None
    tt = Timetable(runs)
    stations = route.stations
    if start:
        full = plan_trip(tt, route, first)
        full = variant(tt, full) or full
        if not 0 < start < len(full.actual):
            return None
        route, first = Route(route.edges[start:]), full.actual[start]
    else:
        full = None
    trip = plan_trip(tt, route, first, planned, actual, end)
    if trip.end is None:
        return None
    return {
        "journey": snapshot(trip),
        "start": start,
        "starts": [{"start": i, "name": n} for i, n in enumerate(stations[: len((full or trip).actual)])],
        "end": trip.end,
        "ends": [
            {"end": i, "name": trip.actual[i].to_name, "arr_delay_min": trip.delay(i)} for i in trip.ends
        ],
        "planned": [r.id for r in trip.planned],
        "actual": [r.id for r in trip.actual],
        "legs": [
            {
                "from_name": e.from_name,
                "to_name": e.to_name,
                "planned": [_brief(r) for r in po],
                "actual": [
                    {
                        **_brief(r),
                        "arr_delay_min": delay_minutes(r.planned_arr, r.actual_arr) if r.actual_arr else None,
                    }
                    for r in sorted(ao, key=lambda r: r.planned_dep)
                ],
            }
            for e, po, ao in zip(route.edges, trip.planned_options, trip.actual_options, strict=False)
        ],
    }


# --- Schon bestätigte einzelne Züge neu rechnen ---------------------------------------------------------
def corrections(conn: sqlite3.Connection, user_id: int, now: datetime) -> list[dict]:
    """Bestätigte Fahrten aus der Zeit, als jeder Zug einzeln zählte, die Teil einer Reise mit Umstieg sein
    können: die Reise und die Fahrten, die sie ersetzt. Verschickte Monate bleiben, wie sie sind."""
    old = repo.legacy_confirmed(conn, user_id)
    if not old:
        return []
    deps = [datetime.fromisoformat(c["planned_dep"]) for c in old]
    runs = load_runs(conn, user_id, min(deps) - S.longest, max(deps) + S.longest)
    routes = [r for r in saved_routes(conn, user_id, edges_from(conn, user_id, runs)) if len(r.edges) > 1]
    tt = Timetable(runs)
    found: dict[str, tuple[Trip, list[dict]]] = {}
    for route in routes:
        for dep in deps:
            for first in tt.window(route.edges[0].watch_id, dep - S.longest / 2, dep):
                key = trip_key(route, first)
                if key in found or not first.serves:
                    continue
                trip = plan_trip(tt, route, first)
                if trip.end is None or not trip.settled(now):
                    continue
                legs = trip.actual[: trip.end + 1]
                rows = [k for k in old if any(_is_leg(k, r) for r in legs)]
                if rows and not (len(legs) == 1 and rows[0]["arr_delay_min"] == trip.delay_min):
                    found[key] = (trip, rows)
    out, used = [], set()
    # die Reise mit den meisten bestätigten Zügen, bei Gleichstand der knappste Zubringer
    for trip, rows in sorted(found.values(), key=lambda x: (len(x[1]), x[0].first.planned_dep), reverse=True):
        ids = {r["id"] for r in rows}
        if ids & used:
            continue
        used |= ids
        out.append({"journey": snapshot(trip), "replaces": rows})
    out.sort(key=lambda x: x["journey"]["planned_dep"], reverse=True)
    return out


def _is_leg(c: dict, r: Run) -> bool:
    mine = {c["train_number"], *(p["train_number"] for p in c["coupled"])}
    return (
        bool(mine & r.numbers)
        and c["to_eva"] == r.to_eva
        and datetime.fromisoformat(c["planned_dep"]) == r.planned_dep
    )
