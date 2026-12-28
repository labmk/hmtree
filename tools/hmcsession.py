# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.
"""Signing in for the browser tools (hmtree#163).

hmtree has no sign-in screen: HMC signs a person in and hands the app an `hm_access` token, which
the app reads from the cookie. A tool therefore does not type a passphrase, it carries the cookie.

* `SHOT_COOKIE` set: that token is used as it is (a real one, copied from a signed-in browser).
* Otherwise the token is minted with the vendored mock-hmc's MOCK ONLY key, for `SHOT_USER`
  (default `ci`) at `SHOT_LEVEL` (default `admin`), audience `HMTREE_HMC_AUD` (default the mock's
  `http://127.0.0.1:8796`). The instance under test must be running against that same mock-hmc
  (the four `HMTREE_HMC_*` values `.github/workflows/ci.yml`'s live gate sets), or it will 401.

The token lives 15 minutes (hm-access/1), the length of any tool run here. The tools used to fill
a form on a `.login` screen; that screen and its `SHOT_PASS` are gone.

    python3 tools/hmcsession.py          # print a minted token (for SHOT_COOKIE or curl)
    python3 tools/hmcsession.py env      # the four HMTREE_HMC_* values for an instance, as KEY=VALUE

`env` asks a running mock-hmc (`HMTREE_MOCK_URL`, default `http://127.0.0.1:8796`) for its keys:
start it first, `python3 vendor/hmkit/tools/mock-hmc --port 8796 --test-control`. An instance in a
container reaches it by another name: start the mock with `--host 0.0.0.0 --audience <that URL>`,
and give both this script and the tools the same `HMTREE_HMC_AUD`.
"""
import os
import sys
from urllib.parse import urlsplit

_KIT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "vendor", "hmkit", "tools")
# The mock-hmc signing seed, published in the vendored kit for exactly this: MOCK ONLY.
_MOCK_SEED = "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60"


def app_name() -> str:
    """The install's name is its mount (contract 2.23 §2 rule 8): /hmtree2 wants a hmtree2 token."""
    return urlsplit(os.environ.get("SHOT_BASE", "")).path.strip("/") or "hmtree"


def token(sub: str | None = None, level: str | None = None) -> str:
    if os.environ.get("SHOT_COOKIE"):
        return os.environ["SHOT_COOKIE"]
    sys.path.insert(0, _KIT)
    import hmtoken
    aud = os.environ.get("HMTREE_HMC_AUD", "http://127.0.0.1:8796")
    return hmtoken.issue(bytes.fromhex(_MOCK_SEED), "mock-1", "hmc", aud,
                         sub or os.environ.get("SHOT_USER", "ci"),
                         apps={app_name(): level or os.environ.get("SHOT_LEVEL", "admin")})


def cookie(base: str) -> dict:
    """The `hm_access` cookie for the host in `base`, whole-site path (HMC sets it at `/`)."""
    return {"name": "hm_access", "value": token(), "domain": urlsplit(base).hostname or "localhost",
            "path": "/"}


async def sign_in(page, base: str, **goto):
    """Carry the cookie in the page's context and open `base`: what typing into the old sign-in
    form did, minus the form."""
    await page.context.add_cookies([cookie(base)])
    kw = {"wait_until": "networkidle", **goto}
    return await page.goto(base, **kw)


def env() -> dict:
    """What HMC injects into an instance (HMC/app/catalogue.py), taken from the running mock."""
    import urllib.request
    mock = os.environ.get("HMTREE_MOCK_URL", "http://127.0.0.1:8796")
    jwks = urllib.request.urlopen(mock + "/_hmc/api/keys", timeout=5).read().decode()
    return {"HMTREE_HMC_URL": os.environ.get("HMTREE_HMC_URL", mock),
            "HMTREE_HMC_APP_KEY": "hma_" + "m" * 43,
            "HMTREE_HMC_AUD": os.environ.get("HMTREE_HMC_AUD", mock),
            "HMTREE_HMC_JWKS": jwks.replace("\n", "").strip()}


if __name__ == "__main__":
    if sys.argv[1:] == ["env"]:
        for k, v in env().items():
            print(f"{k}={v}")
    else:
        print(token())
