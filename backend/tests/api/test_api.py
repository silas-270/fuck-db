"""JSON-API und Dashboard, gegen dieselbe Simulation wie die Engine-Tests."""

from conftest import at

from tracker import repo


def test_health_is_public(anon):
    r = anon.get("/health")
    assert r.status_code == 200 and r.json()["ok"] is True


def _eva(h, name):
    return h.world.station(name).eva


def test_everything_else_needs_login(anon):
    for path in [
        "/api/delays",
        "/api/watches",
        "/api/routes",
        "/api/status",
        "/api/review",
        "/api/corrections",
        "/api/profile",
    ]:
        r = anon.get(path)
        assert r.status_code == 401, path
        assert "www-authenticate" not in r.headers  # kein Browser-Popup, das Frontend hat ein Login
        assert anon.get(path, headers={"Authorization": "Bearer falsch"}).status_code == 401, path
        assert anon.get(path, headers={"Authorization": "Basic YWRtaW46Z2VoZWlt"}).status_code == 401


def test_old_html_dashboard_is_gone(client):
    for path in ["/", "/strecken", "/monat", "/ui/stations"]:
        assert client.get(path).status_code == 404, path


def test_cors_allows_the_frontend_origin(client):
    pre = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization"}
    ok = client.options("/api/review", headers={"Origin": "http://localhost:3000", **pre})
    assert ok.status_code == 200
    assert ok.headers["access-control-allow-origin"] == "http://localhost:3000"
    bad = client.options("/api/review", headers={"Origin": "https://evil.example", **pre})
    assert "access-control-allow-origin" not in bad.headers


def test_status_has_clock_and_mode(client, h, line):
    h.world.train(line, "101", at(6, 0), delays=25)
    h.watch(line)
    h.run_until(at(9, 0))
    st = client.get("/api/status").json()
    assert st["now"].startswith("2026-12-07T09:00") and st["demo"] is True
    assert st["watches"] == 1 and st["review"] == 1 and "tick" in st["heartbeat"]


def _numbers(journeys):
    return [[leg["train_number"] for leg in j["legs"]] for j in journeys]


def _post(client, action, j, **choice):
    return client.post(f"/api/review/{action}", json={"id": j["id"], **choice})


def test_review_accept_reject_and_month(client, h, line):
    h.world.train(line, "101", at(6, 0), delays=[0, 0, 5, 10, 15, 22, 25])
    h.world.train(line, "102", at(7, 0), delays=30)
    h.world.train(line, "103", at(7, 30), delays=1)
    h.watch(line)
    h.run_until(at(10, 0))
    second, first = client.get("/api/review").json()  # neueste zuerst
    assert _numbers([second, first]) == [["102"], ["101"]]
    assert client.get("/api/delays").json()["cases"] == []
    r = _post(client, "accept", first)
    assert r.status_code == 200 and r.json()["month"] == "2026-12"
    assert _post(client, "reject", second).status_code == 204
    assert _post(client, "reject", second).status_code == 404
    assert _post(client, "accept", first).status_code == 404
    h.run_until(at(11, 0))  # Verworfenes kommt beim nächsten Rechnen nicht wieder
    assert client.get("/api/review").json() == []
    (c,) = client.get("/api/delays", params={"month": "2026-12"}).json()["cases"]
    assert c["train_number"] == "101" and c["line"] == "RE 99" and c["arr_delay_min"] == 25
    assert c["planned_dep"].startswith("2026-12-07T06:00")
    assert client.get("/api/delays", params={"month": "2027-01"}).json()["cases"] == []
    assert client.get("/api/delays").json()["month"] == "2026-12"  # Default: aktueller Monat


def test_delete_confirmed_trip(client, h, line):
    h.world.train(line, "101", at(6, 0), delays=25)
    h.world.train(line, "102", at(8, 0), delays=30)
    h.watch(line)
    h.run_until(at(11, 0))
    for j in client.get("/api/review").json():
        assert _post(client, "accept", j).status_code == 200
    late, early = client.get("/api/delays").json()["cases"]
    assert client.get("/api/claim").json()["total_min"] == 55
    assert client.delete(f"/api/delays/{late['id']}").status_code == 204
    assert client.delete(f"/api/delays/{late['id']}").status_code == 404
    assert client.get("/api/claim").json()["total_min"] == 25
    (again,) = client.get("/api/review").json()  # steht wieder zur Prüfung
    assert _numbers([again]) == [["102"]]

    with h.db.connect() as conn:  # schon beantragt: gesperrt, und es kommt nichts mehr dazu
        repo.prepare_claim(conn, h.user_id, "2026-12", "cap", h.clock.now())
        repo.mark_claim_sent(conn, h.user_id, "2026-12", h.clock.now())
    assert client.delete(f"/api/delays/{early['id']}").status_code == 409
    assert len(client.get("/api/delays").json()["cases"]) == 1
    assert client.get("/api/review").json() == []
    assert client.get("/api/status").json()["review"] == 0


