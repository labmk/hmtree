"""Checks on the suite's own footing.

A suite that measures the wrong copy of the code is worse than no suite,
because it reports in green. Two failures elsewhere came from exactly that
shape: a harness that preferred `/app` over the checkout ran a stale plugin
and produced seven failures that were nothing of the kind, and a version test
read `/app/VERSION` first and reported a mismatch that did not exist. Both
were *reported as regressions* and neither was one.

Worse, and the reason for the database assertion below: a fixture pointed at
the real database does not fail — it reads and writes the live archive and
passes.
"""
import os

import pytest

from backend import db, obs
from conftest import ROOT, SEED_DIR, VERSION, VERSION_FILE


IN_IMAGE = ROOT == "/app" or str(ROOT) == "/app"


def test_the_suite_is_not_pointed_at_a_real_database():
    assert db.DB_PATH != "/data/hmtree.sqlite", (
        "this run would read and write the family's live database")
    assert "hmtree-tests-" in db.DB_PATH, db.DB_PATH
    assert not os.path.exists("/data/hmtree.sqlite") or os.path.getsize(db.DB_PATH) >= 0


def test_the_version_is_one_number_in_every_place_that_states_it(anon):
    """`podman ps`, the string compiled into the image, the OTLP
    `service.version` and `/api/version` are the same number, and that is the
    whole point of the scheme — they cannot drift apart."""
    assert obs.VERSION == VERSION, (
        f"the code reports {obs.VERSION} and {VERSION_FILE} says {VERSION}")
    assert anon.get("/api/version").json()["version"] == VERSION


def test_the_version_maps_to_exactly_one_image_tag():
    """`x.yy.z`, the middle position always two digits, so `2.09.2` deploys as
    `:v2092` and every tag is four digits (hmcode rules/common.md §4, operator
    2026-09-26). The old single-digit rule here failed on main once hmtree
    moved to 2.09.x: with one digit, the tenth feature forced a major."""
    parts = VERSION.split(".")
    assert len(parts) == 3, f"VERSION is {VERSION!r}, not x.yy.z"
    x, yy, z = parts
    assert x.isdigit() and len(x) == 1 and yy.isdigit() and len(yy) == 2 and z.isdigit() and len(z) == 1, (
        f"{VERSION} is not x.yy.z, so the image tag :v{''.join(parts)} is not four digits")


@pytest.mark.skipif(not IN_IMAGE, reason="about the published image, not a checkout")
def test_no_real_family_travels_in_the_image():
    """`seed/small.ged` is 59 living and dead relatives. It was gitignored and
    still went into every image, because `.containerignore` did not exclude
    it. Only the invented sample travels; a real tree is mounted at runtime."""
    stray = sorted(p.name for p in SEED_DIR.iterdir()
                   if p.name not in ("sample.ged", "README.md"))
    assert stray == [], f"{SEED_DIR} carries {stray} — an image is a thing that gets pushed"


def test_an_unknown_path_falls_back_to_the_shell_not_to_a_404(anon):
    """The app is a single page; a deep link a family member pastes has to
    land on it rather than on a server error."""
    r = anon.get("/tree/anything")
    assert r.status_code == 200


def test_metrics_are_not_readable_by_a_stranger(anon):
    """`/metrics` says how many people are in the family, how many accounts
    exist and how often logins fail. The app is published through a tunnel."""
    r = anon.get("/metrics", headers={"X-Forwarded-For": "203.0.113.9"})
    assert r.status_code in (401, 403, 404), (
        f"/metrics answered {r.status_code} to an address off the LAN")


def test_ping_answers_without_a_session(anon):
    """The connection light calls it, signed in or not."""
    assert anon.get("/ping").status_code == 200
