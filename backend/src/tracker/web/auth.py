"""Login per Passkey (WebAuthn), Registrierung nur mit Einladung (ACCOUNTS.md, Schritt 1).

Ablauf je Zeremonie: `…/options` liefert die WebAuthn-Optionen und eine challenge_id, der Browser
erzeugt bzw. benutzt den Passkey, `…/verify` prüft die Antwort und gibt ein Bearer-Token zurück.
Die Challenges liegen nur im Arbeitsspeicher (ein Prozess, 5 min gültig).

RP-ID ist der Hostname der Frontend-Origin (GitHub Pages: silas-270.github.io; lokal: localhost).
Erlaubt sind nur Origins aus CORS_ORIGINS.
"""

from __future__ import annotations

import json
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Annotated, Any
from urllib.parse import urlparse

import webauthn
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from webauthn.helpers import parse_authentication_credential_json
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from tracker import accounts
from tracker.accounts import Account
from tracker.clock import Clock
from tracker.config import Settings
from tracker.db import Database

RP_NAME = "F*ckDB"
CHALLENGE_TTL = 300.0
CHALLENGES_MAX = 1000  # Obergrenze gegen Fluten des Speichers mit unbenutzten Challenges

_bearer = HTTPBearer(auto_error=False)
_TRANSPORTS = {t.value for t in AuthenticatorTransport}