def test_month_validation(client):
    assert client.get("/api/delays", params={"month": "12/2026"}).status_code == 422


def test_station_search(client):
    r = client.get("/api/stations", params={"q": "feld"})
    assert [s["name"] for s in r.json()] == ["Feldkirch Hbf"]
    assert client.get("/api/stations", params={"q": "x"}).status_code == 422


def _conns(client, h, a, b, direction="both"):
    return client.get(
        "/api/connections", params={"from_eva": _eva(h, a), "to_eva": _eva(h, b), "direction": direction}
    )


def test_connections_both_directions(client, h, line, back):
    h.world.train(line, "1", at(12, 20))
    h.world.train(line, "3", at(12, 50))
    h.world.train(back, "2", at(12, 20))
    r = _conns(client, h, "Bergheim", "Eschental").json()
    (fwd,) = r["fwd"]["lines"]
    assert fwd["line_name"] == "RE 99" and fwd["towards"] == ["Grünau"] and fwd["trains"] == 2
    assert fwd["times"] == ["12:29", "12:59"]
    assert [s["name"] for s in r["fwd"]["stops"]] == ["Bergheim", "Celle-Süd", "Dornstadt", "Eschental"]
    assert [s["name"] for s in r["back"]["stops"]] == ["Eschental", "Dornstadt", "Celle-Süd", "Bergheim"]
    assert set(_conns(client, h, "Bergheim", "Eschental", "fwd").json()) == {"fwd"}


def test_connections_and_logic_and_regional_only(client, h, world, line):
    """Mehrere Linien zählen, solange sie A UND B bedienen; Fernverkehr wird nur benannt."""
    rb = world.line("RB 5", ["Adorf", "Bergheim", "Celle-Süd"], [12, 9])  # hält in A und B
    short = world.line("RB 7", ["Adorf", "Bergheim"], [10])  # nur A
    ice = world.line("ICE 5", ["Adorf", "Celle-Süd"], [12])  # Fernverkehr
    for ln, n in ((line, "1"), (rb, "9"), (short, "7"), (ice, "500")):
        world.train(ln, n, at(12, 30))
    r = _conns(client, h, "Adorf", "Celle-Süd", "fwd").json()["fwd"]
    assert [g["line_name"] for g in r["lines"]] == ["RB 5", "RE 99"]
    assert r["excluded"] == ["ICE"]  # je Gattung, nicht je Zug
    assert [s["name"] for s in r["stops"]] == ["Adorf", "Bergheim", "Celle-Süd"]


def test_connections_sample_noon_to_eight_pm(client, h, line):
    """Eine Anfrage je Richtung: nächster Mittag 12-20 Uhr; Züge davor oder danach zählen nicht."""
    h.world.train(line, "1", at(11, 0))
    h.world.train(line, "2", at(19, 30))
    h.world.train(line, "3", at(21, 0))
    r = _conns(client, h, "Adorf", "Grünau", "fwd").json()["fwd"]
    assert r["lines"][0]["times"] == ["19:30"] and r["lines"][0]["trains"] == 1


def test_connections_without_direct_train(client, h, world, line):
    world.train(line, "1", at(12, 20))
    rb = world.line("RB 98", ["Grünau", "Hainbach"], [9])
    world.train(rb, "7", at(12, 20))
    r = _conns(client, h, "Adorf", "Hainbach").json()  # nur mit Umstieg
    assert r["fwd"]["lines"] == [] and r["back"]["lines"] == []
    assert _conns(client, h, "Adorf", "Adorf").status_code == 422


def test_connections_reports_source_error(client, h):
    h.world.outage(at(0, 0), at(23, 0))
    assert _conns(client, h, "Adorf", "Grünau").status_code == 502


def test_app_starts_without_env_profile(settings, h):
    """Das Profil liegt verschlüsselt beim Nutzer, die USER_*-Variablen sind nur noch für den Umzug."""
    from tracker.web.app import create_app

    create_app(settings.with_(source="openboards"), h.db, h.source, h.clock)


def test_profile_from_env_and_masking(monkeypatch, client):
    from tracker.config import Profile, Settings

    for k, v in {
        "USER_FIRST_NAME": "Max",
        "USER_LAST_NAME": "Muster",
        "USER_STREET": "Weg 2",
        "USER_ZIP": "70173",
        "USER_CITY": "Stuttgart",
        "USER_EMAIL": "max@example.org",
        "USER_CONTRACT_NUMBER": "123",
        "USER_IBAN": "de89 3704 0044 0532 0130 00",
    }.items():
        monkeypatch.setenv(k, v)
    p = Profile.from_env()
    assert p.missing() == [] and p.holder == "Max Muster"
    assert p.iban_masked == "DE89 •••• •••• 3000" and "3704" not in repr(p)
    monkeypatch.delenv("USER_EMAIL")
    assert Profile.from_env().missing() == ["USER_EMAIL"]
    monkeypatch.setenv("TRACKER_SOURCE", "sim")
    assert Settings.from_env().profile == Profile.demo()  # Demo ohne Profil: Demo-Profil
    assert client.get("/api/profile/legacy").status_code == 404  # Test-Settings: kein Env-Profil


