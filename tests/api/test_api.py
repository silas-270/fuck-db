"""JSON-API und Dashboard, gegen dieselbe Simulation wie die Engine-Tests."""

from conftest import at


def test_health_is_public(client):
    r = client.get("/health", auth=None)
    assert r.status_code == 200 and r.json()["ok"] is True


def _eva(h, name):
    return h.world.station(name).eva


def test_everything_else_needs_login(client):
    for path in ["/", "/strecken", "/monat", "/api/delays", "/api/watches", "/api/status", "/api/review"]:
        assert client.get(path, auth=None).status_code == 401, path
        assert client.get(path, auth=("admin", "falsch")).status_code == 401, path


def test_review_accept_reject_and_month(client, h, line):
    h.world.train(line, "101", at(6, 0), delays=[0, 0, 5, 10, 15, 22, 25])
    h.world.train(line, "102", at(7, 0), delays=30)
    h.world.train(line, "103", at(7, 30), delays=1)
    h.watch(line)
    h.run_until(at(10, 0))
    review = client.get("/api/review").json()
    assert [c["train_number"] for c in review] == ["101", "102"]
    assert client.get("/api/delays").json()["cases"] == []  # noch nichts bestätigt
    first, second = review
    assert client.post(f"/api/review/{first['id']}/accept").status_code == 200
    assert client.post(f"/api/review/{second['id']}/reject").status_code == 204
    assert client.post(f"/api/review/{second['id']}/reject").status_code == 404
    assert client.post(f"/api/review/{first['id']}/accept").status_code == 404
    assert client.get("/api/review").json() == []
    r = client.get("/api/delays", params={"month": "2026-12"})
    (c,) = r.json()["cases"]
    assert c["train_number"] == "101" and c["line"] == "RE 99" and c["max_delay_min"] == 25
    assert c["max_delay_station"] == "Grünau" and c["planned_dep"].startswith("2026-12-07T06:00")
    assert [s["name"] for s in c["stops"]][0] == "Adorf"
    assert client.get("/api/delays", params={"month": "2027-01"}).json()["cases"] == []
    assert client.get("/api/delays").json()["month"] == "2026-12"  # Default: aktueller Monat


def test_month_validation(client):
    assert client.get("/api/delays", params={"month": "12/2026"}).status_code == 422
    assert client.get("/monat", params={"month": "x"}).status_code == 422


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


def test_dashboard_pages_render(client, h, line):
    h.world.train(line, "101", at(6, 0), delays=25)
    h.watch(line, "Bergheim", "Feldkirch Hbf", direction="both")
    h.run_until(at(9, 0))
    page = client.get("/")
    assert page.status_code == 200 and "101" in page.text and "+25" in page.text
    assert 'data-n="1"' in page.text  # Zähler in der Navigation
    strecken = client.get("/strecken").text
    assert "Bergheim ⇄ Feldkirch Hbf" in strecken and 'id="q-from"' in strecken and 'id="q-to"' in strecken
    month = client.get("/monat").text
    assert "Erika" not in month and "Keine bestätigten" in month
    hits = client.get("/ui/stations", params={"q": "ado", "field": "to"}).text
    assert 'data-name="Adorf"' in hits and 'data-field="to"' in hits
    h.world.train(line, "102", at(12, 30))
    h.world.train(line.reversed(), "103", at(12, 40))
    a, b = _eva(h, "Adorf"), _eva(h, "Dornstadt")
    form = client.get("/ui/connections", params={"from_eva": a, "to_eva": b}).text
    assert "RE 99" in form and "Adorf → Bergheim → Celle-Süd → Dornstadt" in form
    assert 'name="from_eva"' in form and "Strecke speichern" in form and 'data-empty="false"' in form
    none = client.get("/ui/connections", params={"from_eva": b, "to_eva": b}).text
    assert "verschieden" in none


def test_dashboard_review_buttons(client, h, line):
    h.world.train(line, "101", at(6, 0), delays=25)
    h.world.train(line, "102", at(7, 0), delays=25)
    h.watch(line)
    h.run_until(at(9, 0))
    a, b = (c["id"] for c in client.get("/api/review").json())
    r = client.post(f"/ui/review/{a}/accept")
    assert r.status_code == 200 and 'hx-swap-oob="true"' in r.text and 'data-n="1"' in r.text
    r = client.post(f"/ui/review/{b}/reject")
    assert 'data-n="0"' in r.text
    assert client.post(f"/ui/review/{b}/reject").status_code == 404
    page = client.get("/").text
    assert "Keine offenen" in page
    month = client.get("/monat").text
    assert "101" in month and "102" not in month and "Halte" in month


def test_dashboard_forms_add_and_remove(client, h, line):
    h.world.train(line, "1", at(12, 20))
    data = {"from_eva": _eva(h, "Adorf"), "to_eva": _eva(h, "Celle-Süd"), "direction": "fwd"}
    r = client.post("/ui/watches", data=data, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/strecken"
    (w,) = client.get("/api/watches").json()
    assert w["both"] is False and w["stops"] == 3
    client.post(f"/ui/watches/{w['id']}/delete")
    assert client.get("/api/watches").json() == []
    empty = client.get(
        "/ui/connections", params={"from_eva": _eva(h, "Adorf"), "to_eva": _eva(h, "Celle-Süd")}
    )
    assert (
        'data-empty="true"' in empty.text and "Keine Nahverkehrszüge gefunden" in empty.text
    )  # Rückrichtung leer


def test_app_refuses_to_start_without_password_outside_demo(settings, h):
    import pytest

    from tracker.config import Profile
    from tracker.web.app import create_app

    with pytest.raises(RuntimeError, match="PASSWORD"):
        create_app(settings.with_(source="openboards"), h.db, h.source, h.clock)
    s = settings.with_(source="openboards", dashboard_password_hash="x")
    with pytest.raises(RuntimeError, match="USER_CONTRACT_NUMBER"):
        create_app(s, h.db, h.source, h.clock)
    create_app(s.with_(profile=Profile.demo()), h.db, h.source, h.clock)  # vollständig: startet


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
    assert client.get("/api/profile").json()["iban"] == ""


def test_auth_hashing():
    from tracker.web.auth import hash_password, verify_password

    hsh = hash_password("pw")
    assert verify_password("pw", hsh) and not verify_password("nein", hsh)
    assert not verify_password("pw", "kaputt") and not verify_password("pw", "md5$a$b")


def test_bundled_station_list_loads(db):
    from tracker.stations import load_bundled

    n = load_bundled(db)
    assert n > 5000
    assert load_bundled(db) == n  # idempotent
    with db.connect() as conn:
        from tracker import repo

        names = [r["name"] for r in repo.search_stations(conn, "osterburken")]
    assert "Osterburken" in names
