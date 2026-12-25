"""Alle SQL-Zugriffe an einer Stelle."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from tracker.claim import exclusion_hints, overlap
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
    """Strecke (beide Richtungen) beenden. Offene Fahrten werden sofort gelöscht,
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
            f"SELECT id FROM runs WHERE watch_id IN ({marks}) AND state = 'open'",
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
def _local(s: str | None) -> str | None:
    return to_berlin(dt(s)).isoformat() if s else None


def save_journey(conn: sqlite3.Connection, user_id: int, j: dict, now: datetime) -> bool:
    """Reise in die Prüfliste oder ihren Stand auffrischen; Verworfenes bleibt verworfen. True = neu."""
    data = json.dumps(j, ensure_ascii=False)
    new = conn.execute(
        "INSERT OR IGNORE INTO journeys(user_id, key, planned_dep, data, created_at) VALUES (?, ?, ?, ?, ?)",
        (user_id, j["id"], ts(datetime.fromisoformat(j["planned_dep"])), data, ts(now)),
    ).rowcount
    if not new:
        conn.execute(
            "UPDATE journeys SET data = ? WHERE user_id = ? AND key = ? AND rejected = 0 AND data <> ?",
            (data, user_id, j["id"], data),
        )
    return new > 0


def drop_open_journeys(conn: sqlite3.Connection, user_id: int, keys: Iterable[str]) -> None:
    """Reisen, die nach neuen Daten doch nicht (mehr) verspätet sind"""
    conn.executemany(
        "DELETE FROM journeys WHERE user_id = ? AND key = ? AND rejected = 0", [(user_id, k) for k in keys]
    )


def sent_months(conn: sqlite3.Connection, user_id: int) -> set[str]:
    return {
        r[0]
        for r in conn.execute(
            "SELECT month FROM claims WHERE user_id = ? AND sent_at IS NOT NULL", (user_id,)
        )
    }


