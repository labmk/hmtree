"""Contract 1.13 views (hmkit contract/spec.md §13, hmkit#221; filters and the
web's own layouts 1.15, hmkit#241, hmtree#125).

What a native client (hmobile) needs to draw hmtree's people without code for
hmtree: the entity `person`, with typed fields, the layouts it draws in and
its actions, and `tree`, the web's Settings > Trees (hmtree#137). The family canvas is hmtree's own (`custom:hmtree.canvas`):
a client without that module falls back to the list, never to a worse tree.

Scope is the reader's, exactly as the app's own screens: the trees they may
read (`access.visible_person_ids`), and relations to anyone outside it are
dropped, never shown as an id (db.person_full's rule). Writes go through
`tools.update_person`, the function the app's own PATCH calls, so the two
cannot disagree on what an edit may change.

Contract 1.30 adds the changes that needed a connection (hmtree#139): attach an
existing relative, detach, place, links and a union's date and divorce. Each is
the function the web's private route calls (tools.add_parent / add_child /
add_union / detach / set_place / set_links / update_union), behind the same
predicates (can_read_person, can_write_person); only the refusal codes follow
this file's rule: 404 not yours to see, 403 seen but not yours to change, 400 a
form value that names nothing the reader may use.
"""
import json
import re

from . import access, db, i18n, mount, places, stage, tools
from .apphelp import APP
from .german import german

PATH = "api/hm/people"
TREES = "api/hm/trees"
# The kinds the web's media store keeps (main.KINDS, `kind_for`), as `accepts`.
MEDIA_ACCEPTS = ["image/*", "audio/*", "video/*"]
MEDIA_KIND = {"image": "photo", "audio": "audio", "video": "video"}
MANAGE = "api/hm/manage/trees"
UNIONS = "api/hm/unions"
PLACES = "api/hm/places"
UNION_KINDS = ["marriage", "parents"]

def _texts(en: str, de: str, ru: str) -> dict[str, str]:
    return {"en": en, "de": de, "ru": ru}


def _input(key: str, type_: str, labels: dict, *, helps: dict | None = None, **options) -> dict:
    item = {"key": key, "type": type_, "label": labels["en"], "labels": labels, **options}
    if helps:
        item.update(help=helps["en"], helps=helps)
    return item


NAME = _input("name", "string", _texts("Name", "Name", "Название"))
PERSON = _input("person", "item", _texts("Person", "Person", "Человек"), of="person")

# A new person, as the web's Add a person asks for one: the name, sex and
# the birth as written (parse_date keeps the words, derives the date).
NEW_FORM = [
    _input("given", "string", _texts("Given name", "Vorname", "Имя")),
    _input("surname", "string", _texts("Surname", "Nachname", "Фамилия")),
    _input("sex", "enum", _texts("Sex", "Geschlecht", "Пол"), choices=["M", "F", "U"], choices_texts={
        "M": _texts("Male", "Männlich", "Мужской"),
        "F": _texts("Female", "Weiblich", "Женский"),
        "U": _texts("Unknown", "Unbekannt", "Неизвестен"),
    }),
    _input("birth", "string", _texts("Birth", "Geburt", "Рождение"), helps=_texts(
        "As written: 1871, 03.1871 or 12.03.1871; other words are kept, undated",
        "Wie notiert: 1871, 03.1871 oder 12.03.1871. Andere Angaben bleiben als Text ohne Datum erhalten.",
        "Как записано: 1871, 03.1871 или 12.03.1871. Другие слова сохраняются как текст без даты.",
    )),
]

