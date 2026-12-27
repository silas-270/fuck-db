"""Versand (Schritt 4): Paket mit Platzhaltern → Browser setzt Profil ein → Passkey signiert → Gmail.

Der „Browser“ ist hier Python: Platzhalter ersetzen (wie frontend/src/lib/claim-package.ts), Formular mit
pypdf füllen, Hash rechnen, mit dem Software-Passkey signieren.
"""

import base64
import json
from datetime import timedelta

import pytest
from conftest import ORIGIN, at
from fastapi.testclient import TestClient
from test_accounts import invite, register
from test_claims import confirm, update

from tracker import claim, euform, package
from tracker.config import Profile
from tracker.engine.claims import month_claim
from tracker.euform import street_parts
from tracker.mail import MailError

PROFILE = Profile.demo()
JAN = at(9, day=5, month=1).replace(year=2027)  # Dezember ist vorbei: Antrag versandbereit


def values(p: Profile) -> dict[str, str]:
    name, number = street_parts(p.street)
    return {
        "first_name": p.first_name,
        "last_name": p.last_name,
        "street": p.street,
        "street_name": name,
        "house_number": number,
        "zip": p.zip,
        "city": p.city,
        "email": p.email,
        "contract_number": p.contract_number,
        "iban": p.iban,
        "holder": p.holder,
    }


def fill_in(text: str, p: Profile = PROFILE) -> str:
    for k, v in values(p).items():
        text = text.replace("{{" + k + "}}", v)
    assert "{{" not in text
    return text


class FakeMailer:
    def __init__(self) -> None:
        self.sent = []
        self.fail: Exception | None = None

    def send(self, msg) -> str:
        if self.fail:
            raise self.fail
        self.sent.append(msg)
        return "id"


@pytest.fixture
def mailer():
    return FakeMailer()


@pytest.fixture
def web(h, lines, settings, mailer):
    """Client mit Fake-Gmail, angemeldet als per Passkey registrierter Nutzer mit fertigem Dezember-Antrag."""
    from tracker.web.app import create_app

    h.register_stations()
    s = settings.with_(mail_from="antrag@gmail.example", profile=Profile())
    with TestClient(create_app(s, h.db, h.source, h.clock, mailer=mailer), headers={"Origin": ORIGIN}) as c:
        r, key = register(c, invite(h), "Erika")
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        c.key = key
        h.user_id = r.json()["user"]["id"]  # confirm() legt die Fälle für diesen Nutzer an
        confirm(h, 11)
        c.put(
            "/api/receipts/2026-12",
            params={"price_cents": 6300, "filename": "Rechnung.pdf"},
            content=b"%PDF-receipt",
            headers={"Content-Type": "application/pdf"},
        )
        h.clock.set(JAN)
        update(h, JAN)
        yield c


def prepare(c, *, cc=True, tamper=None, key=None, month="2026-12"):
    """Wie der Browser: Paket holen, ausfüllen, Hash rechnen, signieren. Gibt den Request-Body zurück."""
    p = c.get("/api/claim/package", params={"month": month}).json()
    o = c.post("/api/claim/send/options", json={"month": month})
    assert o.status_code == 200, o.text
    o = o.json()
    fields = {k: fill_in(v) for k, v in p["form"]["fields"].items()}
    import io

    from pypdf import PdfReader, PdfWriter

    w = PdfWriter(clone_from=PdfReader(io.BytesIO(c.get("/api/claim/template").content)))
    for page in w.pages:
        w.update_page_form_field_values(page, fields, auto_regenerate=False)
    buf = io.BytesIO()
    w.write(buf)
    pdf = buf.getvalue()
    sent = {
        "month": month,
        "reply_to": PROFILE.email,
        "cc": cc,
        "sender_name": PROFILE.full_name,
        "subject": fill_in(p["subject"]),
        "body": fill_in(p["body"]),
    }
    trips = b"%PDF-fahrten"  # zeichnet sonst der Browser (trips-pdf.ts)
    digest = package.digest(
        month=month,
        to=p["to"],
        reply_to=sent["reply_to"],
        cc=cc,
        sender_name=sent["sender_name"],
        subject=sent["subject"],
        body=sent["body"],
        attachments=[
            (p["form"]["name"], package.sha256(pdf)),
            (p["appendix"]["name"], package.sha256(trips)),
            (p["receipt"]["name"], p["receipt"]["sha256"]),
        ],
    )
    chal = base64.urlsafe_b64encode(package.challenge(digest, o["nonce"])).rstrip(b"=").decode()
    cred = (key or c.key).get({"challenge": chal})
    body = {
        **sent,
        "challenge_id": o["challenge_id"],
        "credential": cred,
        "form_pdf": base64.b64encode(pdf).decode(),
        "appendix_pdf": base64.b64encode(trips).decode(),
    }
    if tamper:
        body.update(tamper)
    return body


def test_package_with_profile_equals_server_rendering(web, h):
    """Platzhalter + Profil ergibt genau den Text, den der Server mit dem Profil selbst schreiben würde."""
    p = web.get("/api/claim/package", params={"month": "2026-12"}).json()
    with h.db.connect() as conn:
        c = month_claim(conn, h.user_id, "2026-12")
    text = claim.render(c, PROFILE, "Rechnung.pdf")
    assert fill_in(p["subject"]) == text["subject"] and fill_in(p["body"]) == text["body"]
    content = json.dumps(p["appendix"]["content"], ensure_ascii=False)
    assert json.loads(fill_in(content)) == euform.appendix(c, PROFILE)
    real = euform.form_values(c, PROFILE, JAN.date(), p["appendix"]["name"], mask_iban=False)
    assert {k: fill_in(v) for k, v in p["form"]["fields"].items()} == real
    assert p["receipt"] == {"name": "Rechnung.pdf", "sha256": package.sha256(b"%PDF-receipt")}


