"""Antrag als Paket für den Browser (ACCOUNTS.md, Schritt 4).

Das Profil kennt nur der Browser. Der Server erzeugt deshalb Betreff, Begleittext, Inhalt der Anlage und die
Werte des EU-Formulars mit Platzhaltern wie {{iban}}; der Browser setzt das entschlüsselte Profil ein, macht
die beiden PDFs, zeigt alles an und lässt den Passkey den Hash der fertigen Sendung signieren (digest). Beim
Versand rechnet der Server denselben Hash über das, was ankommt, und verschickt nur bei gültiger Signatur.
"""

from __future__ import annotations

import hashlib
from datetime import date

from tracker import claim as claims
from tracker import euform
from tracker.claim import Claim
from tracker.config import Profile

# Platzhalter, die der Browser ersetzt (frontend/src/lib/claim-package.ts). holder = Kontoinhaber oder Name.
FIELDS = (
    "first_name",
    "last_name",
    "street",
    "street_name",
    "house_number",
    "zip",
    "city",
    "email",
    "contract_number",
    "iban",
    "holder",
)


def ph(name: str) -> str:
    return "{{" + name + "}}"


PLACEHOLDER = Profile(
    first_name=ph("first_name"),
    last_name=ph("last_name"),
    street=ph("street"),
    zip=ph("zip"),
    city=ph("city"),
    email=ph("email"),
    contract_number=ph("contract_number"),
    iban=ph("iban"),
    account_holder=ph("holder"),
)


def build(c: Claim, today: date, receipt: dict | None, to: str) -> dict:
    """Alles für den Antrag eines Monats, mit Platzhaltern statt Profil. receipt: Name und sha256."""
    names = claims.attachment_names(c.month, receipt["filename"] if receipt else None)
    text = claims.render(c, PLACEHOLDER, names["receipt"])
    return {
        "month": c.month,
        "to": to,
        "subject": text["subject"],
        "body": text["body"],
        "form": {
            "name": names["form"],
            "fields": euform.form_values(
                c,
                PLACEHOLDER,
                today,
                names["appendix"],
                mask_iban=False,
                street=(ph("street_name"), ph("house_number")),
            ),
        },
        "appendix": {"name": names["appendix"], "content": euform.appendix(c, PLACEHOLDER)},
        "receipt": None if receipt is None else {"name": receipt["filename"], "sha256": receipt["sha256"]},
        "placeholders": list(FIELDS),
    }


def sha256(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def digest(
    *,
    month: str,
    to: str,
    reply_to: str,
    cc: bool,
    sender_name: str,
    subject: str,
    body: str,
    attachments: list[tuple[str, str]],
) -> str:
    """Hash der Sendung: genau so auch im Browser (claim-package.ts). attachments = (Name, sha256)."""
    lines = [
        "fuck-db/claim/v1",
        month,
        to,
        reply_to,
        "cc" if cc else "no-cc",
        sender_name,
        sha256(subject),
        sha256(body),
        *(f"{name}:{h}" for name, h in attachments),
    ]
    return sha256("\n".join(lines))


def challenge(digest_hex: str, nonce: str) -> bytes:
    """WebAuthn-Challenge: bindet die Signatur an genau diese Sendung und an diese eine Anfrage."""
    return hashlib.sha256(f"{digest_hex}|{nonce}".encode()).digest()
