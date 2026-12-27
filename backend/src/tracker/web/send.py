"""Antrag verschicken (ACCOUNTS.md, Schritt 4): nur mit gültiger Passkey-Signatur über genau diese Sendung.

1. /api/claim/send/options: Nonce und die Passkeys des Nutzers.
2. Der Browser füllt das Formular aus, rechnet den Hash der Sendung (package.digest) und lässt den Passkey
   die Challenge sha256(digest|nonce) signieren.
3. /api/claim/send: Der Server rechnet den Hash über das, was ankommt, prüft die Signatur und verschickt per
   Gmail. Gespeichert wird nur der Zeitpunkt („Monat X versendet“); Mail und Anhänge nur im Speicher.
"""

from __future__ import annotations

import base64
import binascii
import logging
import re
import secrets
from typing import Any
from urllib.parse import urlparse

import webauthn
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from webauthn.helpers import bytes_to_base64url, parse_authentication_credential_json
from webauthn.helpers.exceptions import WebAuthnException

from tracker import accounts, claim, mail, package, repo
from tracker.clock import Clock, to_berlin
from tracker.config import Settings
from tracker.db import Database
from tracker.engine.claims import month_claim
from tracker.web.auth import User, _Challenge, _Challenges

log = logging.getLogger("tracker.send")

EMAIL = re.compile(r"^[^@\s<>,;\"]+@[^@\s<>,;\"]+\.[A-Za-z]{2,}$")
PDF_MAX = 3 * 1024 * 1024
TEXT_MAX = 100_000


class OptionsIn(BaseModel):
    month: str


class SendIn(BaseModel):
    challenge_id: str
    credential: dict[str, Any]
    month: str
    reply_to: str = Field(max_length=200)
    cc: bool = True
    sender_name: str = Field(max_length=100)
    subject: str = Field(max_length=300)
    body: str = Field(max_length=TEXT_MAX)
    form_pdf: str  # Base64
    appendix_pdf: str  # Base64


def decode_pdf(data: str, what: str) -> bytes:
    try:
        pdf = base64.b64decode(data, validate=True)
    except binascii.Error as e:
        raise HTTPException(422, f"{what} ungültig") from e
    if not pdf.startswith(b"%PDF-") or len(pdf) > PDF_MAX:
        raise HTTPException(422, f"{what} ist kein PDF oder zu groß")
    return pdf


