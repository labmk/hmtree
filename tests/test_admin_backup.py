"""`storage` + `admin.backup` (hmkit contract/spec.md §8, contract 1.3; HMC#145 step 2).

HMC calls POST and then zerobyte, so the 201 must mean the zip is whole on
disk; only the governor's own token is accepted (a person's, an administrator's
included, is 403: HMC has decided who may act); there is no schedule; retention
is short and never eats a `migration` snapshot.
"""
from __future__ import annotations

import json
import os
import zipfile

import pytest
from fastapi.testclient import TestClient

from backend import backup
from backend.main import app
from backend import mount

URL = "/api/admin/hmc/backup"


def _u(path):
    return mount.BASE + path


@pytest.fixture
def snaps(tmp_path, monkeypatch):
    d = tmp_path / "backups"
    monkeypatch.setattr(backup, "BACKUP_DIR", str(d))
    monkeypatch.delenv("HMTREE_BACKUP_KEEP", raising=False)
    return d


def test_the_document_declares_storage_and_backup():
    d = TestClient(app).get(_u("/.well-known/hm-app.json")).json()
    assert d["admin"] == {"backup": "api/admin/hmc/backup"}
    st = d["storage"]
    assert st["data"] == "/data" and st["config"] == "/config" and st["snapshots"]
    assert len({st["data"], st["config"], st["snapshots"]}) == 3


def test_the_governor_takes_a_snapshot(snaps, governor):
    r = governor.post(_u(URL), json={})
    assert r.status_code == 201, r.text
    e = r.json()
    assert e["trigger"] == "hmc" and e["bytes"] > 0
    assert backup.NAME_RE.match(e["id"])

    body = governor.get(_u(URL)).json()
    assert body["keep"] == backup.keep()
    assert [s["id"] for s in body["snapshots"]] == [e["id"]]
    assert set(body["snapshots"][0]) == {"id", "created", "bytes", "trigger"}

    got = governor.get(_u(f"{URL}/{e['id']}"))
    assert got.status_code == 200
    assert got.headers["content-type"] == "application/octet-stream"
    assert got.headers["content-disposition"].startswith("attachment")
    with zipfile.ZipFile(backup.path_of(e["id"])) as z:
        names = z.namelist()
        man = backup.manifest_of(z)
    # The database, not the photographs: zerobyte reads media from data.
    assert "data/hmtree.sqlite" in names
    assert not any(n.startswith("data/media/") for n in names)
    assert man["trigger"] == "hmc" and man["media"] is False


def test_an_administrators_own_token_is_refused(snaps, admin):
    """HMC decides who may take a snapshot; a person's token, an admin's too, is 403."""
    assert admin.post(_u(URL), json={}).status_code == 403
    assert admin.get(_u(URL)).status_code == 403
    assert backup.listing() == []


def test_refusals_carry_the_contract_error_body(snaps, editor, governor):
    c = TestClient(app)
    r = c.get(_u(URL))
    assert r.status_code == 401 and set(r.json()) == {"error"}
    r = editor.get(_u(URL))
    assert r.status_code == 403 and set(r.json()) == {"error"}
    r = governor.post(_u(URL), content=b"{}")
    assert r.status_code == 415 and "error" in r.json()
    r = governor.get(_u(f"{URL}/..%2F..%2Fetc%2Fpasswd"))
    assert r.status_code == 404


def test_a_second_snapshot_while_one_runs_is_409(snaps, governor):
    assert backup._running.acquire(blocking=False)
    try:
        r = governor.post(_u(URL), json={})
        assert r.status_code == 409 and "error" in r.json()
    finally:
        backup._running.release()


def test_no_half_file_is_ever_listed(snaps):
    snaps.mkdir(parents=True, exist_ok=True)
    (snaps / ".writing-hmtree-20260101-000000.zip").write_bytes(b"half")
    assert backup.listing() == []


def test_same_second_names_are_listed_and_pruned(snaps):
    for _ in range(3):
        backup.snapshot("cli", "cli")
    names = [b["name"] for b in backup.listing()]
    assert len(names) == 3, names           # `-2` and `-3` used to be invisible


def test_retention_keeps_the_newest_and_never_a_migration(snaps):
    first = backup.create("x", media=False, trigger="migration")["name"]
    for _ in range(backup.keep() + 2):
        backup.snapshot("hmc", "hmc")
    got = backup.listing()
    routine = [b for b in got if b["trigger"] != "migration"]
    assert len(routine) == backup.keep()
    assert first in [b["name"] for b in got]


def test_the_cli_does_what_post_does(snaps, capsys):
    assert backup.main(["snapshot"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["trigger"] == "cli"
    assert os.path.isfile(backup.path_of(out["id"]))
    assert backup.main([]) == 2
