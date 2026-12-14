"""Vertragstests für den OpenBoards-Adapter gegen echte, aufgezeichnete Antworten."""

import json
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from conftest import at, login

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


class FakeBoardApi:
    """Kürzt wie die echte API: je Verkehrsart die zeitlich ersten `cap` Einträge aller betrachteten
    Haltestellen (inkl. Nachbarn), sortiert; `transportTypes` filtert. Züge: (eva, typ, minute ab 6 Uhr)."""

    def __init__(self, trains, cap=5):
        self.trains = trains
        self.cap = cap
        self.bodies: list[dict] = []

    def __call__(self, req: httpx.Request):
        from datetime import datetime

        body = json.loads(req.content)
        self.bodies.append(body)
        lo = datetime.fromisoformat(body["timeWindow"]["timeStart"])
        hi = datetime.fromisoformat(body["timeWindow"]["timeEnd"])
        types = body.get("transportTypes")
        by_type: dict[str, list] = {}
        for n, (eva, ttype, minute) in enumerate(self.trains):
            t = at(6, 0) + timedelta(minutes=minute)
            if lo <= t <= hi and (not types or ttype in types):
                by_type.setdefault(ttype, []).append((t, n, eva))
        out, truncated = [], []
        for ttype, items in by_type.items():
            items.sort()
            if len(items) > self.cap:
                truncated.append(ttype)
            for t, n, eva in items[: self.cap]:
                stamp = t.isoformat(timespec="seconds")
                out.append(
                    {
                        "evaNumber": eva,
                        "journeyId": f"j{n}",
                        "timeSchedule": stamp,
                        "time": stamp,
                        "timeType": "SCHEDULE",
                        "transport": {
                            "type": ttype,
                            "category": "RE",
                            "journeyNumber": n,
                            "line": {"name": "RE1"},
                        },
                        "journeyInfo": {"destination": {"evaNumber": "9"}},
                    }
                )
        out.sort(key=lambda e: e["time"])
        return httpx.Response(200, json={"arrivals": out, "meta": {"truncatedTransportTypes": truncated}})

    def expected(self, eva, ttypes, minutes):
        return sorted(
            str(n) for n, (e, t, m) in enumerate(self.trains) if e == eva and t in ttypes and m <= minutes
        )


def numbers(events):
    return sorted(e.train_number for e in events)


def test_untruncated_board_needs_one_request():
    api = FakeBoardApi([("1", "REGIONAL_TRAIN", m) for m in range(0, 40, 10)])
    events = make_source(api)._complete(Kind.ARR, "1", at(6, 0), 60)
    assert numbers(events) == api.expected("1", {"REGIONAL_TRAIN"}, 60)
    assert len(api.bodies) == 1 and "transportTypes" not in api.bodies[0]


def test_truncated_long_distance_is_not_fetched_again():
    """ICE zählt nicht (Deutschlandticket): gekürzter Fernverkehr kostet keine weitere Anfrage."""
    trains = [("1", "HIGH_SPEED_TRAIN", m) for m in range(0, 480, 5)] + [("1", "REGIONAL_TRAIN", 30)]
    api = FakeBoardApi(trains)
    events = make_source(api)._complete(Kind.ARR, "1", at(6, 0), 480)
    assert len(api.bodies) == 1
    assert [e.train_number for e in events if e.transport_type == "REGIONAL_TRAIN"] == ["96"]


def test_truncated_regional_resumes_after_last_entry_until_complete():
    """Ulm-artig: viele Regionalzüge in 8 h. Nachgeholt wird nur ab dem letzten gelieferten Zug,
    gefiltert auf die gekürzte Art, und zwar vollständig, ohne Doppelte."""
    trains = [("1", "REGIONAL_TRAIN", m) for m in range(0, 480, 4)]  # 120 Züge, cap 5
    trains += [("1", "REGIONAL_TRAIN", 100)] * 2  # mehrere Züge in derselben Minute
    api = FakeBoardApi(trains)
    events = make_source(api)._complete(Kind.ARR, "1", at(6, 0), 480)
    assert numbers(events) == api.expected("1", {"REGIONAL_TRAIN"}, 480)
    assert all(b.get("transportTypes") == ["REGIONAL_TRAIN"] for b in api.bodies[1:])
    second = api.bodies[1]["timeWindow"]["timeStart"]
    assert second[11:16] == "06:16"  # ab dem 5. (letzten gelieferten) Zug, nicht ab der Fenstermitte


