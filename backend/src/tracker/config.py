"""Einstellungen. Alles Geheime/Persönliche kommt ausschließlich aus Env-Variablen."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields, replace
from datetime import timedelta
from pathlib import Path


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


# Regulärer Monatspreis des Deutschland-Tickets ab Monat (YYYY-MM). Nur Rückfall für die Prognose, solange
# für keinen Monat eine Rechnung hochgeladen ist; maßgeblich ist der gezahlte Preis (Teil C Nr. 8.1).
# 63,00 € seit 01/2026, 66,80 € ab 01/2027 (Beschluss Koordinierungsrat 30.09.2026).
REGULAR_PRICES_CENTS = {"2025-01": 5800, "2026-01": 6300, "2027-01": 6680}


def regular_price_cents(month: str) -> int:
    prices = sorted(REGULAR_PRICES_CENTS.items())
    return next((v for k, v in reversed(prices) if k <= month), prices[0][1])


@dataclass(frozen=True)
class Profile:
    """Antragsteller (Deutschlandticket-Abo). Nur aus Env-Variablen, nie im Repo."""

    first_name: str = ""
    last_name: str = ""
    street: str = ""
    zip: str = ""
    city: str = ""
    email: str = ""
    contract_number: str = ""
    iban: str = field(default="", repr=False)
    account_holder: str = ""

    OPTIONAL = ("account_holder",)

    @classmethod
    def from_env(cls) -> Profile:
        e = os.environ
        return cls(
            first_name=e.get("USER_FIRST_NAME", "").strip(),
            last_name=e.get("USER_LAST_NAME", "").strip(),
            street=e.get("USER_STREET", "").strip(),
            zip=e.get("USER_ZIP", "").strip(),
            city=e.get("USER_CITY", "").strip(),
            email=e.get("USER_EMAIL", "").strip(),
            contract_number=e.get("USER_CONTRACT_NUMBER", "").strip(),
            iban=e.get("USER_IBAN", "").replace(" ", "").upper(),
            account_holder=e.get("USER_ACCOUNT_HOLDER", "").strip(),
        )

    @classmethod
    def demo(cls) -> Profile:
        return cls(
            "Erika",
            "Mustermann",
            "Musterstraße 1",
            "12345",
            "Musterstadt",
            "erika@example.org",
            "D-TICKET-0000",
            "DE02120300000000202051",
        )

    def missing(self) -> list[str]:
        """Env-Namen der fehlenden Pflichtfelder."""
        return [
            "USER_" + f.name.upper()
            for f in fields(self)
            if f.name not in self.OPTIONAL and not getattr(self, f.name)
        ]

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def holder(self) -> str:
        return self.account_holder or self.full_name

    @property
    def iban_masked(self) -> str:
        if len(self.iban) < 8:
            return "•" * len(self.iban)
        return f"{self.iban[:4]} •••• •••• {self.iban[-4:]}"

    def public(self) -> dict:
        """Für Anzeige/API: IBAN maskiert."""
        return {
            "first_name": self.first_name,
            "last_name": self.last_name,
            "street": self.street,
            "zip": self.zip,
            "city": self.city,
            "email": self.email,
            "contract_number": self.contract_number,
            "iban": self.iban_masked,
            "account_holder": self.holder,
        }


@dataclass(frozen=True)
class Settings:
    # Engine
    collect_interval: timedelta = timedelta(minutes=5)  # jede Strecke in festem Takt
    case_threshold_min: int = 20  # Ankunftsverspätung in B, ab der ein Fall entsteht (Teil C Nr. 8.1)
    board_lookback: timedelta = timedelta(minutes=60)  # echte Werte bleiben so lange sichtbar
    board_window_min: int = 120
    close_timeout: timedelta = timedelta(hours=4)  # ohne echte Ankunft: nach Soll-Ende ohne Fall schließen
    # geschlossene Fahrten ohne offenen Fall löschen; so lange dienen sie als Anschlüsse (smarter Modus)
    purge_after: timedelta = timedelta(days=40)
    match_window: timedelta = timedelta(hours=6)  # Zuordnung ohne journeyId
    max_requests_per_second: int = 8  # API erlaubt 10/s, etwas Abstand
    tick_seconds: float = 30.0

    # Infrastruktur
    data_dir: Path = Path("data")
    source: str = "openboards"  # openboards | sim
    sim_speed: float = 60.0
    db_client_id: str = ""
    db_api_key: str = field(default="", repr=False)
    openboards_url: str = "https://apis.deutschebahn.com/db-api-marketplace/apis/open-boards/v1"
    # Origins des Frontends (CORS), z. B. GitHub Pages; lokal der Next.js-Dev-Server.
    # Zugleich die Origins, an denen Passkeys gelten (RP-ID = Hostname der Origin).
    cors_origins: tuple[str, ...] = ("http://localhost:3000",)
    frontend_url: str = "http://localhost:3000"  # für Einladungslinks, mit Pfad (GitHub Pages: /fuck-db)
    # Versand per Gmail-API (scripts/gmail_token.py); ohne diese Werte ist Versenden aus
    gmail_client_id: str = ""
    gmail_client_secret: str = field(default="", repr=False)
    gmail_refresh_token: str = field(default="", repr=False)
    mail_from: str = ""  # Adresse des Gmail-Kontos
    claim_to: str = "EUAntragFGR@deutschebahn.com"  # zum Testen auf die eigene Adresse umbiegen
    mail_outbox: str = ""  # nur lokal: Mails als .eml-Dateien ablegen statt senden
    profile: Profile = field(default_factory=Profile)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "tracker.db"

    @property
    def demo(self) -> bool:
        return self.source == "sim"

    @classmethod
    def from_env(cls) -> Settings:
        e = os.environ
        source = e.get("TRACKER_SOURCE", "openboards")
        profile = Profile.from_env()
        if source == "sim" and profile.missing():
            profile = Profile.demo()
        return cls(
            collect_interval=timedelta(minutes=_int("COLLECT_INTERVAL_MIN", 5)),
            case_threshold_min=_int("CASE_THRESHOLD_MIN", 20),
            data_dir=Path(e.get("DATA_DIR", "data")),
            source=source,
            sim_speed=float(e.get("SIM_SPEED", 60)),
            db_client_id=e.get("DB_CLIENT_ID", ""),
            db_api_key=e.get("DB_API_KEY", ""),
            cors_origins=tuple(
                o.strip().rstrip("/")
                for o in e.get("CORS_ORIGINS", "http://localhost:3000").split(",")
                if o.strip()
            ),
            frontend_url=e.get("FRONTEND_URL", "http://localhost:3000").rstrip("/"),
            gmail_client_id=e.get("GMAIL_CLIENT_ID", ""),
            gmail_client_secret=e.get("GMAIL_CLIENT_SECRET", ""),
            gmail_refresh_token=e.get("GMAIL_REFRESH_TOKEN", ""),
            mail_from=e.get("MAIL_FROM", ""),
            claim_to=e.get("CLAIM_TO", "EUAntragFGR@deutschebahn.com"),
            mail_outbox=e.get("MAIL_OUTBOX", ""),
            profile=profile,
        )

    def check(self) -> None:
        """Startprüfung außerhalb des Demo-Modus."""
        if self.demo:
            return
        # Das Profil aus USER_* ist optional: Es wird nur noch einmalig ins verschlüsselte Profil
        # übernommen (GET /api/profile/legacy) und bis Schritt 4 für die Vorschau des Admins genutzt.

    def with_(self, **kw) -> Settings:
        return replace(self, **kw)