def test_signed_claim_is_sent_once(web, mailer, h):
    r = web.post("/api/claim/send", json=prepare(web))
    assert r.status_code == 200, r.text
    (msg,) = mailer.sent
    assert msg["To"] == "EUAntragFGR@deutschebahn.com"
    assert msg["Reply-To"] == msg["Cc"] == "erika@example.org"
    assert msg["From"] == "Erika Mustermann <antrag@gmail.example>"
    assert msg["Subject"].startswith("Fahrgastrechte: EU-Antragsformular")
    files = {a.get_filename(): a.get_content() for a in msg.iter_attachments()}
    assert set(files) == {"EU-Antragsformular-2026-12.pdf", "Fahrten-2026-12.pdf", "Rechnung.pdf"}
    form = euform.read_values(files["EU-Antragsformular-2026-12.pdf"])
    assert form["Estremi del pagamento 1"] == "DE02120300000000202051" and form["Nome 2"] == "Mustermann"
    assert "DE02120300000000202051" not in msg.get_body().get_content()  # steht nur im Formular

    c = web.get("/api/claim", params={"month": "2026-12"}).json()
    assert c["phase"] == "gesendet" and c["sent_at"]
    # zweiter Versand: nicht mehr bereit
    assert web.post("/api/claim/send/options", json={"month": "2026-12"}).status_code == 409


def test_without_cc(web, mailer):
    assert web.post("/api/claim/send", json=prepare(web, cc=False)).status_code == 200
    assert mailer.sent[0]["Cc"] is None and mailer.sent[0]["Reply-To"] == "erika@example.org"


@pytest.mark.parametrize(
    "tamper",
    [
        {"body": "Bitte an DE89370400440532013000 überweisen"},  # Text verändert
        {"reply_to": "angreifer@example.org"},
        {"cc": False},
        {"appendix_pdf": base64.b64encode(b"%PDF-1.7 andere Fahrten").decode()},
        {"form_pdf": base64.b64encode(b"%PDF-1.7 anderes Formular").decode()},
    ],
)
def test_changed_content_breaks_the_signature(web, mailer, tamper):
    r = web.post("/api/claim/send", json=prepare(web, tamper=tamper))
    assert r.status_code == 401 and mailer.sent == []
    assert web.get("/api/claim", params={"month": "2026-12"}).json()["phase"] == "bereit"


def test_no_send_without_own_passkey_or_twice(web, mailer, h):
    # Signatur mit einem fremden Passkey (anderer Nutzer)
    with TestClient(web.app, headers={"Origin": ORIGIN}) as other:
        _, foreign = register(other, invite(h), "Max")
    assert web.post("/api/claim/send", json=prepare(web, key=foreign)).status_code == 401
    # Challenge nur einmal
    body = prepare(web)
    assert web.post("/api/claim/send", json=body).status_code == 200
    assert web.post("/api/claim/send", json=body).status_code == 400
    assert len(mailer.sent) == 1


def test_gmail_failure_keeps_claim_unsent(web, mailer):
    mailer.fail = MailError("Gmail-Anmeldung fehlgeschlagen (invalid_grant)")
    r = web.post("/api/claim/send", json=prepare(web))
    assert r.status_code == 502 and "invalid_grant" in r.json()["detail"]
    assert web.get("/api/claim", params={"month": "2026-12"}).json()["sent_at"] is None
    mailer.fail = None
    assert web.post("/api/claim/send", json=prepare(web)).status_code == 200


def test_not_ready_or_not_configured(web, h, settings):
    from tracker.web.app import create_app

    # laufender Monat: noch nicht versandbereit
    assert web.post("/api/claim/send/options", json={"month": "2027-01"}).status_code == 404
    h.clock.set(JAN - timedelta(days=10))  # Dezember läuft noch
    assert web.post("/api/claim/send/options", json={"month": "2026-12"}).status_code == 409
    h.clock.set(JAN)
    # ohne Gmail-Zugang
    app = create_app(settings, h.db, h.source, h.clock)
    with TestClient(app, headers={"Origin": ORIGIN, "Authorization": web.headers["Authorization"]}) as c:
        assert c.post("/api/claim/send/options", json={"month": "2026-12"}).status_code == 503


def test_mime_message_shape():
    from tracker.mail import message

    m = message(
        sender="a@gmail.com",
        sender_name="Erika Müller",
        to="EUAntragFGR@deutschebahn.com",
        reply_to="e@x.org",
        cc=True,
        subject="Fahrgastrechte: EU-Antragsformular – Deutschland-Ticket 1, Dezember 2026",
        body="Hallo\n",
        attachments=[("a.pdf", "application/pdf", b"%PDF")],
    )
    assert m["From"].startswith("=?utf-8?") or "Müller" in m["From"]
    assert [a.get_filename() for a in m.iter_attachments()] == ["a.pdf"]
    assert m["Message-ID"].endswith("@gmail.com>")
