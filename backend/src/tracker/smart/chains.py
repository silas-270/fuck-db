"""Ketten: Für jeden offenen Verspätungsfall die Fahrt über die ganze Route, mit Umstiegen.

Ablauf je Fall (Zug r auf Strecke k einer Route):
  * rückwärts bis zum Routenanfang: der Zug, der planmäßig zuletzt vor r ankommt und r auch wirklich
    noch erreicht hat (sonst hätte man nicht in r sitzen können)
  * vorwärts bis zum Routenende zweimal:
      - echt: erster Zug, den man mit den echten Zeiten noch erreicht (verpasste Anschlüsse fallen auf)
      - Soll: erster Zug laut Fahrplan (was man ab r geplant hätte)
    Verspätung der Kette = echte Ankunft der echten Kette – Soll-Ankunft der Soll-Kette, am letzten
    Bahnhof, den beide erreichen. Einzelverspätungen werden nicht addiert.
  * fährt derselbe Zug weiter (journeyId oder Zugnummer), bleibt man sitzen: keine Umstiegszeit.

Gewählt wird nach Zeit, nie danach, ob ein Zug verspätet ist.

Gezeigt werden nur vollständige Ketten, vom ersten bis zum letzten Bahnhof der Route; was sich nicht
zusammensetzen lässt, bleibt in der Einzelliste. Erreichen am Routenanfang mehrere Linien den Anschluss
(MEX12 und MEX18), gibt es nur dann mehrere Ketten, wenn ✓ Unterschiedliches übernehmen würde: Ob man im
pünktlichen MEX12 oder im pünktlichen MEX18 saß, ist für den Antrag egal.

Duplikate fallen vor dem Rechnen raus: Steckt der Zug eines Falls schon in einer vollständigen Kette
derselben Route, wird nichts neu gebaut. Alles kommt aus der eigenen DB, kein Aufruf nach außen.
"""

from __future__ import annotations

import json
import sqlite3
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from tracker import repo
from tracker.clock import to_berlin
from tracker.db import dt, ts
from tracker.model import delay_minutes
from tracker.smart.routes import Edge, Route


@dataclass(frozen=True)
class SmartSettings:
    min_transfer: timedelta = timedelta(minutes=5)
    max_transfer: timedelta = timedelta(minutes=120)  # Zweistundentakt (RE9 in Ulm)
    through_window: timedelta = timedelta(minutes=30)  # derselbe Zug fährt so lange nach Ankunft weiter
    late_window: timedelta = timedelta(hours=4)  # so verspätet kann ein früher geplanter Zug noch kommen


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
    case_id: int | None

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
       c.id AS case_id
FROM runs r
LEFT JOIN run_stops d ON d.run_id = r.id AND d.eva = r.from_eva AND d.kind = 'dep'
LEFT JOIN run_stops a ON a.run_id = r.id AND a.eva = r.to_eva AND a.kind = 'arr'
LEFT JOIN delay_cases c ON c.run_id = r.id
WHERE r.planned_start IS NOT NULL AND r.planned_end IS NOT NULL AND r.planned_start >= ?
  AND r.watch_id IN (SELECT id FROM watches WHERE user_id = ?)
  AND (c.id IS NOT NULL OR r.watch_id IN (SELECT id FROM watches WHERE active = 1))
