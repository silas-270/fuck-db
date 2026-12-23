"""SQLite-Zugriff: eine Verbindung pro Arbeitseinheit, WAL für parallele Leser."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

SCHEMA_VERSION = 12

# Verlustfreie Schritte: Version -> Anweisungen auf die nächste Version
MIGRATIONS = {
    3: [
        "ALTER TABLE runs ADD COLUMN coupled TEXT NOT NULL DEFAULT '[]'",
        "ALTER TABLE confirmed_cases ADD COLUMN coupled TEXT NOT NULL DEFAULT '[]'",
    ],
    # Fall = echte Ankunft in B ab 20 min (Teil C Nr. 8.1), nicht mehr das Maximum unterwegs.
    # Offene Fälle nach alter Regel fliegen raus; bestätigte bleiben, zählen aber nur mit Ankunft >= 20.
    4: [
        "DELETE FROM delay_cases WHERE run_id IN (SELECT id FROM runs WHERE end_type IS NOT 'REAL' "
        "OR end_delay_min IS NULL OR end_delay_min < 20)",
        *(
            f"ALTER TABLE runs DROP COLUMN {c}"
            for c in ("max_delay_min", "max_delay_eva", "max_delay_station", "max_delay_planned")
        ),
        *(
            f"ALTER TABLE confirmed_cases DROP COLUMN {c}"
            for c in ("max_delay_min", "max_delay_station", "max_delay_planned")
        ),
    ],
    # Bahnunternehmen je Fahrt (EU-Formular 3.1 fragt danach)
    5: [
        "ALTER TABLE runs ADD COLUMN operator TEXT",
        "ALTER TABLE confirmed_cases ADD COLUMN operator TEXT",
    ],
    # Fahrten bleiben länger (Anschlüsse für den smarten Modus), daher Index für die Zeitsuche
    6: ["CREATE INDEX IF NOT EXISTS runs_start ON runs(watch_id, planned_start)"],
    # Konten: Die übrigen neuen Tabellen legt schema.sql an; users muss schon vor Schritt 8 da sein,
    # weil dort Spalten darauf verweisen (gleiche Definition wie in schema.sql)
    7: [
        "CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, handle BLOB NOT NULL UNIQUE, "
        "name TEXT NOT NULL, is_admin INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)"
    ],
    # Daten je Nutzer. Bestehende Zeilen bekommen erst einmal keinen Besitzer (NULL); sie gehen an den
    # ersten Admin (accounts.adopt_orphans), sobald es einen gibt.
    8: [
        "DROP INDEX IF EXISTS confirmed_month",
        "ALTER TABLE watches ADD COLUMN user_id INTEGER REFERENCES users(id)",
        "ALTER TABLE confirmed_cases ADD COLUMN user_id INTEGER REFERENCES users(id)",
        "CREATE TABLE claims_v9 (user_id INTEGER REFERENCES users(id), month TEXT NOT NULL, "
        "reason TEXT NOT NULL, prepared_at TEXT NOT NULL, sent_at TEXT, PRIMARY KEY (user_id, month))",
        "INSERT INTO claims_v9 (month, reason, prepared_at, sent_at) "
        "SELECT month, reason, prepared_at, sent_at FROM claims",
        "DROP TABLE claims",
        "ALTER TABLE claims_v9 RENAME TO claims",
        "CREATE TABLE receipts_v9 (user_id INTEGER REFERENCES users(id), month TEXT NOT NULL, "
        "price_cents INTEGER NOT NULL, filename TEXT NOT NULL, content_type TEXT NOT NULL, "
        "data BLOB NOT NULL, uploaded_at TEXT NOT NULL, PRIMARY KEY (user_id, month))",
        "INSERT INTO receipts_v9 (month, price_cents, filename, content_type, data, uploaded_at) "
        "SELECT month, price_cents, filename, content_type, data, uploaded_at FROM receipts",
        "DROP TABLE receipts",
        "ALTER TABLE receipts_v9 RENAME TO receipts",
    ],
    9: [],  # verschlüsseltes Profil: nur neue Tabellen (schema.sql)
    10: [],  # Routen: nur neue Tabellen
    # Eine Reise mit Umstiegen ist ein Fall. delay_cases bleibt stehen, bis journeys.backfill die offenen
    # Fälle übernommen hat (erster Takt der Engine).
    11: [
        "ALTER TABLE confirmed_cases ADD COLUMN legs TEXT",
        "ALTER TABLE confirmed_cases ADD COLUMN planned TEXT NOT NULL DEFAULT '[]'",
    ],
}


def ts(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        raise ValueError("naive datetime")
    return dt.astimezone(UTC).isoformat(timespec="seconds")


def dt(s: str | None) -> datetime | None:
    return None if s is None else datetime.fromisoformat(s)


class Database:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def migrate(self) -> None:
        """Legt das Schema an. Bekannte Versionen werden verlustfrei angehoben (MIGRATIONS),
        unbekannte ältere verworfen."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        schema = resources.files("tracker").joinpath("schema.sql").read_text(encoding="utf-8")
        with self.connect() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            while version in MIGRATIONS:
                for stmt in MIGRATIONS[version]:
                    conn.execute(stmt)
                version += 1
            if version != SCHEMA_VERSION:
                conn.execute("PRAGMA foreign_keys=OFF")
                tables = [
                    r[0]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                    )
                ]
                for t in tables:
                    conn.execute(f'DROP TABLE "{t}"')
            conn.executescript(schema)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()
