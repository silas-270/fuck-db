"""Anträge je Monat: Anspruch berechnen und den Antrag vorbereiten, sobald er fertig ist.

Vorbereitet wird, sobald im laufenden Monat die Obergrenze erreicht ist (Text steht, Versand erst ab dem
1. des Folgemonats, Teil C Nr. 8.2) oder wenn ein vergangener Monat einen Anspruch über 4 € hat. Bis zum
Versand wird der Text immer frisch aus den bestätigten Fällen erzeugt, später bestätigte Fälle des Monats
kommen also noch mit (mehr Fälle = Puffer, falls die Bahn einzelne ablehnt).
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from tracker import claim, repo
from tracker.clock import to_berlin


def month_claim(conn: sqlite3.Connection, user_id: int, month: str) -> claim.Claim:
    price = claim.price_for(month, repo.receipt_prices(conn, user_id))
    return claim.evaluate(month, repo.list_confirmed(conn, user_id, month), price)


def update_claims(conn: sqlite3.Connection, now: datetime) -> list[str]:
    """Antragsstatus aller Nutzer fortschreiben. Gibt die Monate zurück, die neu vorbereitet wurden."""
    fresh = []
    for (uid,) in conn.execute("SELECT id FROM users ORDER BY id").fetchall():
        fresh += update_user_claims(conn, uid, now)
    return fresh


def update_user_claims(conn: sqlite3.Connection, user_id: int, now: datetime) -> list[str]:
    current = to_berlin(now).strftime("%Y-%m")
    months = set(repo.confirmed_months(conn, user_id)) | {
        r[0]
        for r in conn.execute("SELECT month FROM claims WHERE user_id = ? AND sent_at IS NULL", (user_id,))
    }
    fresh = []
    for month in sorted(m for m in months if m <= current):
        row = repo.get_claim(conn, user_id, month)
        if row is not None and row["sent_at"]:
            continue
        c = month_claim(conn, user_id, month)
        # laufender Monat: Text steht ab Obergrenze; vergangener Monat: alles über 4 € geht raus
        ready = c.cap_reached if month == current else c.due
        reason = None if not ready else "cap" if month == current else "month_end"
        if reason is None:
            if row is not None:
                repo.drop_claim(conn, user_id, month)  # z. B. reicht es nach einem ✗ nicht mehr
            continue
        if row is None or row["reason"] != reason:
            repo.prepare_claim(conn, user_id, month, reason, now)
            fresh.append(month)
    return fresh
