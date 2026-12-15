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
        "/api/status",
        "/api/review",
        "/api/review/routes",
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


def test_review_accept_reject_and_month(client, h, line):
    h.world.train(line, "101", at(6, 0), delays=[0, 0, 5, 10, 15, 22, 25])
    h.world.train(line, "102", at(7, 0), delays=30)
    h.world.train(line, "103", at(7, 30), delays=1)
    h.watch(line)
    h.run_until(at(10, 0))
    review = client.get("/api/review").json()
    assert [c["train_number"] for c in review] == ["102", "101"]  # neueste zuerst
    assert client.get("/api/delays").json()["cases"] == []  # noch nichts bestätigt
    second, first = review
    assert client.post(f"/api/review/{first['id']}/accept").status_code == 200
    assert client.post(f"/api/review/{second['id']}/reject").status_code == 204
    assert client.post(f"/api/review/{second['id']}/reject").status_code == 404
    assert client.post(f"/api/review/{first['id']}/accept").status_code == 404
    assert client.get("/api/review").json() == []
    r = client.get("/api/delays", params={"month": "2026-12"})
    (c,) = r.json()["cases"]
    assert c["train_number"] == "101" and c["line"] == "RE 99" and c["arr_delay_min"] == 25
    assert c["planned_dep"].startswith("2026-12-07T06:00")
    assert [s["name"] for s in c["stops"]][0] == "Adorf"
    assert client.get("/api/delays", params={"month": "2027-01"}).json()["cases"] == []
    assert client.get("/api/delays").json()["month"] == "2026-12"  # Default: aktueller Monat


def test_review_routes_lists_chains(client, h, line):
    """Smarter Modus: dieselben Fälle als Ketten, die Einzelliste bleibt unverändert."""
    h.world.train(line, "104", at(6, 0), delays=30)
    h.watch(line)
    h.run_until(at(10, 0))
    (case,) = client.get("/api/review").json()
    (chain,) = client.get("/api/review/routes").json()
    assert chain["case_ids"] == [case["id"]] and chain["delay_min"] == 30
    assert chain["route"] == ["Adorf", "Grünau"] and chain["legs"][0]["train_number"] == "104"


def test_lists_newest_first(client, h, line):
    h.world.train(line, "101", at(6, 0), delays=30)
    h.world.train(line, "102", at(7, 0), delays=30)
    h.watch(line)
    h.run_until(at(10, 0))
    chains = client.get("/api/review/routes").json()
    assert [c["legs"][0]["train_number"] for c in chains] == ["102", "101"]
    for c in client.get("/api/review").json():
        assert client.post(f"/api/review/{c['id']}/accept").status_code == 200
    cases = client.get("/api/delays", params={"month": "2026-12"}).json()["cases"]
    assert [c["train_number"] for c in cases] == ["102", "101"]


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


def test_watch_crud_both_directions(client, h, line, back):
    h.world.train(line, "300", at(6, 0), delays=30)
    h.world.train(back, "301", at(6, 0), delays=30)
    h.world.train(line, "310", at(13, 0))  # Fahrplan-Stichprobe 12-20 Uhr zum Anlegen
    h.world.train(back, "311", at(13, 0))
    body = {"from_eva": _eva(h, "Bergheim"), "to_eva": _eva(h, "Dornstadt"), "direction": "both"}
    r = client.post("/api/watches", json=body)
    assert r.status_code == 201
    pid = r.json()["id"]
    assert len(r.json()["watch_ids"]) == 2
    assert client.post("/api/watches", json=body).json()["id"] == pid  # doppelt: dieselbe Strecke
    (w,) = client.get("/api/watches").json()
    assert (w["from_name"], w["to_name"], w["both"], w["stops"], w["lines"]) == (
        "Bergheim",
        "Dornstadt",
        True,
        3,
        ["RE 99"],
    )
    h.run_until(at(9, 0))
    got = {(c["train_number"], c["from_name"]) for c in client.get("/api/review").json()}
    assert got == {("300", "Bergheim"), ("301", "Dornstadt")}
    assert client.delete(f"/api/watches/{pid}").status_code == 204
    assert client.delete(f"/api/watches/{pid}").status_code == 404
    assert client.get("/api/watches").json() == []


