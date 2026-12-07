"""Domänenobjekte. `StopEvent` ist die einzige Form, in der Echtzeitdaten in die Engine gelangen."""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class TimeType(StrEnum):
    SCHEDULE = "SCHEDULE"  # nur Fahrplan, keine Echtzeit
    PREVIEW = "PREVIEW"  # Prognose
    REAL = "REAL"  # tatsächlich gemeldet


class Kind(StrEnum):
    ARR = "arr"
    DEP = "dep"


@dataclass(frozen=True)
class StopRef:
    eva: str | None
    name: str


# Geprüft am 06.12.2026 an echten Tafeln (Stuttgart, Ulm, Frankfurt): ICE/ECE/RJ/RJX/TGV =
# HIGH_SPEED_TRAIN, IC/EC/NJ = INTERCITY_TRAIN, WESTbahn/FlixTrain/EuroNight = INTER_REGIONAL_TRAIN.
# Nahverkehr = REGIONAL_TRAIN (RE, RB, MEX, VIA, HLB, ARV, ALX …) bzw. CITY_TRAIN (S-Bahn).
LONG_DISTANCE_TYPES = frozenset({"HIGH_SPEED_TRAIN", "INTERCITY_TRAIN", "INTER_REGIONAL_TRAIN"})
# Zusätzlich nach Gattung (greift auch, wenn eine Antwort keinen oder einen unerwarteten Typ hat)
LONG_DISTANCE_CATEGORIES = frozenset(
    {"ICE", "IC", "EC", "ECE", "RJ", "RJX", "NJ", "EN", "TGV", "FLX", "ES", "EST", "THA", "WB", "IR"}
)


@dataclass(frozen=True)
class Coupled:
    """Angekuppelter Zugteil (Flügelzug), wie die Tafel ihn unter `travelsWith` meldet.

    Beispiel: MEX18 Tübingen–Osterburken fährt bis Bad Friedrichshall-Jagstfeld zusammen mit dem
    RB10a nach Mosbach-Neckarelz. Beide Teile stehen mit eigener journeyId auf der Tafel.
    """

    journey_id: str | None
    line_name: str
    train_number: str
    destination: StopRef | None = None
    separation_eva: str | None = None  # Trennung dort; None: gekuppelt bis zum Ende bzw. Vereinigung


@dataclass(frozen=True)
class StopEvent:
    """Ein Zug an einem Bahnhof (Ankunft oder Abfahrt), so wie eine Tafel ihn zeigt."""

    eva: str
    station_name: str
    kind: Kind
    line_name: str  # z. B. "MEX 18"
    category: str  # z. B. "MEX"
    train_number: str  # z. B. "19214"
    journey_id: str | None
    origin: StopRef
    destination: StopRef
    planned: datetime
    actual: datetime | None  # bestbekannte Zeit (Prognose oder Ist)
    time_type: TimeType
    cancelled: bool = False
    via: tuple[StopRef, ...] = ()
    cause_codes: tuple[str, ...] = ()
    operator: str | None = None
    transport_type: str | None = None  # z. B. REGIONAL_TRAIN, CITY_TRAIN, HIGH_SPEED_TRAIN
    coupled: tuple[Coupled, ...] = ()  # weitere Zugteile desselben Zugs (Flügelzug)

    @property
    def is_regional(self) -> bool:
        """Nahverkehr (Deutschlandticket). Fernverkehr (ICE, IC/EC, WESTbahn, FlixTrain …) zählt nicht."""
        if self.transport_type and self.transport_type.upper() in LONG_DISTANCE_TYPES:
            return False
        return self.category.upper().replace(" ", "") not in LONG_DISTANCE_CATEGORIES

    @property
    def delay_min(self) -> int | None:
        """Verspätung in ganzen Minuten (abgerundet). None ohne Echtzeit."""
        if self.actual is None or self.time_type is TimeType.SCHEDULE:
            return None
        return delay_minutes(self.planned, self.actual)


def coupled_through(ev: StopEvent, before_b: Collection[str]) -> list[Coupled]:
    """Zugteile, die mit `ev` bis B physisch derselbe Zug sind.

    `before_b`: EVAs von A bis zum Halt vor B. Trennen sich die Teile dort, sind es ab da zwei Züge;
    trennen sie sich erst in B oder dahinter, sitzt man auf A..B in einem einzigen Zug.
    """
    return [c for c in ev.coupled if c.separation_eva is None or c.separation_eva not in before_b]


def delay_minutes(planned: datetime, actual: datetime) -> int:
    """Ganze Minuten, abgerundet; verfrühte Züge zählen als 0."""
    seconds = (actual - planned).total_seconds()
    return max(0, math.floor(seconds / 60))


def norm(name: str) -> str:
    """Vergleichsschlüssel für Linien- und Bahnhofsnamen."""
    s = unicodedata.normalize("NFKC", name).casefold().strip()
    return " ".join(s.split())


def norm_line(name: str) -> str:
    """Linien: 'MEX 18' == 'MEX18' == 'mex18'."""
    return norm(name).replace(" ", "")


def same_stop(a: StopRef, eva: str, name: str) -> bool:
    return (a.eva is not None and a.eva == eva) or norm(a.name) == norm(name)


@dataclass
class Watch:
    """Teilstrecke Einstieg A (stops[0]) bis Ausstieg B (stops[-1]) in Fahrtrichtung.

    Linienunabhängig: Es zählt jeder Nahverkehrszug, der A und danach B bedient.
    `stops` sind alle Halte, die solche Züge zwischen A und B anfahren (Vereinigung).
    """

    id: int
    stops: list[StopRef]
    pair_id: int | None = None
    active: bool = True

    @property
    def start(self) -> StopRef:
        return self.stops[0]

    @property
    def end(self) -> StopRef:
        return self.stops[-1]

    @property
    def evas(self) -> list[str]:
        return [s.eva for s in self.stops if s.eva]

    def matches(self, ev: StopEvent) -> bool:
        """Nahverkehr, Halt auf der Teilstrecke und Fahrtrichtung A -> B.

        Abfahrt an X: B muss noch kommen (Via oder Ziel). Ankunft an X: A muss schon passiert sein
        (Via oder Start). So fällt die Gegenrichtung heraus und ein Zug, der nur einen der beiden
        Bahnhöfe bedient, ebenfalls.
        """
        if not ev.is_regional or ev.eva not in self.evas:
            return False
        a, b = self.start, self.end
        if ev.kind is Kind.DEP:
            if ev.eva == b.eva:
                return False
            return any(same_stop(r, b.eva or "", b.name) for r in (*ev.via, ev.destination))
        if ev.eva == a.eva:
            return False
        return any(same_stop(r, a.eva or "", a.name) for r in (ev.origin, *ev.via))
