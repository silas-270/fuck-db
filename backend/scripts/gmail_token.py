"""Einmalig: Refresh-Token fürs zentrale Gmail-Konto holen (nur Recht „E-Mails senden“).

Vorher in der Google Cloud Console:
  1. Projekt anlegen, „Gmail API“ aktivieren.
  2. OAuth-Zustimmungsbildschirm: Typ „Extern“, Scope .../auth/gmail.send, dann auf „In Produktion“ stellen
     (im Testmodus läuft das Token nach 7 Tagen ab und der Monatsversand scheitert still).
  3. Anmeldedaten → OAuth-Client-ID, Typ „Desktop-App“.

Dann lokal:
  GMAIL_CLIENT_ID=... GMAIL_CLIENT_SECRET=... uv run python scripts/gmail_token.py
Browser öffnet sich, mit dem Versand-Konto anmelden, die Warnung „App nicht überprüft“ wegklicken.
Das ausgegebene Token nur als Railway-Variable GMAIL_REFRESH_TOKEN setzen, nie ins Repo.
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import os
import secrets
import sys
import urllib.parse
import webbrowser

import httpx

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/gmail.send"


def main() -> None:
    client_id = os.environ.get("GMAIL_CLIENT_ID") or sys.exit("GMAIL_CLIENT_ID fehlt")
    secret = os.environ.get("GMAIL_CLIENT_SECRET") or sys.exit("GMAIL_CLIENT_SECRET fehlt")
    state = secrets.token_urlsafe(16)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    result: dict[str, str] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            if q.get("state") == state:
                result.update(q)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Fertig, das Fenster kann zu.")

        def log_message(self, *args) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{server.server_port}/"
    url = (
        AUTH_URL
        + "?"
        + urllib.parse.urlencode(
            {
                "client_id": client_id,
                "redirect_uri": redirect,
                "response_type": "code",
                "scope": SCOPE,
                "access_type": "offline",
                "prompt": "consent",
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
    )
    print("Im Browser anmelden:\n" + url)
    webbrowser.open(url)
    while "code" not in result and "error" not in result:
        server.handle_request()
    if "error" in result:
        sys.exit(f"Abgebrochen: {result['error']}")
    r = httpx.post(
        TOKEN_URL,
        data={
            "client_id": client_id,
            "client_secret": secret,
            "code": result["code"],
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect,
        },
    )
    r.raise_for_status()
    token = r.json().get("refresh_token") or sys.exit("Kein Refresh-Token erhalten (prompt=consent?)")
    print("\nGMAIL_REFRESH_TOKEN=" + token)


if __name__ == "__main__":
    main()