# The household language picks a title; `en` is the fallback every client has.
VIEWS = {"schema": "hm-views/1", "entities": [{
    "kind": "person",
    "title": {"en": "People", "ru": "Люди", "hy": "Մարդիկ"},
    "icon": "people",
    # The web's tree tabs (hmtree#125): `?tree=<id>` narrows every layout,
    # "All" sends none. A choice list, not an entity: an entity is a tab of
    # its own and the web has no Trees view.
    "list": {"path": PATH, "page": "cursor", "search": True,
             "filters": [{"key": "tree", "path": TREES, "of": "tree",
                          "label": {"en": "Trees", "ru": "Деревья", "hy": "Ծառեր"},
                          # 1.16 (hmobile#80): the web's "No tree yet" offers Create a tree.
                          "create": {"label": {"en": "Create a tree", "ru": "Создать дерево", "hy": "Ստեղծել ծառ"},
                                     "form": [NAME]}}]},
    "detail": {"path": PATH + "/{id}"},
    "fields": [
        {"key": "name", "type": "text", "role": "title", "label": {"en": "Name", "ru": "Имя"}},
        {"key": "life", "type": "text", "role": "subtitle", "label": {"en": "Life", "ru": "Годы жизни"}},
        {"key": "photo", "type": "image", "role": "thumb", "label": {"en": "Photo", "ru": "Фото"}},
        {"key": "born", "type": "date", "role": "date", "label": {"en": "Born", "ru": "Родился"}},
        {"key": "died", "type": "date", "label": {"en": "Died", "ru": "Умер"}},
        {"key": "at", "type": "geo", "role": "geo", "label": {"en": "Place", "ru": "Место"}},
        {"key": "sex", "type": "enum", "choices": ["M", "F", "U"], "label": {"en": "Sex", "ru": "Пол"}},
        # The edit form's own keys, so the client prefills it from the item.
        {"key": "given", "type": "text", "label": {"en": "Given name", "ru": "Имя"}},
        {"key": "surname", "type": "text", "label": {"en": "Surname", "ru": "Фамилия"}},
        {"key": "birth", "type": "text", "label": {"en": "Birth (as written)", "ru": "Рождение (как записано)"}},
        {"key": "death", "type": "text", "label": {"en": "Death (as written)", "ru": "Смерть (как записано)"}},
        {"key": "note", "type": "text", "label": {"en": "Note", "ru": "Заметка"}},
        {"key": "parents", "type": "ref", "of": "person", "many": True, "label": {"en": "Parents", "ru": "Родители"}},
        {"key": "partners", "type": "ref", "of": "person", "many": True, "label": {"en": "Partners", "ru": "Супруги"}},
        {"key": "children", "type": "ref", "of": "person", "many": True, "label": {"en": "Children", "ru": "Дети"}},
        # 1.30 (hmtree#139): what the new actions edit, so the client prefills.
        {"key": "unions", "type": "ref", "of": "union", "many": True, "label": {"en": "Families", "ru": "Семьи"}},
        {"key": "place", "type": "ref", "of": "place", "label": {"en": "Place", "ru": "Место"}},
        {"key": "address", "type": "text", "label": {"en": "Address (in words)", "ru": "Адрес (словами)"}},
        *({"key": k, "type": "text", "label": {"en": label}} for k, label, _ in tools.SOCIAL),
        # 1.33 (hmtree#139): the person's photos, recordings and videos, which
        # `add_media` attaches; each is also a §16 resource of the person.
        {"key": "media", "type": "file", "many": True, "label": {"en": "Media", "ru": "Медиа"}},
        # 1.54 (hmtree#153): the `tree` filter's membership, so a carried copy
        # narrows to one tree the way `?tree=<id>` does.
        {"key": "tree", "type": "ref", "of": "tree", "many": True, "label": {"en": "Trees", "ru": "Деревья", "hy": "Ծառեր"}},
    ],
    # The web's own views in its order (1.15): Tree, Map, Timeline. A list
    # and a gallery the data allows but the web lacks read as another app.
    "layouts": [f"custom:{mount.NAME}.canvas", "map", "timeline"],
    "actions": [{
        "id": "edit", "label": {"en": "Edit", "ru": "Изменить"}, "method": "PATCH",
        "path": PATH + "/{id}",
        # `birth`/`death` are free text, as on the person card:
        # parse_date keeps the words and derives the sortable date beside them.
        "form": [
            *NEW_FORM,
            _input("death", "string", _texts("Death", "Tod", "Смерть")),
            _input("note", "string", _texts("Note", "Notiz", "Заметка")),
        ],
    },
        # hmobile#80 (hmtree#130): the web's Delete this person and its Add a
        # person dialog, the same functions behind the same checks. The client
        # confirms a DELETE before it sends it.
        {"id": "delete", "label": {"en": "Delete this person", "ru": "Удалить человека"},
         "method": "DELETE", "path": PATH + "/{id}"},
        *({"id": f"add_{rel}", "label": label, "method": "POST",
           "path": PATH + "/{id}/" + rel, "form": NEW_FORM}
          for rel, label in (("child", {"en": "Add a child", "ru": "Добавить ребёнка"}),
                             ("parent", {"en": "Add a parent", "ru": "Добавить родителя"}),
                             ("spouse", {"en": "Add a spouse", "ru": "Добавить супруга"}))),
        # No {id}: an entity action (1.16), the web's "alone". It lands in the
        # tree the client has selected (`?tree=<id>`, as on the list), or the
        # reader's only writable tree.
        {"id": "new", "label": {"en": "Add a person", "ru": "Добавить человека"},
         "method": "POST", "path": PATH, "form": NEW_FORM},
        # 1.30 (hmtree#139): the web's existing-person choice, detach, place and
        # links, each through the function the web's route calls. Every one
        # takes If-Match on the person's rev and answers the person.
        *({"id": f"attach_{rel}", "label": label, "method": "POST",
           "path": PATH + "/{id}/attach/" + rel,
           "form": [PERSON]}
          for rel, label in (("child", {"en": "Attach an existing child", "ru": "Привязать ребёнка"}),
                             ("parent", {"en": "Attach an existing parent", "ru": "Привязать родителя"}),
                             ("spouse", {"en": "Attach an existing spouse", "ru": "Привязать супруга"}))),
        {"id": "detach", "label": {"en": "Remove a relation", "ru": "Убрать связь"}, "method": "POST",
         "path": PATH + "/{id}/detach",
         "form": [_input("rel", "enum", _texts("They are this person's", "Verwandtschaft", "Кем приходится"),
                         choices=["parent", "child", "spouse"], choices_texts={
                             "parent": _texts("Parent", "Elternteil", "Родитель"),
                             "child": _texts("Child", "Kind", "Ребёнок"),
                             "spouse": _texts("Spouse", "Ehepartner", "Супруг или супруга"),
                         }, helps=_texts("Only the link goes; both people stay in the tree",
                                         "Die Verbindung wird entfernt. Beide Personen bleiben im Stammbaum.",
                                         "Удаляется только связь. Оба человека остаются в дереве.")),
                  PERSON]},
        {"id": "place", "label": {"en": "Set the place", "ru": "Указать место"}, "method": "PUT",
         "path": PATH + "/{id}/place",
         "form": [_input("place", "item", _texts("Place", "Ort", "Место"), of="place", helps=_texts(
             "From the bundled list of countries and cities",
             "Aus der Liste der Länder und Städte.", "Из списка стран и городов.")),
                  _input("address", "string", _texts("Or a place in words", "Oder einen Ort eingeben", "Или укажи место текстом"),
                         helps=_texts("For a village or a house the list does not have; it gets no pin on the map",
                                     "Für einen Ort oder ein Haus, das nicht in der Liste steht. Ohne Markierung auf der Karte.",
                                     "Для деревни или дома, которых нет в списке. На карте метки не будет."))]},
        # `string`, not `url`: what is stored is a handle (@name, +374…), as the web's field takes.
        # 1.33 (hmtree#139): staged files (§16, stage.py) become the person's
        # media, all of them or none, through the web's own media store.
        {"id": "add_media", "label": {"en": "Add photos or media", "ru": "Добавить фото или медиа"},
         "method": "POST", "path": PATH + "/{id}/media",
         "form": [_input("files", "file", _texts("Files", "Dateien", "Файлы"),
                         accepts=MEDIA_ACCEPTS, max_bytes=stage.MAX_BYTES, many=True)]},
        {"id": "links", "label": {"en": "Social links", "ru": "Соцсети"}, "method": "PUT",
         "path": PATH + "/{id}/links",
         "form": [_input(key, "string", {"en": label}) for key, label, _ in tools.SOCIAL]},
    ],
}, {
    # The web's Settings > Trees (hmtree#137, hmobile#104): every tree the
    # reader may open, archived ones last, as that screen lists them. Its
    # owner actions are the screen's: create, rename and open to linking,
    # archive and bring back. No delete and no reorder, because the web has
    # neither: deleting a tree deletes its people, and archive is the
    # reversible way out; the order is the order of creation. The `tree`
    # filter above stays the person list's tabs, live trees only.
    "kind": "tree",
    "title": {"en": "Trees", "ru": "Деревья", "hy": "Ծառեր"},
    "icon": "tree",
    "list": {"path": MANAGE, "page": "none"},
    "detail": {"path": MANAGE + "/{id}"},
    "fields": [
        {"key": "name", "type": "text", "role": "title", "label": {"en": "Name", "ru": "Название"}},
        {"key": "people", "type": "number", "role": "subtitle", "label": {"en": "People", "ru": "Людей"}},
        {"key": "role", "type": "enum", "choices": ["owner", "editor", "viewer"],
         "label": {"en": "Your role", "ru": "Ваша роль"}},
        {"key": "archived", "type": "bool", "label": {"en": "Archived", "ru": "В архиве"}},
        {"key": "open_to_linking", "type": "bool",
         "label": {"en": "Open to linking", "ru": "Открыто для связей"}},
        # hmtree#153: the Trees screen's two GEDCOM saves, on the detail and
        # the carried item (not the list: each is a whole export).
        {"key": "gedcom", "type": "file", "label": {"en": "GEDCOM 5.5.1"}},
        {"key": "gedcom7", "type": "file", "label": {"en": "GEDCOM 7"}},
    ],
    "layouts": ["list"],
    "actions": [
        {"id": "new", "label": {"en": "Create a tree", "ru": "Создать дерево", "hy": "Ստեղծել ծառ"},
         "method": "POST", "path": MANAGE, "form": [NAME]},
        {"id": "edit", "label": {"en": "Rename", "ru": "Переименовать"}, "method": "PATCH",
         "path": MANAGE + "/{id}",
         "form": [NAME,
                  _input("open_to_linking", "bool", _texts("Open to linking", "Offen für Verknüpfungen", "Разрешить связывать деревья"),
                         helps=_texts("May take part in proposals to link people across trees",
                                      "Personen aus diesem Stammbaum können für Verknüpfungen mit anderen vorgeschlagen werden.",
                                      "Людей из этого дерева можно предлагать для связи с другими деревьями."))]},
        # No form: the web's Archive and Unarchive are one tap each.
        {"id": "archive", "label": {"en": "Archive", "ru": "В архив"}, "method": "POST",
         "path": MANAGE + "/{id}/archive"},
        {"id": "unarchive", "label": {"en": "Unarchive", "ru": "Вернуть из архива"}, "method": "POST",
         "path": MANAGE + "/{id}/unarchive"},
    ],
}, {
    # 1.30 (hmtree#139): a family, the pair of partners and what the pair
    # shares: the web's PATCH /api/union. Children hang off it and are read on
    # the person (`children`); no create here, a family is made by attaching.
    "kind": "union",
    "title": {"en": "Families", "ru": "Семьи"},
    "icon": "family",
    "list": {"path": UNIONS, "page": "cursor",
             "filters": [{"key": "tree", "path": TREES, "of": "tree",
                          "label": {"en": "Trees", "ru": "Деревья", "hy": "Ծառեր"}}]},
    "detail": {"path": UNIONS + "/{id}"},
    "fields": [
        {"key": "name", "type": "text", "role": "title", "label": {"en": "Family", "ru": "Семья"}},
        {"key": "date", "type": "text", "role": "subtitle", "label": {"en": "Date (as written)", "ru": "Дата (как записано)"}},
        {"key": "married", "type": "date", "label": {"en": "Year", "ru": "Год"}},
        {"key": "kind", "type": "enum", "choices": UNION_KINDS, "label": {"en": "Kind", "ru": "Вид"}},
        {"key": "divorced", "type": "bool", "label": {"en": "Divorced", "ru": "Развод"}},
        {"key": "partners", "type": "ref", "of": "person", "many": True, "label": {"en": "Partners", "ru": "Супруги"}},
        {"key": "children", "type": "ref", "of": "person", "many": True, "label": {"en": "Children", "ru": "Дети"}},
        {"key": "tree", "type": "ref", "of": "tree", "many": True, "label": {"en": "Trees", "ru": "Деревья", "hy": "Ծառեր"}},  # 1.54 (hmtree#153)
    ],
    "layouts": ["list"],
    "actions": [
        {"id": "edit", "label": {"en": "Edit", "ru": "Изменить"}, "method": "PATCH",
         "path": UNIONS + "/{id}",
         "form": [_input("date", "string", _texts("Date", "Datum", "Дата"), helps=_texts(
             "As written: 1871, 03.1871 or 12.03.1871",
             "Wie notiert: 1871, 03.1871 oder 12.03.1871.", "Как записано: 1871, 03.1871 или 12.03.1871.")),
                  _input("divorced", "bool", _texts("Divorced", "Geschieden", "В разводе"))]},
    ],
}, {
    # 1.30 (hmtree#139): the bundled list of countries and cities, read only
    # (backend/places.py): what the `place` action's picker offers. Not carried
    # (sync.kinds): 34 thousand rows ship in the app, not in every copy.
    "kind": "place",
    "title": {"en": "Places", "ru": "Места"},
    "icon": "place",
    "list": {"path": PLACES, "page": "cursor", "search": True},
    "detail": {"path": PLACES + "/{id}"},
    "fields": [
        {"key": "name", "type": "text", "role": "title", "label": {"en": "Name", "ru": "Название"}},
        {"key": "country", "type": "text", "role": "subtitle", "label": {"en": "Country", "ru": "Страна"}},
        {"key": "at", "type": "geo", "role": "geo", "label": {"en": "Place", "ru": "Место"}},
    ],
    "layouts": ["list"],
    "actions": [],
}]}

