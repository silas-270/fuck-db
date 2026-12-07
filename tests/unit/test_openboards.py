"""Vertragstests für den OpenBoards-Adapter gegen echte, aufgezeichnete Antworten."""

import json
from pathlib import Path

import httpx
import pytest
from conftest import at

from tracker.model import Kind, StopRef, TimeType, Watch
from tracker.source.base import AuthError, SourceError
from tracker.source.openboards import OpenBoardsSource, build_request, parse_board

FIX = Path(__file__).parents[1] / "fixtures/openboards"
HN = "8000157"  # Heilbronn Hbf


def load(kind: str) -> dict:
    return json.loads((FIX / f"real_{HN}_{kind}_20261206T2046.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def deps():
    return parse_board(load("dep"), Kind.DEP, HN)


@pytest.fixture(scope="module")
def arrs():
    return parse_board(load("arr"), Kind.ARR, HN)


def mex(events, number="19337"):
    return next(e for e in events if e.train_number == number)


def test_only_requested_station_is_kept(deps, arrs):
    raw = load("dep")["departures"]
    assert {e["evaNumber"] for e in raw} > {HN}  # API liefert Nachbar-Haltestellen mit
    assert {e.eva for e in deps} == {HN} and {e.eva for e in arrs} == {HN}
    assert all(e.station_name == "Heilbronn Hbf" for e in deps)


def test_departure_fields(deps):
    e = mex(deps)
    assert (e.line_name, e.category, e.kind) == ("MEX18", "RE", Kind.DEP)
    assert e.journey_id == "20261206-d0ca55d0-e9b4-37f1-99d8-d16d2d2a3d79"
    assert e.origin.name == "Osterburken" and e.destination.name == "Tübingen Hbf"
    assert e.destination.eva == "8000141"
    assert e.time_type is TimeType.REAL and e.delay_min == 0  # 21:30:33 statt 21:30
    assert e.operator == "DB Regio AG Baden-Württemberg"
    assert e.cause_codes == ("49 Kurzfristiger Personalausfall",)


def test_via_stops_have_eva_and_names(deps, arrs):
    """Grundlage fürs Lernen der Halte: alle Via-Halte mit EVA und Namen aus der API."""
    dep = mex(deps)
    assert len(dep.via) == 15
    assert [v.name for v in dep.via[:2]] == ["Nordheim(Württ)", "Lauffen(Neckar)"]
    assert "Stuttgart Hbf" in {v.name for v in dep.via}
    for e in deps + arrs:
        assert all(v.eva and v.name != v.eva for v in e.via)
    assert mex(arrs).via[0].name == "Heilbronn Sülmertor"  # Ankunft: bisheriger Laufweg


def test_cancelled_arrival_without_realtime(arrs):
    e = mex(arrs)  # Zug startet heute erst in Heilbronn: Ankunft fällt aus
    assert e.cancelled and e.time_type is TimeType.SCHEDULE
    assert e.actual is None and e.delay_min is None


def test_real_delays_are_parsed(deps, arrs):
    assert any(e.delay_min and e.delay_min >= 5 for e in deps)
    assert max(e.delay_min or 0 for e in arrs) == 16


def test_watch_matches_real_events(deps, arrs):
    """MEX18 19337 Osterburken -> Tübingen: Abfahrt Heilbronn (Via vorwärts), Ankunft (Via rückwärts)."""
    d, a = mex(deps), mex(arrs)
    assert d.transport_type == "REGIONAL_TRAIN" and d.is_regional
    hn = StopRef(HN, "Heilbronn Hbf")
    stgt = next(v for v in d.via if v.name == "Stuttgart Hbf")
    neckarsulm = next(v for v in a.via if v.name == "Neckarsulm")
    assert Watch(1, [hn, stgt]).matches(d)
    assert Watch(1, [hn, StopRef(None, "tübingen hbf")]).matches(d)
    assert not Watch(1, [stgt, hn]).matches(d)  # Gegenrichtung
    assert Watch(1, [neckarsulm, hn]).matches(a)
    assert not Watch(1, [hn, neckarsulm]).matches(a)


def test_request_body():
    body = build_request(HN, at(6, 0), 120)
    assert body["stopPlaceOrStation"] == {"evaNumbers": [HN]}
    assert body["timeWindow"]["timeStart"].startswith("2026-12-07T06:00:00")
    assert body["timeWindow"]["timeEnd"].startswith("2026-12-07T08:00:00")


@pytest.mark.parametrize(
    ("doc", "msg"),
    [
        ({}, "arrivals"),
        ({"arrivals": [{"evaNumber": "1", "transport": {}}]}, "timeSchedule"),
        ({"arrivals": [{"evaNumber": "1", "timeSchedule": "2026-12-07T06:00:00+01:00"}]}, "Zug"),
        (
            {"arrivals": [{"timeSchedule": "2026-12-07T06:00:00", "transport": {"journeyNumber": 1}}]},
            "Zeitzone",
        ),
    ],
)
def test_parser_rejects_incomplete_data(doc, msg):
    with pytest.raises(SourceError, match=msg):
        parse_board(doc, Kind.ARR, "1")


def make_source(handler):
    return OpenBoardsSource("https://example.invalid/v1", "id", "key", transport=httpx.MockTransport(handler))


def test_client_calls_both_endpoints_with_headers():
    seen = []

    def handler(req: httpx.Request):
        kind = "arr" if req.url.path.endswith("arrivals") else "dep"
        seen.append((req.url.path, req.headers["DB-Client-Id"], req.headers["DB-Api-Key"]))
        return httpx.Response(200, json=load(kind))

    events = make_source(handler).board(HN, at(6, 0), 60)
    assert [s[0] for s in seen] == ["/v1/arrivals", "/v1/departures"]
    assert all(s[1:] == ("id", "key") for s in seen)
    assert {e.kind for e in events} == {Kind.ARR, Kind.DEP}


@pytest.mark.parametrize(
    ("status", "exc"), [(401, AuthError), (403, AuthError), (500, SourceError), (429, SourceError)]
)
def test_client_http_errors(status, exc):
    src = make_source(lambda req: httpx.Response(status, text="nope"))
    with pytest.raises(exc):
        src.board("1", at(6, 0), 60)


def test_client_network_error_and_bad_json():
    def boom(req):
        raise httpx.ConnectTimeout("timeout")

    with pytest.raises(SourceError):
        make_source(boom).board("1", at(6, 0), 60)
    with pytest.raises(SourceError, match="JSON"):
        make_source(lambda r: httpx.Response(200, text="<html>")).board("1", at(6, 0), 60)


def test_requires_credentials():
    with pytest.raises(ValueError):
        OpenBoardsSource("https://x", "", "")


def test_truncated_board_is_split_until_complete():
    """Große Bahnhöfe: API kürzt auf 50 Einträge je Verkehrsart -> Fenster halbieren."""
    calls = []

    def entry(n, minute):
        return {
            "evaNumber": "1",
            "journeyId": f"j{n}",
            "timeSchedule": f"2026-12-07T06:{minute:02d}:00+01:00",
            "timeType": "SCHEDULE",
            "transport": {"category": "RE", "journeyNumber": n, "line": {"name": "RE1"}},
            "journeyInfo": {"destination": {"evaNumber": "2"}},
        }

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        assert body["maxEntriesPerTransportType"] == 50
        start = body["timeWindow"]["timeStart"]
        end = body["timeWindow"]["timeEnd"]
        calls.append((start[11:16], end[11:16]))
        if (start[11:16], end[11:16]) == ("06:00", "06:40"):  # ganzes Fenster: gekürzt
            return httpx.Response(
                200, json={"arrivals": [entry(1, 5)], "meta": {"truncatedTransportTypes": ["REGIONAL_TRAIN"]}}
            )
        # Hälften: vollständig, Zug 2 liegt genau auf der Grenze und kommt doppelt
        if start[11:16] == "06:00":
            return httpx.Response(200, json={"arrivals": [entry(1, 5), entry(2, 20)]})
        return httpx.Response(200, json={"arrivals": [entry(2, 20), entry(3, 30)]})

    src = make_source(handler)
    events = src._complete(Kind.ARR, "1", at(6, 0), 40)
    assert calls == [("06:00", "06:40"), ("06:00", "06:20"), ("06:20", "06:40")]
    assert [e.train_number for e in events] == ["1", "2", "3"]


def test_split_stops_at_minimum_window():
    def handler(req):
        return httpx.Response(200, json={"arrivals": [], "meta": {"truncatedTransportTypes": ["CITY_TRAIN"]}})

    calls = []

    def counting(req):
        calls.append(1)
        return handler(req)

    make_source(counting)._complete(Kind.ARR, "1", at(6, 0), 40)
    assert len(calls) == 7  # 40 -> 2x20 -> 4x10 (Minimum erreicht)


def test_connections_from_real_board(deps, arrs, db, clock):
    """Heilbronn Hbf -> Stuttgart Hbf aus der echten Abfahrtstafel: MEX18 mit allen Halten dazwischen."""
    from fastapi.testclient import TestClient

    from tracker.config import Settings
    from tracker.web.app import create_app

    calls = []

    class Fixed:
        def board(self, eva, start, minutes, kinds=(Kind.ARR, Kind.DEP)):
            calls.append((minutes, kinds))
            return [e for e in deps + arrs if e.kind in kinds]

    stgt = next(v.eva for v in mex(deps).via if v.name == "Stuttgart Hbf")
    app = create_app(Settings(source="sim"), db, Fixed(), clock)
    with TestClient(app) as c:
        r = c.get("/api/connections", params={"from_eva": HN, "to_eva": stgt, "direction": "fwd"})
    fwd = r.json()["fwd"]
    # MEX18 und RE8 bedienen beide Heilbronn -> Stuttgart; S4/RB83 & Co. nicht
    assert [g["line_name"] for g in fwd["lines"]] == ["MEX18", "RE8"]
    names = [s["name"] for s in fwd["stops"]]
    assert names[:3] == ["Heilbronn Hbf", "Nordheim(Württ)", "Lauffen(Neckar)"]
    assert names[-2:] == ["Ludwigsburg", "Stuttgart Hbf"] and len(names) == 9
    assert calls == [(480, (Kind.DEP,))]  # eine Anfrage: 12-20 Uhr, nur Abfahrten


def test_every_http_request_passes_the_rate_limiter():
    """Eine Tafel = mindestens 2 HTTP-Anfragen (an + ab). Gezählt wird jede einzelne."""
    from datetime import timedelta

    from tracker.clock import FakeClock
    from tracker.engine.ratelimit import RateLimiter

    clock = FakeClock(at(6, 0))
    sent: list = []

    def handler(req: httpx.Request):
        sent.append(clock.now())
        kind = "arr" if req.url.path.endswith("arrivals") else "dep"
        return httpx.Response(200, json=load(kind))

    src = OpenBoardsSource(
        "https://example.invalid/v1",
        "id",
        "key",
        transport=httpx.MockTransport(handler),
        limiter=RateLimiter(clock, per_second=8),
    )
    for _ in range(10):
        src.board(HN, at(6, 0), 60)
    assert len(sent) == 20
    for t in sent:  # in keinem Sekundenfenster mehr als 10 Anfragen
        assert sum(1 for u in sent if t <= u < t + timedelta(seconds=1)) <= 10
    assert clock.now() - at(6, 0) == timedelta(seconds=2)  # 8 + 8 + 4 Anfragen


def test_rate_limiter_is_thread_safe():
    import threading
    from datetime import timedelta

    from tracker.clock import FakeClock
    from tracker.engine.ratelimit import RateLimiter

    clock = FakeClock(at(6, 0))
    rl = RateLimiter(clock, per_second=10)
    stamps: list = []

    def worker():
        for _ in range(25):
            rl.acquire()
            stamps.append(clock.now())

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(stamps) == 100
    for t in stamps:
        assert sum(1 for u in stamps if t <= u < t + timedelta(seconds=1)) <= 10
    assert clock.now() - at(6, 0) == timedelta(seconds=9)


def test_merge_stops_keeps_travel_order():
    from tracker.web.app import merge_stops

    rb = [("a", "A"), ("x", "X"), ("y", "Y"), ("b", "B")]
    re_ = [("a", "A"), ("y", "Y"), ("b", "B")]
    other = [("a", "A"), ("z", "Z"), ("y", "Y"), ("b", "B")]  # anderer Laufweg
    assert [n for _, n in merge_stops([re_, rb])] == ["A", "X", "Y", "B"]
    assert [n for _, n in merge_stops([rb, other])] == ["A", "Z", "X", "Y", "B"]
    assert merge_stops([]) == []
