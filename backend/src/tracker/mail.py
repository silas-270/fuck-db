"""Versand per Gmail-API (Railway Hobby sperrt SMTP). Ein zentrales Gmail-Konto verschickt für alle;
Antworten der Bahn gehen per Reply-To (und auf Wunsch CC) direkt an den Nutzer.

Einrichten: scripts/gmail_token.py liefert das Refresh-Token. Die OAuth-App in der Google Cloud Console muss
auf „In Produktion“ stehen, sonst läuft das Token nach 7 Tagen ab (ACCOUNTS.md).
Nichts hier wird gespeichert oder geloggt: Mail und Anhänge liegen nur während des Versands im Speicher.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import Protocol

import httpx

TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"


class MailError(Exception):
    pass


class Mailer(Protocol):
    def send(self, msg: EmailMessage) -> str: ...


def message(
    *,
    sender: str,
    sender_name: str,
    to: str,
    reply_to: str,
    cc: bool,
    subject: str,
    body: str,
    attachments: list[tuple[str, str, bytes]],
) -> EmailMessage:
    """attachments = (Name, MIME-Typ, Inhalt)"""
    msg = EmailMessage()
    msg["From"] = formataddr((sender_name, sender))
    msg["To"] = to
    msg["Reply-To"] = reply_to
    if cc:
        msg["Cc"] = reply_to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
    msg.set_content(body)
    for name, ctype, data in attachments:
        maintype, subtype = ctype.split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    return msg


@dataclass
class GmailMailer:
    client_id: str
    client_secret: str = field(repr=False)
    refresh_token: str = field(repr=False)
    timeout: float = 30.0

    def _access_token(self, client: httpx.Client) -> str:
        r = client.post(
            TOKEN_URL,
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": self.refresh_token,
                "grant_type": "refresh_token",
            },
        )
        if r.status_code != 200:
            # invalid_grant: Token abgelaufen/widerrufen (App noch im Testmodus?) — keine Details ins Log
            raise MailError(f"Gmail-Anmeldung fehlgeschlagen ({r.json().get('error', r.status_code)})")
        return r.json()["access_token"]

    def send(self, msg: EmailMessage) -> str:
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        with httpx.Client(timeout=self.timeout) as client:
            token = self._access_token(client)
            r = client.post(SEND_URL, json={"raw": raw}, headers={"Authorization": f"Bearer {token}"})
        if r.status_code != 200:
            raise MailError(f"Gmail hat nicht verschickt (HTTP {r.status_code})")
        return r.json().get("id", "")


@dataclass
class OutboxMailer:
    """Nur zum lokalen Testen (MAIL_OUTBOX): legt die Mail als .eml-Datei ab, statt sie zu verschicken.
    Achtung: Die Datei enthält das Profil im Klartext. Nie in Produktion setzen."""

    directory: str

    def send(self, msg: EmailMessage) -> str:
        from pathlib import Path

        d = Path(self.directory)
        d.mkdir(parents=True, exist_ok=True)
        name = msg["Message-ID"].strip("<>").split("@")[0] + ".eml"
        (d / name).write_bytes(msg.as_bytes())
        return name