FORM = {f["key"] for f in VIEWS["entities"][0]["actions"][0]["form"]}
NEW = {f["key"] for f in NEW_FORM}
TREE_FORM = {f["key"] for f in VIEWS["entities"][1]["actions"][1]["form"]}
UNION_FORM = {f["key"] for f in VIEWS["entities"][2]["actions"][0]["form"]}

# The web's Help → How it works, in its order (web/src/components/Help.tsx GUIDE).
GUIDE = ("helpTree", "helpPerson", "helpAdd", "helpSearch", "helpViews",
         "helpMedia", "helpTrees", "helpChat", "helpLang")


def help_text():
    """1.16 `help` (hmobile#81): the web's guide per installed language, in the app's own words
    where the web speaks of what only it has (apphelp.py), plain
    paragraphs, each titled as on the web. A language without a two-letter code
    is the web's only: §13 labels are keyed by two-letter codes."""
    out = {}
    for lang in i18n.available():
        code = lang["code"]
        if not re.fullmatch(r"[a-z]{2}", code):
            continue
        s = i18n.strings(code)
        own = APP.get(code, {})
        paras = [s.get("helpIntro", "")] + [f"{s.get(k + 'T', '')}: {own.get(k) or s.get(k, '')}" for k in GUIDE]
        out[code] = "\n\n".join(p for p in paras if p.strip(": "))
    return out


