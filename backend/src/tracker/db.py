"""SQLite-Zugriff: eine Verbindung pro Arbeitseinheit, WAL für parallele Leser."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

SCHEMA_VERSION = 8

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
    7: [],  # Konten: nur neue Tabellen, die schema.sql anlegt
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
