"""Konten: Nutzer, Passkeys, Einladungen, Anmeldungen (ACCOUNTS.md, Schritt 1).

Tokens (Einladung, Anmeldung) liegen nur als SHA-256-Hash in der DB: Wer die DB liest, kann sich damit
weder anmelden noch registrieren.

Erste Einladung (Admin), z. B. per `railway ssh`:
    uv run python -m tracker.accounts invite --admin
"""

from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

from tracker.db import dt, ts

INVITE_TTL = timedelta(days=7)
SESSION_IDLE = timedelta(days=90)  # unbenutzt so lange: Anmeldung verfällt
SEEN_EVERY = timedelta(hours=1)  # last_seen_at nicht bei jeder Anfrage schreiben
NAME_MAX = 60


@dataclass(frozen=True)
class Account:
    id: int
    name: str
    is_admin: bool

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "is_admin": self.is_admin}


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _account(row: sqlite3.Row) -> Account:
    return Account(row["id"], row["name"], bool(row["is_admin"]))


def clean_name(name: str) -> str:
    return " ".join(name.split())[:NAME_MAX]


# --------------------------------------------------------------------------- Einladungen
def create_invite(
    conn: sqlite3.Connection, now: datetime, *, note: str = "", is_admin: bool = False, by: int | None = None
) -> tuple[int, str]:
    """Neue Einladung: (id, Token). Das Token gibt es nur hier, die DB kennt nur seinen Hash."""
    token = secrets.token_urlsafe(32)
    cur = conn.execute(
        "INSERT INTO invites (token_hash, note, is_admin, created_by, created_at, expires_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (_hash(token), clean_name(note), int(is_admin), by, ts(now), ts(now + INVITE_TTL)),
    )
    return cur.lastrowid, token


def find_invite(conn: sqlite3.Connection, token: str, now: datetime) -> sqlite3.Row | None:
    row = conn.execute("SELECT * FROM invites WHERE token_hash = ?", (_hash(token),)).fetchone()
    return row if row and dt(row["expires_at"]) > now else None


def list_invites(conn: sqlite3.Connection, now: datetime) -> list[dict]:
    conn.execute("DELETE FROM invites WHERE expires_at <= ?", (ts(now),))
    return [
        {"id": r["id"], "note": r["note"], "created_at": r["created_at"], "expires_at": r["expires_at"]}
        for r in conn.execute("SELECT * FROM invites ORDER BY created_at DESC, id DESC")
    ]


def delete_invite(conn: sqlite3.Connection, invite_id: int) -> bool:
    return conn.execute("DELETE FROM invites WHERE id = ?", (invite_id,)).rowcount > 0


# --------------------------------------------------------------------------- Nutzer und Passkeys
def register(
    conn: sqlite3.Connection,
    invite_token: str,
    now: datetime,
    *,
    handle: bytes,
    name: str,
    credential_id: bytes,
    public_key: bytes,
    sign_count: int,
    transports: list[str],
) -> Account | None:
    """Löst die Einladung ein und legt Nutzer und Passkey an. None: Einladung nicht (mehr) gültig."""
    inv = find_invite(conn, invite_token, now)
    if inv is None:
        return None
    # Einlösen = Löschen; rowcount schützt davor, dass zwei Registrierungen dieselbe Einladung nutzen
    if conn.execute("DELETE FROM invites WHERE id = ?", (inv["id"],)).rowcount != 1:
        return None
    cur = conn.execute(
        "INSERT INTO users (handle, name, is_admin, created_at) VALUES (?, ?, ?, ?)",
        (handle, clean_name(name), inv["is_admin"], ts(now)),
    )
    conn.execute(
        "INSERT INTO credentials (id, user_id, public_key, sign_count, transports, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (credential_id, cur.lastrowid, public_key, sign_count, json.dumps(transports), ts(now)),
    )
    if inv["is_admin"]:
        adopt_orphans(conn)
    return Account(cur.lastrowid, clean_name(name), bool(inv["is_admin"]))


def get_credential(conn: sqlite3.Connection, credential_id: bytes) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT c.*, u.handle FROM credentials c JOIN users u ON u.id = c.user_id WHERE c.id = ?",
        (credential_id,),
    ).fetchone()


def touch_credential(conn: sqlite3.Connection, credential_id: bytes, sign_count: int, now: datetime) -> None:
    conn.execute(
        "UPDATE credentials SET sign_count = ?, last_used_at = ? WHERE id = ?",
        (sign_count, ts(now), credential_id),
    )


