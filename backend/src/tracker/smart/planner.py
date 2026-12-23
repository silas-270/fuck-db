"""Draws a believable travel plan worth about TARGET_SCORE points.

There are no rules about weekends or commuting. Every stay follows the same law (short ones are
not worth it, long ones level off), working hours are best spent at home and travelling costs
energy. Plans are drawn at random, realistic ones exponentially more often. Several are drawn,
and one that does not keep repeating itself is picked from them.

Trips that are already settled can be handed over as well, the plan is then built around them."""

import heapq
import math
import random
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

from tracker.smart.recommend import Ride

TARGET_SCORE = 500
TARGET_TOLERANCE = 0.02  # free of cost, further away every point costs a little realism
MAX_TRIPS_PER_DAY = 2
TRANSFER = timedelta(minutes=10)
GET_READY = timedelta(hours=1)  # from getting up to departure
GET_HOME = timedelta(minutes=30)  # from arrival to bed
POOL = 200  # plans drawn before one is picked

# What makes a plan realistic. A plan that is one point better is drawn e times as often.
STAY = 15.0  # most a single stay can be worth
SETTLE = 8.0  # free hours below which a stay was not worth it
WORK = 2.0  # cost per working hour not spent at home
TRAVEL = 3.0  # cost of a three hour ride
BEND = 0.3  # below 1, a ride twice as long is less than twice as bad
SLEEP = 20.0  # cost per hour of sleep lost to a trip
SPREAD = 100.0  # cost of a single trip that is worth the whole target, half of it costs a quarter
HABIT = 4.0  # cost of going back to a place right after the last visit
HABIT_DAYS = 10  # how quickly a visit is forgotten
TASTE = 3.0  # how much places differ in appeal, in points per stay


@dataclass
class Plan:
    home: str | None  # None if there is no plan
    trips: list[Ride]  # without the existing ones
    realism: float  # of the whole plan, including existing trips
    score: int  # of the whole plan, including existing trips


class Clock:
    """Running totals of free, working and sleeping hours."""

    def __init__(self, start, end):
        self.start, self.end = start, end
        rows = [(0.0, 0.0, 0.0)]
        for h in range(math.ceil((end - start) / timedelta(hours=1))):
            t = start + timedelta(hours=h)
            work = t.weekday() < 5 and 9 <= t.hour < 17
            awake = 7 <= t.hour < 23
            a, b, c = rows[-1]
            rows.append((a + (awake and not work), b + work, c + (t.hour < 6)))
        self.totals = np.array(rows)

    def at(self, t):
        x = (t - self.start).total_seconds() / 3600
        i = int(x)
        return self.totals[i] + ((x - i) * (self.totals[i + 1] - self.totals[i]) if x > i else 0.0)


def stay_value(free, home_at_last=False):
    """What a stay with this many free hours is worth. Rises steeply, then levels off (concave)."""
    if home_at_last:  # goes on after the plan. A visit has to be worth it before the plan ends.
        return STAY * free / (free + SETTLE)
    return STAY * (1 - SETTLE / (free + 1))


def ride_value(trip: Ride, clock, target: int):
    departure, arrival = trip.planned_dep, trip.planned_arr
    hours = (arrival - departure).total_seconds() / 3600
    up, bed = max(departure - GET_READY, clock.start), min(arrival + GET_HOME, clock.end)
    lost_sleep = clock.at(bed)[2] - clock.at(up)[2]
    lost_work = clock.at(arrival)[1] - clock.at(departure)[1]
    concentration = min(1, trip.delay_min / target) ** 2
    return -TRAVEL * (hours / 3) ** BEND - SLEEP * lost_sleep - SPREAD * concentration - WORK * lost_work


def habit_cost(chain, home):
    """How much a plan repeats itself: every earlier visit to the same place counts, recent ones most."""
    visits, cost = [], 0.0
    for trip in chain:
        place, t = trip.to_eva, trip.planned_arr
        if place != home:
            cost += sum(
                math.exp(-(t - then) / timedelta(days=HABIT_DAYS)) for p, then in visits if p == place
            )
            visits.append((place, t))
    return HABIT * cost


def realism(chain, clock, home, appeal, target):
    """Value of a whole chain, without the cost of habit."""
    total, place, since = STAY + appeal[home], home, None  # the first stay began long before the plan
    for trip in [*chain, None]:
        now = clock.at(trip.planned_dep if trip else clock.end)
        if since is not None:
            free, work = now[:2] - since[:2]
            total += stay_value(free, home_at_last=trip is None and place == home) + appeal[place]
            total -= WORK * work if place != home else 0
        if trip:
            total += ride_value(trip, clock, target)
            place, since = trip.to_eva, clock.at(trip.planned_arr)
    return float(total)