def router(settings: Settings, db: Database, clock: Clock, mailer: mail.Mailer | None) -> APIRouter:
    r = APIRouter()
    challenges = _Challenges()

    def origin(request: Request) -> str:
        o = (request.headers.get("origin") or "").rstrip("/")
        if o not in settings.cors_origins:
            raise HTTPException(403, "Unbekannte Herkunft")
        return o

    def ready_claim(user_id: int, month: str) -> claim.Claim:
        """Nur ein vorbereiteter, fälliger, noch nicht versendeter Antrag mit Rechnung geht raus."""
        with db.connect() as conn:
            row = repo.get_claim(conn, user_id, month)
            if row is None:
                raise HTTPException(404, "Für diesen Monat ist noch kein Antrag vorbereitet")
            c = month_claim(conn, user_id, month)
        phase = c.phase(to_berlin(clock.now()).date(), sent=bool(row["sent_at"]))
        if phase != "bereit":
            raise HTTPException(409, f"Antrag ist nicht versandbereit ({phase})")
        return c

    @r.post("/api/claim/send/options")
    def send_options(request: Request, user: User, body: OptionsIn) -> dict:
        o = origin(request)
        if mailer is None or not settings.mail_from:
            raise HTTPException(503, "Versand ist auf dem Server noch nicht eingerichtet (Gmail)")
        ready_claim(user.id, body.month)
        nonce = secrets.token_urlsafe(16)
        cid = challenges.put(
            _Challenge(b"", o, "send", {"user_id": user.id, "month": body.month, "nonce": nonce})
        )
        with db.connect() as conn:
            creds = [bytes_to_base64url(c["id"]) for c in accounts.user_credentials(conn, user.id)]
        return {"challenge_id": cid, "nonce": nonce, "credentials": creds}

    @r.post("/api/claim/send")
    def send(user: User, body: SendIn) -> dict:
        c = challenges.take(body.challenge_id, "send")
        if c.data["user_id"] != user.id or c.data["month"] != body.month:
            raise HTTPException(400, "Anfrage passt nicht zu diesem Antrag")
        ready_claim(user.id, body.month)
        if mailer is None or not settings.mail_from:
            raise HTTPException(503, "Versand ist auf dem Server noch nicht eingerichtet (Gmail)")
        if not EMAIL.match(body.reply_to):
            raise HTTPException(422, "E-Mail-Adresse im Profil ist ungültig")
        if "\n" in body.sender_name or "\r" in body.sender_name or not body.sender_name.strip():
            raise HTTPException(422, "Name ungültig")
        if not body.subject.startswith(claim.SUBJECT_PREFIX) or "\n" in body.subject:
            raise HTTPException(422, "Betreff ungültig")
        pdf = decode_pdf(body.form_pdf, "Formular")
        appendix = decode_pdf(body.appendix_pdf, "Fahrtenübersicht")

        with db.connect() as conn:
            receipt = repo.receipt_file(conn, user.id, body.month)
            row = accounts.get_credential(conn, parse_authentication_credential_json(body.credential).raw_id)
        if receipt is None:
            raise HTTPException(409, "Rechnung fehlt")
        names = claim.attachment_names(body.month, receipt["filename"])
        files = [
            (names["form"], "application/pdf", pdf),
            (names["appendix"], "application/pdf", appendix),
            (receipt["filename"], receipt["content_type"], receipt["data"]),
        ]
        digest = package.digest(
            month=body.month,
            to=settings.claim_to,
            reply_to=body.reply_to,
            cc=body.cc,
            sender_name=body.sender_name,
            subject=body.subject,
            body=body.body,
            attachments=[(n, package.sha256(d)) for n, _, d in files],
        )
        if row is None or row["user_id"] != user.id:
            raise HTTPException(401, "Dieser Passkey gehört nicht zu deinem Konto")
        try:
            v = webauthn.verify_authentication_response(
                credential=body.credential,
                expected_challenge=package.challenge(digest, c.data["nonce"]),
                expected_rp_id=urlparse(c.origin).hostname or "",
                expected_origin=c.origin,
                credential_public_key=row["public_key"],
                credential_current_sign_count=row["sign_count"],
                require_user_verification=True,
            )
        except WebAuthnException as e:
            # Auch, wenn unterwegs etwas am Antrag verändert wurde: dann passt der Hash nicht mehr
            raise HTTPException(401, "Signatur passt nicht zu diesem Antrag") from e

        now = clock.now()
        with db.connect() as conn:
            accounts.touch_credential(conn, row["id"], v.new_sign_count, now)
            if not repo.mark_claim_sent(conn, user.id, body.month, now):
                raise HTTPException(409, "Dieser Antrag wurde schon verschickt")
        msg = mail.message(
            sender=settings.mail_from,
            sender_name=body.sender_name,
            to=settings.claim_to,
            reply_to=body.reply_to,
            cc=body.cc,
            subject=body.subject,
            body=body.body,
            attachments=files,
        )
        try:
            mailer.send(msg)
        except Exception as e:
            with db.connect() as conn:
                repo.mark_claim_sent(conn, user.id, body.month, None)
            log.warning(
                "Versand für Nutzer %d, Monat %s gescheitert: %s", user.id, body.month, type(e).__name__
            )
            detail = str(e) if isinstance(e, mail.MailError) else "Gmail nicht erreichbar"
            raise HTTPException(502, f"Nicht verschickt: {detail}") from e
        log.info("Antrag verschickt: Nutzer %d, Monat %s", user.id, body.month)
        return {"sent_at": now.isoformat()}

    return r