def add_credential(
    conn: sqlite3.Connection,
    user_id: int,
    now: datetime,
    *,
    credential_id: bytes,
    public_key: bytes,
    sign_count: int,
    transports: list[str],
) -> None:
    """Weiterer Passkey für ein bestehendes Konto (nach Login per Recovery-Code)."""
    conn.execute(
        "INSERT INTO credentials (id, user_id, public_key, sign_count, transports, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (credential_id, user_id, public_key, sign_count, json.dumps(transports), ts(now)),
    )


def user_credentials(conn: sqlite3.Connection, user_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT id, transports FROM credentials WHERE user_id = ? ORDER BY created_at", (user_id,)
    ).fetchall()


def user_handle(conn: sqlite3.Connection, user_id: int) -> bytes:
    return conn.execute("SELECT handle FROM users WHERE id = ?", (user_id,)).fetchone()[0]


# --------------------------------------------------------------------------- verschlüsseltes Profil
def get_profile(conn: sqlite3.Connection, user_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        return None
    keys = conn.execute("SELECT credential_id, wrap FROM profile_keys WHERE user_id = ?", (user_id,))
    return {
        "ciphertext": row["ciphertext"],
        "recovery_wrap": row["recovery_wrap"],
        "keys": [{"credential_id": k["credential_id"], "wrap": k["wrap"]} for k in keys],
        "updated_at": row["updated_at"],
    }


def put_profile(
    conn: sqlite3.Connection,
    user_id: int,
    now: datetime,
    *,
    ciphertext: str,
    recovery_wrap: str,
    recovery_auth: str,
    keys: list[tuple[bytes, str]],
) -> bool:
    """Profil neu anlegen oder ganz ersetzen (neuer Schlüssel, neuer Recovery-Code).
    False, wenn ein Passkey nicht zum Nutzer gehört."""
    own = {r["id"] for r in user_credentials(conn, user_id)}
    if any(cid not in own for cid, _ in keys):
        return False
    conn.execute("DELETE FROM profile_keys WHERE user_id = ?", (user_id,))
    conn.execute(
        "INSERT INTO profiles (user_id, ciphertext, recovery_wrap, recovery_hash, updated_at) "
        "VALUES (?, ?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET ciphertext = excluded.ciphertext, "
        "recovery_wrap = excluded.recovery_wrap, recovery_hash = excluded.recovery_hash, "
        "updated_at = excluded.updated_at",
        (user_id, ciphertext, recovery_wrap, _hash(recovery_auth), ts(now)),
    )
    conn.executemany(
        "INSERT INTO profile_keys (credential_id, user_id, wrap) VALUES (?, ?, ?)",
        [(cid, user_id, wrap) for cid, wrap in keys],
    )
    return True


def update_profile_data(conn: sqlite3.Connection, user_id: int, ciphertext: str, now: datetime) -> bool:
    return (
        conn.execute(
            "UPDATE profiles SET ciphertext = ?, updated_at = ? WHERE user_id = ?",
            (ciphertext, ts(now), user_id),
        ).rowcount
        > 0
    )


def put_profile_key(conn: sqlite3.Connection, user_id: int, credential_id: bytes, wrap: str) -> bool:
    """Profilschlüssel für einen weiteren Passkey des Nutzers hinterlegen."""
    if conn.execute("SELECT 1 FROM profiles WHERE user_id = ?", (user_id,)).fetchone() is None:
        return False
    if credential_id not in {r["id"] for r in user_credentials(conn, user_id)}:
        return False
    conn.execute(
        "INSERT INTO profile_keys (credential_id, user_id, wrap) VALUES (?, ?, ?) "
        "ON CONFLICT(credential_id) DO UPDATE SET wrap = excluded.wrap",
        (credential_id, user_id, wrap),
    )
    return True


def delete_profile(conn: sqlite3.Connection, user_id: int) -> bool:
    conn.execute("DELETE FROM profile_keys WHERE user_id = ?", (user_id,))
    return conn.execute("DELETE FROM profiles WHERE user_id = ?", (user_id,)).rowcount > 0


def user_by_recovery(conn: sqlite3.Connection, recovery_auth: str) -> Account | None:
    """Nutzer zum Recovery-Code. Der Browser schickt nur einen daraus abgeleiteten Wert, nie den Code."""
    row = conn.execute(
        "SELECT u.* FROM profiles p JOIN users u ON u.id = p.user_id WHERE p.recovery_hash = ?",
        (_hash(recovery_auth),),
    ).fetchone()
    return _account(row) if row else None


def get_user(conn: sqlite3.Connection, user_id: int) -> Account | None:
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return _account(row) if row else None


def count_users(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def create_user(conn: sqlite3.Connection, name: str, now: datetime, *, is_admin: bool = False) -> Account:
    """Nutzer ohne Passkey (nur für Tests und Werkzeuge)."""
    cur = conn.execute(
        "INSERT INTO users (handle, name, is_admin, created_at) VALUES (?, ?, ?, ?)",
        (secrets.token_bytes(32), clean_name(name), int(is_admin), ts(now)),
    )
    return Account(cur.lastrowid, clean_name(name), is_admin)


# Tabellen mit user_id
OWNED = ("routes", "watches", "journeys", "checkins", "confirmed_cases", "claims", "receipts")


def owner_id(conn: sqlite3.Connection) -> int | None:
    """Der erste Admin: Ihm gehören die Daten aus der Zeit vor den Konten und (bis Schritt 3) das Profil
    aus den USER_*-Env-Variablen."""
    return conn.execute("SELECT min(id) FROM users WHERE is_admin = 1").fetchone()[0]


def adopt_orphans(conn: sqlite3.Connection) -> int:
    """Daten ohne Besitzer (Migration auf v9) dem ersten Admin geben. Gibt die Zahl der Zeilen zurück."""
    uid = owner_id(conn)
    if uid is None:
        return 0
    return sum(
        conn.execute(f"UPDATE {t} SET user_id = ? WHERE user_id IS NULL", (uid,)).rowcount for t in OWNED
    )


def delete_account(conn: sqlite3.Connection, user_id: int) -> None:
    """Konto mit allem, was daran hängt, endgültig löschen: keine Datenreste."""
    watches = "SELECT id FROM watches WHERE user_id = ?"
    runs = f"SELECT id FROM runs WHERE watch_id IN ({watches})"
    for table in ("run_stops", "stop_obs"):
        conn.execute(f"DELETE FROM {table} WHERE run_id IN ({runs})", (user_id,))
    conn.execute(f"DELETE FROM runs WHERE watch_id IN ({watches})", (user_id,))
    conn.execute(f"DELETE FROM watch_stops WHERE watch_id IN ({watches})", (user_id,))
    for table in OWNED:
        conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))
    conn.execute("UPDATE invites SET created_by = NULL WHERE created_by = ?", (user_id,))
    for table in ("profile_keys", "profiles", "sessions", "credentials"):
        conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM users WHERE id = ?", (user_id,))


