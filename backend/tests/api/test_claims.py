"""Antrag: Auslöser (Obergrenze, Monatsende), Rechnung hochladen, Fortschritt, Text, Dubletten."""

from datetime import timedelta

from conftest import at

from tracker.engine.claims import update_claims


def confirm(h, n: int, delay: int = 60, month: str = "2026-12", start: int = 0) -> None:
    """n bestätigte Fälle direkt in den Monatsspeicher (je ein anderer Zug)."""
    with h.db.connect() as conn:
        for i in range(start, start + n):
            day = 1 + i % 28
            conn.execute(
                "INSERT INTO confirmed_cases(user_id, month, confirmed_at, line, train_number, origin, "
                "destination, from_eva, from_name, to_eva, to_name, planned_dep, planned_arr, actual_arr, "
                "arr_delay_min) VALUES (?, ?, 'x', 'MEX 18', ?, 'Tübingen Hbf', 'Stuttgart Hbf', '1', "
                "'Reutlingen Hbf', '2', 'Wendlingen (Neckar)', ?, ?, ?, ?)",
                (
                    h.user_id,
                    month,
                    str(19000 + i),
                    f"{month}-{day:02d}T07:12:00+01:00",
                    f"{month}-{day:02d}T07:40:00+01:00",
                    f"{month}-{day:02d}T08:40:00+01:00",
                    delay,
                ),
            )


def claims(h) -> dict:
    with h.db.connect() as conn:
        return {r["month"]: r["reason"] for r in conn.execute("SELECT * FROM claims")}


def update(h, when) -> list[str]:
    with h.db.connect() as conn:
        return update_claims(conn, when)


def test_cap_prepares_claim_during_month(h):
    confirm(h, 10)
    assert update(h, at(12)) == [] and claims(h) == {}
    confirm(h, 1, start=10)
    assert update(h, at(12)) == ["2026-12"]
    assert claims(h) == {"2026-12": "cap"}
    assert update(h, at(13)) == []  # nur einmal


def test_month_end_prepares_claim_over_bagatelle(h):
    confirm(h, 3)
    assert update(h, at(23, 59, day=31)) == []  # Monat läuft, Obergrenze nicht erreicht
    assert update(h, at(0, 1, day=1, month=1).replace(year=2027)) == ["2026-12"]
    assert claims(h) == {"2026-12": "month_end"}


def test_month_end_below_bagatelle_prepares_nothing(h):
    confirm(h, 2)
    update(h, at(0, 1, day=1, month=1).replace(year=2027))
    assert claims(h) == {}


def test_cap_claim_becomes_final_at_month_end(h):
    confirm(h, 11)
    update(h, at(12))
    update(h, at(0, 1, day=1, month=1).replace(year=2027))
    assert claims(h) == {"2026-12": "month_end"}


def test_engine_tick_runs_trigger(h, line):
    confirm(h, 11)
    h.watch(line)
    rep = h.tick()
    assert rep.claims == ["2026-12"]


def test_claim_progress_and_receipt(client, h):
    confirm(h, 4, delay=45)  # 180 min = 3 volle Stunden = 4,50 €
    c = client.get("/api/claim", params={"month": "2026-12"}).json()
    assert c["phase"] == "sammeln" and c["total_min"] == 180 and c["payable_cents"] == 450 and c["due"]
    assert c["price"] == {"cents": 6300, "source": "regulaer", "from_month": None}
    assert c["cap_cents"] == 1575 and c["min_for_due"] == 180 and c["min_for_cap"] == 660
    assert c["receipt"] is None and c["prepared"] is None

    pdf = b"%PDF-1.4 rechnung"
    r = client.put(
        "/api/receipts/2026-12",
        params={"price_cents": 5800, "filename": "Rechnung Dez.pdf"},
        content=pdf,
        headers={"Content-Type": "application/pdf"},
    )
    assert r.status_code == 201 and r.json()["size"] == len(pdf)
    c = client.get("/api/claim", params={"month": "2026-12"}).json()
    assert c["price"]["source"] == "beleg" and c["cap_cents"] == 1450
    # Folgemonat ohne Rechnung: Prognose aus dem Vormonat
    nxt = client.get("/api/claim", params={"month": "2027-01"}).json()
    assert nxt["price"] == {"cents": 5800, "source": "vormonat", "from_month": "2026-12"}

    f = client.get("/api/receipts/2026-12/file")
    assert f.content == pdf and f.headers["content-type"] == "application/pdf"
    assert (
        client.post("/api/receipts/2026-12/price", json={"price_cents": 6300}).json()["price_cents"] == 6300
    )
    assert client.delete("/api/receipts/2026-12").status_code == 204
    assert client.get("/api/receipts/2026-12/file").status_code == 404


def test_receipt_validation(client):
    put = lambda **kw: client.put(  # noqa: E731
        "/api/receipts/2026-12",
        params={"price_cents": kw.get("price", 6300), "filename": "r.pdf"},
        content=kw.get("data", b"x"),
        headers={"Content-Type": kw.get("ctype", "application/pdf")},
    )
    assert put(ctype="application/zip").status_code == 415
    assert put(price=50).status_code == 422
    assert put(data=b"").status_code == 422
    assert put(data=b"x" * (5 * 1024 * 1024 + 1)).status_code == 413
    assert put().status_code == 201


