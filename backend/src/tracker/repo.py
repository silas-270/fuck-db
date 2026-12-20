"""Alle SQL-Zugriffe an einer Stelle."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from tracker.claim import exclusion_hints
from tracker.clock import to_berlin
from tracker.db import dt, ts
from tracker.model import Coupled, StopEvent, StopRef, Watch, norm, norm_line


# --- Bahnhöfe ---------------------------------------------------------------
def upsert_stations(conn: sqlite3.Connection, rows: list[tuple[str, str]]) -> None:
    conn.executemany(
        "INSERT INTO stations(eva, name, name_norm) VALUES (?, ?, ?) "
        "ON CONFLICT(eva) DO UPDATE SET name = excluded.name, name_norm = excluded.name_norm",
        [(eva, name, norm(name)) for eva, name in rows],
    )


def search_stations(conn: sqlite3.Connection, q: str, limit: int = 15) -> list[sqlite3.Row]:
    qn = norm(q)
    if not qn:
        return []
    return conn.execute(
        "SELECT eva, name FROM stations WHERE name_norm LIKE ? "
        "ORDER BY (name_norm LIKE ?) DESC, length(name), name LIMIT ?",
        (f"%{qn}%", f"{qn}%", limit),
    ).fetchall()


def station_name(conn: sqlite3.Connection, eva: str) -> str | None:
    row = conn.execute("SELECT name FROM stations WHERE eva = ?", (eva,)).fetchone()
    return row["name"] if row else None


# --- Strecken (Watches) -------------------------------------------------------
Stop = tuple[str, str]  # (eva, name)


def add_watch(
    conn: sqlite3.Connection,
    user_id: int | None,
    stops: list[Stop],
    now: datetime,
    pair_id: int | None = None,
    lines: str = "",
) -> int:
    """Strecke anlegen; `stops` in Fahrtrichtung von A bis B. Hat der Nutzer sie schon, deren id."""
    if len(stops) < 2 or len({e for e, _ in stops}) != len(stops):
        raise ValueError("Strecke braucht mindestens zwei verschiedene Halte")
    (a_eva, a_name), (b_eva, b_name) = stops[0], stops[-1]
    row = conn.execute(
        "SELECT id FROM watches WHERE user_id = ? AND from_eva = ? AND to_eva = ? AND active = 1",
        (user_id, a_eva, b_eva),
    ).fetchone()
    if row:
        return row["id"]
    cur = conn.execute(
        "INSERT INTO watches(user_id, pair_id, lines, from_eva, from_name, to_eva, to_name, created_at, "
        "next_collect_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, pair_id, lines, a_eva, a_name, b_eva, b_name, ts(now), ts(now)),
    )
    wid = cur.lastrowid
    if pair_id is None:
        conn.execute("UPDATE watches SET pair_id = ? WHERE id = ?", (wid, wid))
    conn.executemany(
        "INSERT INTO watch_stops(watch_id, pos, eva, name) VALUES (?, ?, ?, ?)",
        [(wid, i, eva, name) for i, (eva, name) in enumerate(stops)],
    )
    return wid


def add_watches(
    conn: sqlite3.Connection, user_id: int | None, legs: list[tuple[list[Stop], str]], now: datetime
) -> list[int]:
    """Eine oder beide Richtungen anlegen: legs = [(Halte A..B, Linien-Info), ...]. Gemeinsame pair_id."""
    ids: list[int] = []
    pair: int | None = None
    for stops, lines in legs:
        wid = add_watch(conn, user_id, stops, now, pair_id=pair, lines=lines)
        ids.append(wid)
        if pair is None:
            pair = conn.execute("SELECT pair_id FROM watches WHERE id = ?", (wid,)).fetchone()["pair_id"]
    return ids


def remove_pair(conn: sqlite3.Connection, user_id: int, pair_id: int, now: datetime) -> bool:
    """Strecke (beide Richtungen) beenden. Offene Fahrten ohne Fall werden sofort gelöscht,
    der Rest räumt `purge` auf, sobald keine Fahrt mehr daran hängt."""
    ids = [
        r["id"]
        for r in conn.execute(
            "SELECT id FROM watches WHERE pair_id = ? AND user_id = ? AND active = 1", (pair_id, user_id)
        )
    ]
    end_watches(conn, ids)
    return bool(ids)


def end_watches(conn: sqlite3.Connection, ids: list[int]) -> None:
    marks = ",".join("?" * len(ids))
    conn.execute(f"UPDATE watches SET active = 0 WHERE id IN ({marks})", ids)
    run_ids = [
        r["id"]
        for r in conn.execute(
            f"SELECT id FROM runs WHERE watch_id IN ({marks}) AND state = 'open' "
            "AND id NOT IN (SELECT run_id FROM delay_cases)",
            ids,
        )
    ]
    _delete_runs(conn, run_ids)
    _delete_orphan_watches(conn)


# --- Routen -------------------------------------------------------------------
Leg = tuple[str, str]  # (from_eva, to_eva), eine Richtung


def route_legs(evas: Sequence[str], both: bool) -> list[Leg]:
    """Alle Abschnitte einer Route, je Abschnitt erst hin, dann zurück."""
    out: list[Leg] = []
    for a, b in zip(evas, evas[1:], strict=False):
        out += [(a, b), (b, a)] if both else [(a, b)]
    return out


def watched_legs(conn: sqlite3.Connection, user_id: int | None) -> dict[Leg, sqlite3.Row]:
    rows = conn.execute("SELECT * FROM watches WHERE active = 1 AND user_id IS ?", (user_id,))
    return {(r["from_eva"], r["to_eva"]): r for r in rows}


def list_routes(conn: sqlite3.Connection, user_id: int | None) -> list[dict]:
    """Routen mit Halten und den Linien je Abschnitt, nach Start und Ziel sortiert."""
    watched = watched_legs(conn, user_id)
    out = []
    for r in conn.execute("SELECT * FROM routes WHERE user_id IS ? ORDER BY id", (user_id,)).fetchall():
        stops = [
            dict(s)
            for s in conn.execute(
                "SELECT eva, name FROM route_stops WHERE route_id = ? ORDER BY pos", (r["id"],)
            )
        ]
        out.append({"id": r["id"], **route_view(stops, bool(r["both"]), watched)})
    out.sort(key=lambda r: (norm(r["stops"][0]["name"]), norm(r["stops"][-1]["name"]), r["id"]))
    return out


def route_view(stops: list[dict], both: bool, watched: dict[Leg, sqlite3.Row]) -> dict:
    lines = []
    for a, b in zip(stops, stops[1:], strict=False):
        ws = [watched[leg] for leg in route_legs([a["eva"], b["eva"]], both) if leg in watched]
        lines.append(sorted({x for w in ws for x in w["lines"].split(", ") if x}, key=norm_line))
    return {"stops": stops, "both": both, "lines": lines}


def add_route(
    conn: sqlite3.Connection,
    user_id: int | None,
    stops: list[Stop],
    both: bool,
    new: dict[Leg, tuple[list[Stop], str]],
    now: datetime,
) -> int:
    """Route anlegen, dazu die Strecken, die noch fehlen: `new` = Abschnitt -> (Halte A..B, Linien-Info).
    Hat der Nutzer die Route schon, deren id; aus „nur hin“ wird dabei bei Bedarf „hin und zurück“."""
    evas = [e for e, _ in stops]
    if len(evas) < 2 or len(set(evas)) != len(evas):
        raise ValueError("Route braucht mindestens zwei verschiedene Bahnhöfe")
    for a, b in route_legs(evas, both):
        watched = watched_legs(conn, user_id)
        if (a, b) not in watched:
            back = watched.get((b, a))
            leg_stops, lines = new[a, b]
            add_watch(conn, user_id, leg_stops, now, pair_id=back["pair_id"] if back else None, lines=lines)

    same, reverse = [], []
    for r in list_routes(conn, user_id):
        have = [s["eva"] for s in r["stops"]]
        if have == evas:
            same.append(r)
        elif have == evas[::-1] and (both or r["both"]):
            reverse.append(r)
    if known := same + reverse:
        keep, *rest = (r["id"] for r in known)
        if both:
            conn.execute("UPDATE routes SET both = 1 WHERE id = ?", (keep,))
            for rid in rest:  # „nur hin“ und „nur zurück“ gehen in einer Route auf
                conn.execute("DELETE FROM route_stops WHERE route_id = ?", (rid,))
                conn.execute("DELETE FROM routes WHERE id = ?", (rid,))
        return keep
    rid = conn.execute(
        "INSERT INTO routes(user_id, both, created_at) VALUES (?, ?, ?)", (user_id, int(both), ts(now))
    ).lastrowid
    conn.executemany(
        "INSERT INTO route_stops(route_id, pos, eva, name) VALUES (?, ?, ?, ?)",
        [(rid, i, eva, name) for i, (eva, name) in enumerate(stops)],
    )
    return rid


def needed_legs(conn: sqlite3.Connection, user_id: int | None) -> set[Leg]:
    """Abschnitte, die zu mindestens einer Route gehören"""
    return {
        leg
        for r in list_routes(conn, user_id)
        for leg in route_legs([s["eva"] for s in r["stops"]], r["both"])
    }


def end_unneeded(conn: sqlite3.Connection, user_id: int, legs: list[Leg]) -> None:
    """Strecken dieser Abschnitte beenden, soweit keine Route sie braucht."""
    needed, watched = needed_legs(conn, user_id), watched_legs(conn, user_id)
    end_watches(conn, [watched[leg]["id"] for leg in legs if leg in watched and leg not in needed])


def remove_route(conn: sqlite3.Connection, user_id: int, route_id: int) -> bool:
    route = next((r for r in list_routes(conn, user_id) if r["id"] == route_id), None)
    if route is None:
        return False
    conn.execute("DELETE FROM route_stops WHERE route_id = ?", (route_id,))
    conn.execute("DELETE FROM routes WHERE id = ?", (route_id,))
    end_unneeded(conn, user_id, route_legs([s["eva"] for s in route["stops"]], route["both"]))
    return True


def _watch(conn: sqlite3.Connection, r: sqlite3.Row) -> Watch:
    stops = [
        StopRef(s["eva"], s["name"])
        for s in conn.execute("SELECT eva, name FROM watch_stops WHERE watch_id = ? ORDER BY pos", (r["id"],))
    ]
    return Watch(r["id"], stops, r["pair_id"], bool(r["active"]))


def active_watches(conn: sqlite3.Connection) -> list[tuple[Watch, datetime]]:
    rows = conn.execute("SELECT * FROM watches WHERE active = 1 ORDER BY id").fetchall()
    return [(_watch(conn, r), dt(r["next_collect_at"])) for r in rows]


def list_watches(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Eine Zeile pro Paar: 'A ⇄ B' bei beiden Richtungen, sonst 'A → B'."""
    rows = conn.execute(
        "SELECT w.*, (SELECT count(*) FROM watch_stops s WHERE s.watch_id = w.id) AS n_stops, "
        "(SELECT count(*) FROM runs r WHERE r.watch_id = w.id AND r.state = 'open') AS n_open "
        "FROM watches w WHERE active = 1 AND user_id = ? ORDER BY id",
        (user_id,),
    ).fetchall()
    pairs: dict[int, list[sqlite3.Row]] = {}
    for r in rows:
        pairs.setdefault(r["pair_id"], []).append(r)
    out = []
    for pid, ws in pairs.items():
        first = ws[0]
        lines = sorted({x for w in ws for x in w["lines"].split(", ") if x}, key=norm_line)
        out.append(
            {
                "id": pid,
                "lines": lines,
                "from_name": first["from_name"],
                "to_name": first["to_name"],
                "from_eva": first["from_eva"],
                "to_eva": first["to_eva"],
                "both": len(ws) > 1,
                "watch_ids": [w["id"] for w in ws],
                "stops": first["n_stops"],
                "open_runs": sum(w["n_open"] for w in ws),
                "created_at": first["created_at"],
            }
        )
    out.sort(key=lambda p: (norm(p["from_name"]), norm(p["to_name"])))
    return out


