"""Simulierte Bahnwelt auf einer virtuellen Uhr.

Dieselbe Simulation treibt Unit-, Engine- und API-Tests sowie den Demo-Modus.
Modell: Jeder Zug hat pro Halt eine *wahre* Verspätung. Eine Tafel zeigt für bereits
passierte Halte den wahren Wert (REAL), für kommende Halte eine Prognose: die zuletzt
real gemessene Verspätung wird nach vorne fortgeschrieben (wie echte Prognosen auch).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from tracker.clock import Clock
from tracker.model import Coupled, Kind, StopEvent, StopRef, TimeType
from tracker.source.base import AuthError, SourceError


@dataclass(frozen=True)
class SimStation:
    eva: str
    name: str

    @property
    def ref(self) -> StopRef:
        return StopRef(self.eva, self.name)


@dataclass
class SimLine:
    name: str
    category: str
    stations: list[SimStation]
    offsets: list[int]  # Minuten ab Start, je Halt
    dwell: int = 1

    def reversed(self) -> SimLine:
        total = self.offsets[-1]
        return SimLine(
            self.name,
            self.category,
            list(reversed(self.stations)),
            [total - o for o in reversed(self.offsets)],
            self.dwell,
        )

    def station(self, name: str) -> SimStation:
        return next(s for s in self.stations if s.name == name)


@dataclass
class SimStop:
    station: SimStation
    planned_arr: datetime | None
    planned_dep: datetime | None

    @property
    def planned(self) -> datetime:
        return self.planned_arr or self.planned_dep  # type: ignore[return-value]


@dataclass
class SimTrain:
    line: SimLine
    number: str
    journey_id: str | None
    stops: list[SimStop]
    delays: list[int]  # wahre Verspätung je Halt (Minuten)
    cancelled: set[int] = field(default_factory=set)  # Indizes ausfallender Halte
    cancelled_arrivals: set[int] = field(default_factory=set)  # nur Ankunft gestrichen
    cancel_known_from: datetime | None = None
    pre_departure_delay: int = 0  # Prognose vor Abfahrt
    cause_codes: tuple[str, ...] = ()
    operator: str = "Sim-Bahn"
    coupled: list[tuple[SimTrain, str | None]] = field(default_factory=list)  # (Partner, Trennung)

    @property
    def origin(self) -> SimStation:
        return self.stops[0].station

    @property
    def destination(self) -> SimStation:
        return self.stops[-1].station

    def true_time(self, i: int) -> datetime:
        return self.stops[i].planned + timedelta(minutes=self.delays[i])

    def is_cancelled(self, i: int, now: datetime, kind: Kind = Kind.DEP) -> bool:
        known = self.cancel_known_from is None or now >= self.cancel_known_from
        return known and (i in self.cancelled or (kind is Kind.ARR and i in self.cancelled_arrivals))

    def view(self, i: int, now: datetime) -> tuple[int, TimeType]:
        """Verspätung und Zeittyp, wie eine Tafel sie zum Zeitpunkt `now` für Halt i zeigt."""
        if self.true_time(i) <= now:
            return self.delays[i], TimeType.REAL
        passed = [k for k in range(len(self.stops)) if self.true_time(k) <= now]
        forecast = self.delays[passed[-1]] if passed else self.pre_departure_delay
        return forecast, TimeType.PREVIEW


SIM_TYPES = {"ICE": "HIGH_SPEED_TRAIN", "IC": "INTERCITY_TRAIN", "EC": "INTERCITY_TRAIN", "S": "CITY_TRAIN"}

DelaySpec = Sequence[int] | Callable[[int, int], int] | int


class World:
    def __init__(self, clock: Clock, max_via: int = 99) -> None:
        self.clock = clock
        self.max_via = max_via
        self.trains: list[SimTrain] = []
        self.outages: list[tuple[datetime, datetime]] = []
        self.station_outages: dict[str, list[tuple[datetime, datetime]]] = {}
        self.auth_broken = False
        self.calls: list[tuple[datetime, str]] = []
        self._eva_counter = 9900000
        self._stations: dict[str, SimStation] = {}
        self._journey_counter = 0

    # --- Aufbau -------------------------------------------------------------
    def station(self, name: str, eva: str | None = None) -> SimStation:
        if name not in self._stations:
            if eva is None:
                self._eva_counter += 1
                eva = str(self._eva_counter)
            self._stations[name] = SimStation(eva, name)
        return self._stations[name]

    @property
    def stations(self) -> list[SimStation]:
        return list(self._stations.values())

    def line(self, name: str, stations: Sequence[str], minutes: Sequence[int], dwell: int = 1) -> SimLine:
        """`minutes`: Fahrzeit zwischen aufeinanderfolgenden Halten."""
        if len(minutes) != len(stations) - 1:
            raise ValueError("minutes braucht len(stations) - 1 Einträge")
        offsets = [0]
        for m in minutes:
            offsets.append(offsets[-1] + m + dwell)
        category = name.split()[0]
        return SimLine(name, category, [self.station(s) for s in stations], offsets, dwell)

    def train(
        self,
        line: SimLine,
        number: str,
        departs: datetime,
        delays: DelaySpec = 0,
        *,
        until: str | None = None,
        journey_id: str | None | bool = True,
        **kw,
    ) -> SimTrain:
        """Legt einen Zug an. `delays`: int (überall gleich), Liste je Halt oder f(i, n)."""
        stations = line.stations
        offsets = line.offsets
        if until is not None:
            cut = [s.name for s in stations].index(until) + 1
            stations, offsets = stations[:cut], offsets[:cut]
        stops = []
        for i, (st, off) in enumerate(zip(stations, offsets, strict=True)):
            base = departs + timedelta(minutes=off)
            arr = None if i == 0 else base - timedelta(minutes=line.dwell)
            dep = None if i == len(stations) - 1 else base
            stops.append(SimStop(st, arr, dep))
        n = len(stops)
        if isinstance(delays, int):
            dl = [delays] * n
        elif callable(delays):
            dl = [delays(i, n) for i in range(n)]
        else:
            dl = list(delays)
            if len(dl) != n:
                raise ValueError(f"delays braucht {n} Werte")
        if journey_id is True:
            self._journey_counter += 1
            jid: str | None = f"sim-{number}-{self._journey_counter}"
        else:
            jid = journey_id or None
        t = SimTrain(SimLine(line.name, line.category, stations, offsets), number, jid, stops, dl, **kw)
        self.trains.append(t)
        return t

    def schedule(
        self,
        line: SimLine,
        first: datetime,
        last: datetime,
        every: timedelta,
        number_start: int,
        delays: Callable[[int], DelaySpec] | DelaySpec = 0,
        number_step: int = 2,
    ) -> list[SimTrain]:
        """Taktfahrplan. `delays` darf eine Funktion der laufenden Nummer k sein."""
        out, t, k = [], first, 0
        while t <= last:
            spec = delays(k) if callable(delays) and not _is_stop_fn(delays) else delays
            out.append(self.train(line, str(number_start + k * number_step), t, spec))
            t += every
            k += 1
        return out

    def couple(self, a: SimTrain, b: SimTrain, split_at: str | None = None) -> None:
        """Flügelzug: `a` und `b` fahren gekuppelt (gleiche Halte und Zeiten) bis `split_at`."""
        a.coupled.append((b, split_at))
        b.coupled.append((a, split_at))

    def outage(self, start: datetime, end: datetime, eva: str | None = None) -> None:
        if eva is None:
            self.outages.append((start, end))
        else:
            self.station_outages.setdefault(eva, []).append((start, end))

    # --- Abfrage --------------------------------------------------------------
    def board(
        self, eva: str, start: datetime, minutes: int, kinds: tuple[Kind, ...] = (Kind.ARR, Kind.DEP)
    ) -> list[StopEvent]:
        now = self.clock.now()
        self.calls.append((now, eva))
        if self.auth_broken:
            raise AuthError("401 (sim)")
        for s, e in self.outages + self.station_outages.get(eva, []):
            if s <= now < e:
                raise SourceError("503 (sim)")
        end = start + timedelta(minutes=minutes)
        out: list[StopEvent] = []
        for tr in self.trains:
            for i, stop in enumerate(tr.stops):
                if stop.station.eva != eva:
                    continue
                delay, ttype = tr.view(i, now)
                for kind, planned in ((Kind.ARR, stop.planned_arr), (Kind.DEP, stop.planned_dep)):
                    if planned is None or kind not in kinds:
                        continue
                    actual = planned + timedelta(minutes=delay)
                    if not (start <= planned <= end or start <= actual <= end):
                        continue
                    if kind is Kind.DEP:
                        via_stops = tr.stops[i + 1 :][: self.max_via]
                    else:  # wie die echte API: bisheriger Laufweg, nächster Halt zuerst
                        via_stops = tr.stops[:i][::-1][: self.max_via]
                    out.append(
                        StopEvent(
                            eva=eva,
                            station_name=stop.station.name,
                            kind=kind,
                            line_name=tr.line.name,
                            category=tr.line.category,
                            train_number=tr.number,
                            journey_id=tr.journey_id,
                            origin=tr.origin.ref,
                            destination=tr.destination.ref,
                            planned=planned,
                            actual=actual,
                            time_type=ttype,
                            cancelled=tr.is_cancelled(i, now, kind),
                            via=tuple(s.station.ref for s in via_stops),
                            cause_codes=tr.cause_codes if delay else (),
                            operator=tr.operator,
                            transport_type=SIM_TYPES.get(tr.line.category, "REGIONAL_TRAIN"),
                            coupled=_coupled_at(tr, i, kind),
                        )
                    )
        out.sort(key=lambda e: e.actual or e.planned)
        return out


def _coupled_at(tr: SimTrain, i: int, kind: Kind) -> tuple[Coupled, ...]:
    """Wie die echte Tafel: gekuppelt bis zur Ankunft am Trennungsbahnhof, dort fahren beide einzeln ab."""
    out = []
    names = [s.station.name for s in tr.stops]
    for other, split in tr.coupled:
        k = names.index(split) if split else len(names)
        if i < k or (i == k and kind is Kind.ARR):
            sep = tr.stops[k].station.eva if split else None
            out.append(Coupled(other.journey_id, other.line.name, other.number, other.destination.ref, sep))
    return tuple(out)


def _is_stop_fn(f: Callable) -> bool:
    """Unterscheidet f(i, n) (Verspätung je Halt) von f(k) (Spezifikation je Zug)."""
    import inspect

    try:
        return len(inspect.signature(f).parameters) == 2
    except (TypeError, ValueError):
        return False


class SimSource:
    """Adapter: Simulation als Datenquelle (für Tests und Demo-Modus)."""

    def __init__(self, world: World) -> None:
        self.world = world

    def board(
        self, eva: str, start: datetime, minutes: int, kinds: tuple[Kind, ...] = (Kind.ARR, Kind.DEP)
    ) -> list[StopEvent]:
        return self.world.board(eva, start, minutes, kinds)