def list_review(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Offene Reisen (Prüfliste), älteste zuerst. Was sich mit einer bestätigten überschneidet, ist
    entschieden: Man kann nur auf einer gewesen sein. Verschickte Monate sind abgeschlossen."""
    done = list_confirmed(conn, user_id)
    sent = sent_months(conn, user_id)
    out = []
    for r in conn.execute(
        "SELECT data FROM journeys WHERE user_id = ? AND rejected = 0 ORDER BY planned_dep, key", (user_id,)
    ):
        j = json.loads(r["data"])
        if j["planned_dep"][:7] in sent or any(overlap(j, c) for c in done):
            continue
        out.append({**j, "exclusion_hints": exclusion_hints(j["cause_codes"])})
    return out


class ClaimSent(Exception):
    """Monat schon beantragt: nichts mehr zu ändern"""


class DuplicateCase(Exception):
    """Zur selben Zeit ist schon eine Reise bestätigt: kein doppelter Antrag."""


def confirm_journey(conn: sqlite3.Connection, user_id: int, j: dict, now: datetime) -> int:
    """✓: Reise als ein Fall in den Monatsspeicher, mit geplanten und genutzten Zügen. Der Eintrag in
    `journeys` bleibt; wird die Reise wieder aus dem Monat gelöscht, steht sie erneut zur Prüfung."""
    month = j["planned_dep"][:7]
    if month in sent_months(conn, user_id):
        raise ClaimSent("Der Antrag für diesen Monat ist schon verschickt")
    if any(overlap(j, c) for c in list_confirmed(conn, user_id)):
        raise DuplicateCase("Für diese Zeit ist schon eine Reise bestätigt")
    legs = j["legs"]
    operators = list(dict.fromkeys(x["operator"] for x in legs if x["operator"]))
    row = {
        "user_id": user_id,
        "month": month,
        "confirmed_at": ts(now),
        "line": legs[0]["line"],
        "train_number": legs[0]["train_number"],
        "journey_id": legs[0]["journey_id"],
        "origin": legs[0]["origin"],
        "destination": legs[-1]["destination"],
        "operator": ", ".join(operators) or None,
        **{
            k: j[k]
            for k in ("from_eva", "from_name", "to_eva", "to_name", "planned_dep", "actual_dep",
                      "planned_arr", "actual_arr", "arr_delay_min")
        },
        "cause_codes": json.dumps(j["cause_codes"], ensure_ascii=False),
        "coupled": json.dumps(legs[0]["coupled"] if len(legs) == 1 else [], ensure_ascii=False),
        "legs": json.dumps(legs, ensure_ascii=False),
        "planned": json.dumps(j["planned"], ensure_ascii=False),
    }  # fmt: skip
    return conn.execute(
        f"INSERT INTO confirmed_cases({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
        tuple(row.values()),
    ).lastrowid


def reject_journey(conn: sqlite3.Connection, user_id: int, key: str) -> bool:
    """✗: nicht mitgefahren. Bleibt gemerkt, sonst käme die Reise beim nächsten Rechnen wieder."""
    return (
        conn.execute(
            "UPDATE journeys SET rejected = 1 WHERE user_id = ? AND key = ? AND rejected = 0", (user_id, key)
        ).rowcount
        > 0
    )


def legacy_confirmed(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Einzeln bestätigte Züge von früher, über die noch nicht neu entschieden ist (legs IS NULL)"""
    sent = sent_months(conn, user_id)
    return [c for c in list_confirmed(conn, user_id) if c["legs"] is None and c["month"] not in sent]


def replace_confirmed(conn: sqlite3.Connection, user_id: int, ids: list[int], j: dict, now: datetime) -> int:
    """Einzeln bestätigte Züge durch die ganze Reise ersetzen"""
    conn.executemany("DELETE FROM confirmed_cases WHERE id = ? AND user_id = ?", [(i, user_id) for i in ids])
    return confirm_journey(conn, user_id, j, now)


def keep_confirmed(conn: sqlite3.Connection, user_id: int, ids: list[int]) -> None:
    """Der einzelne Zug war die ganze Reise: so lassen und nicht wieder fragen"""
    conn.executemany(
        "UPDATE confirmed_cases SET legs = '[]' WHERE id = ? AND user_id = ?", [(i, user_id) for i in ids]
    )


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
        d["legs"] = None if d["legs"] is None else json.loads(d["legs"])
        d["planned"] = json.loads(d["planned"])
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
    """Geschlossene Fahrt: nur Abfahrt an A und Ankunft an B bleiben (Anschlüsse der
    Reisen), Zwischenhalte fliegen raus, damit 40 Tage Aufbewahrung klein bleiben.
    Den Verlauf der Prognosen räumt `purge` später auf."""
    conn.execute(
        "DELETE FROM run_stops WHERE run_id = ? AND NOT ("
        "(kind = 'dep' AND eva = (SELECT from_eva FROM runs WHERE id = ?)) OR "
        "(kind = 'arr' AND eva = (SELECT to_eva FROM runs WHERE id = ?)))",
        (run_id, run_id, run_id),
    )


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


def purge(conn: sqlite3.Connection, before: datetime, history_before: datetime) -> int:
    """Geschlossene Fahrten (vor `before`, bei entfernten Strecken sofort) und
    beendete Strecken löschen."""
    run_ids = [
        r["id"]
        for r in conn.execute(
            "SELECT id FROM runs WHERE state = 'closed' "
            "AND (closed_at < ? OR watch_id IN (SELECT id FROM watches WHERE active = 0))",
            (ts(before),),
        )
    ]
    _delete_runs(conn, run_ids)
    _delete_orphan_watches(conn)
    # Verlauf der Prognosen: nur zum Nachspielen echter Tage
    conn.execute("DELETE FROM stop_obs WHERE fetched_at < ?", (ts(history_before),))
    # Verworfene Reisen nur so lange merken, wie sie aus den Zugdaten wieder entstehen könnten
    conn.execute("DELETE FROM journeys WHERE rejected = 1 AND planned_dep < ?", (ts(before),))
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
        "(SELECT count(*) FROM confirmed_cases WHERE user_id = :u) AS confirmed",
        {"u": user_id},
    ).fetchone()
    return {
        "heartbeat": hb,
        "review": sum(not j.get("hint") for j in list_review(conn, user_id)),
        **dict(counts),
    }
