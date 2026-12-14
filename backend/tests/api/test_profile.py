"""Verschlüsseltes Profil: Der Server speichert nur Chiffretext und verpackte Schlüssel (Schritt 3).

Die Kryptografie selbst passiert im Browser (frontend/src/lib/vault.ts); hier zählt, dass der Server
nur Wohlgeformtes annimmt, Besitz prüft, nichts Fremdes herausgibt und der Recovery-Code zum Konto führt.
"""

import base64
import os

from conftest import ORIGIN, login
from softkey import SoftKey
from test_accounts import invite, register

from tracker import accounts
from tracker.config import Profile


def sealed(n: int = 64) -> str:
    b = lambda x: base64.urlsafe_b64encode(x).rstrip(b"=").decode()  # noqa: E731
    return f"v1.{b(os.urandom(12))}.{b(os.urandom(n))}"


def auth() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).rstrip(b"=").decode()


def setup_profile(c, key_cid: str, recovery_auth: str | None = None) -> dict:
    body = {
        "ciphertext": sealed(200),
        "recovery_wrap": sealed(48),
        "recovery_auth": recovery_auth or auth(),
        "keys": [{"credential_id": key_cid, "wrap": sealed(48)}],
    }
    r = c.put("/api/profile", json=body)
    assert r.status_code == 204, r.text
    return body


def new_user(anon, h):
    """Registriert per Passkey; gibt (Header, Passkey, credential_id) zurück."""
    r, key = register(anon, invite(h))
    hdr = {"Authorization": f"Bearer {r.json()['token']}"}
    (cid,) = anon.get("/api/profile", headers=hdr).json()["credentials"]
    return hdr, key, cid


def test_store_and_read_back(anon, h):
    hdr, _, cid = new_user(anon, h)
    anon.headers.update(hdr)
    assert anon.get("/api/profile").json()["profile"] is None
    body = setup_profile(anon, cid)
    p = anon.get("/api/profile").json()["profile"]
    assert p["ciphertext"] == body["ciphertext"] and p["recovery_wrap"] == body["recovery_wrap"]
    assert p["keys"] == body["keys"] and "recovery_auth" not in p and "recovery_hash" not in p

    new = sealed(300)
    assert anon.put("/api/profile/data", json={"ciphertext": new}).status_code == 204
    assert anon.get("/api/profile").json()["profile"]["ciphertext"] == new
    with h.db.connect() as conn:  # nur der Hash des abgeleiteten Werts liegt in der DB
        row = conn.execute("SELECT * FROM profiles").fetchone()
        assert body["recovery_auth"] not in [str(v) for v in tuple(row)]

    assert anon.delete("/api/profile").status_code == 204
    assert anon.get("/api/profile").json()["profile"] is None
    assert anon.put("/api/profile/data", json={"ciphertext": new}).status_code == 404


def test_rejects_plaintext_and_foreign_keys(client, anon, h):
    hdr, _, cid = new_user(anon, h)
    ok = {"ciphertext": sealed(), "recovery_wrap": sealed(48), "recovery_auth": auth(), "keys": []}
    for bad in (
        {"ciphertext": '{"iban": "DE89370400440532013000"}'},  # Klartext
        {"ciphertext": "v1.kurz.x"},
        {"ciphertext": sealed(20_000)},
        {"recovery_auth": "zu-kurz"},
        {"keys": [{"credential_id": cid, "wrap": "klartext"}]},
    ):
        assert anon.put("/api/profile", json={**ok, **bad}, headers=hdr).status_code == 422, bad
    # Passkey eines anderen Nutzers
    r = client.put("/api/profile", json={**ok, "keys": [{"credential_id": cid, "wrap": sealed(48)}]})
    assert r.status_code == 422
    assert client.put(f"/api/profile/keys/{cid}", json={"wrap": sealed(48)}).status_code == 404
    assert client.get("/api/profile").json()["profile"] is None


def test_recovery_code_adds_a_new_passkey(anon, h):
    hdr, old_key, cid = new_user(anon, h)
    anon.headers.update(hdr)
    code = auth()
    setup_profile(anon, cid, code)
    del anon.headers["Authorization"]

    assert anon.post("/api/auth/recover/options", json={"recovery_auth": auth()}).status_code == 401
    o = anon.post("/api/auth/recover/options", json={"recovery_auth": code}).json()
    assert [c["id"] for c in o["options"]["excludeCredentials"]] == [cid]  # nicht doppelt auf einem Gerät
    new_key = SoftKey(ORIGIN)
    r = anon.post(
        "/api/auth/recover/verify",
        json={"challenge_id": o["challenge_id"], "credential": new_key.create(o["options"])},
    )
    assert r.status_code == 200, r.text
    assert new_key.handle == old_key.handle  # derselbe Nutzer
    anon.headers["Authorization"] = f"Bearer {r.json()['token']}"
    data = anon.get("/api/profile").json()
    assert len(data["credentials"]) == 2 and len(data["profile"]["keys"]) == 1
    new_cid = next(c for c in data["credentials"] if c != cid)
    assert anon.put(f"/api/profile/keys/{new_cid}", json={"wrap": sealed(48)}).status_code == 204
    assert len(anon.get("/api/profile").json()["profile"]["keys"]) == 2

    # neuer Recovery-Code ersetzt den alten
    setup_profile(anon, new_cid)
    assert anon.post("/api/auth/recover/options", json={"recovery_auth": code}).status_code == 401


def test_recovery_needs_the_code_still_valid_at_verify(anon, h):
    hdr, _, cid = new_user(anon, h)
    code = auth()
    anon.headers.update(hdr)
    setup_profile(anon, cid, code)
    o = anon.post("/api/auth/recover/options", json={"recovery_auth": code}).json()
    setup_profile(anon, cid)  # inzwischen neuer Code
    r = anon.post(
        "/api/auth/recover/verify",
        json={"challenge_id": o["challenge_id"], "credential": SoftKey(ORIGIN).create(o["options"])},
    )
    assert r.status_code == 401


def test_profile_goes_with_the_account(anon, h):
    hdr, _, cid = new_user(anon, h)
    anon.headers.update(hdr)
    setup_profile(anon, cid)
    assert anon.delete("/api/me").status_code == 204
    with h.db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM profiles").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM profile_keys").fetchone()[0] == 0


def test_legacy_profile_only_until_migrated(h, anon):
    from fastapi.testclient import TestClient

    from tracker.web.app import create_app

    app = create_app(h.settings.with_(profile=Profile.demo()), h.db, h.source, h.clock)
    with TestClient(app, headers={"Origin": ORIGIN}) as c:
        login(c, h.db, h.clock, user_id=h.user_id)  # erster Admin
        assert c.get("/api/profile/legacy").json()["contract_number"] == "D-TICKET-0000"
        with h.db.connect() as conn:  # Passkey für den Harness-Nutzer, damit er ein Profil anlegen kann
            accounts.add_credential(
                conn,
                h.user_id,
                h.clock.now(),
                credential_id=b"k1",
                public_key=b"p",
                sign_count=0,
                transports=[],
            )
        setup_profile(c, "azE")  # base64url von b"k1"
        assert c.get("/api/profile/legacy").status_code == 404
