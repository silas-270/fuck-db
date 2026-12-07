"""Bahnhofsverzeichnis (EVA-Nummern) für die Suche im Dashboard."""

from __future__ import annotations

import csv
from importlib import resources

from tracker import repo
from tracker.db import Database


def load_bundled(db: Database) -> int:
    """Lädt die mitgelieferte Liste, falls die Tabelle leer ist. Gibt die Anzahl zurück."""
    with db.connect() as conn:
        n = conn.execute("SELECT count(*) FROM stations").fetchone()[0]
        if n:
            return n
        text = resources.files("tracker").joinpath("data/stations_de.csv").read_text("utf-8")
        rows = [(r["eva"], r["name"]) for r in csv.DictReader(text.splitlines(), delimiter=";")]
        repo.upsert_stations(conn, rows)
        return len(rows)