def watch_stops(conn: sqlite3.Connection, watch_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT pos, eva, name FROM watch_stops WHERE watch_id = ? ORDER BY pos", (watch_id,)
    ).fetchall()


def set_next_collect(conn: sqlite3.Connection, watch_id: int, when: datetime) -> None:
    conn.execute("UPDATE watches SET next_collect_at = ? WHERE id = ?", (ts(when), watch_id))


# --- Fahrten ----------------------------------------------------------------
@dataclass
class RunRow:
    id: int
    watch_id: int
    state: str
    train_number: str
    from_eva: str
    to_eva: str
    planned_start: datetime | None
    planned_end: datetime | None
    end_delay_min: int | None
    end_type: str | None

    @classmethod
    def of(cls, r: sqlite3.Row) -> RunRow:
        return cls(
            r["id"],
            r["watch_id"],
            r["state"],
            r["train_number"],
            r["from_eva"],
            r["to_eva"],
            dt(r["planned_start"]),
            dt(r["planned_end"]),
            r["end_delay_min"],
            r["end_type"],
        )


def find_run(
    conn: sqlite3.Connection, watch_id: int, ev: StopEvent, window, partners: Sequence[str] = ()
) -> int | None:
    """Fahrt zu `ev`: über die eigene journeyId, sonst über die eines angekuppelten Zugteils
    (`partners`, Flügelzug: derselbe Zug bis B), zuletzt über Zugnummer und Zeit."""
    keys = (["j:" + ev.journey_id] if ev.journey_id else []) + ["j:" + p for p in partners]
    for key in keys:
        row = conn.execute(
            "SELECT id FROM runs WHERE watch_id = ? AND run_key = ?", (watch_id, key)
        ).fetchone()
        if row:
            return row["id"]
    # Fallback: gleiche Zugnummer, zeitlich passend
    lo, hi = ts(ev.planned - window), ts(ev.planned + window)
    row = conn.execute(
        "SELECT id FROM runs WHERE watch_id = ? AND train_number = ? "
        "AND planned_start <= ? AND planned_end >= ? ORDER BY planned_start DESC LIMIT 1",
        (watch_id, ev.train_number, hi, lo),
    ).fetchone()
    return row["id"] if row else None


