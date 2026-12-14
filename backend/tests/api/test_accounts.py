"""Konten: Einladung, Registrierung und Login per Passkey (echte WebAuthn-Kryptografie, SoftKey)."""

from datetime import timedelta

from conftest import ORIGIN, login
from softkey import UP, SoftKey

from tracker import accounts


def invite(h, *, is_admin=False, note="") -> str:
    with h.db.connect() as conn:
        return accounts.create_invite(conn, h.clock.now(), is_admin=is_admin, note=note)[1]


def register(anon, token, name="Max", key=None):
    """Ganze Registrierung; gibt (Antwort von verify, Passkey) zurück."""
    key = key or SoftKey(ORIGIN)
    r = anon.post("/api/auth/register/options", json={"token": token, "name": name})
    assert r.status_code == 200, r.text
    o = r.json()
    cred = key.create(o["options"])
    return anon.post(
        "/api/auth/register/verify", json={"challenge_id": o["challenge_id"], "credential": cred}
    ), key


def sign_in(anon, key, **kw):
    o = anon.post("/api/auth/login/options").json()
    assert o["options"]["rpId"] == "localhost" and o["options"]["allowCredentials"] == []
    cred = key.get(o["options"], **kw)
    return anon.post("/api/auth/login/verify", json={"challenge_id": o["challenge_id"], "credential": cred})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_invite_register_logout_login(anon, h):
    token = invite(h, is_admin=True, note="Silas")
    assert anon.post("/api/auth/invite", json={"token": token}).json()["note"] == "Silas"
    o = anon.post("/api/auth/register/options", json={"token": token, "name": "  Silas  "}).json()
    opts = o["options"]
    assert opts["rp"] == {"id": "localhost", "name": "F*ckDB"} and opts["user"]["name"] == "Silas"
    assert opts["authenticatorSelection"]["residentKey"] == "required"
    assert opts["authenticatorSelection"]["userVerification"] == "required"

    r, key = register(anon, token, "Silas")
    assert r.status_code == 200, r.text
    first = r.json()
    assert first["user"]["name"] == "Silas" and first["user"]["is_admin"] is True
    assert anon.get("/api/me", headers=bearer(first["token"])).json()["name"] == "Silas"
    assert anon.get("/api/status", headers=bearer(first["token"])).status_code == 200

    # Einladung ist eingelöst
    assert anon.post("/api/auth/invite", json={"token": token}).status_code == 404
    assert anon.post("/api/auth/register/options", json={"token": token, "name": "X"}).status_code == 404

    assert anon.post("/api/auth/logout", headers=bearer(first["token"])).status_code == 204
    assert anon.get("/api/me", headers=bearer(first["token"])).status_code == 401

    r = sign_in(anon, key)
    assert r.status_code == 200, r.text
    second = r.json()
    assert second["token"] != first["token"] and second["user"]["id"] == first["user"]["id"]
    assert anon.get("/api/me", headers=bearer(second["token"])).json()["is_admin"] is True
    with h.db.connect() as conn:
        assert conn.execute("SELECT sign_count FROM credentials").fetchone()[0] == 1
        # In der DB liegen nur Hashes der Tokens
        assert token not in str([tuple(x) for x in conn.execute("SELECT * FROM sessions")])


def test_invite_is_single_use_even_when_raced(anon, h):
    token = invite(h)
    k1, k2 = SoftKey(ORIGIN), SoftKey(ORIGIN)
    o1 = anon.post("/api/auth/register/options", json={"token": token, "name": "A"}).json()
    o2 = anon.post("/api/auth/register/options", json={"token": token, "name": "B"}).json()
    v = "/api/auth/register/verify"
    r = anon.post(v, json={"challenge_id": o1["challenge_id"], "credential": k1.create(o1["options"])})
    assert r.status_code == 200
    r = anon.post(v, json={"challenge_id": o2["challenge_id"], "credential": k2.create(o2["options"])})
    assert r.status_code == 404
    with h.db.connect() as conn:
        assert accounts.count_users(conn) == 2  # Nutzer des Harness + A


