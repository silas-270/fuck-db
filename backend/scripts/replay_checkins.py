# ruff: noqa: E501
"""Spielt das Einchecken mit echten Zugdaten nach: In jeden Zug, der am Start einer Route losfuhr, steigt je Weg
ein gedachter Fahrgast ein, checkt kurz nach der Abfahrt ein und fährt bis zum Ziel.

    uv run python scripts/replay_checkins.py kopie.db --from 2026-12-13 --to 2026-12-24 [--csv faelle.csv]

Braucht eine Kopie der Datenbank (wird nur gelesen). Der Code der App läuft unverändert, nur sieht er alle
`STEP` Minuten den damaligen Stand: Züge und Ankünfte jenseits der Tafel fehlen, Fahrten sind noch offen.
Grenze: Der Verlauf der Prognosen ist nicht gespeichert. Was auf der Tafel steht, hat hier schon den
endgültigen Wert; die Prognose ist also besser als in echt.
"""

from __future__ import annotations

import argparse
import csv
import os
import sqlite3
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

from tracker import repo
from tracker.claim import MIN_CASE_MIN
from tracker.clock import BERLIN, to_berlin
from tracker.db import dt, ts
from tracker.model import delay_minutes
from tracker.smart import checkins, live
from tracker.smart.journeys import Run, Timetable, Trip, load_runs, plan_trip

STEP = timedelta(minutes=5)
BOARD = timedelta(minutes=60)
WINDOW = timedelta(hours=30)  # ältere Fahrten sind abgeschlossen und ändern sich nicht mehr


class Past:
    """Arbeitskopie im Speicher, die immer den Stand von `now` zeigt"""

    def __init__(self, path: Path) -> None:
        self.full = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        self.full.row_factory = sqlite3.Row
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.full.backup(self.conn)
        self.conn.execute("DELETE FROM checkins")
        self.runs = [dict(r) for r in self.full.execute("SELECT * FROM runs WHERE planned_start IS NOT NULL")]
        self.stops: dict[int, list[dict]] = {}
        for s in self.full.execute("SELECT * FROM run_stops"):
            self.stops.setdefault(s["run_id"], []).append(dict(s))

    def _insert(self, table: str, rows: list[dict]) -> None:
        if rows:
            cols = list(rows[0])
            self.conn.executemany(
                f"INSERT INTO {table}({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                [tuple(r[c] for c in cols) for r in rows],
            )

    def show(self, now: datetime) -> None:
        lo, t = ts(now - WINDOW), ts(now)
        self.conn.execute(
            "DELETE FROM run_stops WHERE run_id IN (SELECT id FROM runs WHERE planned_start >= ?)", (lo,)
        )
        self.conn.execute("DELETE FROM runs WHERE planned_start >= ?", (lo,))
        runs, stops = [], []
        for r in self.runs:
            if r["planned_start"] < lo or r["first_seen_at"] > t:
                continue
            if r["closed_at"] and r["closed_at"] > t:
                r = r | {"state": "open", "close_reason": None, "closed_at": None}
            runs.append(r)
            for s in self.stops.get(r["id"], []):
                if dt(s["planned"]) > now + BOARD:
                    continue
                if s["time_type"] == "REAL" and s["actual"] and s["actual"] > t:
                    s = s | {"time_type": "PREVIEW"}
                stops.append(s)
        self._insert("runs", runs)
        self._insert("run_stops", stops)


def why(trip: Trip | None) -> str:
    """Was an dieser Fahrt nicht glatt lief"""
    if trip is None:
        return "Verbindung nicht mehr auffindbar"
    if any(r.dep_cancelled or r.arr_cancelled for r in trip.planned):
        return "Zug ausgefallen"
    if len(trip.actual) < len(trip.planned):
        return "kein Anschluss gefunden"
    if [r.id for r in trip.actual] != [r.id for r in trip.planned]:
        return "Anschluss verpasst"
    if not trip.actual[-1].arrived:
        return "keine Meldung vom Ziel"
    return "glatt" if checkins._clear(trip) else "Anschluss knapp"


def ride(tt: Timetable, trip: Trip, due: datetime, margin: timedelta) -> int | None:
    """Unabhängige Gegenprobe: immer den nächsten Zug nehmen, der beim Umstieg noch `margin` Zeit lässt.
    Verspätung gegen `due`, None ohne gemeldete Ankunft."""
    cur: Run = trip.first
    for e in trip.route.edges[1:]:
        t = tt.through(cur, e.watch_id)
        if t is None or not t.usable:
            near = tt.window(e.watch_id, cur.arr - timedelta(hours=4), cur.arr + timedelta(hours=3))
            t = min(
                (r for r in near if r.usable and r.dep >= cur.arr + margin), key=lambda r: r.dep, default=None
            )
        if t is None:
            return None
        cur = t
    return delay_minutes(due, cur.arr) if cur.arrived else None