class Sampler:
    """All chains of trips from one home at once, each weighted by exp(realism).
    Every chain contains all `existing` trips. None of the other trips may overlap with them."""

    def __init__(self, trips, existing, clock, home, appeal, size, target):
        self.home, self.appeal = home, appeal
        steps = sorted(
            [(t, False) for t in trips] + [(t, True) for t in existing], key=lambda s: s[0].planned_dep
        )
        n = Counter(t.to_eva for t, _ in steps)
        places = set(n) | {t.from_eva for t, _ in steps} | {home}
        # per place: one row per way of having arrived, columns are the score so far
        self.mass = {p: np.zeros((n[p] * (MAX_TRIPS_PER_DAY + 1) + (p == home), size)) for p in places}
        self.arrived = {p: np.zeros((len(m), 2)) for p, m in self.mass.items()}  # free, work hours at arrival
        self.day = {p: np.full(len(m), -1) for p, m in self.mass.items()}
        self.count = {p: np.zeros(len(m), int) for p, m in self.mass.items()}
        self.node = {p: [] for p in places}
        self.nodes = []
        self.alive = dict.fromkeys(places, 0)  # rows before this one missed an existing trip
        self.mass[home][0, 0] = 1.0
        self.node[home].append(None)
        way = []
        for trip, fixed in steps:
            o, dep, arr, score = trip.from_eva, trip.planned_dep, trip.planned_arr, trip.delay_min
            self.arrive(way, dep)
            # An existing trip is part of every chain, so its cost makes no difference.
            ride = 0.0 if fixed else ride_value(trip, clock, target)
            k = len(self.node[o])
            weight = self.stay_weight(o, clock.at(dep))
            today = np.where(self.day[o][:k] == dep.toordinal(), self.count[o][:k], 0)
            # Existing trips always take place, the others have to leave room for those later that day.
            later = sum(t.planned_dep.date() == dep.date() and t.planned_dep > dep for t in existing)
            for c in range(MAX_TRIPS_PER_DAY + 1 if fixed else MAX_TRIPS_PER_DAY - later):
                rows = weight * (today == c)
                if not rows.any():
                    continue
                before = rows @ self.mass[o][:k]
                after = np.zeros(size)
                after[score:] = before[: size - score] * math.exp(ride)
                if not after.any():
                    continue
                ready = arr if fixed else arr + TRANSFER
                count = min(c + 1, MAX_TRIPS_PER_DAY)
                heapq.heappush(
                    way, (ready, len(self.nodes), after, clock.at(arr)[:2], dep.toordinal(), count)
                )
                self.nodes.append((trip, rows))
            if fixed:
                self.alive = {p: len(nodes) for p, nodes in self.node.items()}
        self.arrive(way)
        self.final = {}
        for p in places:
            weight = self.stay_weight(p, clock.at(clock.end), last=True)
            if p == home:
                weight[0] = 0.0  # never having travelled is no plan
            self.final[p] = weight[:, None] * self.mass[p][: len(weight)]
        self.by_score = sum(f.sum(axis=0) for f in self.final.values())

    def arrive(self, way, t=None):
        """Everyone on the way who can continue by the time t reaches their destination."""
        while way and (t is None or way[0][0] <= t):
            _, node, after, arrived, day, count = heapq.heappop(way)
            p = self.nodes[node][0].to_eva
            k = len(self.node[p])
            self.mass[p][k], self.arrived[p][k], self.day[p][k], self.count[p][k] = after, arrived, day, count
            self.node[p].append(node)

    def stay_weight(self, place, now, last=False):
        """Weight of staying at a place until now, for every way of having arrived there."""
        free, work = (now[:2] - self.arrived[place][: len(self.node[place])]).T
        value = stay_value(free, home_at_last=last and place == self.home)
        if place == self.home and not last:
            value[0] = STAY  # began long before the plan
        value = value + self.appeal[place]
        if place != self.home:
            value = value - WORK * work
        weight = np.exp(value)
        weight[: self.alive[place]] = 0.0
        return weight

    def draw(self, rng, score):
        """Walk backwards from the end, picking every step in proportion to its weight."""
        options = [
            (p, r, f[r, score]) for p, f in self.final.items() for r in range(len(f)) if f[r, score] > 0
        ]
        place, row, _ = rng.choices(options, [o[2] for o in options])[0]
        chain = []
        while (node := self.node[place][row]) is not None:
            trip, rows = self.nodes[node]
            chain.append(trip)
            place, score = trip.from_eva, score - trip.delay_min
            row = rng.choices(range(len(rows)), rows * self.mass[place][: len(rows), score])[0]
        return chain[::-1]


