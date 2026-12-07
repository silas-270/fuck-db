"""Die Simulation selbst muss stimmen, sonst testen alle anderen Tests gegen Unsinn."""

from datetime import timedelta

import pytest
from conftest import at

from tracker.model import Kind, TimeType
from tracker.source.base import AuthError, SourceError


def board(world, name, minutes=120):
    st = world.station(name)
    return world.board(st.eva, world.clock.now() - timedelta(minutes=30), minutes)


def test_timetable_offsets(world, line):
    t = world.train(line, "1", at(6, 0))
    assert t.stops[0].planned_arr is None and t.stops[0].planned_dep == at(6, 0)
    assert t.stops[-1].planned_dep is None
    assert t.stops[1].planned_arr == at(6, 8) and t.stops[1].planned_dep == at(6, 9)


def test_reverse_line_mirrors(line, back):
    assert [s.name for s in back.stations] == list(reversed([s.name for s in line.stations]))
    assert back.offsets[0] == 0 and back.offsets[-1] == line.offsets[-1]


def test_forecast_propagates_last_real_delay(world, clock, line):
    t = world.train(line, "1", at(6, 0), delays=[0, 10, 30, 30, 30, 30, 30])
    clock.set(at(6, 12))  # Bergheim passiert mit +10 (06:19?) -> noch nicht
    assert t.view(2, clock.now()) == (0, TimeType.PREVIEW)
    clock.set(at(6, 20))  # Bergheim real um 06:19 mit +10
    assert t.view(1, clock.now()) == (10, TimeType.REAL)
    assert t.view(5, clock.now()) == (10, TimeType.PREVIEW)


def test_board_contains_arrivals_and_departures_with_via(world, clock, line):
    world.train(line, "1", at(6, 0))
    clock.set(at(6, 0))
    events = board(world, "Celle-Süd")
    kinds = {e.kind for e in events}
    assert kinds == {Kind.ARR, Kind.DEP}
    dep = next(e for e in events if e.kind is Kind.DEP)
    assert [v.name for v in dep.via] == ["Dornstadt", "Eschental", "Feldkirch Hbf", "Grünau"]
    assert dep.destination.name == "Grünau" and dep.origin.name == "Adorf"


def test_board_window(world, clock, line):
    world.train(line, "1", at(6, 0))
    world.train(line, "2", at(12, 0))
    clock.set(at(5, 30))
    assert {e.train_number for e in board(world, "Adorf")} == {"1"}


def test_outages_and_auth(world, clock, line):
    world.outage(at(6, 0), at(6, 10))
    clock.set(at(6, 5))
    with pytest.raises(SourceError):
        board(world, "Adorf")
    clock.set(at(6, 10))
    board(world, "Adorf")
    world.auth_broken = True
    with pytest.raises(AuthError):
        board(world, "Adorf")


def test_delay_spec_validation(world, line):
    with pytest.raises(ValueError):
        world.train(line, "1", at(6, 0), delays=[1, 2])
    with pytest.raises(ValueError):
        world.line("X", ["a", "b"], [1, 2])


def test_schedule_with_per_train_profile(world, line):
    trains = world.schedule(line, at(6, 0), at(7, 0), timedelta(minutes=30), 100, delays=lambda k: k * 10)
    assert [t.number for t in trains] == ["100", "102", "104"]
    assert [t.delays[0] for t in trains] == [0, 10, 20]


def test_demo_world_builds(world):
    from tracker.sim.scenarios import demo_world

    demo_world(world, at(4, 0), days=1)
    assert len(world.trains) > 100
