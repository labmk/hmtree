# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""HMC's sign-in for the suite (hmtree#163, as hmfin's tests/hmc.py): a throwaway Ed25519 key
whose public half is set as HMTREE_HMC_JWKS before any test module imports the app, and the
`hm_access` cookie a test signs in with.

The cookie path, not only the header, is what `sign_in` uses: spec §3 "Test the cookie path, not
only the header" (hmedia 6.01.0 tested only the header and every browser got 401). The
`apps` claim carries the level in hmtree (`hmstate.level`); `level=None` mints a valid token with
no hmtree entry, the case that must be a 403."""
from __future__ import annotations

import base64
import json
import os
import secrets
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

AUD = "https://hmc.test/hmtree"
KID = "test-1"
_KEY = Ed25519PrivateKey.generate()


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


JWKS = {"keys": [{"kty": "OKP", "crv": "Ed25519", "kid": KID,
                  "x": _b64u(_KEY.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))}]}


def install_env() -> None:
    """The four values HMC injects (HMC/app/catalogue.py); the app refuses to start without them."""
    os.environ["HMTREE_HMC_JWKS"] = json.dumps(JWKS)
    os.environ["HMTREE_HMC_AUD"] = AUD
    os.environ["HMTREE_HMC_URL"] = "http://hmc.invalid"
    os.environ["HMTREE_HMC_APP_KEY"] = "hma_" + "x" * 43


def token(sub: str = "boss", level: str | None = "admin", **extra) -> str:
    """A token for HMC person `sub`; `level` None leaves the `apps` claim without an hmtree entry."""
    now = int(time.time())
    claims = {"iss": "hmc", "aud": AUD, "sub": sub, "iat": now, "exp": now + 900,
              "jti": secrets.token_hex(8), **extra}
    if level is not None:
        claims["apps"] = {"hmtree": level}
    head = _b64u(json.dumps({"alg": "EdDSA", "typ": "JWT", "kid": KID}).encode())
    body = _b64u(json.dumps(claims).encode())
    sig = _b64u(_KEY.sign(f"{head}.{body}".encode()))
    return f"{head}.{body}.{sig}"


def governor_token() -> str:
    """HMC acting for itself (`sub: "hmc"`, spec §8): the menu and admin.backup take only this."""
    return token("hmc", None)


def bearer(tok: str) -> dict:
    return {"Authorization": f"Bearer {tok}"}


def sign_in(client, sub: str = "boss", level: str | None = "admin"):
    """Sign `client` in as HMC person `sub` at `level` (None: a token with no hmtree entry)."""
    client.cookies.set("hm_access", token(sub, level))
    client.username = sub
    return client


def sign_out(client):
    client.cookies.delete("hm_access")
    return client
