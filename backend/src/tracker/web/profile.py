"""Verschlüsseltes Profil (ACCOUNTS.md, Schritt 3). Der Server speichert nur, was der Browser schickt:
Chiffretext und verpackte Schlüssel. Er kann nichts davon lesen und prüft nur Form und Besitz.

Formate (siehe frontend/src/lib/vault.ts): "v1.<iv>.<ciphertext>" in Base64url.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url

from tracker import accounts
from tracker.clock import Clock
from tracker.config import Settings
from tracker.db import Database
from tracker.web.auth import User

SEALED = re.compile(r"^v1\.[A-Za-z0-9_-]{16}\.[A-Za-z0-9_-]{22,}$")  # 12 Byte IV, mind. 16 Byte Tag
CIPHERTEXT_MAX = 16_384
WRAP_MAX = 200  # 32-Byte-Schlüssel + Tag
AUTH = re.compile(r"^[A-Za-z0-9_-]{43}$")  # 32 Byte, aus dem Recovery-Code abgeleitet

_SEALED = Field(max_length=CIPHERTEXT_MAX, pattern=SEALED.pattern)
_WRAP = Field(max_length=WRAP_MAX, pattern=SEALED.pattern)


class KeyIn(BaseModel):
    credential_id: str = Field(max_length=1400)
    wrap: str = _WRAP


class ProfileIn(BaseModel):
    ciphertext: str = _SEALED
    recovery_wrap: str = _WRAP
    recovery_auth: str = Field(pattern=AUTH.pattern)
    keys: list[KeyIn] = Field(max_length=20)


class DataIn(BaseModel):
    ciphertext: str = _SEALED


class WrapIn(BaseModel):
    wrap: str = _WRAP


def _cred(cid: str) -> bytes:
    try:
        return base64url_to_bytes(cid)
    except ValueError as e:
        raise HTTPException(422, "Ungültige Passkey-ID") from e


def router(settings: Settings, db: Database, clock: Clock) -> APIRouter:
    r = APIRouter()

    @r.get("/api/profile")
    def get_profile(user: User) -> dict:
        """Chiffretext und verpackte Schlüssel; `credentials` = alle Passkeys des Nutzers."""
        with db.connect() as conn:
            p = accounts.get_profile(conn, user.id)
            creds = accounts.user_credentials(conn, user.id)
        cred_ids = [bytes_to_base64url(c["id"]) for c in creds]
        if p is None:
            return {"profile": None, "credentials": cred_ids}
        keys = [
            {"credential_id": bytes_to_base64url(k["credential_id"]), "wrap": k["wrap"]} for k in p["keys"]
        ]
        return {"profile": {**p, "keys": keys}, "credentials": cred_ids}

    @r.put("/api/profile", status_code=204)
    def put_profile(user: User, body: ProfileIn) -> None:
        """Profil anlegen oder mit neuem Schlüssel und neuem Recovery-Code ersetzen."""
        with db.connect() as conn:
            ok = accounts.put_profile(
                conn,
                user.id,
                clock.now(),
                ciphertext=body.ciphertext,
                recovery_wrap=body.recovery_wrap,
                recovery_auth=body.recovery_auth,
                keys=[(_cred(k.credential_id), k.wrap) for k in body.keys],
            )
        if not ok:
            raise HTTPException(422, "Passkey gehört nicht zu diesem Konto")

    @r.put("/api/profile/data", status_code=204)
    def put_data(user: User, body: DataIn) -> None:
        """Profil bearbeitet: nur der Chiffretext ändert sich, Schlüssel bleiben."""
        with db.connect() as conn:
            if not accounts.update_profile_data(conn, user.id, body.ciphertext, clock.now()):
                raise HTTPException(404, "Noch kein Profil angelegt")

    @r.put("/api/profile/keys/{credential_id}", status_code=204)
    def put_key(user: User, credential_id: str, body: WrapIn) -> None:
        """Profilschlüssel für einen weiteren Passkey (z. B. nach Login per Recovery-Code)."""
        with db.connect() as conn:
            if not accounts.put_profile_key(conn, user.id, _cred(credential_id), body.wrap):
                raise HTTPException(404, "Kein Profil oder fremder Passkey")

    @r.delete("/api/profile", status_code=204)
    def delete_profile(user: User) -> None:
        """Passkey kann nicht entschlüsseln und Recovery-Code ist weg: Profil verwerfen, neu eingeben."""
        with db.connect() as conn:
            if not accounts.delete_profile(conn, user.id):
                raise HTTPException(404, "Kein Profil vorhanden")

    @r.get("/api/profile/legacy")
    def legacy_profile(user: User) -> dict:
        """Einmaliger Umzug: das Profil aus den USER_*-Env-Variablen, damit der Browser es verschlüsselt.
        Nur für den ersten Admin und nur, solange er noch kein verschlüsseltes Profil hat."""
        p = settings.profile
        with db.connect() as conn:
            if (
                accounts.owner_id(conn) != user.id
                or accounts.get_profile(conn, user.id) is not None
                or not p.last_name
            ):
                raise HTTPException(404, "Kein altes Profil zum Übernehmen")
        return {
            "first_name": p.first_name,
            "last_name": p.last_name,
            "street": p.street,
            "zip": p.zip,
            "city": p.city,
            "email": p.email,
            "contract_number": p.contract_number,
            "iban": p.iban,
            "account_holder": p.account_holder,
        }

    return r