def test_expired_invite_and_idle_session(anon, h):
    token = invite(h)
    h.clock.advance(accounts.INVITE_TTL + timedelta(minutes=1))
    assert anon.post("/api/auth/invite", json={"token": token}).status_code == 404

    r, _ = register(anon, invite(h))
    t = r.json()["token"]
    assert r.json()["user"]["is_admin"] is False
    h.clock.advance(timedelta(days=89))
    assert anon.get("/api/me", headers=bearer(t)).status_code == 200  # Nutzung verlängert
    h.clock.advance(timedelta(days=89))
    assert anon.get("/api/me", headers=bearer(t)).status_code == 200
    h.clock.advance(accounts.SESSION_IDLE + timedelta(days=1))
    assert anon.get("/api/me", headers=bearer(t)).status_code == 401


def test_ceremonies_reject_foreign_origin_replay_and_forgery(anon, h):
    # Options nur für bekannte Frontend-Origins
    r = anon.post("/api/auth/login/options", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = anon.post(
        "/api/auth/register/options", json={"token": invite(h), "name": "X"}, headers={"Origin": ""}
    )
    assert r.status_code == 403

    # Phishing: Antwort für eine andere Origin
    token = invite(h)
    o = anon.post("/api/auth/register/options", json={"token": token, "name": "X"}).json()
    cred = SoftKey(ORIGIN).create(o["options"], origin="https://evil.example")
    r = anon.post("/api/auth/register/verify", json={"challenge_id": o["challenge_id"], "credential": cred})
    assert r.status_code == 400
    # ohne Nutzerverifikation (Fingerabdruck/PIN) kein Konto
    o = anon.post("/api/auth/register/options", json={"token": token, "name": "X"}).json()
    cred = SoftKey(ORIGIN).create(o["options"], flags=UP)
    r = anon.post("/api/auth/register/verify", json={"challenge_id": o["challenge_id"], "credential": cred})
    assert r.status_code == 400

    r, key = register(anon, token)
    assert r.status_code == 200
    assert sign_in(anon, key, tamper=True).status_code == 401
    assert sign_in(anon, key, flags=UP).status_code == 401
    assert sign_in(anon, SoftKey(ORIGIN)).status_code == 401  # unbekannter Passkey

    # Challenge nur einmal verwendbar
    o = anon.post("/api/auth/login/options").json()
    body = {"challenge_id": o["challenge_id"], "credential": key.get(o["options"])}
    assert anon.post("/api/auth/login/verify", json=body).status_code == 200
    assert anon.post("/api/auth/login/verify", json=body).status_code == 400


def test_admin_manages_invites(client, anon, h):
    r = client.post("/api/invites", json={"note": "Max"})
    assert r.status_code == 201
    inv = r.json()
    assert inv["note"] == "Max" and inv["url"].startswith("http://localhost:3000/einladung/#")
    assert [i["id"] for i in client.get("/api/invites").json()] == [inv["id"]]
    token = inv["url"].split("#", 1)[1]
    assert client.post("/api/auth/invite", json={"token": token}).status_code == 200
    assert client.delete(f"/api/invites/{inv['id']}").status_code == 204
    assert client.delete(f"/api/invites/{inv['id']}").status_code == 404
    assert client.post("/api/auth/invite", json={"token": token}).status_code == 404

    # per App eingeladene Nutzer sind keine Admins und dürfen nicht einladen
    t = client.post("/api/invites", json={}).json()["url"].split("#", 1)[1]
    del anon.headers["Authorization"]
    r, _ = register(anon, t, "Max")
    friend = bearer(r.json()["token"])
    assert r.json()["user"]["is_admin"] is False
    assert anon.post("/api/invites", json={}, headers=friend).status_code == 403
    assert anon.get("/api/invites", headers=friend).status_code == 403


def test_login_helper_makes_plain_users(anon, h):
    uid = login(anon, h.db, h.clock, "Freund", is_admin=False)
    assert anon.get("/api/me").json() == {"id": uid, "name": "Freund", "is_admin": False}