def document():
    return {**german(VIEWS), "help": help_text()}


def create_tree(user, body):
    """(status, body): the tree filter's `create` (1.16), the web's own create;
    201 and the new choice, which the client selects."""
    name = body.get("name") if isinstance(body, dict) and set(body) == {"name"} else None
    if not (isinstance(name, str) and name.strip()):
        return 400, {"error": "name: a non-empty string"}
    tid = access.create_tree(user, name.strip())
    return 201, {"id": str(tid), "title": name.strip()}


def _date(y, m, d):
    """§13 date: YYYY, YYYY-MM or YYYY-MM-DD from what is known, else None."""
    if not y:
        return None
    out = f"{int(y):04d}"
    if m:
        out += f"-{int(m):02d}"
        if d:
            out += f"-{int(d):02d}"
    return out


def _life(birth, death):
    return " – ".join(x for x in (birth or "", death or "") if x) or None


def _photos(ids):
    """Primary photo per person: the lowest photo id, as the tree's card shows."""
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    return {r["person_id"]: f"api/media/{r['mid']}" for r in db.conn().execute(
        f"SELECT person_id, MIN(id) AS mid FROM media WHERE kind='photo' "
        f"AND person_id IN ({marks}) GROUP BY person_id", tuple(ids))}


def _live(user):
    """The `tree` filter's choices as ids: what a membership field may name."""
    return {int(t["id"]) for t in trees(user)}


def _membership(pids, live):
    """pid -> the uris of the live trees it is in, the rule `page`'s `?tree=` applies."""
    if not pids or not live:
        return {}
    marks = ",".join("?" * len(pids))
    out = {}
    for r in db.conn().execute(f"SELECT person_id, tree_id FROM person_tree WHERE person_id IN ({marks}) "
                               f"ORDER BY tree_id", tuple(pids)):
        if r["tree_id"] in live:
            out.setdefault(r["person_id"], []).append(uri_("tree", r["tree_id"]))
    return out


def _rows(ids, live):
    if not ids:
        return []
    c = db.conn()
    marks = ",".join("?" * len(ids))
    rows = {r["id"]: r for r in c.execute(
        f"SELECT id,birth_text,birth_y,birth_m,birth_d,death_text,death_y,death_m,death_d,lat,lon "
        f"FROM person WHERE id IN ({marks})", tuple(ids))}
    photos = _photos(ids)
    trees_of = _membership(ids, live)
    out = []
    for pid in ids:
        r = rows.get(pid)
        if r is None:
            continue
        out.append({
            "id": str(pid), "name": tools.display_name(pid),
            "life": _life(r["birth_text"], r["death_text"]),
            "photo": photos.get(pid),
            "born": _date(r["birth_y"], r["birth_m"], r["birth_d"]),
            "died": _date(r["death_y"], r["death_m"], r["death_d"]),
            "at": {"lat": r["lat"], "lon": r["lon"]} if r["lat"] is not None and r["lon"] is not None else None,
            "tree": trees_of.get(pid, []),
        })
    return out


def trees(user):
    """The choices of the `tree` filter: the trees the reader may open, in the
    order of the web's tabs. Archived trees are not offered, as on the web."""
    return [{"id": str(t["id"]), "title": t["name"]}
            for t in access.trees_for(user) if not t["archived"]]