def check(trips, existing, start, end):
    if end <= start:
        raise ValueError("end must be after start")
    for trip in [*trips, *existing]:
        if trip.planned_arr <= trip.planned_dep:
            raise ValueError(f"arrival must be after departure: {trip}")
        if trip.from_eva == trip.to_eva:
            raise ValueError(f"origin and destination must differ: {trip}")
        if not isinstance(trip.delay_min, int) or trip.delay_min < 0:
            raise ValueError(f"delay_min must be a whole number from 0: {trip}")
    for trip in existing:
        if trip.planned_dep < start or trip.planned_arr > end:
            raise ValueError(f"existing trip is outside of the planned time: {trip}")
    for one, two in zip(existing, existing[1:], strict=False):
        if two.planned_dep < one.planned_arr:
            raise ValueError(f"existing trips overlap: {one} and {two}")


def plan_trips(
    trips: Sequence[Ride],
    seed: int = 0,
    existing: Sequence[Ride] = (),
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    day: int | None = None,
    target: int | None = None,
) -> Plan:
    """A plan made from any list of trips, worth about `target` points if that is realistic.
    The seed decides on the person. Without `start` and `end`, whole days around the trips are used;
    with `day`, the month of the earliest trip up to that day of the month is used.
    Either all times have a time zone or none.

    `existing` trips are settled: the plan is built around them, they count towards the target, and
    only the trips to add are returned. Raises ValueError if no plan can contain all of them."""
    everything = [*trips, *existing]
    if not everything:
        return Plan(None, [], 0.0, 0)
    if day is not None and day < 1:
        raise ValueError("day must be at least 1")
    target = TARGET_SCORE if target is None else target
    midnight = dict(hour=0, minute=0, second=0, microsecond=0)
    first = min(t.planned_dep for t in everything).replace(**midnight)
    if day is None:
        start = start or first
        end = end or max(t.planned_arr for t in everything).replace(**midnight) + timedelta(days=1)
    else:
        month_start = first.replace(day=1)
        start = start or month_start
        end = end or month_start + timedelta(days=day)
    trips, existing = (sorted(ts, key=lambda t: (t.planned_dep, t.planned_arr)) for ts in (trips, existing))
    check(trips, existing, start, end)
    # This also drops the existing trips themselves, in case they are among the others.
    trips = [
        t for t in trips
        if start <= t.planned_dep and t.planned_arr <= end
        and all(
            t.planned_arr + TRANSFER <= e.planned_dep or e.planned_arr + TRANSFER <= t.planned_dep
            for e in existing
        )
    ]

    rng = random.Random(f"person-{seed}")
    places = sorted({t.from_eva for t in everything} | {t.to_eva for t in everything})
    appeal = {p: rng.gauss(0, TASTE) for p in places}
    clock = Clock(start, end)
    # Existing trips can need others to connect them, even if that goes far beyond the target.
    most = max(t.delay_min for t in everything)
    size = max(target, sum(t.delay_min for t in existing)) + most * (len(existing) + 1) + 1
    samplers = [Sampler(trips, existing, clock, home, appeal, size, target) for home in places]
    table = np.array([s.by_score for s in samplers])
    if not np.isfinite(table).all():
        raise OverflowError("the planned time is too long")
    if not table.any():
        if existing:
            raise ValueError(
                "no plan contains all existing trips, a connection between two of them may be missing"
            )
        return Plan(None, [], 0.0, 0)
    miss = np.maximum(0, abs(np.arange(size) - target) - target * TARGET_TOLERANCE)
    # Relative to the best reachable score, otherwise far away targets would round to zero.
    miss = np.maximum(0, miss - miss[table.any(axis=0)].min())
    table = table * np.exp(-miss)

    drawn = []
    for i in rng.choices(range(table.size), table.ravel(), k=POOL):
        h, score = divmod(i, size)
        chain = samplers[h].draw(rng, score)
        drawn.append((places[h], score, chain, habit_cost(chain, places[h])))
    lowest = min(cost for *_, cost in drawn)
    home, score, chain, cost = rng.choices(drawn, [math.exp(lowest - cost) for *_, cost in drawn])[0]
    settled = {id(t) for t in existing}
    return Plan(
        home,
        [t for t in chain if id(t) not in settled],
        realism(chain, clock, home, appeal, target) - cost,
        score,
    )