"""


def load_runs(conn: sqlite3.Connection, user_id: int, since: datetime) -> list[Run]:
    out = []
    for r in conn.execute(_LOAD_SQL, (ts(since), user_id)):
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
                case_id=r["case_id"],
            )
        )
    return out


class Timetable:
    """Fahrten je Strecke, nach Soll-Abfahrt sortiert (Fenstersuche per bisect)."""

    def __init__(self, runs: list[Run], s: SmartSettings) -> None:
        self.s = s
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

    # --- ein Schritt ------------------------------------------------------------
    def through_next(self, cur: Run, watch_id: int) -> Run | None:
        for c in self.window(watch_id, cur.planned_arr, cur.planned_arr + self.s.through_window):
            if same_train(cur, c):
                return c
        return None

    def next_actual(self, cur: Run, watch_id: int) -> tuple[Run, bool] | None:
        t = self.through_next(cur, watch_id)
        if t is not None and t.usable:
            return t, True
        earliest = cur.arr + self.s.min_transfer
        latest = cur.arr + self.s.max_transfer
        ok = [
            c
            for c in self.window(watch_id, earliest - self.s.late_window, latest)
            if c.usable and earliest <= c.dep <= latest
        ]
        return (min(ok, key=lambda c: (c.dep, c.planned_dep)), False) if ok else None

    def next_planned(self, cur: Run, watch_id: int) -> tuple[Run, bool] | None:
        t = self.through_next(cur, watch_id)
        if t is not None and t.serves:
            return t, True
        earliest = cur.planned_arr + self.s.min_transfer
        ok = [c for c in self.window(watch_id, earliest, cur.planned_arr + self.s.max_transfer) if c.serves]
        return (ok[0], False) if ok else None

    def feeders(self, cur: Run, watch_id: int) -> list[tuple[Run, bool]]:
        """Zubringer zu `cur`, je Linie der späteste, spätester zuerst; True = `cur` ist derselbe Zug
        (sitzen bleiben), dann gibt es nur den."""
        lo = cur.planned_dep - self.s.max_transfer - self.s.late_window
        cands = self.window(watch_id, lo, cur.planned_dep)
        stay_from = cur.planned_dep - self.s.through_window
        for c in cands:
            if same_train(c, cur) and stay_from <= c.planned_arr <= cur.planned_dep and c.usable:
                return [(c, True)]
        earliest, latest = cur.planned_dep - self.s.max_transfer, cur.planned_dep - self.s.min_transfer
        by_line: dict[str, Run] = {}
        for c in sorted(cands, key=lambda c: c.planned_arr, reverse=True):
            if c.usable and earliest <= c.planned_arr <= latest and c.arr + self.s.min_transfer <= cur.dep:
                by_line.setdefault(c.line, c)
        return [(c, False) for c in by_line.values()]


def _local(d: datetime | None) -> str | None:
    return to_berlin(d).isoformat() if d else None


def _leg(run: Run, through: bool, planned: Run | None) -> dict:
    missed = planned is not None and planned.id != run.id
    return {
        "run_id": run.id,
        "case_id": run.case_id,
        "line": run.line,
        "train_number": run.train_number,
        "from_name": run.from_name,
        "to_name": run.to_name,
        "planned_dep": _local(run.planned_dep),
        "actual_dep": _local(run.actual_dep),
        "planned_arr": _local(run.planned_arr),
        "actual_arr": _local(run.actual_arr),
        "arr_delay_min": delay_minutes(run.planned_arr, run.actual_arr) if run.actual_arr else None,
        "arrived": run.arrived,
        "cancelled": run.dep_cancelled or run.arr_cancelled,
        "through": through,  # sitzen bleiben: derselbe Zug wie der Abschnitt davor
        # Anschluss laut Fahrplan war ein anderer Zug (verpasst oder ausgefallen)
        "planned_instead": f"{planned.line} {planned.train_number}".strip() if missed and planned else None,
    }


def build_chain(
    tt: Timetable, route: Route, pos: int, anchor: Run, first_line: str | None = None
) -> dict | None:
    """Kette über die ganze Route um `anchor` auf Strecke `pos`; None, wenn sie nicht vollständig wird.
    `first_line`: auf der ersten Strecke diese Linie nehmen statt des spätesten Zubringers."""
    edges = route.edges
    back: list[tuple[Run, bool]] = []
    cur = anchor
    for k in range(pos - 1, -1, -1):
        options = tt.feeders(cur, edges[k].watch_id)
        if k == 0 and first_line is not None:
            options = [o for o in options if o[0].line == first_line]
        if not options:
            return None
        step = options[0]
        back.append(step)
        cur = step[0]
    back.reverse()
    # back[i] = (Zug, ob der *folgende* Abschnitt derselbe Zug ist); umlegen auf "dieser Abschnitt bleibt
    # im Zug des vorigen sitzen"
    back_runs = [r for r, _ in back]
    back_through = ([False] + [t for _, t in back[:-1]])[: len(back)]
    anchor_through = back[-1][1] if back else False

    actual: list[tuple[Run, bool]] = [(anchor, anchor_through)]
    planned: list[Run] = [anchor]
    for k in range(pos + 1, len(edges)):
        step = tt.next_actual(actual[-1][0], edges[k].watch_id)
        if step is None:
            return None
        actual.append(step)
    for k in range(pos + 1, len(edges)):
        step2 = tt.next_planned(planned[-1], edges[k].watch_id)
        if step2 is None:
            break
        planned.append(step2[0])

    legs = [_leg(r, t, None) for r, t in zip(back_runs, back_through, strict=True)]
    legs += [_leg(r, t, planned[i] if i < len(planned) else None) for i, (r, t) in enumerate(actual)]

    last_actual = actual[-1][0]
    # Soll-Verbindung bis ans Ziel nicht bekannt: dann auch keine Verspätung am Ziel
    planned_arr = planned[-1].planned_arr if len(planned) == len(actual) else None
    runs = back_runs + [r for r, _ in actual]
    # Es zählt die Ankunft am Ende: Zwischenzüge ohne echte Ankunft (z. B. Unter-EVA in München) stören nicht
    if last_actual.arrived:
        status = "done"
    elif any(r.state == "open" for r in runs):
        status = "open"
    else:
        status = "uncertain"  # am Ende nie echt angekommen (Zeitüberschreitung) oder ausgefallen
    return {
        "id": "-".join(str(r.id) for r in runs),
        "route": route.stations,
        "from_name": runs[0].from_name,
        "to_name": last_actual.to_name,
        "status": status,
        "planned_dep": _local(runs[0].planned_dep),
        "planned_arr": _local(planned_arr),
        "actual_arr": _local(last_actual.actual_arr),
        "delay_min": (
            delay_minutes(planned_arr, last_actual.actual_arr)
            if planned_arr and last_actual.actual_arr
            else None
        ),
        "case_ids": [r.case_id for r in runs if r.case_id is not None],
        "legs": legs,
        "_runs": runs,
    }


def first_line_variants(tt: Timetable, route: Route, pos: int, anchor: Run, chain: dict) -> list[dict]:
    """Dieselbe Fahrt mit einer anderen Linie am Routenanfang. Deren Anschluss ist der erste, den sie
    erreicht: Fährt vorher schon ein anderer Zug, geht die Kette mit dem weiter."""
    if len(route.edges) < 2:
        return []
    first, second = chain["_runs"][:2]
    out = []
    for feeder, _ in tt.feeders(second, route.edges[0].watch_id):
        if feeder.line == first.line:
            continue
        step = tt.next_actual(feeder, route.edges[1].watch_id)
        if pos > 0 and step is not None and step[0] is second:
            c = build_chain(tt, route, pos, anchor, feeder.line)
        else:
            c = build_chain(tt, route, 0, feeder)
        if c is not None and c["case_ids"]:
            out.append(c)
    return out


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


def estimate_arrivals(runs: list[Run], edges: list[Edge]) -> None:
    """Offene Fahrt, deren Ankunft in B noch nicht auf der Tafel steht: Soll-Ankunft aus der typischen
    Fahrzeit der Strecke schätzen (sonst wäre es der letzte bekannte Zwischenhalt)."""
    minutes = {e.watch_id: e.minutes for e in edges}
    for r in runs:
        m = minutes.get(r.watch_id)
        if not r.has_arr and m is not None:
            r.planned_arr = r.planned_dep + timedelta(minutes=m)


def smart_review(conn: sqlite3.Connection, user_id: int, s: SmartSettings | None = None) -> list[dict]:
    """Offene Fälle des Nutzers als vollständige Ketten über seine Routen, älteste zuerst."""
    s = s or SmartSettings()
    first = conn.execute(
        "SELECT min(r.planned_start) FROM delay_cases c JOIN runs r ON r.id = c.run_id "
        "JOIN watches w ON w.id = r.watch_id WHERE w.user_id = ?",
        (user_id,),
    ).fetchone()[0]
    if first is None:
        return []
    runs = load_runs(conn, user_id, dt(first) - timedelta(days=1))
    edges = edges_from(conn, user_id, runs)
    estimate_arrivals(runs, edges)
    tt = Timetable(runs, s)
    routes = saved_routes(conn, user_id, edges)

    by_watch: dict[int, list[tuple[Route, int]]] = defaultdict(list)
    for route in routes:
        for i, e in enumerate(route.edges):
            by_watch[e.watch_id].append((route, i))

    cases = sorted((r for r in runs if r.case_id is not None), key=lambda r: r.planned_dep)
    # Route -> ihre Ketten mit Strecke und Zug, um die sie gebaut sind
    found: dict[tuple[int, ...], list[tuple[Route, int, Run, dict]]] = defaultdict(list)
    for case in cases:
        # Strecke inzwischen entfernt: auf keiner Route mehr, der Fall steht nur in der Einzelliste
        for route, pos in by_watch.get(case.watch_id, []):
            if any(case in c["_runs"] for *_, c in found[route.key]):
                continue
            chain = build_chain(tt, route, pos, case)
            if chain is not None:
                found[route.key].append((route, pos, case, chain))

    out: list[dict] = []
    for built in found.values():
        chains = [c for *_, c in built]
        for route, pos, anchor, chain in built:
            for v in first_line_variants(tt, route, pos, anchor, chain):
                # ✓ würde dasselbe übernehmen, oder derselbe erste Zug steht schon mit allen diesen
                # Verspätungen da
                if not any(
                    set(v["case_ids"]) == set(c["case_ids"])
                    or (c["_runs"][0] is v["_runs"][0] and set(v["case_ids"]) <= set(c["case_ids"]))
                    for c in chains
                ):
                    chains.append(v)
        out += chains
    for c in out:
        del c["_runs"]
    out.sort(key=lambda c: (c["planned_dep"], c["id"]))
    return out
