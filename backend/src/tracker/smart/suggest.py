"""Vorschläge für Strecken ohne Route (aus der Zeit, als man einzelne Strecken angelegt hat)."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from tracker import repo
from tracker.smart.journeys import edges_from, load_runs
from tracker.smart.routes import find_routes

MAX_STOPS = 7  # Start, Ziel und höchstens 5 Umstiege


def suggest_routes(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Mögliche Routen über alle Strecken, Hin- und Rückweg zusammengefasst. Nur solche mit mindestens
    einer Strecke, die noch zu keiner Route gehört."""
    watched = repo.watched_legs(conn, user_id)
    needed = repo.needed_legs(conn, user_id)
    if watched.keys() <= needed:
        return []
    ends = {r["stops"][i]["eva"] for r in repo.list_routes(conn, user_id) for i in (0, -1)}
    names = {}
    for w in watched.values():
        names |= {w["from_eva"]: w["from_name"], w["to_eva"]: w["to_name"]}

    edges = edges_from(conn, user_id, load_runs(conn, user_id, datetime(2000, 1, 1, tzinfo=UTC)))
    paths = {
        tuple([r.edges[0].from_eva, *(e.to_eva for e in r.edges)]): sum(r.key)
        for r in find_routes(edges, max_len=MAX_STOPS - 1)
    }
    found: dict[tuple[tuple[str, ...], bool], None] = {}
    # Von Hin- und Rückweg gewinnt der mit den kleineren ids: Die Hinrichtung wurde zuerst angelegt
    for path in sorted(paths, key=lambda p: (paths[p], p)):
        both = path[::-1] in paths
        if both and (path[::-1], True) in found:
            continue
        found[path, both] = None

    trimmed: list[tuple[tuple[str, ...], bool]] = []
    for path, both in found:
        open_legs = [
            i for i in range(len(path) - 1) if not needed.issuperset(repo.route_legs(path[i : i + 2], both))
        ]
        if not open_legs:
            continue
        # Endet schon eine Route dort, wo die offenen Strecken anfangen, ist das kein Umstieg:
        # Nach Reutlingen -> München bleibt von der Kette bis Nürnberg nur München -> Nürnberg
        first, last = open_legs[0], open_legs[-1] + 1
        lo = first if path[first] in ends else 0
        hi = last if path[last] in ends else len(path) - 1
        trimmed.append((path[lo : hi + 1], both))

    # Die längsten zuerst; was keine weitere offene Strecke abdeckt, wäre nur Lärm
    out: list[dict] = []
    covered = set(needed)
    for evas, both in sorted(trimmed, key=lambda t: -len(t[0])):
        legs = repo.route_legs(evas, both)
        if covered.issuperset(legs):
            continue
        covered.update(legs)
        out.append(repo.route_view([{"eva": e, "name": names[e]} for e in evas], both, watched))
    return out