def page(user, after=None, limit=50, q="", tree=None):
    """(status, body) of the list: ids ascending, `next` the last id of a full
    page. A search answers one page of hits, ranked, `next` null. `tree`
    narrows to one of `trees(user)`; any other id is 404 (1.15)."""
    limit = max(1, min(limit, 200))
    visible = access.visible_person_ids(user)
    if tree is not None:
        if tree not in {t["id"] for t in trees(user)}:
            return 404, {"error": "no such tree"}
        members = {r["person_id"] for r in db.conn().execute(
            "SELECT person_id FROM person_tree WHERE tree_id=?", (int(tree),))}
        visible = members if visible is None else visible & members
    if q:
        hits = tools.find_people(q, limit, visible_to=access.readable_tree_ids(user),
                                 unrestricted=access.is_admin(user))
        if tree is not None:
            hits = [h for h in hits if h["id"] in visible]
        return 200, {"items": _rows([h["id"] for h in hits[:limit]], _live(user)), "next": None}
    start = 0
    if after is not None:
        if not after.isdigit():
            return 400, {"error": "malformed after"}
        start = int(after)
    if visible is None:
        ids = [r["id"] for r in db.conn().execute(
            "SELECT id FROM person WHERE id>? ORDER BY id LIMIT ?", (start, limit + 1))]
    else:
        ids = sorted(i for i in visible if i > start)[:limit + 1]
    more = len(ids) > limit
    ids = ids[:limit]
    return 200, {"items": _rows(ids, _live(user)), "next": str(ids[-1]) if more else None}


def uri_(kind, id_):
    return f"hm://{mount.NAME}/{kind}/{id_}"


def _readable(user):
    """A predicate over person ids: the people this reader may see. The set
    first (one query), the per-person rule only for a person in no tree."""
    visible = access.visible_person_ids(user)
    return lambda p: visible is None or p in visible or access.can_read_person(user, p)


def item(user, pid):
    """The detail, or None when the reader may not see this person (404)."""
    if not access.can_read_person(user, pid):
        return None
    visible = access.visible_person_ids(user)
    p = db.person_full(pid, visible=visible)
    if not p:
        return None
    base = _rows([pid], _live(user))[0]
    names = p.get("names") or []
    first = names[0] if names else {}
    uri = lambda x: f"hm://{mount.NAME}/person/{x}"
    c = db.conn()
    parents = []
    for uid in p.get("parent_unions") or []:
        u = c.execute("SELECT a_id,b_id FROM union_ WHERE id=?", (uid,)).fetchone()
        parents += [uri(x) for x in (u["a_id"], u["b_id"]) if u and x is not None
                    and (visible is None or x in visible)]
    partners, children = [], []
    for u in p.get("unions") or []:
        other = u["b_id"] if u["a_id"] == pid else u["a_id"]
        if other is not None:
            partners.append(uri(other))
        children += [uri(k) for k in u.get("children") or []]
    ok = _readable(user)
    unions = [uri_("union", u["id"]) for u in p.get("unions") or []
              if any(x is not None and ok(x) for x in (u["a_id"], u["b_id"]))]
    # `place_key` names a row of the bundled list; a key the list no longer
    # has draws no place rather than a dangling uri.
    key = p.get("place_key")
    place = uri_("place", places.item_id(key)) if key and places.get(key) else None
    links = p.get("links") or {}
    return {**base,
            "sex": p.get("sex") if p.get("sex") in ("M", "F", "U") else "U",
            "given": first.get("given") or "", "surname": first.get("surname") or "",
            "birth": p.get("birth_text"), "death": p.get("death_text"), "note": p.get("note"),
            "parents": list(dict.fromkeys(parents)), "partners": list(dict.fromkeys(partners)),
            "children": list(dict.fromkeys(children)),
            "unions": unions, "place": place, "address": p.get("address"),
            "media": [{"path": f"api/media/{r['id']}", "mime": r["mime"],
                       "name": r["filename"] or str(r["id"]), "bytes": r["size"]}
                      for r in c.execute("SELECT id, mime, filename, size FROM media "
                                         "WHERE person_id=? ORDER BY id", (pid,))],
            **{k: links.get(k) for k, _, _ in tools.SOCIAL}}


def edit(user, pid, body):
    """(status, body) of the edit action: the form's keys only, strings only,
    answered with the fresh item."""
    if not access.can_read_person(user, pid):
        return 404, {"error": "no such person"}
    # Readable but not this reader's to change: they already know the person
    # exists, so 403 discloses nothing a 404 would hide.
    if not access.can_write_person(user, pid):
        return 403, {"error": "this person's record belongs to another tree"}
    if not isinstance(body, dict) or set(body) - FORM:
        return 400, {"error": f"only {', '.join(sorted(FORM))}"}
    bad = [k for k, v in body.items() if not isinstance(v, str)]
    if bad:
        return 400, {"error": f"{', '.join(sorted(bad))}: a string"}
    if "sex" in body and body["sex"] not in ("M", "F", "U"):
        return 400, {"error": "sex: one of M, F, U"}
    r = tools.update_person(user, pid, body.get("given"), body.get("surname"), body.get("sex"),
                            body.get("birth"), body.get("death"), body.get("note"))
    if isinstance(r, dict) and r.get("error"):
        return 400, {"error": r["error"]}
    return 200, item(user, pid)


def _new_person(body):
    """(error, fields) of an add form: its keys only, strings only, a given name."""
    if not isinstance(body, dict) or set(body) - NEW:
        return f"only {', '.join(sorted(NEW))}", None
    bad = [k for k, v in body.items() if not isinstance(v, str)]
    if bad:
        return f"{', '.join(sorted(bad))}: a string", None
    if not (body.get("given") or "").strip():
        return "given: a name is required", None
    if body.get("sex", "U") not in ("M", "F", "U"):
        return "sex: one of M, F, U", None
    return None, {"given": body["given"].strip(), "surname": (body.get("surname") or "").strip(),
                  "sex": body.get("sex") or "U", "birth": body.get("birth") or None}


def _gone(pid):
    return not db.conn().execute("SELECT 1 FROM person WHERE id=?", (pid,)).fetchone()


