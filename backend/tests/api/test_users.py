"""Mehrere Nutzer: Jeder sieht und ändert nur seine Strecken, Fälle, Anträge und Rechnungen."""

import pytest
from conftest import at, login
from fastapi.testclient import TestClient

from tracker import accounts, repo
from tracker.config import Profile


@pytest.fixture
def friend(app, h):
    """Zweiter Client, angemeldet als Freund (kein Admin) mit eigener Strecke auf derselben Linie."""
    with TestClient(app, headers={"Origin": "http://localhost:3000"}) as c:
        c.user_id = login(c, h.db, h.clock, "Max", is_admin=False)
        yield c


def watch_for(h, user_id, line):
    stops = [(s.eva, s.name) for s in line.stations]
    with h.db.connect() as conn:
        repo.add_watches(conn, user_id, [(stops, line.name)], h.clock.now())


def test_each_user_sees_only_own_data(client, friend, h, line):
    h.world.train(line, "101", at(6, 0), delays=30)
    h.watch(line)  # Strecke des Admins
    watch_for(h, friend.user_id, line)  # dieselbe Strecke beim Freund: eigene Fahrten, eigener Fall
    h.run_until(at(9, 0))

    (mine,) = client.get("/api/review").json()
    (theirs,) = friend.get("/api/review").json()
    assert mine["id"] != theirs["id"]
    assert mine["legs"][0]["train_number"] == theirs["legs"][0]["train_number"] == "101"
    assert [len(c.get("/api/watches").json()) for c in (client, friend)] == [1, 1]
    assert client.get("/api/status").json()["review"] == 1

    # fremde Fälle und Strecken: nicht gefunden
    assert friend.post("/api/review/accept", json={"id": mine["id"]}).status_code == 404
    assert friend.post("/api/review/reject", json={"id": mine["id"]}).status_code == 404
    (s,) = client.get("/api/routes").json()["suggestions"]
    body = {"stops": [x["eva"] for x in s["stops"]], "both": False}
    rid = client.post("/api/routes", json=body).json()["id"]
    assert friend.delete(f"/api/routes/{rid}").status_code == 404
    assert friend.get("/api/routes").json()["routes"] == []

    # ✓ beim Freund: Monatsspeicher nur bei ihm, der Fall des Admins bleibt offen
    assert friend.post("/api/review/accept", json={"id": theirs["id"]}).status_code == 200
    assert len(friend.get("/api/delays").json()["cases"]) == 1
    assert client.get("/api/delays").json()["cases"] == []
    (trip,) = friend.get("/api/delays").json()["cases"]
    assert client.delete(f"/api/delays/{trip['id']}").status_code == 404
    assert len(client.get("/api/review").json()) == 1
    # derselbe Zug ist beim Admin kein Duplikat (eigener Antrag)
    assert client.post("/api/review/accept", json={"id": mine["id"]}).status_code == 200


def test_receipts_and_claims_are_per_user(client, friend):
    pdf = {"Content-Type": "application/pdf"}
    r = client.put("/api/receipts/2026-12?filename=r.pdf&price_cents=6300", content=b"%PDF", headers=pdf)
    assert r.status_code == 201
    assert client.get("/api/claim").json()["receipt"]["filename"] == "r.pdf"
    assert friend.get("/api/claim").json()["receipt"] is None
    assert friend.get("/api/receipts/2026-12/file").status_code == 404
    assert friend.post("/api/receipts/2026-12/price", json={"price_cents": 100}).status_code == 404
    assert friend.delete("/api/receipts/2026-12").status_code == 404
    assert client.get("/api/receipts/2026-12/file").content == b"%PDF"


def test_env_profile_belongs_to_first_admin_only(client, friend, h):
    """Das Profil aus den Env-Variablen gehört dem ersten Admin (Umzug ins verschlüsselte Profil)."""
    from tracker.web.app import create_app

    with TestClient(create_app(h.settings.with_(profile=Profile.demo()), h.db, h.source, h.clock)) as c:
        c.headers.update(client.headers)
        legacy = c.get("/api/profile/legacy").json()
        assert legacy["last_name"] == "Mustermann" and legacy["iban"] == "DE02120300000000202051"
        c.headers["Authorization"] = friend.headers["Authorization"]
        assert c.get("/api/profile/legacy").status_code == 404


def test_delete_account_leaves_nothing(client, friend, h, line):
    h.world.train(line, "101", at(6, 0), delays=30)
    h.watch(line)
    watch_for(h, friend.user_id, line)
    h.run_until(at(9, 0))
    (case,) = friend.get("/api/review").json()
    friend.post("/api/review/accept", json={"id": case["id"]})
    friend.put(
        "/api/receipts/2026-12?filename=r.pdf", content=b"%PDF", headers={"Content-Type": "application/pdf"}
    )

    stops = [line.stations[0].eva, line.stations[-1].eva]
    assert friend.post("/api/routes", json={"stops": stops, "both": False}).status_code == 201

    assert friend.delete("/api/me").status_code == 204
    assert friend.get("/api/me").status_code == 401
    with h.db.connect() as conn:
        for table, col in (("users", "id"), ("sessions", "user_id"), ("credentials", "user_id")):
            n = conn.execute(f"SELECT count(*) FROM {table} WHERE {col} = ?", (friend.user_id,)).fetchone()[0]
            assert n == 0, table
        for table in accounts.OWNED:
            assert (
                conn.execute(f"SELECT count(*) FROM {table} WHERE user_id = ?", (friend.user_id,)).fetchone()[
                    0
                ]
                == 0
            )
        assert conn.execute("SELECT count(*) FROM route_stops").fetchone()[0] == 0
        # Fahrten hängen nur noch an Strecken des Admins
        assert (
            conn.execute(
                "SELECT count(*) FROM runs WHERE watch_id NOT IN (SELECT id FROM watches)"
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM stop_obs WHERE run_id NOT IN (SELECT id FROM runs)"
            ).fetchone()[0]
            == 0
        )
    # der Admin hat noch alles
    assert len(client.get("/api/review").json()) == 1
    assert len(client.get("/api/watches").json()) == 1


def test_orphans_go_to_first_admin(h, db, clock):
    """Daten aus der Zeit vor den Konten (user_id NULL) bekommt der erste Admin, auch beim Registrieren."""
    with db.connect() as conn:
        conn.execute("UPDATE watches SET user_id = NULL")
        repo.add_watches(conn, None, [([("1", "A"), ("2", "B")], "RE 1")], clock.now())
        assert accounts.adopt_orphans(conn) == 1
        assert conn.execute("SELECT user_id FROM watches").fetchone()[0] == h.user_id
        conn.execute("UPDATE users SET is_admin = 0")
        conn.execute("UPDATE watches SET user_id = NULL")
        assert accounts.adopt_orphans(conn) == 0  # noch kein Admin: bleibt ohne Besitzer
        _, token = accounts.create_invite(conn, clock.now(), is_admin=True)
        admin = accounts.register(conn, token, clock.now(), handle=b"h", name="Silas", credential_id=b"c",
                                  public_key=b"k", sign_count=0, transports=[])  # fmt: skip
        assert conn.execute("SELECT user_id FROM watches").fetchone()[0] == admin.id