def add_coupled(conn: sqlite3.Connection, run_id: int, ev: StopEvent, parts: Sequence[Coupled]) -> None:
    """Merkt sich die Zugteile, mit denen die Fahrt auf A..B gekuppelt ist (für Prüfliste und Antrag).

    `ev` kann selbst ein Partner sein (sein Eintrag hängt sich an die Fahrt des anderen Teils);
    der Teil, der die Fahrt angelegt hat, steht nicht in der Liste.
    """
    row = conn.execute("SELECT train_number, coupled FROM runs WHERE id = ?", (run_id,)).fetchone()
    known = json.loads(row["coupled"])
    have = {row["train_number"], *(c["train_number"] for c in known)}
    candidates = [(ev.line_name, ev.train_number, ev.destination.name)] + [
        (c.line_name, c.train_number, c.destination.name if c.destination else None) for c in parts
    ]
    added = False
    for line, number, dest in candidates:
        if number and number not in have:
            known.append({"line": line, "train_number": number, "destination": dest})
            have.add(number)
            added = True
    if added:
        conn.execute(
            "UPDATE runs SET coupled = ? WHERE id = ?", (json.dumps(known, ensure_ascii=False), run_id)
        )


def create_run(conn: sqlite3.Connection, w: Watch, ev: StopEvent, now: datetime) -> int:
    """Neue Fahrt; Linie und Zugnummer kommen vom Zug selbst (die Strecke ist linienunabhängig)."""
    key = "j:" + ev.journey_id if ev.journey_id else f"n:{ev.train_number}:{ts(ev.planned)}"
    cur = conn.execute(
        "INSERT INTO runs(watch_id, run_key, journey_id, line_name, train_number, origin, destination, "
        "operator, from_eva, from_name, to_eva, to_name, planned_start, planned_end, first_seen_at, "
        "last_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            w.id,
            key,
            ev.journey_id,
            ev.line_name,
            ev.train_number,
            ev.origin.name,
            ev.destination.name,
            ev.operator,
            w.start.eva,
            w.start.name,
            w.end.eva,
            w.end.name,
            ts(ev.planned),
            ts(ev.planned),
            ts(now),
            ts(now),
        ),
    )
    return cur.lastrowid