def replay(path: Path, first: date, last: date) -> list[dict]:
    past = Past(path)
    conn = past.conn
    (user,) = conn.execute("SELECT DISTINCT user_id FROM routes").fetchone()
    lo = datetime.combine(first, datetime.min.time(), BERLIN)
    hi = datetime.combine(last + timedelta(days=1), datetime.min.time(), BERLIN)
    final = Timetable(load_runs(past.full, user, lo - timedelta(days=1)))
    routes = [r for r in live.saved_routes(conn, user, live.edges_from(conn, user, [])) if len(r.edges) > 1]
    ends = sorted({(r.edges[0].from_eva, r.edges[-1].to_eva) for r in routes})

    waiting = []  # (Zeitpunkt des Eincheckens, Zug, Route)
    for route in routes:
        for r in final.window(route.edges[0].watch_id, lo, hi):
            if r.serves and not r.dropped:
                waiting.append((max(r.dep, r.planned_dep) + timedelta(minutes=2), r, route))
    waiting.sort(key=lambda w: w[0])

    booked: list[dict] = []
    repo.confirm_journey = lambda conn, uid, j, now: booked.append(j)  # nur mitschreiben
    all_rows, checkins._rows = checkins._rows, lambda *a: []  # viele Fahrgäste auf einem Konto
    real_tt, cache = live.timetable, {}

    def timetable(conn, row, now):  # wie checkins._timetable, je Zeitpunkt nur einmal gerechnet
        key = (row["planned_dep"], now)
        if key not in cache:
            cache[key] = real_tt(conn, user, dt(row["planned_dep"]) - checkins.S.late_window, now)
        return cache[key]

    checkins._timetable = timetable
    loaded: dict[object, list[Run]] = {}

    def load(conn, uid, since, until=None):  # dieselben Tage braucht jeder Fahrgast; gilt nur für `now`
        if (since, until) not in loaded:
            if until is None or since < now - WINDOW:
                loaded[since, until] = load_runs(conn, uid, since, until)
            else:  # einmal breit laden, dann filtern
                if "recent" not in loaded:
                    loaded["recent"] = load_runs(conn, uid, now - WINDOW)
                loaded[since, until] = [r for r in loaded["recent"] if since <= r.planned_dep <= until]
        return loaded[since, until]

    live.load_runs = load
    real_assumed, guessed = live._assumed, {}

    def assumed(conn, uid, days, now, only=None):  # hängt nur an Tagen, Strecken und `now`
        if (key := (tuple(days), None if only is None else frozenset(only))) not in guessed:
            guessed[key] = real_assumed(conn, uid, days, now, only)
        return guessed[key]

    live._assumed = assumed
    out: list[dict] = []
    active: dict[int, dict] = {}
    now = lo
    while now < hi + timedelta(hours=20) and (waiting or active):
        now += STEP
        past.show(now)
        cache.clear()
        loaded.clear()
        guessed.clear()
        due = [w for w in waiting if w[0] <= now]
        waiting = waiting[len(due) :]
        if due:
            lists = {e: live.groups(conn, user, *e, now) for e in ends}
        for _, run, route in due:
            seen = lists[route.edges[0].from_eva, route.edges[-1].to_eva]
            truth = plan_trip(final, route, run)
            case = {
                "day": to_berlin(run.planned_dep).date().isoformat(),
                "dep": f"{to_berlin(run.planned_dep):%H:%M}",
                "way": " > ".join(route.stations),
                "line": run.line,
                "rows": len(seen),
                "listed": "",
                "result": "",
                "why": "",
                "delay": None,
                "plan_moved": None,
                "fast": None,
                "careful": None,
            }
            out.append(case)
            if run.dep_cancelled or run.arr_cancelled:
                case["result"] = "erster Zug fällt aus"
            pos, group = next(
                (
                    (i, g)
                    for i, g in enumerate(seen, 1)
                    if any(t.first.id == run.id and t.route.key == route.key for t in g.trips)
                ),
                (0, None),
            )
            if group is None:
                case["listed"] = "fehlt"
                case["why"] = (
                    "auch hinterher keine Verbindung"
                    if len(truth.planned) < len(route.edges)
                    else "nicht angeboten"
                )
                continue
            case["listed"] = (
                f"{pos}{' nachrangig' if group.minor else ''}{' mit Wegfrage' if len(group.trips) > 1 else ''}"
            )
            if case["result"]:
                continue
            trip = next(t for t in group.trips if t.first.id == run.id and t.route.key == route.key)
            case["_shown"], case["_plan"] = trip.planned[-1].planned_arr, truth
            active[checkins.check_in(conn, user, trip, now)] = case
        for cid, case in list(active.items()):
            row = checkins._get(conn, user, cid)
            trip = checkins._trip(conn, row, timetable(conn, row, now))
            booked.clear()
            if not checkins._advance(conn, row, now):
                continue
            del active[cid]
            case["why"] = why(trip)
            if trip is not None:
                case["delay"] = trip.delay_min if trip.complete else None
                # gegen den Plan, den die App damals kannte: Hinterher gilt ein Zug evtl. als dauerhaft gestrichen
                due_at = trip.planned[-1].planned_arr
                case["fast"] = ride(final, case["_plan"], due_at, timedelta())
                case["careful"] = ride(final, case["_plan"], due_at, checkins.S.min_transfer)
                case["plan_moved"] = delay_minutes(case["_shown"], trip.planned[-1].planned_arr)
            after = checkins._get(conn, user, cid)
            if booked:
                case["result"], case["delay"] = "eingetragen", booked[0]["arr_delay_min"]
            elif after is not None and after["state"] == "ask":
                case["result"] = "gefragt"
                case["choices"] = len(checkins._arrivals(conn, after, now)[1])
            else:
                case["result"] = "verworfen"
            conn.execute("DELETE FROM checkins WHERE id = ?", (cid,))
    for case in active.values():
        case["result"] = "nie fertig"
    checkins._rows = all_rows
    return out


