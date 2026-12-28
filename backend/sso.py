# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""hm-access/1 verification (hmkit contract/spec.md §3).

HMC issues the token; this app verifies it **locally**, with no call back to
HMC per request. `sub` is the person's handle and the `apps` claim carries
their level in hmtree (`hmstate.level`); hmtree keeps no account of its own
(hmtree#163), so a valid token without an hmtree entry is a refusal.

Ported from hmedia's `app/sso.py` (itself from hmtrip's/hmbi's) — same
verifier, same verdict names, so a client library written against one app's
behaviour reads against the others for free.

`cryptography`'s Ed25519 primitives are used, not the kit's pure-Python
`hmtoken.py` reference implementation — that one is for the kit's own tools
and this app's tests, not for verifying a real deployment's tokens.
"""
from __future__ import annotations

import base64
import json
import os
import sys
from typing import Any, Mapping

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

LEEWAY = 30
MAX_TTL = 900


def load_config(env: Mapping[str, str] | None = None) -> tuple[dict, str]:
    """Read `HMTREE_HMC_JWKS` + `HMTREE_HMC_AUD`, both required: hmtree runs only under HMC
    (hmtree#163), so an instance without the trust pair would accept no token and serve nobody.
    Refusing at start says so; a half-configured SSO silently ignoring every token is the case
    that looks like a working app with nobody able to sign in."""
    env = os.environ if env is None else env
    jwks_raw = env.get("HMTREE_HMC_JWKS")
    aud = env.get("HMTREE_HMC_AUD")
    if not jwks_raw or not aud:
        sys.exit(
            "HMTREE_HMC_JWKS and HMTREE_HMC_AUD are required: hmtree runs only under HMC "
            "(hmkit contract/spec.md §3), which injects them at install."
        )
    try:
        jwks = json.loads(jwks_raw)
    except ValueError as e:
        sys.exit(f"HMTREE_HMC_JWKS is not valid JSON: {e}")
    if not isinstance(jwks, dict) or not isinstance(jwks.get("keys"), list):
        sys.exit("HMTREE_HMC_JWKS must be a JWKS object with a \"keys\" array")
    return jwks, aud


# The `sub` of HMC's own token, HMC acting for itself (hmkit contract/spec.md §8). HMC never
# issues it to a person. Accepted on the app's menu (`api/menu*`) and admin.backup only.
GOVERNOR_SUB = "hmc"


def _b64u_decode(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)


def _load_keys(jwks: dict) -> dict[str, Ed25519PublicKey]:
    out = {}
    for k in (jwks or {}).get("keys", []):
        if k.get("kty") != "OKP" or k.get("crv") != "Ed25519" or not k.get("kid"):
            continue
        try:
            raw = _b64u_decode(k["x"])
            out[k["kid"]] = Ed25519PublicKey.from_public_bytes(raw)
        except Exception:
            continue
    return out


def verify(token: str, jwks: dict, aud: str, now: int) -> tuple[str, dict[str, Any]]:
    """Verdict names are exactly the `expect` values in
    `vendor/hmkit/contract/vectors.json`. The eleven rules run in the spec's
    order and the first failure is the verdict — nothing in the claims is
    trusted before the signature holds (rule 4 precedes 5-11)."""
    parts = (token or "").split(".")
    if len(parts) != 3:
        return "malformed", {}
    header_b64, claims_b64, sig_b64 = parts
    try:
        header = json.loads(_b64u_decode(header_b64))
        claims = json.loads(_b64u_decode(claims_b64))
        sig = _b64u_decode(sig_b64)
    except Exception:
        return "malformed", {}
    # Valid base64url and valid JSON is not enough: `[1,2,3]` decodes cleanly
    # but has no .get() a claim name means anything on.
    if not isinstance(header, dict) or not isinstance(claims, dict):
        return "malformed", {}

    if header.get("alg") != "EdDSA":
        return "alg", claims

    kid = header.get("kid")
    keys = _load_keys(jwks)
    if kid not in keys:
        return "kid", claims

    signed = f"{header_b64}.{claims_b64}".encode("ascii")
    try:
        keys[kid].verify(sig, signed)
    except Exception:
        return "signature", claims

    if claims.get("iss") != "hmc":
        return "iss", claims
    if claims.get("aud") != aud:
        return "aud", claims
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub:
        return "sub", claims
    iat, exp = claims.get("iat"), claims.get("exp")
    # type(x) is int, not isinstance: bool is an int subclass in Python, and
    # a JSON true/false must not silently pass as 1/0 here.
    if type(iat) is not int or type(exp) is not int:
        return "exp", claims
    if exp - iat > MAX_TTL:
        return "ttl", claims
    if now > exp + LEEWAY:
        return "expired", claims
    if iat > now + LEEWAY:
        return "iat", claims
    return "valid", claims


# Loaded once at import, same convention as `mount.BASE`: tests that need a
# different value monkeypatch the environment and `importlib.reload(sso)`.
HMC_JWKS, HMC_AUD = load_config()