def upsert_stop(conn: sqlite3.Connection, run_id: int, ev: StopEvent, now: datetime) -> None:
    prev = conn.execute(
        "SELECT actual, time_type, cancelled FROM run_stops WHERE run_id = ? AND eva = ? AND kind = ?",
        (run_id, ev.eva, ev.kind.value),
    ).fetchone()
    new = (ts(ev.actual), ev.time_type.value, int(ev.cancelled))
    if prev is None or (prev["actual"], prev["time_type"], prev["cancelled"]) != new:
        conn.execute(
            "INSERT INTO stop_obs(run_id, eva, kind, actual, time_type, cancelled, fetched_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (run_id, ev.eva, ev.kind.value, *new, ts(now)),
        )
    conn.execute(
        "INSERT INTO run_stops(run_id, eva, station_name, kind, planned, actual, time_type, "
        "cancelled, delay_min, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(run_id, eva, kind) DO UPDATE SET planned = excluded.planned, "
        "actual = excluded.actual, time_type = excluded.time_type, cancelled = excluded.cancelled, "
        "delay_min = excluded.delay_min, updated_at = excluded.updated_at",
        (
            run_id,
            ev.eva,
            ev.station_name,
            ev.kind.value,
            ts(ev.planned),
            *new,
            ev.delay_min,
            ts(now),
        ),
    )
    codes = set(
        json.loads(
            conn.execute("SELECT cause_codes FROM runs WHERE id = ?", (run_id,)).fetchone()["cause_codes"]
        )
    )
    if ev.cause_codes and not set(ev.cause_codes) <= codes:
        codes |= set(ev.cause_codes)
        conn.execute("UPDATE runs SET cause_codes = ? WHERE id = ?", (json.dumps(sorted(codes)), run_id))
    conn.execute(
        "UPDATE runs SET last_seen_at = ?, operator = coalesce(operator, ?) WHERE id = ?",
        (ts(now), ev.operator, run_id),
    )


def run_stops(conn: sqlite3.Connection, run_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM run_stops WHERE run_id = ? ORDER BY planned, kind", (run_id,)
    ).fetchall()


def get_run(conn: sqlite3.Connection, run_id: int) -> RunRow:
    return RunRow.of(conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone())


def update_run(conn: sqlite3.Connection, run_id: int, **fields) -> None:
    conv = {k: (ts(v) if isinstance(v, datetime) else v) for k, v in fields.items()}
    cols = ", ".join(f"{k} = ?" for k in conv)
    conn.execute(f"UPDATE runs SET {cols} WHERE id = ?", (*conv.values(), run_id))