def test_bundled_station_list_loads(db):
    from tracker.stations import load_bundled

    n = load_bundled(db)
    assert n > 5000
    assert load_bundled(db) == n  # idempotent
    with db.connect() as conn:
        from tracker import repo

        names = [r["name"] for r in repo.search_stations(conn, "osterburken")]
    assert "Osterburken" in names


def _month(client):
    cases = client.get("/api/delays", params={"month": "2026-12"}).json()["cases"]
    return [(c["from_name"], c["to_name"], c["arr_delay_min"]) for c in cases]


def _route(client, h, *names):
    body = {"stops": [_eva(h, n) for n in names], "both": False}
    assert client.post("/api/routes", json=body).status_code == 201


def _two_legs(client, h, world):
    """Astadt → Bstadt → Cdorf: RE 1 kommt 15 min zu spät, der Anschluss ist weg, am Ziel 60 min."""
    a = world.line("RE 1", ["Astadt", "Mitte", "Bstadt"], [10, 10])
    b = world.line("RE 2", ["Bstadt", "Halt", "Cdorf"], [10, 10])
    world.train(a, "11", at(6, 0), delays=15)
    world.train(b, "21", at(6, 30))
    world.train(b, "22", at(7, 30))
    h.watch(a)
    h.watch(b)
    _route(client, h, "Astadt", "Bstadt", "Cdorf")
    h.run_until(at(9, 0))
    (j,) = client.get("/api/review").json()
    return j


def test_accept_confirms_the_whole_journey(client, h, world):
    j = _two_legs(client, h, world)
    assert _numbers([j]) == [["11", "22"]] and j["arr_delay_min"] == 60
    assert _post(client, "accept", j).status_code == 200
    assert _month(client) == [("Astadt", "Cdorf", 60)]
    (c,) = client.get("/api/delays").json()["cases"]
    assert _numbers([c]) == [["11", "22"]] and [p["train_number"] for p in c["planned"]] == ["11", "21"]
    assert client.get("/api/claim").json()["total_min"] == 60


def test_edit_before_accept(client, h, world):
    j = _two_legs(client, h, world)
    e = _post(client, "edit", j).json()
    assert e["journey"]["arr_delay_min"] == 60 and e["end"] == 1
    assert _month(client) == []  # Ansehen speichert nichts
    later = next(o["run_id"] for o in e["legs"][1]["planned"] if o["train_number"] == "22")
    calm = _post(client, "edit", j, planned=[None, later]).json()
    assert calm["journey"]["arr_delay_min"] == 0
    assert _post(client, "accept", j, planned=[None, later]).status_code == 422
    assert _post(client, "accept", j, planned=[None, 999]).status_code == 409  # Zug gibt es nicht
    assert _post(client, "accept", j, end=0).status_code == 422  # in Bstadt nur 15 min
    r = _post(client, "accept", j, planned=e["planned"], actual=e["actual"], end=1)
    assert r.status_code == 200 and _month(client) == [("Astadt", "Cdorf", 60)]


def test_correct_old_single_trains(client, h, world):
    j = _two_legs(client, h, world)
    _post(client, "accept", j)
    old = "UPDATE confirmed_cases SET legs = NULL, to_eva = ?, to_name = 'Bstadt', arr_delay_min = 25"
    with h.db.connect() as conn:  # so, wie es früher gespeichert wurde
        conn.execute(old, (_eva(h, "Bstadt"),))
    (c,) = client.get("/api/corrections").json()
    assert c["replaces"][0]["arr_delay_min"] == 25 and c["journey"]["arr_delay_min"] == 60
    body = {"id": c["journey"]["id"]}
    assert client.post("/api/corrections", json={**body, "accept": True}).status_code == 204
    assert _month(client) == [("Astadt", "Cdorf", 60)]
    assert client.get("/api/corrections").json() == []
    assert client.post("/api/corrections", json={**body, "accept": True}).status_code == 404

    with h.db.connect() as conn:
        conn.execute(old, (_eva(h, "Bstadt"),))
    assert client.post("/api/corrections", json={**body, "accept": False}).status_code == 204
    assert _month(client) == [("Astadt", "Bstadt", 25)]  # behalten und nicht wieder fragen
    assert client.get("/api/corrections").json() == []


def test_journeys_of_others_are_untouchable(client, h, line):
    h.world.train(line, "101", at(6, 0), delays=25)
    h.watch(line)
    h.run_until(at(10, 0))
    (j,) = client.get("/api/review").json()
    with h.db.connect() as conn:
        assert repo.reject_journey(conn, h.user_id + 1, j["id"]) is False
    assert len(client.get("/api/review").json()) == 1
