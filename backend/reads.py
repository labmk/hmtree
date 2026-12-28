"""The module reads the canvas, map, timeline and person card draw from, as
the person. One function each, called by the route and by the sync walk
(sync.py), which carries them as resources at the routes' own paths: the
device then answers the same read the network would (hmtree#139).

Each answers None for a tree or person the reader may not open; the route
turns that into 404.
"""
import os

from . import access, db, places

MEDIA_DIR = os.environ.get("HMTREE_MEDIA_DIR", "/data/media")


def _ids(user, tree):
    """The trees a read covers: `tree`, or for 0 the reader's live trees. None
    when the reader may not open `tree`."""
    if tree:
        return [tree] if tree in access.readable_tree_ids(user) else None
    # "all" means all the trees THIS user can see, never the whole bank — and
    # not the archived ones, which is the whole point of archiving.
    return [t["id"] for t in access.trees_for(user) if not t["archived"]]


def _lang(user):
    return access.prefs(user).get("language") or "en"


def graph(user, tree=0):
    ids = _ids(user, tree)
    if ids is None:
        return None
    return db.graph(tree) if tree else db.graph_multi(ids)


def map_points(user, tree=0):
    ids = _ids(user, tree) if tree else access.readable_tree_ids(user)
    if ids is None:
        return None
    pts = db.map_points(ids)
    # The pin's caption is resolved here, in the reader's language, for the
    # same reason the person page does it: the name is not stored. It replaces
    # `address`, which used to be the caption and now cannot be — a free-text
    # place carries no coordinates on purpose, so nothing with an address ever
    # reaches this list, and the popups would all have gone bare.
    lang = _lang(user)
    for p in pts:
        p["place"] = places.label_for(p.get("place_key") or "", lang) or None
    return pts


def timeline(user, tree=0):
    ids = _ids(user, tree) if tree else access.readable_tree_ids(user)
    if ids is None:
        return None
    return db.timeline_points(ids)


def person(user, pid, visible=None):
    """The web's person card; the caller has checked the reader may see them."""
    p = db.person_full(pid, visible=access.visible_person_ids(user) if visible is None else visible)
    if not p:
        return None
    p["divergence"] = access.divergence(user, pid)
    # The place NAME is resolved here rather than stored, in the reader's
    # own language: the same person is `Ереван` in Russian and `Երևան` in
    # Armenian with nothing re-entered, and the label can never disagree
    # with the coordinates it was filed under.
    if p.get("place_key"):
        p["place"] = places.get(p["place_key"], _lang(user))
    return p