def delete(user, pid):
    """(status, body) of the delete action: the web's rule, only the owner of
    the record's home tree removes it from the bank. A missing id is checked
    first: can_read_person counts a person in no tree as readable, and an id
    that names nobody is in no tree."""
    if _gone(pid) or not access.can_read_person(user, pid):
        return 404, {"error": "no such person"}
    if not access.can_delete_person(user, pid):
        return 403, {"error": "only the owner of the record's home tree may delete it"}
    if tools.delete_person(user, pid) is None:
        return 404, {"error": "no such person"}
    return 204, None


def add_relative(user, pid, rel, body):
    """(status, body) of add_child / add_parent / add_spouse: a new person
    attached to `pid`, answered as an Item (201). The new person joins the
    anchor's home tree, as the web puts them in the open tree; a refused
    relationship removes the person it just created, so nothing is left that
    no view can draw (tests/test_person_tree_invariant.py)."""
    if _gone(pid) or not access.can_read_person(user, pid):
        return 404, {"error": "no such person"}
    if not access.can_write_person(user, pid):
        return 403, {"error": "this person's record belongs to another tree"}
    err, f = _new_person(body)
    if err:
        return 400, {"error": err}
    row = db.conn().execute("SELECT owner_tree FROM person WHERE id=?", (pid,)).fetchone()
    home = row["owner_tree"] if row and row["owner_tree"] and access.can_write_tree(user, row["owner_tree"]) else None
    new = tools.add_person(user, f["given"], f["surname"], f["sex"], f["birth"], tree_id=home)["id"]
    if rel == "child":
        r = tools.add_child(user, new, parent_id=pid)
    elif rel == "parent":
        r = tools.add_parent(user, pid, new)
    else:
        r = tools.add_union(user, pid, new)
    if isinstance(r, dict) and r.get("error"):
        c = db.conn()
        c.execute("DELETE FROM person WHERE id=?", (new,))
        c.commit()
        return 400, {"error": r["error"]}
    return 201, item(user, new)


def create(user, body, tree=None):
    """(status, body) of the entity action `new`: a person with no relative,
    in the selected tree, or the reader's only writable tree when the client
    sends none. Several writable trees and none selected is a 400: guessing
    would file a person where the reader is not looking."""
    err, f = _new_person(body)
    if err:
        return 400, {"error": err}
    live = [t for t in access.trees_for(user) if not t["archived"]]
    if tree is not None:
        t = next((t for t in live if str(t["id"]) == tree), None)
        if t is None:
            return 404, {"error": "no such tree"}
        if not access.can_write_tree(user, t["id"]):
            return 403, {"error": "this tree is read-only for you"}
        tid = t["id"]
    else:
        writable = [t["id"] for t in live if access.can_write_tree(user, t["id"])]
        if not writable:
            return 403, {"error": "no tree you may add to"}
        if len(writable) > 1:
            return 400, {"error": "pick a tree: ?tree=<id>"}
        tid = writable[0]
    new = tools.add_person(user, f["given"], f["surname"], f["sex"], f["birth"], tree_id=tid)["id"]
    return 201, item(user, new)


def _tree_row(user, t):
    role = "owner" if access.owns_tree(user, t["id"]) else \
        "editor" if access.can_write_tree(user, t["id"]) else "viewer"
    return {"id": str(t["id"]), "name": t["name"], "people": t["people"], "role": role,
            "archived": bool(t["archived"]), "open_to_linking": bool(t["open_to_linking"])}


def tree_list(user):
    """The `tree` entity's list: Settings > Trees, archived included, one page."""
    return {"items": [_tree_row(user, t) for t in access.trees_for(user)], "next": None}


def gedcom_files(tid):
    """The tree's GEDCOM exports as main.py's export_ged / export_ged7 serve
    them: (field key, path, file name, bytes). One function for the item's
    file fields and the carried copy's resources, so the two cannot differ."""
    from . import gedcom7, portability
    t = db.conn().execute("SELECT name FROM tree WHERE id=?", (tid,)).fetchone()
    name = t["name"] if t else "tree"
    return [("gedcom", f"api/trees/{tid}/export.ged", f"{name}.ged", portability.to_gedcom(tid, name).encode()),
            ("gedcom7", f"api/trees/{tid}/export.ged7", f"{name}-v7.ged", gedcom7.to_text(tid, name).encode())]


GEDCOM = "text/vnd.familysearch.gedcom"


def tree_item(user, tid, files=None):
    """The tree, or None when the reader may not open it (404). `files` is
    gedcom_files(tid) when the caller already has it."""
    t = next((t for t in access.trees_for(user) if t["id"] == tid), None)
    if not t:
        return None
    return {**_tree_row(user, t),
            **{k: {"path": path, "mime": GEDCOM, "name": name, "bytes": len(b)}
               for k, path, name, b in (files if files is not None else gedcom_files(tid))}}


def tree_new(user, body):
    """(status, body) of the entity action `new`: the web's Create a tree,
    answered as the new Item (201), owned by the reader."""
    st, out = create_tree(user, body)
    return (201, tree_item(user, int(out["id"]))) if st == 201 else (st, out)


def tree_change(user, tid, body, allowed=TREE_FORM):
    """(status, body) of `edit`, `archive` and `unarchive`: the owner's change
    through the web's own function, answered with the fresh Item. A reader who
    may open the tree but not own it gets 403; anyone else 404."""
    if tree_item(user, tid) is None:
        return 404, {"error": "no such tree"}
    if not access.owns_tree(user, tid):
        return 403, {"error": "only the owner can change a tree"}
    if not isinstance(body, dict) or not body or set(body) - allowed:
        return 400, {"error": f"only {', '.join(sorted(allowed))}"}
    if "name" in body and not (isinstance(body["name"], str) and body["name"].strip()):
        return 400, {"error": "name: a non-empty string"}
    bad = [k for k in ("open_to_linking", "archived") if k in body and not isinstance(body[k], bool)]
    if bad:
        return 400, {"error": f"{', '.join(bad)}: true or false"}
    access.update_tree(user, tid, body)
    return 200, tree_item(user, tid)


