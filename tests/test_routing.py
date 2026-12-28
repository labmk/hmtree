"""Contract 1.8 routing (hmkit contract/spec.md §11, HMC#10 S5 Part E):
HMC's search box and a person's uri, as the person, within the trees they
may read. Ingest (1.26 into, hmtree#139) only into a person; no events."""
from __future__ import annotations

import sys
from pathlib import Path

from conftest import add_person, new_tree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "vendor" / "hmkit" / "tools"))
import hmcontract as hc   # noqa: E402

KINDS = ["person", "tree", "union", "place"]


def test_document_declares_search_and_resolve(anon):
    doc = anon.get("/.well-known/hm-app.json").json()
    assert hc.routing_doc_errors(doc) == []
    assert doc["entities"] == KINDS and doc["search"] == "api/hm/search"
    assert not {"events", "classify"} & set(doc)
    assert doc["ingest"]["into"] == ["person"] and doc["ingest"]["url"] == "api/hm/ingest"


def test_a_stranger_is_refused(anon):
    assert anon.get("/api/hm/search", params={"q": "a"}).status_code == 401
    assert anon.get("/api/hm/resolve", params={"uri": "hm://hmtree/person/1"}).status_code == 401
    assert anon.delete("/api/hm/resolve", params={"uri": "hm://hmtree/person/1"}).status_code == 401


def test_search_finds_only_the_readers_people(editor, other):
    tid = new_tree(editor, "Routing")
    pid = add_person(editor, "Seda", "Routingyan", tree_id=tid)
    r = editor.get("/api/hm/search", params={"q": "routingyan"})
    assert r.status_code == 200 and hc.search_errors(r.json(), "hmtree") == []
    assert [x["from"]["uri"] for x in r.json()["rows"]] == [f"hm://hmtree/person/{pid}"]
    assert "Seda" in r.json()["rows"][0]["from"]["label"]
    assert other.get("/api/hm/search", params={"q": "routingyan"}).json() == {"rows": [], "partial": False}
    assert editor.get("/api/hm/search", params={"q": "  "}).status_code == 400


def test_resolve_opens_the_tree_with_the_card(editor, other):
    tid = new_tree(editor, "Routing two")
    pid = add_person(editor, "Aram", "Resolvyan", tree_id=tid)
    uri = f"hm://hmtree/person/{pid}"
    r = editor.get("/api/hm/resolve", params={"uri": uri})
    assert r.status_code == 200 and hc.resolve_errors(r.json(), "hmtree", KINDS) == []
    assert r.json()["url"] == f"?tree={tid}&person={pid}"
    # Someone else's, unknown and impossible are one answer; malformed is 400.
    for u in (uri, "hm://hmtree/person/999999", "hm://hmtree/person/x"):
        assert other.get("/api/hm/resolve", params={"uri": u}).status_code == 404, u
    assert editor.get("/api/hm/resolve", params={"uri": "hm://hmbi/document/1"}).status_code == 400
    # Never removed through routing.
    assert editor.delete("/api/hm/resolve", params={"uri": uri}).status_code == 403
    assert other.delete("/api/hm/resolve", params={"uri": uri}).status_code == 404
    assert editor.get("/api/hm/resolve", params={"uri": uri}).status_code == 200


def test_a_tree_resolves_to_itself(editor, other):
    """hmtree#137: `tree` is a kind of the views, so its uri resolves."""
    tid = new_tree(editor, "Routed tree")
    uri = f"hm://hmtree/tree/{tid}"
    r = editor.get("/api/hm/resolve", params={"uri": uri})
    assert r.status_code == 200 and hc.resolve_errors(r.json(), "hmtree", KINDS) == []
    assert r.json()["url"] == f"?tree={tid}" and r.json()["label"] == "Routed tree"
    for u in (uri, "hm://hmtree/tree/999999", "hm://hmtree/tree/x"):
        assert other.get("/api/hm/resolve", params={"uri": u}).status_code == 404, u
    assert editor.delete("/api/hm/resolve", params={"uri": uri}).status_code == 403


def test_every_declared_series_is_exposed(anon, monkeypatch):
    """Contract 1.10 §12 (HMC#62 part 5): HMC draws a panel per declared series, so a name the
    exposition lacks would be an empty panel. The test client is a private caller."""
    doc = anon.get("/.well-known/hm-app.json").json()
    obs = doc["observability"]
    from backend import main
    monkeypatch.setattr(main.clientip, "client_ip", lambda request: "192.168.1.10")   # Prometheus
    r = anon.get("/" + obs["metrics"])
    assert r.status_code == 200, r.status_code
    text = r.text
    missing = [s["name"] for s in obs["series"] if not hc.series_seen(text, s["name"])]
    assert not missing and len({s["name"] for s in obs["series"]}) == len(obs["series"])