# --------------------------------------------------------------------------- Anmeldungen
def create_session(conn: sqlite3.Connection, user_id: int, now: datetime) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, created_at, last_seen_at) VALUES (?, ?, ?, ?)",
        (_hash(token), user_id, ts(now), ts(now)),
    )
    return token


def session_user(conn: sqlite3.Connection, token: str, now: datetime) -> Account | None:
    h = _hash(token)
    row = conn.execute(
        "SELECT u.*, s.last_seen_at FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
        (h,),
    ).fetchone()
    if row is None:
        return None
    seen = dt(row["last_seen_at"])
    if now - seen > SESSION_IDLE:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (h,))
        return None
    if now - seen > SEEN_EVERY:
        conn.execute("UPDATE sessions SET last_seen_at = ? WHERE token_hash = ?", (ts(now), h))
    return _account(row)


def delete_session(conn: sqlite3.Connection, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash(token),))


def invite_url(frontend_url: str, token: str) -> str:
    """Token im Fragment (#): Es landet nie in Server-Logs, auch nicht bei GitHub Pages."""
    return f"{frontend_url.rstrip('/')}/einladung/#{token}"


def main(argv: list[str] | None = None) -> None:  # pragma: no cover
    from tracker.clock import SystemClock
    from tracker.config import Settings
    from tracker.db import Database

    p = argparse.ArgumentParser(prog="python -m tracker.accounts")
    sub = p.add_subparsers(dest="cmd", required=True)
    inv = sub.add_parser("invite", help="Einladungslink erzeugen (7 Tage gültig, einmal einlösbar)")
    inv.add_argument("--admin", action="store_true", help="eingeladene Person wird Admin")
    inv.add_argument("--note", default="", help="für wen (Vorschlag für den Namen)")
    args = p.parse_args(argv)

    settings = Settings.from_env()
    db = Database(settings.db_path)
    db.migrate()
    with db.connect() as conn:
        _, token = create_invite(conn, SystemClock().now(), note=args.note, is_admin=args.admin)
    print(invite_url(settings.frontend_url, token))


if __name__ == "__main__":  # pragma: no cover
    main()