# --- 1.30: the changes that needed a connection (hmtree#139) -----------------

def _anchor(user, pid):
    """(status, body) when the person is not the reader's to change, else None.
    404 for one they cannot see or that is gone, 403 for one they can see but
    whose record belongs to another tree (edit's rule)."""
    if _gone(pid) or not access.can_read_person(user, pid):
        return 404, {"error": "no such person"}
    if not access.can_write_person(user, pid):
        return 403, {"error": "this person's record belongs to another tree"}
    return None


def _pick_person(user, value, key="person"):
    """(status, body, id) of an `item` input of person (spec §13, 1.30): the
    picked person's id, a string. An id the reader may not see is 400, as
    for any item input: the same answer as an id that names nobody, so
    the form discloses nothing. Seen but not theirs to change is 403."""
    if not (isinstance(value, str) and value.isdigit()) or _gone(int(value)) \
            or not access.can_read_person(user, int(value)):
        return 400, {"error": f"{key}: the id of a person you can see"}, None
    if not access.can_write_person(user, int(value)):
        return 403, {"error": "that person's record belongs to another tree"}, None
    return 0, None, int(value)


def _keys(body, allowed, need=True):
    """An error for a body that is not an object of `allowed` keys, else None."""
    if not isinstance(body, dict) or (need and not body) or set(body) - set(allowed):
        return f"only {', '.join(sorted(allowed))}"
    return None


def attach(user, pid, rel, body):
    """(status, body) of attach_child / attach_parent / attach_spouse: an
    existing person joined to `pid`, answered with `pid`'s fresh Item (200).
    The same calls as the web's existing-person choice (/api/person/{pid}/parent
    with parent_id, /api/child with child_id, /api/union with b_id), write
    access to both people as there."""
    refused = _anchor(user, pid)
    if refused:
        return refused
    bad = _keys(body, ["person"]) or (None if "person" in body else "person: required")
    if bad:
        return 400, {"error": bad}
    st, err, other = _pick_person(user, body["person"])
    if st:
        return st, err
    if other == pid:
        return 400, {"error": "person: a person is not their own relative"}
    if rel == "parent":
        r = tools.add_parent(user, pid, other)
    elif rel == "child":
        r = tools.add_child(user, other, None, pid, None)
    else:
        r = tools.add_union(user, pid, other)
    if isinstance(r, dict) and r.get("error"):
        return 400, {"error": r["error"]}
    return 200, item(user, pid)


def detach(user, pid, body):
    """(status, body) of detach: the web's POST /api/person/{pid}/detach
    (tools.detach). Both people stay. Not so related is 400."""
    refused = _anchor(user, pid)
    if refused:
        return refused
    bad = _keys(body, ["rel", "person"]) or (None if set(body) == {"rel", "person"} else "rel and person are required")
    if bad:
        return 400, {"error": bad}
    if body["rel"] not in ("parent", "child", "spouse"):
        return 400, {"error": "rel: one of parent, child, spouse"}
    st, err, other = _pick_person(user, body["person"])
    if st:
        return st, err
    r = tools.detach(user, pid, body["rel"], other)
    if r.get("error"):
        return 400, {"error": r["error"]}
    return 200, item(user, pid)


def set_place(user, pid, body):
    """(status, body) of place: a place of the bundled list, else a place in
    words (tools.set_place, the web's PUT /api/person/{pid}/place). `place` is
    a place entity id; none of either clears both."""
    refused = _anchor(user, pid)
    if refused:
        return refused
    bad = _keys(body, ["place", "address"])
    if bad:
        return 400, {"error": bad}
    if any(v is not None and not isinstance(v, str) for v in body.values()):
        return 400, {"error": "place, address: strings"}
    key = None
    if (body.get("place") or "").strip():
        key = places.key_of(body["place"].strip())
        if key is None or places.get(key) is None:
            return 400, {"error": "place: the id of a place in the list"}
    r = tools.set_place(user, pid, key, body.get("address"))
    if r.get("error"):
        return 400, {"error": r["error"]}
    return 200, item(user, pid)


def add_media(user, pid, body):
    """(status, body) of add_media (1.33): every stage `files` names becomes a
    media row of the person, in one write, or none does. The bytes are renamed
    from the stage folder into the media store after the rows exist and before
    the commit, so a failure leaves the stages as they were."""
    import os

    from . import reads
    refused = _anchor(user, pid)
    if refused:
        return refused
    bad = _keys(body, ["files"])
    if bad:
        return 400, {"error": bad}
    ids = body.get("files")
    if not isinstance(ids, list) or not ids:
        return 400, {"error": "files: a non-empty list of stage ids"}
    st, why, rows = stage.take(user, ids, MEDIA_ACCEPTS, stage.MAX_BYTES)
    if why is not None:
        return st, why
    c, moved = db.conn(), []
    try:
        os.makedirs(reads.MEDIA_DIR, exist_ok=True)
        for r in rows:
            cur = c.execute(
                "INSERT INTO media(person_id,kind,mime,filename,size,created_at,created_by) "
                "VALUES(?,?,?,?,?,?,?)",
                (pid, MEDIA_KIND[r["mime"].split("/", 1)[0]], r["mime"], r["name"], r["bytes"],
                 db.now(), user))
            dest = os.path.join(reads.MEDIA_DIR, str(cur.lastrowid))
            os.replace(r["path"], dest)
            moved.append((dest, r["path"]))
            stage.mark(r, f"hm://{mount.NAME}/person/{pid}")
        c.commit()
    except Exception:
        c.rollback()
        for dest, back in moved:
            os.replace(dest, back)
        raise
    for r in rows:
        db.record_change(user, "media.add", pid, {"stage": r["id"], "filename": r["name"], "size": r["bytes"]})
    return 200, item(user, pid)


