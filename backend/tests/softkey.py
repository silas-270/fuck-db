"""Software-Passkey für Tests: erzeugt echte WebAuthn-Antworten (ES256, Attestierung "none").

So prüfen die Tests die Zeremonien mit echter Kryptografie, ohne Browser und Authenticator.
"""

from __future__ import annotations

import hashlib
import json
import os
import struct

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url, encode_cbor

UP, UV, AT = 0x01, 0x04, 0x40


class SoftKey:
    def __init__(self, origin: str) -> None:
        self.origin = origin
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.id = os.urandom(16)
        self.handle = b""
        self.rp_id = ""
        self.count = 0

    def _client_data(self, kind: str, challenge: str, origin: str | None) -> bytes:
        return json.dumps(
            {"type": kind, "challenge": challenge, "origin": origin or self.origin, "crossOrigin": False}
        ).encode()

    def _auth_data(self, flags: int, extra: bytes = b"") -> bytes:
        return (
            hashlib.sha256(self.rp_id.encode()).digest()
            + bytes([flags])
            + struct.pack(">I", self.count)
            + extra
        )

    def create(self, options: dict, *, origin: str | None = None, flags: int = UP | UV) -> dict:
        """navigator.credentials.create(): Antwort im JSON-Format des Browsers (toJSON)."""
        self.rp_id = options["rp"]["id"]
        self.handle = base64url_to_bytes(options["user"]["id"])
        nums = self.key.public_key().public_numbers()
        cose = encode_cbor(
            {1: 2, 3: -7, -1: 1, -2: nums.x.to_bytes(32, "big"), -3: nums.y.to_bytes(32, "big")}
        )
        attested = bytes(16) + struct.pack(">H", len(self.id)) + self.id + cose
        att = encode_cbor({"fmt": "none", "attStmt": {}, "authData": self._auth_data(flags | AT, attested)})
        cid = bytes_to_base64url(self.id)
        return {
            "id": cid,
            "rawId": cid,
            "type": "public-key",
            "response": {
                "clientDataJSON": bytes_to_base64url(
                    self._client_data("webauthn.create", options["challenge"], origin)
                ),
                "attestationObject": bytes_to_base64url(att),
                "transports": ["internal", "hybrid"],
            },
            "clientExtensionResults": {},
        }

    def get(
        self, options: dict, *, origin: str | None = None, flags: int = UP | UV, tamper: bool = False
    ) -> dict:
        """navigator.credentials.get() mit diesem Passkey (auffindbar, ohne allowCredentials)."""
        self.count += 1
        auth = self._auth_data(flags)
        client = self._client_data("webauthn.get", options["challenge"], origin)
        sig = self.key.sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        if tamper:
            sig = self.key.sign(b"etwas anderes", ec.ECDSA(hashes.SHA256()))
        cid = bytes_to_base64url(self.id)
        return {
            "id": cid,
            "rawId": cid,
            "type": "public-key",
            "response": {
                "clientDataJSON": bytes_to_base64url(client),
                "authenticatorData": bytes_to_base64url(auth),
                "signature": bytes_to_base64url(sig),
                "userHandle": bytes_to_base64url(self.handle),
            },
            "clientExtensionResults": {},
        }
