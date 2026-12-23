"""KI-Knopf: aus den Reisen der Prüfliste die auswählen, die vermutlich gefahren wurden.

Hier steht nur `recommend` selbst. Laden, Umwandeln und Speichern übernimmt der Wrapper `run` und web/app.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from tracker.claim import overlap


@dataclass(frozen=True)
class Ride:
    """Eine Reise, bestätigt oder vorgeschlagen. Zeiten sind deutsche Ortszeit, `planned_dep.weekday()`
    (0 = Montag) stimmt also direkt."""

    id: str
    from_eva: str
    from_name: str
    to_eva: str
    to_name: str
    planned_dep: datetime
    planned_arr: datetime
    actual_arr: datetime
    delay_min: int  # am Ziel
    lines: tuple[str, ...]  # genutzte Züge der Reihe nach, z. B. ("MEX18", "RE8")


def recommend(
    confirmed: list[Ride],
    proposed: list[Ride],
    *,
    day: int | None = None,
    target: int | None = None,
) -> list[Ride]:
    """Auswahl aus `proposed`, passend zu dem, was in diesem Monat schon bestätigt wurde.

    confirmed: bestätigte Reisen des Monats, älteste zuerst
    proposed:  offene Reisen des angezeigten Monats, älteste zuerst; auch mehrere zur selben Zeit
    day:       Tage im Monat, aus denen die Reisen stammen
    target:    Zielwert in Minuten
    Rückgabe:  Reisen aus `proposed`, die beste zuerst: Überschneiden sich zwei, bleibt nur die vordere.
    """
    from tracker.smart.planner import plan_trips

    by_id = {ride.id: ride for ride in proposed}
    try:
        plan = plan_trips(proposed, existing=confirmed, day=day, target=target)
    except (ValueError, OverflowError):
        return []
    return [by_id[ride.id] for ride in plan.trips if ride.id in by_id]


def run(
    confirmed: list[dict],
    proposed: list[dict],
    *,
    day: int | None = None,
    target: int | None = None,
) -> list[dict]:
    """Wrapper: `recommend` mit den Reisen aus der DB aufrufen, die Auswahl wieder als Reisen der Prüfliste,
    neueste zuerst. Was nicht in `proposed` steht oder sich mit einer schon gewählten Reise überschneidet,
    fällt weg."""
    by_id = {j["id"]: j for j in proposed}
    out: list[dict] = []
    known = [_ride(c) for c in confirmed if c["actual_arr"]]  # sehr alte Einträge können ohne sein
    for ride in recommend(known, [_ride(j) for j in proposed], day=day, target=target):
        j = by_id.get(ride.id)
        if j and not any(overlap(j, k) for k in out):
            out.append(j)
    return sorted(out, key=lambda j: j["planned_dep"], reverse=True)


def _ride(d: dict) -> Ride:
    # Früher einzeln bestätigte Züge haben keine `legs`, nur ihre Linie
    legs = [x for x in d["legs"] or [] if not x.get("through")]
    return Ride(
        id=str(d["id"]),
        from_eva=d["from_eva"],
        from_name=d["from_name"],
        to_eva=d["to_eva"],
        to_name=d["to_name"],
        planned_dep=datetime.fromisoformat(d["planned_dep"]),
        planned_arr=datetime.fromisoformat(d["planned_arr"]),
        actual_arr=datetime.fromisoformat(d["actual_arr"]),
        delay_min=d["arr_delay_min"],
        lines=tuple(x["line"] for x in legs) or (d["line"],),
    )
