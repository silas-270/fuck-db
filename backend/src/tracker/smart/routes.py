"""Mögliche Routen aus den Strecken, nur noch für Vorschläge (suggest.py); Routen legt der Nutzer an.

Modell: Bahnhöfe sind Knoten, jede überwachte Strecke (eine Richtung) ist eine Kante.

Eine Route ist ein Weg, der sich nicht verlängern lässt, ohne einen Bahnhof zweimal zu besuchen. Zwei Wege
mit gemeinsamem Anfang (Reutlingen → Wendlingen → Ulm, dann einmal direkt und einmal über Memmingen nach
München) teilen sich dieselben Kanten. Umwege fliegen raus: Ein Weg, der zwischen zwei seiner Bahnhöfe
länger braucht als `detour` × der schnellste Weg zwischen ihnen (Ulm → München → Memmingen statt direkt).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Edge:
    watch_id: int
    from_eva: str
    to_eva: str
    from_name: str
    to_name: str
    minutes: float | None = None  # typische Soll-Fahrzeit; None = noch keine Fahrt bekannt


@dataclass(frozen=True)
class Route:
    edges: tuple[Edge, ...]

    @property
    def key(self) -> tuple[int, ...]:
        return tuple(e.watch_id for e in self.edges)

    @property
    def stations(self) -> list[str]:
        return [self.edges[0].from_name, *(e.to_name for e in self.edges)]

    def position(self, watch_id: int) -> int | None:
        for i, e in enumerate(self.edges):
            if e.watch_id == watch_id:
                return i
        return None


def _duration(path: tuple[Edge, ...]) -> float | None:
    if any(e.minutes is None for e in path):
        return None
    return sum(e.minutes for e in path)  # type: ignore[misc]


def find_routes(
    edges: list[Edge], detour: float = 1.5, max_len: int = 8, max_paths: int = 5000
) -> list[Route]:
    out: dict[str, list[Edge]] = defaultdict(list)
    has_in: dict[str, list[Edge]] = defaultdict(list)
    for e in edges:
        if e.from_eva != e.to_eva:
            out[e.from_eva].append(e)
            has_in[e.to_eva].append(e)

    # alle einfachen Wege (das Netz eines Pendlers hat eine Handvoll Kanten)
    paths: list[tuple[Edge, ...]] = []
    stack: list[tuple[tuple[Edge, ...], frozenset[str]]] = [
        ((e,), frozenset((e.from_eva, e.to_eva))) for e in edges if e.from_eva != e.to_eva
    ]
    while stack:
        path, seen = stack.pop()
        paths.append(path)
        if len(paths) >= max_paths:
            log.warning("Routen: mehr als %d Wege, Suche abgebrochen", max_paths)
            break
        if len(path) >= max_len:
            continue
        for nxt in out[path[-1].to_eva]:
            if nxt.to_eva not in seen:
                stack.append(((*path, nxt), seen | {nxt.to_eva}))

    fastest: dict[tuple[str, str], float] = {}
    for p in paths:
        d = _duration(p)
        if d is not None:
            k = (p[0].from_eva, p[-1].to_eva)
            fastest[k] = min(fastest.get(k, d), d)

    def detour_free(p: tuple[Edge, ...]) -> bool:
        for i in range(len(p)):
            for j in range(i + 1, len(p) + 1):
                sub = p[i:j]
                d = _duration(sub)
                best = fastest.get((sub[0].from_eva, sub[-1].to_eva))
                if d is not None and best is not None and d > detour * best + 1e-9:
                    return False
        return True

    # Route = umwegfreier Weg ohne umwegfreie Verlängerung. Teilwege umwegfreier Wege sind selbst
    # umwegfrei, daher reicht der Blick auf eine Kante mehr an jedem Ende.
    good = {tuple(e.watch_id for e in p): p for p in paths if detour_free(p)}

    def extendable(p: tuple[Edge, ...]) -> bool:
        if len(p) >= max_len:
            return False
        ids = tuple(e.watch_id for e in p)
        return any(ids + (e.watch_id,) in good for e in out[p[-1].to_eva]) or any(
            (e.watch_id,) + ids in good for e in has_in[p[0].from_eva]
        )

    routes: dict[tuple[int, ...], Route] = {k: Route(p) for k, p in good.items() if not extendable(p)}
    # jede Strecke gehört zu mindestens einer Route, notfalls allein
    covered = {e.watch_id for r in routes.values() for e in r.edges}
    for e in edges:
        if e.watch_id not in covered:
            routes[(e.watch_id,)] = Route((e,))
    return sorted(routes.values(), key=lambda r: (r.stations, r.key))
