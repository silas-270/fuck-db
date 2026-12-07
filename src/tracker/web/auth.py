"""Login fürs MVP: HTTP Basic, Passwort-Hash (scrypt) aus der Env.

Hash erzeugen:  uv run python -m tracker.web.auth 'mein-passwort'
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import sys

N, R, P = 2**14, 8, 1


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(dk).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, salt_b64, dk_b64 = stored.split("$")
    except ValueError:
        return False
    if algo != "scrypt":
        return False
    salt = base64.b64decode(salt_b64)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    return hmac.compare_digest(dk, base64.b64decode(dk_b64))


def check(user: str, password: str, expected_user: str, stored_hash: str) -> bool:
    user_ok = secrets.compare_digest(user.encode(), expected_user.encode())
    pw_ok = verify_password(password, stored_hash)
    return user_ok and pw_ok


if __name__ == "__main__":  # pragma: no cover
    print(hash_password(sys.argv[1]))