def set_links(user, pid, body):
    """(status, body) of links: the networks named are set (empty clears), the
    rest stay, through tools.set_links, the web's PUT /api/person/{pid}/links.
    The web sends the whole set; an offline form that sends only what changed
    must not erase the others."""
    refused = _anchor(user, pid)
    if refused:
        return refused
    bad = _keys(body, tools.SOCIAL_KEYS)
    if bad:
        return 400, {"error": bad}
    if any(not isinstance(v, str) for v in body.values()):
        return 400, {"error": "links: strings"}
    row = db.conn().execute("SELECT links FROM person WHERE id=?", (pid,)).fetchone()
    try:
        now = json.loads(row["links"] or "{}")
    except ValueError:
        now = {}
    tools.set_links(user, pid, {**now, **body})
    return 200, item(user, pid)


def _union_item(user, r, ok, live):
    """The union Item of a row, or None when the reader sees neither partner.
    Its `tree` is the live trees either partner is in, `union_page`'s rule."""
    seen = [x for x in (r["a_id"], r["b_id"]) if x is not None and ok(x)]
    if not seen:
        return None
    of = _membership([x for x in (r["a_id"], r["b_id"]) if x is not None], live)
    return {"id": str(r["id"]),
            "name": " & ".join(tools.display_name(x) or f"#{x}" for x in seen),
            "date": r["date_text"], "married": _date(r["date_y"], None, None),
            "kind": r["kind"] if r["kind"] in UNION_KINDS else None,
            "divorced": bool(r["divorced"]),
            "partners": [uri_("person", x) for x in seen],
            "children": [uri_("person", k["person_id"]) for k in db.conn().execute(
                "SELECT person_id FROM child WHERE union_id=? ORDER BY person_id", (r["id"],)) if ok(k["person_id"])],
            "tree": sorted({u for us in of.values() for u in us}, key=lambda u: int(u.rsplit("/", 1)[1]))}


_UNION_COLS = "id,a_id,b_id,kind,date_text,date_y,divorced"


def union_item(user, uid):
    """The union, or None when the reader may not see it (404)."""
    r = db.conn().execute(f"SELECT {_UNION_COLS} FROM union_ WHERE id=?", (uid,)).fetchone()
    return _union_item(user, r, _readable(user), _live(user)) if r else None


def union_page(user, after=None, limit=50, tree=None):
    """(status, body) of the union list: ids ascending, `next` the last id of
    a full page; `tree` narrows to the families with a partner in it."""
    limit = max(1, min(limit, 200))
    members = None
    if tree is not None:
        if tree not in {t["id"] for t in trees(user)}:
            return 404, {"error": "no such tree"}
        members = {r["person_id"] for r in db.conn().execute(
            "SELECT person_id FROM person_tree WHERE tree_id=?", (int(tree),))}
    start = 0
    if after is not None:
        if not after.isdigit():
            return 400, {"error": "malformed after"}
        start = int(after)
    ok, live = _readable(user), _live(user)
    out, more = [], False
    for r in db.conn().execute(f"SELECT {_UNION_COLS} FROM union_ WHERE id>? ORDER BY id", (start,)):
        if members is not None and not ({r["a_id"], r["b_id"]} & members):
            continue
        it = _union_item(user, r, ok, live)
        if it is None:
            continue
        if len(out) == limit:
            more = True
            break
        out.append(it)
    return 200, {"items": out, "next": out[-1]["id"] if more else None}


def union_ids(user):
    """Every union the reader may see, for the carried copy."""
    ok = _readable(user)
    return [r["id"] for r in db.conn().execute(f"SELECT {_UNION_COLS} FROM union_ ORDER BY id")
            if any(x is not None and ok(x) for x in (r["a_id"], r["b_id"]))]


def union_edit(user, uid, body):
    """(status, body) of the union's edit: the date and divorce through
    tools.update_union, the web's PATCH /api/union/{uid} and its rule: write
    access to EITHER partner is enough, since it is one shared fact."""
    if union_item(user, uid) is None:
        return 404, {"error": "no such family"}
    r = db.conn().execute("SELECT a_id,b_id FROM union_ WHERE id=?", (uid,)).fetchone()
    if not any(p and access.can_write_person(user, p) for p in (r["a_id"], r["b_id"])):
        return 403, {"error": "you may not edit this family"}
    bad = _keys(body, UNION_FORM)
    if bad:
        return 400, {"error": bad}
    if "date" in body and not isinstance(body["date"], str):
        return 400, {"error": "date: a string"}
    if "divorced" in body and not isinstance(body["divorced"], bool):
        return 400, {"error": "divorced: true or false"}
    out = tools.update_union(user, uid, body)
    if out.get("error"):
        return 400, {"error": out["error"]}
    return 200, union_item(user, uid)


def _lang(user):
    return access.prefs(user).get("language") or "en"


def _place_item(p):
    return {"id": places.item_id(p["key"]), "name": p["name"], "country": p.get("country"),
            "at": {"lat": p["lat"], "lon": p["lon"]} if p.get("lat") is not None and p.get("lon") is not None else None}


def place_item(user, pid):
    """The place of the bundled list with this entity id, or None (404)."""
    key = places.key_of(pid)
    p = places.get(key, _lang(user)) if key else None
    return _place_item(p) if p else None


def place_page(user, after=None, limit=50, q=""):
    """(status, body) of the place list: the bundled list, a search being one
    page of prefix hits in any language (places.suggest)."""
    start = 0
    if after is not None:
        if not after.isdigit():
            return 400, {"error": "malformed after"}
        start = int(after)
    rows, more = places.page(q, _lang(user), start, max(1, min(limit, 200)))
    n = len(rows)
    return 200, {"items": [_place_item(p) for p in rows], "next": str(start + n) if more else None}