def open_runs(conn: sqlite3.Connection) -> list[RunRow]:
    return [RunRow.of(r) for r in conn.execute("SELECT * FROM runs WHERE state = 'open'")]


# --- Prüfliste und Monatsspeicher ---------------------------------------------
def create_case(conn: sqlite3.Connection, run_id: int, now: datetime) -> None:
    """Fall in die Prüfliste, außer derselbe Zug ist am Tag bestätigt (zweite Strecke, gleiche Fahrt)."""
    r = conn.execute(
        "SELECT r.train_number, r.coupled, r.planned_start, w.user_id FROM runs r "
        "JOIN watches w ON w.id = r.watch_id WHERE r.id = ?",
        (run_id,),
    ).fetchone()
    mine = {"train_number": r["train_number"], "coupled": json.loads(r["coupled"])}
    if confirmed_twin(conn, r["user_id"], {**mine, "planned_dep": _local(r["planned_start"])}) is not None:
        return
    conn.execute("INSERT OR IGNORE INTO delay_cases(run_id, created_at) VALUES (?, ?)", (run_id, ts(now)))


def _stop_details(conn: sqlite3.Connection, run_id: int, watch_id: int) -> list[dict]:
    """Halte der Teilstrecke in Fahrtrichtung mit Soll/Ist je Ankunft und Abfahrt."""
    rows: dict[str, dict[str, sqlite3.Row]] = {}
    for s in run_stops(conn, run_id):
        rows.setdefault(s["eva"], {})[s["kind"]] = s
    out = []
    for st in watch_stops(conn, watch_id):
        ev = rows.get(st["eva"], {})
        item: dict = {"eva": st["eva"], "name": st["name"]}
        for kind in ("arr", "dep"):
            r = ev.get(kind)
            item[kind] = (
                None
                if r is None
                else {
                    "planned": to_berlin(dt(r["planned"])).isoformat(),
                    "actual": to_berlin(dt(r["actual"])).isoformat() if r["actual"] else None,
                    "delay_min": r["delay_min"],
                    "type": r["time_type"],
                    "cancelled": bool(r["cancelled"]),
                }
            )
        out.append(item)
    if out:  # an A zählt nur die Abfahrt, an B nur die Ankunft
        out[0]["arr"] = None
        out[-1]["dep"] = None
    return out


def _local(s: str | None) -> str | None:
    return to_berlin(dt(s)).isoformat() if s else None


def _review_item(conn: sqlite3.Connection, r: sqlite3.Row) -> dict:
    stops = _stop_details(conn, r["id"], r["watch_id"])
    dep = stops[0]["dep"] if stops else None
    arr = stops[-1]["arr"] if stops else None
    return {
        "id": r["case_id"],
        "month": to_berlin(dt(r["planned_start"])).strftime("%Y-%m"),
        "service_date": r["service_date"],
        "line": r["line_name"],
        "train_number": r["train_number"],
        "journey_id": r["journey_id"],
        "origin": r["origin"],
        "destination": r["destination"],
        "operator": r["operator"],
        "from_eva": r["from_eva"],
        "from_name": r["from_name"],
        "to_eva": r["to_eva"],
        "to_name": r["to_name"],
        "planned_dep": _local(r["planned_start"]),
        "actual_dep": dep["actual"] if dep else None,
        "planned_arr": _local(r["planned_end"]),
        "actual_arr": arr["actual"] if arr else None,
        "arr_delay_min": r["end_delay_min"],
        "cause_codes": json.loads(r["cause_codes"]),
        "exclusion_hints": exclusion_hints(json.loads(r["cause_codes"])),
        "coupled": json.loads(r["coupled"]),
        "stops": stops,
    }


# Offene Fälle eines Nutzers (Parameter: user_id); Fahrten gehören über ihre Strecke einem Nutzer
_REVIEW_SQL = (
    "SELECT r.*, c.id AS case_id FROM delay_cases c JOIN runs r ON r.id = c.run_id "
    "JOIN watches w ON w.id = r.watch_id WHERE w.user_id = ?"
)