def test_missing_receipt_blocks_ready(client, h):
    confirm(h, 3)
    h.clock.set(at(12, day=2, month=1).replace(year=2027))
    update(h, h.clock.now())
    c = client.get("/api/claim", params={"month": "2026-12"}).json()
    assert c["phase"] == "beleg_fehlt" and c["prepared"]["reason"] == "month_end"
    client.put(
        "/api/receipts/2026-12",
        params={"price_cents": 6300, "filename": "r.pdf"},
        content=b"%PDF",
        headers={"Content-Type": "application/pdf"},
    )
    assert client.get("/api/claim", params={"month": "2026-12"}).json()["phase"] == "bereit"


def test_package_only_when_prepared_and_without_profile(client, h):
    """Der Server kennt das Profil nicht: Text, Anlage und Formularwerte kommen mit Platzhaltern."""
    confirm(h, 11)
    assert client.get("/api/claim/package", params={"month": "2026-12"}).status_code == 404
    update(h, h.clock.now())
    p = client.get("/api/claim/package", params={"month": "2026-12"}).json()
    assert p["to"] == "EUAntragFGR@deutschebahn.com" and "15,75 €" in p["body"]
    assert "IBAN {{iban}}" in p["body"] and "{{contract_number}}" in p["subject"]
    assert p["receipt"] is None  # Rechnung fehlt
    f = p["form"]["fields"]
    assert (
        f["Selezionare una delle 3 opzioni 3"] == "/Yes" and "11 Fahrten" in f["Informazioni supplementari 1"]
    )
    assert f["Estremi del pagamento 1"] == "{{iban}}" and f["Indirizzo 2"] == "{{house_number}}"
    assert "Beantragte Entschädigung: 15,75 €" in p["appendix"]["text"]
    assert p["form"]["name"] == "EU-Antragsformular-2026-12.pdf"
    t = client.get("/api/claim/template")
    assert t.status_code == 200 and t.content.startswith(b"%PDF")


def test_receipt_without_price_keeps_previous(client):
    def put(month: str, **params):
        return client.put(
            f"/api/receipts/{month}",
            params={"filename": "r.pdf", **params},
            content=b"%PDF",
            headers={"Content-Type": "application/pdf"},
        )

    assert put("2026-11", price_cents=2900).json()["price_cents"] == 2900  # z. B. vergünstigt
    assert put("2026-12").json()["price_cents"] == 2900  # ohne Preis: der bisherige
    assert put("2026-10").json()["price_cents"] == 6300  # davor keiner: regulärer Preis


def test_same_train_on_two_routes_is_confirmed_once(client, h, line):
    h.world.train(line, "101", at(6, 0), delays=25)
    h.watch(line)
    h.watch(line, "Adorf", "Dornstadt")
    h.run_until(at(9, 0))
    first, second = client.get("/api/review").json()
    assert client.post(f"/api/review/{first['id']}/accept").status_code == 200
    assert client.get("/api/review").json() == []  # die zweite Strecke verschwindet mit
    assert client.post(f"/api/review/{second['id']}/accept").status_code == 404
    assert len(client.get("/api/delays", params={"month": "2026-12"}).json()["cases"]) == 1


def test_case_for_already_confirmed_train_is_not_listed(h):
    """Kommt die zweite Strecke erst nach dem Bestätigen an, landet sie gar nicht erst in der Prüfliste."""
    from tracker import repo

    confirm(h, 1)  # Zug 19000 am 01.12.
    with h.db.connect() as conn:
        conn.execute(
            "INSERT INTO watches(id, user_id, from_eva, from_name, to_eva, to_name, created_at, "
            "next_collect_at) VALUES (99, ?, '1', 'A', '2', 'B', 'x', 'x')",
            (h.user_id,),
        )
        conn.execute(
            "INSERT INTO runs(id, watch_id, run_key, line_name, train_number, origin, destination, from_eva, "
            "from_name, to_eva, to_name, planned_start, planned_end, first_seen_at, last_seen_at) VALUES "
            "(1, 99, 'k', 'MEX 18', '19000', 'O', 'D', '1', 'A', '2', 'B', '2026-12-01T06:12:00Z', "
            "'2026-12-01T07:00:00Z', 'x', 'x')"
        )
        repo.create_case(conn, 1, at(9))
        assert repo.review_count(conn, h.user_id) == 0
        conn.execute("UPDATE runs SET planned_start = '2026-12-02T06:12:00Z' WHERE id = 1")
        repo.create_case(conn, 1, at(9))  # anderer Tag: zählt
        assert repo.review_count(conn, h.user_id) == 1


def test_trigger_survives_quiet_days(h):
    """Kein Zug, keine Strecke: der Takt bereitet den Antrag trotzdem am 1. vor."""
    confirm(h, 3)
    h.clock.set(at(23, 50, day=31))
    h.run_for(timedelta(minutes=20))
    assert claims(h) == {"2026-12": "month_end"}


def test_status_lists_pending_claims(client, h):
    """Wartet ein Antrag aus dem Vormonat auf den Nutzer, nennt ihn der Status („Ausstehender Antrag“)."""
    confirm(h, 3)
    update(h, h.clock.now())
    assert client.get("/api/status").json()["pending_claims"] == []  # Monat läuft noch
    h.clock.set(at(12, day=2, month=1).replace(year=2027))
    update(h, h.clock.now())
    pending = client.get("/api/status").json()["pending_claims"]
    assert pending == [{"month": "2026-12", "phase": "beleg_fehlt"}]
    with h.db.connect() as conn:
        conn.execute("UPDATE claims SET sent_at = 'x'")
    assert client.get("/api/status").json()["pending_claims"] == []
