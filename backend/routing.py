"""Contract 1.8 routing (hmkit contract/spec.md §11, HMC#10 S5 Part E).

hmtree answers HMC's search box and resolves a person's uri, `hm://hmtree/
person/<id>`, so another app can show "Anna Petrova" as a link without
knowing where hmtree lives. Both as the person: the trees they may read,
exactly as the app's own search (`access`, `tools.find_people`).

`ingest` (1.26 `into`, hmtree#139) takes a photo, a recording or a video for a
person, and only for one: the upload names the person it belongs in
(`hm://hmtree/person/<id>`), because a family tree has no inbox to file a loose
file in. No `events`: nothing is routed OUT of a family tree.
A person is never removed through routing (DELETE answers 403): removing
someone from the bank is a decision with its own review in the app. A tree
is a kind too since hmtree#137 (the views' Settings > Trees): it resolves to
the app open on that tree, and search stays people only.
"""
import re

from . import access, mount, places, tools, views

# Every kind of the views (1.30 adds union and place): a uri's kind must resolve.
ENTITIES = ["person", "tree", "union", "place"]
URI = re.compile(rf"^hm://{mount.NAME}/(person|tree|union|place)/([A-Za-z0-9._-]{{1,64}})$")

# What the web's upload takes (main.KINDS): a picture, a recording, a video.
# Kept as a list here because the declaration is a list of types; the web
# decides by the same prefixes.
ACCEPTS = ["image/*", "audio/*", "video/*"]


def declaration() -> dict:
    return {"resolve": "api/hm/resolve", "search": "api/hm/search", "entities": ENTITIES,
            "ingest": {"url": "api/hm/ingest", "accepts": ACCEPTS, "resumable": False,
                       # 1.31 (hmkit#344): a file is filed onto a person or not at all, so HMC
                       # must never route a plain photo here by "auto" or as a default target.
                       "into": ["person"], "into_only": True}}


def _label(pid: int) -> str:
    return (tools.display_name(pid) or f"#{pid}")[:200]


def _from(pid: int) -> dict:
    return {"app": mount.NAME, "uri": f"hm://{mount.NAME}/person/{pid}", "label": _label(pid)}


def parse(uri: str):
    """(kind, id); None for a malformed or foreign uri (400), id -1 for an id
    that cannot exist (404). A place's id is a word (`c.AM`), the rest are
    numbers."""
    m = URI.match(uri or "")
    if not m:
        return None
    if m.group(1) == "place":
        return "place", m.group(2)
    return m.group(1), int(m.group(2)) if m.group(2).isdigit() else -1


def visible(user: str, kind: str, pid) -> bool:
    if kind == "place":
        return places.key_of(pid) is not None and places.get(places.key_of(pid)) is not None
    if pid < 0:
        return False
    if kind == "tree":
        return pid in set(access.readable_tree_ids(user) or [])
    if kind == "union":
        return views.union_item(user, pid) is not None
    from . import db
    if not db.conn().execute("SELECT 1 FROM person WHERE id=?", (pid,)).fetchone():
        return False
    return access.can_read_person(user, pid)


def resolved(user: str, kind: str, pid) -> dict:
    """`url` opens the app on a tree the person may read that holds them,
    with their card open (web/src/App.tsx reads `tree` and `person`); a tree
    opens on itself."""
    from . import db
    if kind == "place":
        # A place of the bundled list has no page of its own: the link opens the app.
        return {"uri": f"hm://{mount.NAME}/place/{pid}", "label": views.place_item(user, pid)["name"][:200],
                "url": f"?place={pid}", "kind": "place"}
    if kind == "union":
        # A family opens on its first partner the reader sees.
        it = views.union_item(user, pid)
        first = int(it["partners"][0].rsplit("/", 1)[1])
        return {"uri": f"hm://{mount.NAME}/union/{pid}", "label": it["name"][:200],
                "url": resolved(user, "person", first)["url"], "kind": "union"}
    if kind == "tree":
        name = db.conn().execute("SELECT name FROM tree WHERE id=?", (pid,)).fetchone()["name"]
        return {"uri": f"hm://{mount.NAME}/tree/{pid}", "label": name[:200], "url": f"?tree={pid}",
                "kind": "tree"}
    ids = access.readable_tree_ids(user)
    row = None
    if ids:
        marks = ",".join("?" * len(ids))
        row = db.conn().execute(
            f"SELECT tree_id FROM person_tree WHERE person_id=? AND tree_id IN ({marks}) "
            "ORDER BY tree_id LIMIT 1", (pid, *ids)).fetchone()
    url = f"?tree={row['tree_id']}&person={pid}" if row else f"?person={pid}"
    return {"uri": f"hm://{mount.NAME}/person/{pid}", "label": _label(pid), "url": url, "kind": "person"}


def search(user: str, q: str, limit: int) -> list:
    hits = tools.find_people(q, limit, visible_to=access.readable_tree_ids(user),
                             unrestricted=access.is_admin(user))
    rows = []
    for h in hits[:limit]:
        row = {"from": _from(h["id"])}
        life = " – ".join(x for x in (h.get("birth_text"), h.get("death_text")) if x)
        why = "; ".join(f"{m.get('field')}: {m.get('text')}" for m in (h.get("matched") or [])
                        if isinstance(m, dict) and m.get("field") not in ("name", "aka"))
        snippet = " · ".join(x for x in (life, why) if x)
        if snippet:
            row["snippet"] = snippet[:200]
        rows.append(row)
    return rows
