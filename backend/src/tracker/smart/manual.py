"""Von Hand eingetragene Fahrt: Schritt für Schritt, was man wirklich gefahren ist.

Für alles, was die App nicht kennt (andere Strecke, Ersatzbus). Je Schritt Linie, Start und Ziel, Zeiten
laut Fahrplan und die Verspätung bei der Ankunft. Daraus wird derselbe Schnappschuss wie bei jeder anderen
Reise, der Antrag sieht also gleich aus. Was der Nutzer nicht angibt (Zugnummer, Unternehmen, tatsächliche
Abfahrt), bleibt leer und wird nirgends ergänzt.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from tracker.claim import MIN_CASE_MIN
from tracker.clock import berlin, to_berlin
from tracker.model import delay_minutes

DAY = timedelta(days=1)
MAX_LEG = timedelta(hours=12)
LONG_DISTANCE = re.compile(r"^(ICE|IC|ECE|EC|TGV|RJX?|NJ|EN|FLX|WB)\s*\d*$", re.I)


class Invalid(Exception):
    """Mit dieser Angabe stimmt etwas nicht; der Text geht an den Nutzer"""


@dataclass(frozen=True)
class Step:
    line: str
    dep: time
    to: tuple[str, str]  # EVA, Name
    arr: time
    delay_min: int | None  # None: weiß der Nutzer nicht (nur unterwegs erlaubt)


def _near(clock: time, ref: datetime) -> datetime:
    """Die Uhrzeit, die am nächsten an `ref` liegt: über Mitternacht am Tag davor oder danach"""
    day = to_berlin(ref).date()
    options = [_at(day + n * DAY, clock) for n in (-1, 0, 1)]
    return min(options, key=lambda t: abs(t - ref))


def _at(day: date, clock: time) -> datetime:
    return berlin(day.year, day.month, day.day, clock.hour, clock.minute)


def journey(
    day: date, start: tuple[str, str], steps: list[Step], planned_arr: time | None, now: datetime
) -> dict:
    """`planned_arr`: ursprünglich geplante Ankunft am Ziel, falls man anders fuhr als geplant"""
    legs: list[dict] = []
    here, at = start, None  # wo man ist, und seit wann
    for i, s in enumerate(steps):
        line = " ".join(s.line.split())
        nr = f"Zug {i + 1}" if len(steps) > 1 else "Der Zug"
        if LONG_DISTANCE.match(line):
            raise Invalid(f"{line}: Im Fernverkehr gilt das Deutschlandticket nicht")
        if here[0] == s.to[0]:
            raise Invalid(f"{nr}: Start und Ziel sind gleich")
        dep = _at(day, s.dep) if at is None else _near(s.dep, at)
        arr = _at(to_berlin(dep).date(), s.arr)
        arr = arr if arr > dep else _at(to_berlin(dep).date() + DAY, s.arr)
        if arr - dep > MAX_LEG:
            raise Invalid(f"{nr}: Die Ankunft liegt vor der Abfahrt")
        real = None if s.delay_min is None else arr + timedelta(minutes=s.delay_min)
        if at is not None and (real or arr) <= at:
            raise Invalid(f"{nr} kommt an, bevor du in {here[1]} warst")
        legs.append(
            {
                "run_id": -(i + 1),
                "journey_id": None,
                "line": line,
                "train_number": "",
                "operator": None,
                "origin": here[1],
                "destination": s.to[1],
                "from_name": here[1],
                "to_name": s.to[1],
                "planned_dep": to_berlin(dep).isoformat(),
                "planned_arr": to_berlin(arr).isoformat(),
                "actual_dep": None,
                "actual_arr": to_berlin(real).isoformat() if real else None,
                "arr_delay_min": s.delay_min,
                "coupled": [],
                "through": False,
            }
        )
        here, at = s.to, real or arr
    if steps[-1].delay_min is None:
        raise Invalid("Wie viel zu spät warst du am Ziel?")
    if here[0] == start[0]:
        raise Invalid("Start und Ziel sind gleich")
    if at > now:
        raise Invalid("Diese Fahrt ist noch nicht vorbei")
    own_plan = _at(date.fromisoformat(legs[-1]["planned_arr"][:10]), steps[-1].arr)
    due = own_plan if planned_arr is None else _near(planned_arr, own_plan)
    if due <= datetime.fromisoformat(legs[0]["planned_dep"]):
        raise Invalid("Die geplante Ankunft liegt vor der Abfahrt")
    delay = delay_minutes(due, at)
    if delay < MIN_CASE_MIN:
        raise Invalid(f"Am Ziel {max(0, delay)} min zu spät, gezählt wird erst ab {MIN_CASE_MIN}")
    # Fuhr man anders als geplant, sind die geplanten Züge unbekannt: Im Antrag steht dann nur die Ankunft
    planned = [{**x, "cancelled": False} for x in legs] if due == own_plan else []
    return {
        "from_eva": start[0],
        "from_name": start[1],
        "to_eva": here[0],
        "to_name": here[1],
        "planned_dep": legs[0]["planned_dep"],
        "actual_dep": None,
        "planned_arr": to_berlin(due).isoformat(),
        "actual_arr": to_berlin(at).isoformat(),
        "arr_delay_min": delay,
        "cause_codes": [],
        "planned": planned,
        "legs": legs,
    }