def list_review(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Offene Fälle (Prüfliste), älteste zuerst."""
    return [
        _review_item(conn, r) for r in conn.execute(_REVIEW_SQL + " ORDER BY r.planned_start", (user_id,))
    ]


def review_count(conn: sqlite3.Connection, user_id: int) -> int:
    return conn.execute(f"SELECT count(*) FROM ({_REVIEW_SQL})", (user_id,)).fetchone()[0]


class ClaimSent(Exception):
    """Monat schon beantragt: nichts mehr zu ändern"""


class DuplicateCase(Exception):
    """Derselbe Zug ist für den Tag schon bestätigt (zwei Strecken, ein Zug): kein doppelter Antrag."""


def _numbers(train_number: str, coupled: list[dict]) -> set[str]:
    return {train_number, *(p["train_number"] for p in coupled)}


def confirmed_twin(conn: sqlite3.Connection, user_id: int, c: dict) -> sqlite3.Row | None:
    """Bestätigter Fall des Nutzers mit demselben Zug (oder einem gekuppelten Teil) am selben Tag."""
    mine = _numbers(c["train_number"], c["coupled"])
    for r in conn.execute(
        "SELECT * FROM confirmed_cases WHERE user_id = ? AND substr(planned_dep, 1, 10) = ?",
        (user_id, c["planned_dep"][:10]),
    ):
        if _numbers(r["train_number"], json.loads(r["coupled"])) & mine:
            return r
    return None


def accept_case(conn: sqlite3.Connection, user_id: int, case_id: int, now: datetime) -> int | None:
    """✓: Schnappschuss in den Monatsspeicher, offenen Fall löschen. Gibt die neue id zurück.

    Ist derselbe Zug am selben Tag schon bestätigt, wird nichts gespeichert (DuplicateCase)."""
    r = conn.execute(_REVIEW_SQL + " AND c.id = ?", (user_id, case_id)).fetchone()
    if r is None:
        return None
    c = _review_item(conn, r)
    if (twin := confirmed_twin(conn, user_id, c)) is not None:
        raise DuplicateCase(
            f"{c['line']} am {to_berlin(dt(r['planned_start'])):%d.%m.} ist schon bestätigt "
            f"({twin['from_name']} → {twin['to_name']})"
        )
    cur = conn.execute(
        "INSERT INTO confirmed_cases(user_id, month, confirmed_at, line, train_number, journey_id, origin, "
        "destination, operator, from_eva, from_name, to_eva, to_name, planned_dep, actual_dep, "
        "planned_arr, actual_arr, arr_delay_min, cause_codes, stops, coupled) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            user_id,
            c["month"],
            ts(now),
            c["line"],
            c["train_number"],
            c["journey_id"],
            c["origin"],
            c["destination"],
            c["operator"],
            c["from_eva"],
            c["from_name"],
            c["to_eva"],
            c["to_name"],
            c["planned_dep"],
            c["actual_dep"],
            c["planned_arr"],
            c["actual_arr"],
            c["arr_delay_min"],
            json.dumps(c["cause_codes"], ensure_ascii=False),
            json.dumps(c["stops"], ensure_ascii=False),
            json.dumps(c["coupled"], ensure_ascii=False),
        ),
    )
    conn.execute("DELETE FROM delay_cases WHERE id = ?", (case_id,))
    # derselbe Zug auf einer anderen Strecke: ist jetzt erledigt, raus aus der Prüfliste
    mine = _numbers(c["train_number"], c["coupled"])
    for o in conn.execute(_REVIEW_SQL, (user_id,)).fetchall():
        same_day = _local(o["planned_start"])[:10] == c["planned_dep"][:10]
        if same_day and _numbers(o["train_number"], json.loads(o["coupled"])) & mine:
            conn.execute("DELETE FROM delay_cases WHERE id = ?", (o["case_id"],))
    return cur.lastrowid


def reject_case(conn: sqlite3.Connection, user_id: int, case_id: int) -> bool:
    """✗: Fall endgültig löschen."""
    mine = conn.execute(_REVIEW_SQL + " AND c.id = ?", (user_id, case_id)).fetchone()
    return mine is not None and conn.execute("DELETE FROM delay_cases WHERE id = ?", (case_id,)).rowcount > 0


def accept_cases(conn: sqlite3.Connection, user_id: int, case_ids: list[int], now: datetime) -> list[str]:
    """✓ für eine ganze Route: jeder offene Fall wird eine eigene Fahrt. Gibt den Monat je Fahrt zurück.

    Von hinten nach vorn: Bleibt man im selben Zug sitzen, zählt er nur einmal, und zwar mit der Ankunft
    am letzten Ausstieg (accept_case räumt den Abschnitt davor weg). Schon Erledigtes wird übergangen."""
    months = []
    for c in reversed(list_review(conn, user_id)):
        if c["id"] not in case_ids:
            continue
        try:
            if accept_case(conn, user_id, c["id"], now) is not None:
                months.append(c["month"])
        except DuplicateCase:
            reject_case(conn, user_id, c["id"])  # Zug ist schon bestätigt: nichts mehr zu entscheiden
    return months


def list_confirmed(conn: sqlite3.Connection, user_id: int, month: str | None = None) -> list[dict]:
    sql, args = "SELECT * FROM confirmed_cases WHERE user_id = ?", (user_id,)
    if month:
        sql, args = sql + " AND month = ?", (user_id, month)
    out = []
    for r in conn.execute(sql + " ORDER BY planned_dep", args):
        d = dict(r)
        d["cause_codes"] = json.loads(d["cause_codes"])
        d["exclusion_hints"] = exclusion_hints(d["cause_codes"])
        d["stops"] = json.loads(d["stops"])
        d["coupled"] = json.loads(d["coupled"])
        d["service_date"] = d["planned_dep"][:10]
        d["claimed"] = d.pop("claim_id") is not None
        del d["user_id"]
        out.append(d)
    return out


def delete_confirmed(conn: sqlite3.Connection, user_id: int, confirmed_id: int) -> bool:
    """Bestätigte Fahrt endgültig aus dem Monat löschen (Papierkorb). Ist der Antrag schon verschickt,
    bleibt die Liste, wie die Bahn sie bekommen hat (ClaimSent)."""
    r = conn.execute(
        "SELECT c.month, a.sent_at FROM confirmed_cases c "
        "LEFT JOIN claims a ON a.user_id = c.user_id AND a.month = c.month "
        "WHERE c.id = ? AND c.user_id = ?",
        (confirmed_id, user_id),
    ).fetchone()
    if r is None:
        return False
    if r["sent_at"]:
        raise ClaimSent("Der Antrag für diesen Monat ist schon verschickt")
    conn.execute("DELETE FROM confirmed_cases WHERE id = ?", (confirmed_id,))
    return True


def confirmed_months(conn: sqlite3.Connection, user_id: int) -> list[str]:
    return [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT month FROM confirmed_cases WHERE user_id = ? ORDER BY month", (user_id,)
        )
    ]


# --- Anträge ----------------------------------------------------------------
def get_claim(conn: sqlite3.Connection, user_id: int, month: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM claims WHERE user_id = ? AND month = ?", (user_id, month)).fetchone()


def prepare_claim(conn: sqlite3.Connection, user_id: int, month: str, reason: str, now: datetime) -> None:
    """Antrag als vorbereitet markieren; bei Monatsende wird aus 'cap' 'month_end' (endgültige Fassung)."""
    conn.execute(
        "INSERT INTO claims(user_id, month, reason, prepared_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(user_id, month) DO UPDATE SET reason = excluded.reason, "
        "prepared_at = excluded.prepared_at "
        "WHERE claims.sent_at IS NULL AND claims.reason <> excluded.reason",
        (user_id, month, reason, ts(now)),
    )


def mark_claim_sent(conn: sqlite3.Connection, user_id: int, month: str, when: datetime | None) -> bool:
    """Versand vermerken (when) oder zurücknehmen (None, Versand gescheitert). Mehr wird nicht gespeichert.
    Beim Vermerken False, wenn schon versendet: schützt vor doppeltem Versand."""
    if when is None:
        conn.execute("UPDATE claims SET sent_at = NULL WHERE user_id = ? AND month = ?", (user_id, month))
        return True
    return (
        conn.execute(
            "UPDATE claims SET sent_at = ? WHERE user_id = ? AND month = ? AND sent_at IS NULL",
            (ts(when), user_id, month),
        ).rowcount
        > 0
    )


def drop_claim(conn: sqlite3.Connection, user_id: int, month: str) -> None:
    """Vorbereiteten (nicht gesendeten) Antrag verwerfen, z. B. wenn er nach ✗ nicht mehr reicht."""
    conn.execute("DELETE FROM claims WHERE user_id = ? AND month = ? AND sent_at IS NULL", (user_id, month))


# --- Rechnungen ------------------------------------------------------------
def receipt_prices(conn: sqlite3.Connection, user_id: int) -> dict[str, int]:
    return {
        r["month"]: r["price_cents"]
        for r in conn.execute("SELECT month, price_cents FROM receipts WHERE user_id = ?", (user_id,))
    }


def receipt_info(conn: sqlite3.Connection, user_id: int, month: str) -> dict | None:
    r = conn.execute(
        "SELECT month, price_cents, filename, content_type, length(data) AS size, uploaded_at "
        "FROM receipts WHERE user_id = ? AND month = ?",
        (user_id, month),
    ).fetchone()
    return dict(r) if r else None


def receipt_file(conn: sqlite3.Connection, user_id: int, month: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT filename, content_type, data FROM receipts WHERE user_id = ? AND month = ?", (user_id, month)
    ).fetchone()


def save_receipt(
    conn: sqlite3.Connection,
    user_id: int,
    month: str,
    price_cents: int,
    filename: str,
    content_type: str,
    data: bytes,
    now: datetime,
) -> None:
    conn.execute(
        "INSERT INTO receipts(user_id, month, price_cents, filename, content_type, data, uploaded_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(user_id, month) DO UPDATE SET "
        "price_cents = excluded.price_cents, "
        "filename = excluded.filename, content_type = excluded.content_type, data = excluded.data, "
        "uploaded_at = excluded.uploaded_at",
        (user_id, month, price_cents, filename, content_type, data, ts(now)),
    )


def set_receipt_price(conn: sqlite3.Connection, user_id: int, month: str, price_cents: int) -> bool:
    return (
        conn.execute(
            "UPDATE receipts SET price_cents = ? WHERE user_id = ? AND month = ?",
            (price_cents, user_id, month),
        ).rowcount
        > 0
    )


def delete_receipt(conn: sqlite3.Connection, user_id: int, month: str) -> bool:
    return conn.execute("DELETE FROM receipts WHERE user_id = ? AND month = ?", (user_id, month)).rowcount > 0


# --- Aufräumen --------------------------------------------------------------
def trim_run(conn: sqlite3.Connection, run_id: int) -> None:
    """Geschlossene Fahrt ohne Fall: nur Abfahrt an A und Ankunft an B bleiben (Anschlüsse im smarten
    Modus), Zwischenhalte und Verlauf fliegen raus, damit 40 Tage Aufbewahrung klein bleiben."""
    conn.execute(
        "DELETE FROM run_stops WHERE run_id = ? AND NOT ("
        "(kind = 'dep' AND eva = (SELECT from_eva FROM runs WHERE id = ?)) OR "
        "(kind = 'arr' AND eva = (SELECT to_eva FROM runs WHERE id = ?)))",
        (run_id, run_id, run_id),
    )
    conn.execute("DELETE FROM stop_obs WHERE run_id = ?", (run_id,))


def _delete_runs(conn: sqlite3.Connection, run_ids: list[int]) -> None:
    for i in range(0, len(run_ids), 500):
        chunk = run_ids[i : i + 500]
        marks = ",".join("?" * len(chunk))
        for table in ("stop_obs", "run_stops"):
            conn.execute(f"DELETE FROM {table} WHERE run_id IN ({marks})", chunk)
        conn.execute(f"DELETE FROM runs WHERE id IN ({marks})", chunk)


def _delete_orphan_watches(conn: sqlite3.Connection) -> None:
    dead = "SELECT id FROM watches WHERE active = 0 AND id NOT IN (SELECT watch_id FROM runs)"
    conn.execute(f"DELETE FROM watch_stops WHERE watch_id IN ({dead})")
    conn.execute(f"DELETE FROM watches WHERE id IN ({dead})")


def purge(conn: sqlite3.Connection, before: datetime) -> int:
    """Geschlossene Fahrten ohne offenen Fall (vor `before`, bei entfernten Strecken sofort) und
    beendete Strecken löschen."""
    run_ids = [
        r["id"]
        for r in conn.execute(
            "SELECT id FROM runs WHERE state = 'closed' "
            "AND (closed_at < ? OR watch_id IN (SELECT id FROM watches WHERE active = 0)) "
            "AND id NOT IN (SELECT run_id FROM delay_cases)",
            (ts(before),),
        )
    ]
    _delete_runs(conn, run_ids)
    _delete_orphan_watches(conn)
    return len(run_ids)


# --- Status -----------------------------------------------------------------
def heartbeat_ok(conn: sqlite3.Connection, job: str, now: datetime) -> None:
    conn.execute(
        "INSERT INTO heartbeat(job, last_ok_at) VALUES (?, ?) "
        "ON CONFLICT(job) DO UPDATE SET last_ok_at = excluded.last_ok_at",
        (job, ts(now)),
    )


def heartbeat_error(conn: sqlite3.Connection, job: str, err: str, now: datetime) -> None:
    conn.execute(
        "INSERT INTO heartbeat(job, last_error, last_error_at) VALUES (?, ?, ?) "
        "ON CONFLICT(job) DO UPDATE SET last_error = excluded.last_error, "
        "last_error_at = excluded.last_error_at",
        (job, err[:500], ts(now)),
    )


def status(conn: sqlite3.Connection, user_id: int | None = None) -> dict:
    """Heartbeat (für alle gleich) und Zähler des Nutzers; ohne Nutzer nur der Heartbeat."""
    hb = {r["job"]: dict(r) for r in conn.execute("SELECT * FROM heartbeat")}
    if user_id is None:
        return {"heartbeat": hb}
    mine = "SELECT id FROM watches WHERE user_id = :u"
    counts = conn.execute(
        "SELECT (SELECT count(DISTINCT pair_id) FROM watches WHERE active = 1 AND user_id = :u) AS watches, "
        f"(SELECT count(*) FROM runs WHERE state = 'open' AND watch_id IN ({mine})) AS open_runs, "
        "(SELECT count(*) FROM delay_cases WHERE run_id IN "
        f"(SELECT id FROM runs WHERE watch_id IN ({mine}))) AS review, "
        "(SELECT count(*) FROM confirmed_cases WHERE user_id = :u) AS confirmed",
        {"u": user_id},
    ).fetchone()
    return {"heartbeat": hb, **dict(counts)}