def table(title: str, counts: Counter, total: int) -> None:
    print(f"\n{title}")
    for k, n in counts.most_common():
        print(f"  {n:5}  {n / total:6.1%}  {k}")


def report(cases: list[dict]) -> None:
    print(f"{len(cases)} Fahrgäste an {len({c['day'] for c in cases})} Tagen")
    table(
        "In der Auswahl",
        Counter(
            "fehlt: " + c["why"]
            if c["listed"] == "fehlt"
            else "nachrangig"
            if "nachrangig" in c["listed"]
            else "normal"
            for c in cases
        ),
        len(cases),
    )
    rode = [c for c in cases if c["result"] in ("eingetragen", "gefragt", "verworfen", "nie fertig")]
    if not rode:
        return
    table("Am Ziel", Counter(c["result"] for c in rode), len(rode))
    table("Was unterwegs los war", Counter(c["why"] for c in rode), len(rode))
    table("Ergebnis je Grund", Counter(f"{c['why']}: {c['result']}" for c in rode), len(rode))
    table(
        "Geplante Ankunft nach dem Einchecken verschoben",
        Counter("ja" if c["plan_moved"] else "nein" for c in rode),
        len(rode),
    )

    late = lambda d: d is not None and d >= MIN_CASE_MIN  # noqa: E731
    checks = {
        "eingetragen, aber beim schnellsten Umsteigen keine 20 min": [
            c for c in rode if c["result"] == "eingetragen" and not late(c["fast"])
        ],
        "verworfen, aber sicher 20 min zu spät": [
            c for c in rode if c["result"] == "verworfen" and late(c["fast"]) and late(c["careful"])
        ],
        "verworfen, aber vielleicht 20 min zu spät": [
            c for c in rode if c["result"] == "verworfen" and late(c["careful"]) and not late(c["fast"])
        ],
        "gefragt, ohne einen Zug zur Wahl": [
            c for c in rode if c["result"] == "gefragt" and not c["choices"]
        ],
    }
    for title, found in checks.items():
        print(f"\n{title}: {len(found)}")
        for c in found[:12]:
            print(
                "   ",
                c["day"],
                c["dep"],
                c["line"],
                c["way"],
                "|",
                c["why"],
                "| App",
                c["delay"],
                "| Gegenprobe",
                c["fast"],
                "/",
                c["careful"],
                "| Plan",
                c["plan_moved"],
            )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("db", type=Path)
    p.add_argument("--from", dest="first", type=date.fromisoformat, required=True)
    p.add_argument("--to", dest="last", type=date.fromisoformat, required=True)
    p.add_argument("--csv", type=Path)
    a = p.parse_args()
    days = [a.first + timedelta(days=n) for n in range((a.last - a.first).days + 1)]
    with ProcessPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) - 2)) as pool:  # Tage sind unabhängig
        cases = [c for part in pool.map(replay, [a.db] * len(days), days, days) for c in part]
    report(cases)
    if a.csv:
        cols = [
            "day",
            "dep",
            "way",
            "line",
            "rows",
            "listed",
            "result",
            "why",
            "delay",
            "plan_moved",
            "fast",
            "careful",
            "choices",
        ]
        with a.csv.open("w", newline="") as f:
            w = csv.DictWriter(f, cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(cases)


if __name__ == "__main__":
    main()