def test_neighbour_s_bahn_truncation_still_finds_own_trains():
    """München-artig: Die API zählt S-Bahnen der Nachbar-Haltestelle (Hbf tief) mit. Eigene
    S-Bahnen und Regionalzüge müssen trotzdem vollständig ankommen."""
    trains = [("2", "CITY_TRAIN", m) for m in range(0, 480, 2)]  # Nachbar: 240 S-Bahnen
    trains += [("1", "CITY_TRAIN", m) for m in (7, 133, 401)]
    trains += [("1", "REGIONAL_TRAIN", m) for m in range(0, 480, 60)]
    trains += [("1", "HIGH_SPEED_TRAIN", m) for m in range(0, 480, 3)]
    api = FakeBoardApi(trains)
    events = make_source(api)._complete(Kind.ARR, "1", at(6, 0), 480)
    regional_city = [e for e in events if e.transport_type in ("CITY_TRAIN", "REGIONAL_TRAIN")]
    assert numbers(regional_city) == api.expected("1", {"CITY_TRAIN", "REGIONAL_TRAIN"}, 480)
    assert all(b.get("transportTypes") in (None, ["CITY_TRAIN"], ["REGIONAL_TRAIN"]) for b in api.bodies)
    assert not any(b.get("transportTypes") == ["HIGH_SPEED_TRAIN"] for b in api.bodies)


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
        login(c, db, clock)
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


# --- Flügelzug (echte Antwort: Reutlingen Hbf, 08.12.2026 15:00–15:40) -------------------------
RT = "8000314"  # Reutlingen Hbf
BFJ = "8000017"  # Bad Friedrichshall-Jagstfeld (Trennung)


@pytest.fixture(scope="module")
def rt_deps():
    doc = json.loads((FIX / "real_8000314_dep_20261208T1500.json").read_text(encoding="utf-8"))
    return parse_board(doc, Kind.DEP, RT)


def test_coupled_parts_are_parsed(rt_deps):
    mex18 = mex(rt_deps, "19324")
    rb10a = mex(rt_deps, "19278")
    assert mex18.line_name == "MEX18" and rb10a.line_name == "RB10a"
    assert mex18.planned == rb10a.planned
    (c,) = mex18.coupled
    assert (c.line_name, c.train_number, c.journey_id) == ("RB10a", "19278", rb10a.journey_id)
    assert c.separation_eva == BFJ
    assert c.destination is not None and c.destination.name == "Mosbach-Neckarelz"
    assert [p.train_number for p in rb10a.coupled] == ["19324"]
    assert mex(rt_deps, "19321").coupled == ()  # gewöhnlicher Zug


def test_connections_show_coupled_part_as_note_not_as_line(rt_deps, db, clock):
    """Reutlingen -> Wendlingen: RB10a ist bis Bad Friedrichshall der hintere Teil des MEX18,
    also keine eigene Linie, sondern ein Hinweis am MEX18."""
    from fastapi.testclient import TestClient

    from tracker.config import Settings
    from tracker.web.app import create_app

    class Fixed:
        def board(self, eva, start, minutes, kinds=(Kind.ARR, Kind.DEP)):
            return list(rt_deps)

    wendlingen = next(v.eva for v in mex(rt_deps, "19324").via if v.name.startswith("Wendlingen"))
    app = create_app(Settings(source="sim"), db, Fixed(), clock)
    with TestClient(app) as c:
        login(c, db, clock)
        r = c.get("/api/connections", params={"from_eva": RT, "to_eva": wendlingen, "direction": "fwd"})
    lines = {g["line_name"]: g for g in r.json()["fwd"]["lines"]}
    assert "RB10a" not in lines
    assert any("Flügel RB10a → Mosbach-Neckarelz" in n for n in lines["MEX18"]["coupled"])


def test_coupled_through_respects_separation():
    from tracker.model import Coupled, StopEvent, coupled_through

    ev = StopEvent(
        eva="A",
        station_name="A",
        kind=Kind.DEP,
        line_name="X",
        category="RE",
        train_number="1",
        journey_id="j1",
        origin=StopRef("A", "A"),
        destination=StopRef("Z", "Z"),
        planned=at(6, 0),
        actual=None,
        time_type=TimeType.SCHEDULE,
        coupled=(
            Coupled("j2", "Y", "2", StopRef("Q", "Q"), separation_eva="M"),  # trennt sich zwischen A und B
            Coupled("j3", "W", "3", StopRef("R", "R"), separation_eva="B"),  # erst in B
            Coupled("j4", "V", "4", None, separation_eva=None),  # bleibt gekuppelt
        ),
    )
    assert [c.train_number for c in coupled_through(ev, ["A", "M"])] == ["3", "4"]