def test_add_watch_needs_regional_trains(client, h, world, line):
    world.train(line, "1", at(12, 20))  # nur Hinrichtung im Fahrplan
    body = {"from_eva": _eva(h, "Adorf"), "to_eva": _eva(h, "Bergheim")}
    r = client.post("/api/watches", json={**body, "direction": "both"})
    assert r.status_code == 422 and "Bergheim nach Adorf" in r.json()["detail"]
    assert client.post("/api/watches", json={**body, "direction": "fwd"}).status_code == 201
    same = {"from_eva": _eva(h, "Adorf"), "to_eva": _eva(h, "Adorf")}
    assert client.post("/api/watches", json=same).status_code == 422
    assert client.post("/api/watches", json={**body, "direction": "sideways"}).status_code == 422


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
    return [(c["train_number"], c["to_name"], c["arr_delay_min"]) for c in cases]


def _two_legs(h, world):
    """Astadt → Bstadt → Cdorf mit Umstieg, beide Züge verspätet; dazu ein einzelner Fall am Nachmittag."""
    a = world.line("RE 1", ["Astadt", "Mitte", "Bstadt"], [10, 10])
    b = world.line("RE 2", ["Bstadt", "Halt", "Cdorf"], [10, 10])
    world.train(a, "11", at(6, 0), delays=25)
    world.train(b, "21", at(6, 55), delays=40)
    world.train(b, "29", at(8, 55), delays=30)
    h.watch(a)
    h.watch(b)
    h.run_until(at(11, 0))


def test_accept_route_confirms_each_late_train(client, h, world):
    _two_legs(h, world)
    route = next(c for c in client.get("/api/review/routes").json() if len(c["case_ids"]) == 2)
    r = client.post("/api/review/accept", json={"case_ids": route["case_ids"]})
    assert r.status_code == 200 and r.json() == {"months": ["2026-12", "2026-12"]}
    assert _month(client) == [("21", "Cdorf", 40), ("11", "Bstadt", 25)]
    assert [c["train_number"] for c in client.get("/api/review").json()] == ["29"]  # nicht Teil der Route
    assert client.post("/api/review/accept", json={"case_ids": route["case_ids"]}).status_code == 404


def test_reject_route_drops_its_trains(client, h, world):
    _two_legs(h, world)
    route = next(c for c in client.get("/api/review/routes").json() if len(c["case_ids"]) == 2)
    assert client.post("/api/review/reject", json={"case_ids": route["case_ids"]}).status_code == 204
    assert _month(client) == []
    assert [c["train_number"] for c in client.get("/api/review").json()] == ["29"]


def test_accept_route_counts_a_through_train_once(client, h, line):
    """Im selben Zug sitzen geblieben: eine Fahrt, mit der Ankunft am letzten Ausstieg."""
    h.world.train(line, "101", at(6, 0), delays=25)
    h.watch(line, "Adorf", "Dornstadt")
    h.watch(line, "Dornstadt", "Grünau")
    h.run_until(at(10, 0))
    (route,) = client.get("/api/review/routes").json()
    assert len(route["case_ids"]) == 2 and route["legs"][1]["through"]
    r = client.post("/api/review/accept", json={"case_ids": route["case_ids"]})
    assert r.json() == {"months": ["2026-12"]}
    assert _month(client) == [("101", "Grünau", 25)]
    assert client.get("/api/review").json() == []


def test_routes_of_others_are_untouchable(client, h, line):
    h.world.train(line, "101", at(6, 0), delays=25)
    h.watch(line)
    h.run_until(at(10, 0))
    (case,) = client.get("/api/review").json()
    with h.db.connect() as conn:
        assert repo.accept_cases(conn, h.user_id + 1, [case["id"]], at(10)) == []
        assert repo.reject_case(conn, h.user_id + 1, case["id"]) is False
    assert len(client.get("/api/review").json()) == 1