def require_user(
    request: Request, creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> Account:
    if creds:
        db: Database = request.app.state.db
        with db.connect() as conn:
            user = accounts.session_user(conn, creds.credentials, request.app.state.clock.now())
        if user:
            request.state.token = creds.credentials
            return user
    # Bewusst ohne WWW-Authenticate: Das Frontend hat ein eigenes Login, kein Browser-Popup.
    raise HTTPException(401, "Login erforderlich")


User = Annotated[Account, Depends(require_user)]


def require_admin(user: User) -> Account:
    if not user.is_admin:
        raise HTTPException(403, "Nur für Admins")
    return user


Admin = Annotated[Account, Depends(require_admin)]


@dataclass
class _Challenge:
    challenge: bytes
    origin: str
    kind: str  # register | login
    data: dict[str, Any] = field(default_factory=dict)
    expires: float = field(default_factory=lambda: time.monotonic() + CHALLENGE_TTL)


class _Challenges:
    def __init__(self) -> None:
        self._items: dict[str, _Challenge] = {}
        self._lock = threading.Lock()

    def put(self, c: _Challenge) -> str:
        cid = secrets.token_urlsafe(16)
        with self._lock:
            now = time.monotonic()
            self._items = {k: v for k, v in self._items.items() if v.expires > now}
            while len(self._items) >= CHALLENGES_MAX:
                self._items.pop(next(iter(self._items)))
            self._items[cid] = c
        return cid

    def take(self, cid: str, kind: str) -> _Challenge:
        """Einmal verwendbar: Die Challenge ist danach weg, auch wenn die Prüfung scheitert."""
        with self._lock:
            c = self._items.pop(cid, None)
        if c is None or c.kind != kind or c.expires < time.monotonic():
            raise HTTPException(400, "Anfrage abgelaufen, bitte noch einmal versuchen")
        return c


class InviteIn(BaseModel):
    token: str


class RegisterIn(BaseModel):
    token: str
    name: str


class VerifyIn(BaseModel):
    challenge_id: str
    credential: dict[str, Any]


class NewInviteIn(BaseModel):
    note: str = ""


class RecoverIn(BaseModel):
    recovery_auth: str


def router(settings: Settings, db: Database, clock: Clock) -> APIRouter:
    r = APIRouter()
    challenges = _Challenges()

    def origin(request: Request) -> str:
        o = (request.headers.get("origin") or "").rstrip("/")
        if o not in settings.cors_origins:
            raise HTTPException(403, "Unbekannte Herkunft")
        return o

    def rp_id(o: str) -> str:
        return urlparse(o).hostname or ""

    def options(opts) -> dict:
        return json.loads(webauthn.options_to_json(opts))

    def signed_in(user: Account) -> dict:
        with db.connect() as conn:
            token = accounts.create_session(conn, user.id, clock.now())
        return {"token": token, "user": user.public()}

    @r.post("/api/auth/invite")
    def invite_info(body: InviteIn) -> dict:
        """Ist die Einladung gültig? (für die Einladungsseite, vor dem Anlegen des Passkeys)"""
        with db.connect() as conn:
            inv = accounts.find_invite(conn, body.token, clock.now())
        if inv is None:
            raise HTTPException(404, "Einladung ungültig, abgelaufen oder schon benutzt")
        return {"note": inv["note"], "expires_at": inv["expires_at"]}

    @r.post("/api/auth/register/options")
    def register_options(request: Request, body: RegisterIn) -> dict:
        o = origin(request)
        name = accounts.clean_name(body.name)
        if not name:
            raise HTTPException(422, "Bitte einen Namen angeben")
        with db.connect() as conn:
            if accounts.find_invite(conn, body.token, clock.now()) is None:
                raise HTTPException(404, "Einladung ungültig, abgelaufen oder schon benutzt")
        handle = secrets.token_bytes(32)
        opts = webauthn.generate_registration_options(
            rp_id=rp_id(o),
            rp_name=RP_NAME,
            user_id=handle,
            user_name=name,
            user_display_name=name,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED,  # Login ohne Benutzernamen
                user_verification=UserVerificationRequirement.REQUIRED,
            ),
        )
        cid = challenges.put(
            _Challenge(opts.challenge, o, "register", {"token": body.token, "name": name, "handle": handle})
        )
        return {"challenge_id": cid, "options": options(opts)}

    @r.post("/api/auth/register/verify")
    def register_verify(body: VerifyIn) -> dict:
        c = challenges.take(body.challenge_id, "register")
        try:
            v = webauthn.verify_registration_response(
                credential=body.credential,
                expected_challenge=c.challenge,
                expected_rp_id=rp_id(c.origin),
                expected_origin=c.origin,
                require_user_verification=True,
            )
        except WebAuthnException as e:
            raise HTTPException(400, f"Passkey nicht akzeptiert: {e}") from e
        transports = body.credential.get("response", {}).get("transports") or []
        with db.connect() as conn:
            user = accounts.register(
                conn,
                c.data["token"],
                clock.now(),
                handle=c.data["handle"],
                name=c.data["name"],
                credential_id=v.credential_id,
                public_key=v.credential_public_key,
                sign_count=v.sign_count,
                transports=[t for t in transports if isinstance(t, str)],
            )
        if user is None:
            raise HTTPException(404, "Einladung ungültig, abgelaufen oder schon benutzt")
        return signed_in(user)

    @r.post("/api/auth/recover/options")
    def recover_options(request: Request, body: RecoverIn) -> dict:
        """Passkey weg: Mit dem Recovery-Code einen neuen Passkey für das bestehende Konto anlegen."""
        o = origin(request)
        with db.connect() as conn:
            user = accounts.user_by_recovery(conn, body.recovery_auth)
            if user is None:
                raise HTTPException(401, "Recovery-Code passt zu keinem Konto")
            handle = accounts.user_handle(conn, user.id)
            existing = accounts.user_credentials(conn, user.id)
        opts = webauthn.generate_registration_options(
            rp_id=rp_id(o),
            rp_name=RP_NAME,
            user_id=handle,
            user_name=user.name,
            user_display_name=user.name,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED,
                user_verification=UserVerificationRequirement.REQUIRED,
            ),
            exclude_credentials=[
                PublicKeyCredentialDescriptor(
                    id=c["id"],
                    transports=[
                        AuthenticatorTransport(t) for t in json.loads(c["transports"]) if t in _TRANSPORTS
                    ],
                )
                for c in existing
            ],
        )
        cid = challenges.put(
            _Challenge(opts.challenge, o, "recover", {"user_id": user.id, "auth": body.recovery_auth})
        )
        return {"challenge_id": cid, "options": options(opts)}

    @r.post("/api/auth/recover/verify")
    def recover_verify(body: VerifyIn) -> dict:
        c = challenges.take(body.challenge_id, "recover")
        try:
            v = webauthn.verify_registration_response(
                credential=body.credential,
                expected_challenge=c.challenge,
                expected_rp_id=rp_id(c.origin),
                expected_origin=c.origin,
                require_user_verification=True,
            )
        except WebAuthnException as e:
            raise HTTPException(400, f"Passkey nicht akzeptiert: {e}") from e
        transports = body.credential.get("response", {}).get("transports") or []
        with db.connect() as conn:
            user = accounts.user_by_recovery(conn, c.data["auth"])  # Code inzwischen ersetzt?
            if user is None or user.id != c.data["user_id"]:
                raise HTTPException(401, "Recovery-Code passt zu keinem Konto")
            accounts.add_credential(
                conn,
                user.id,
                clock.now(),
                credential_id=v.credential_id,
                public_key=v.credential_public_key,
                sign_count=v.sign_count,
                transports=[t for t in transports if isinstance(t, str)],
            )
        return signed_in(user)

    @r.post("/api/auth/login/options")
    def login_options(request: Request) -> dict:
        o = origin(request)
        opts = webauthn.generate_authentication_options(
            rp_id=rp_id(o), user_verification=UserVerificationRequirement.REQUIRED
        )
        cid = challenges.put(_Challenge(opts.challenge, o, "login"))
        return {"challenge_id": cid, "options": options(opts)}

    @r.post("/api/auth/login/verify")
    def login_verify(body: VerifyIn) -> dict:
        c = challenges.take(body.challenge_id, "login")
        try:
            cred = parse_authentication_credential_json(body.credential)
        except WebAuthnException as e:
            raise HTTPException(400, "Ungültige Antwort des Passkeys") from e
        with db.connect() as conn:
            row = accounts.get_credential(conn, cred.raw_id)
        if row is None:
            raise HTTPException(401, "Diesen Passkey kennt F*ckDB nicht (Konto gelöscht?)")
        if cred.response.user_handle is not None and cred.response.user_handle != row["handle"]:
            raise HTTPException(401, "Passkey passt nicht zum Konto")
        try:
            v = webauthn.verify_authentication_response(
                credential=cred,
                expected_challenge=c.challenge,
                expected_rp_id=rp_id(c.origin),
                expected_origin=c.origin,
                credential_public_key=row["public_key"],
                credential_current_sign_count=row["sign_count"],
                require_user_verification=True,
            )
        except WebAuthnException as e:
            raise HTTPException(401, f"Anmeldung fehlgeschlagen: {e}") from e
        with db.connect() as conn:
            accounts.touch_credential(conn, row["id"], v.new_sign_count, clock.now())
            user = accounts.get_user(conn, row["user_id"])
        assert user is not None  # Passkey hängt am Nutzer (ON DELETE CASCADE)
        return signed_in(user)

    @r.get("/api/me")
    def me(user: User) -> dict:
        return user.public()

    @r.delete("/api/me", status_code=204)
    def delete_me(user: User) -> None:
        """Konto löschen: Passkeys, Anmeldungen, Strecken, Fahrten, Fälle, Anträge, Rechnungen."""
        with db.connect() as conn:
            accounts.delete_account(conn, user.id)

    @r.post("/api/auth/logout", status_code=204)
    def logout(request: Request, _: User) -> None:
        with db.connect() as conn:
            accounts.delete_session(conn, request.state.token)

    # ------------------------------------------------------------------ Einladungen (Admin)
    @r.get("/api/invites")
    def list_invites(_: Admin) -> list[dict]:
        with db.connect() as conn:
            return accounts.list_invites(conn, clock.now())

    @r.post("/api/invites", status_code=201)
    def new_invite(admin: Admin, body: NewInviteIn) -> dict:
        with db.connect() as conn:
            iid, token = accounts.create_invite(conn, clock.now(), note=body.note, by=admin.id)
            inv = next(i for i in accounts.list_invites(conn, clock.now()) if i["id"] == iid)
        return {**inv, "url": accounts.invite_url(settings.frontend_url, token)}

    @r.delete("/api/invites/{invite_id}", status_code=204)
    def delete_invite(_: Admin, invite_id: int) -> None:
        with db.connect() as conn:
            if not accounts.delete_invite(conn, invite_id):
                raise HTTPException(404, "Einladung nicht gefunden")

    return r
