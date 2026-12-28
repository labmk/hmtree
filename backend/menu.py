# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""The app's menu: hmtree's administration, drawn by HMC (contract 2.0 §4 Menu, hmtree#163).

Under managed only hmtree keeps its working screens and Account (the person's own preferences and
data), nothing else. What the Administration page showed and did is here as `hm-menu/1` nodes
HMC draws in Settings › Apps › hmtree: the status, the records browser (people, families), who may
work in which tree, the inbox of messages people wrote, the translations and the log. HMC's own
settings (the keys, the theme, the models) are its `configuration` node and are not repeated here;
the people and their levels are HMC's People.

Every route takes the governor's token only (main.py `_governor`): HMC has already decided that
the person may act and names them in `X-HM-Actor`, which goes into the log and into
`change.actor` and is never authority. Reason: an admin page inside the
app was a second door into the household's controls.

The menu is read when HMC opens the app's group, so it is built from the database each time: the
tree-access form carries one `set` per tree with HMC's people as its choices. Same shape as
hmtrip's `app/menu.py`.
"""
from __future__ import annotations

import os

from . import access, db, i18n, obs, purposes, records, runtime


def _t(en: str, de: str, ru: str) -> dict:
    return {"en": en, "de": de, "ru": ru}


def _node(i: str, title: dict, kind: str, **k) -> dict:
    return {"id": i, "title": title, "kind": kind, **k}


def _tkey(tree_id: int) -> str:
    return f"tree_{tree_id}"


def _confirm(word: str, en: str, de: str, ru: str) -> dict:
    return {"word": word, "label": _t(en, de, ru)}


ISSUES = {  # records.ISSUE_HELP says it in a sentence; a fact wants the short word
    "no_tree": "no tree", "no_name": "no name", "duplicate": "duplicate",
    "self_union": "same person twice", "twin_partners": "twin partners",
    "dangling_partner": "missing partner", "empty_union": "empty", "orphan_partner": "partner in no tree",
}


def _trees(c) -> list:
    return c.execute("SELECT id, name, owner, archived FROM tree ORDER BY archived, sort, id").fetchall()


def _people_choices() -> tuple[list[str], dict]:
    ppl = runtime.people()
    handles = sorted(ppl)
    return handles, {h: ppl[h]["display"] for h in handles}


def menu() -> dict:
    """`GET <menu>`: the nodes, with hmtree's own ids and routes (HMC prefixes and rewrites both)."""
    c = db.conn()
    handles, labels = _people_choices()
    f = lambda key, label: {"key": key, "label": label}
    access_form = []
    for t in _trees(c):
        # The owner is implicit: they always see their tree, and a transfer is the owner's own
        # action in the app, so they are not a choice here (a tick that could not take effect).
        ch = [h for h in handles if h != t["owner"]]
        owner = (labels.get(t["owner"]) or t["owner"]) if t["owner"] else None
        helps = [x for x in (f"Owner: {owner}" if owner else None,
                             "archived" if t["archived"] else None) if x]
        access_form.append({"key": _tkey(t["id"]), "type": "set", "label": t["name"],
                            "choices": ch, "choices_labels": {h: labels[h] for h in ch},
                            **({"help": ", ".join(helps)} if helps else {})})
    return {"children": [
        # `place` (contract 2.2): HMC files Status inside its own Status section and the log
        # inside Observability, instead of a second page under App specifics.
        _node("status", _t("Status", "Status", "Состояние"), "facts", read="api/menu/status",
              place="status", fields=[
            f("version", _t("Version", "Version", "Версия")),
            f("people", _t("People who may use hmtree", "Personen mit Zugang", "Люди с доступом")),
            f("trees", _t("Trees", "Stammbäume", "Деревья")),
            f("persons", _t("People in the trees", "Personen in den Bäumen", "Людей в деревьях")),
            f("media", _t("Photos, audio and video", "Fotos, Audio und Video", "Фото, аудио и видео")),
            f("inbox", _t("Unread messages", "Ungelesene Nachrichten", "Непрочитанные сообщения")),
            f("assistant", _t("Tree assistant model", "Modell des Assistenten", "Модель помощника")),
            f("reader", _t("Chart photo reader", "Foto-Leser", "Чтение фотографий")),
        ]),
        _node("people", _t("People records", "Personendatensätze", "Записи людей"), "resource",
              list="api/menu/people", actions=[
                  {"id": "merge", "label": _t("Merge into another record", "In einen anderen Datensatz zusammenführen", "Слить с другой записью"),
                   "method": "POST", "path": "api/menu/people/{id}/merge",
                   "form": [{"key": "target", "type": "int",
                             "label": "Number of the record to keep",
                             "help": "this record's relations, photos and names move there, then it is deleted"}],
                   "confirm": _confirm("merge", "Type merge to confirm", "merge zur Bestätigung eingeben", "Введите merge для подтверждения")},
                  {"id": "delete", "label": _t("Delete", "Löschen", "Удалить"), "method": "DELETE",
                   "path": "api/menu/people/{id}",
                   "confirm": _confirm("delete", "Type delete to confirm", "delete zur Bestätigung eingeben", "Введите delete для подтверждения")},
              ]),
        _node("families", _t("Families", "Familien", "Семьи"), "resource",
              list="api/menu/families", actions=[
                  {"id": "detach", "label": _t("Detach a child", "Kind lösen", "Отсоединить ребёнка"),
                   "method": "POST", "path": "api/menu/families/{id}/detach",
                   "form": [{"key": "person_id", "type": "int", "label": "Number of the child's record"}]},
                  {"id": "delete", "label": _t("Delete", "Löschen", "Удалить"), "method": "DELETE",
                   "path": "api/menu/families/{id}",
                   "confirm": _confirm("delete", "Type delete to confirm", "delete zur Bestätigung eingeben", "Введите delete для подтверждения")},
              ]),
        # The whole matrix in one form: what comes back for a tree is its editors, so an unticked
        # person loses the tree. A tree the form did not carry is left alone (set_access).
        _node("access", _t("Who works in which tree", "Wer in welchem Baum arbeitet", "Кто работает в каком дереве"),
              "form", read="api/menu/access", submit={"method": "PUT", "path": "api/menu/access"},
              form=access_form),
        _node("inbox", _t("Inbox", "Posteingang", "Входящие"), "resource", list="api/menu/inbox", actions=[
            {"id": "read", "label": _t("Mark read", "Als gelesen markieren", "Отметить прочитанным"),
             "method": "POST", "path": "api/menu/inbox/{id}/read"},
            {"id": "delete", "label": _t("Delete", "Löschen", "Удалить"), "method": "DELETE",
             "path": "api/menu/inbox/{id}",
             "confirm": _confirm("delete", "Type delete to confirm", "delete zur Bestätigung eingeben", "Введите delete для подтверждения")},
        ]),
        _node("translations", _t("Translations", "Übersetzungen", "Переводы"), "form",
              submit={"method": "POST", "path": "api/menu/translations"},
              form=[{"key": "file", "type": "file", "label": "Language file (.json)",
                     "accepts": ["application/json"], "max_bytes": i18n.MAX_FILE_BYTES,
                     "help": "start from the template at api/i18n/template.json; the language is "
                             "installed for everyone"}]),
        _node("log", _t("Log", "Protokoll", "Журнал"), "log", read="api/menu/log",
              place="observability"),
    ]}


# ------------------------------------------------------------------ status

def _purpose(name: str) -> str:
    v = purposes.config_value(name)
    return "off" if v["backend"] == "none" else f"{v['backend']}: {v['model']}"


def status(version: str) -> dict:
    c = db.conn()
    one = lambda sql: str(c.execute(sql).fetchone()[0])
    return {"values": {
        "version": version,
        "people": str(len(runtime.people())),
        "trees": one("SELECT COUNT(*) FROM tree"),
        "persons": one("SELECT COUNT(*) FROM person"),
        "media": one("SELECT COUNT(*) FROM media"),
        "inbox": one("SELECT COUNT(*) FROM message WHERE read_at IS NULL"),
        "assistant": _purpose("text.ask"),
        "reader": _purpose("vision.extract"),
    }}


# --------------------------------------------------------------- records

def _short(issues) -> str:
    return ", ".join(ISSUES.get(i, i) for i in issues)


def people_list(q: str = "", limit: int = 200) -> dict:
    """The records browser's people, as resource items; `q` is the old search (a name or a number)."""
    items = []
    for p in records.people(q, False, limit):
        facts = {"birth": p["birth"] or "", "death": p["death"] or "",
                 "trees": ", ".join(str(t) for t in p["trees"]) or "none",
                 "families": str(len(p["unions"]) + len(p["children_of"])),
                 "media": str(p["media"])}
        if p["issues"]:
            facts["issues"] = _short(p["issues"])
        items.append({"id": str(p["id"]), "title": f"#{p['id']} {p['name'] or '(no name)'}", "facts": facts})
    return {"items": items}


def families_list(q: str = "", limit: int = 200) -> dict:
    items = []
    for u in records.families(q, False, limit):
        facts = {"date": u["date"] or "", "kind": u["kind"] or "",
                 "children": ", ".join(f"#{k['id']} {k['name']}" for k in u["children"]) or "none"}
        if u["issues"]:
            facts["issues"] = _short(u["issues"])
        items.append({"id": str(u["id"]),
                      "title": f"#{u['id']} {u['a'] or '?'} + {u['b'] or '?'}", "facts": facts})
    return {"items": items}


# ----------------------------------------------------------- tree access

def access_values() -> dict:
    """The form's initial values: per tree, its editors among HMC's people (the owner implied)."""
    people = set(runtime.people())
    c = db.conn()
    values = {_tkey(t["id"]): [] for t in _trees(c)}
    owners = {t["id"]: t["owner"] for t in _trees(c)}
    for r in c.execute("SELECT tree_id, username FROM tree_access WHERE role<>'owner' ORDER BY username"):
        if _tkey(r["tree_id"]) in values and r["username"] in people and r["username"] != owners[r["tree_id"]]:
            values[_tkey(r["tree_id"])].append(r["username"])
    return {"values": values}


def set_access(body: dict, actor: str) -> tuple[int, int] | str:
    """Apply the posted form: each `tree_<id>` key is that tree's editors among HMC's people.

    Only the trees the body carries are touched (a tree made after HMC read the menu is not in
    it), and a row for someone who is not one of HMC's people is never removed: the form did not
    show it. The owner is not removable. Answers (granted, revoked), or the problem in words, with
    nothing written."""
    people = set(runtime.people())
    c = db.conn()
    trees = {t["id"]: t["owner"] for t in _trees(c)}
    wanted: dict[int, set] = {}
    for k, v in body.items():
        if k == "confirm":
            continue
        tid = k.removeprefix("tree_")
        if not k.startswith("tree_") or not tid.isdigit() or int(tid) not in trees:
            return f"no such tree: {k[:40]}"
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            return f"{k}: a list of people"
        if set(v) - people:
            return f"{k}: not one of HMC's people"
        wanted[int(tid)] = set(v) - {trees[int(tid)]}
    granted = revoked = 0
    for tid, ids in wanted.items():
        have = {r["username"] for r in c.execute(
            "SELECT username FROM tree_access WHERE tree_id=? AND role<>'owner'", (tid,))} & people
        have.discard(trees[tid])
        for h in ids - have:
            access.grant(tid, h, "editor")
        for h in have - ids:
            access.revoke(tid, h)
        granted, revoked = granted + len(ids - have), revoked + len(have - ids)
        if ids != have:
            db.record_change(actor, "admin.access", tid,
                             {"granted": sorted(ids - have), "revoked": sorted(have - ids)})
    return granted, revoked


# ----------------------------------------------------------------- inbox

def inbox_list(limit: int = 200) -> dict:
    c = db.conn()
    items = []
    for r in c.execute("SELECT id,from_user,reply_to,body,kind,created_at,read_at FROM message "
                       "ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall():
        files = [f["filename"] or str(f["id"]) for f in c.execute(
            "SELECT id,filename FROM message_file WHERE message_id=?", (r["id"],))]
        who = runtime.people().get(r["from_user"], {}).get("display") or r["from_user"]
        facts = {"from": who, "kind": r["kind"], "message": r["body"],
                 "sent": _when(r["created_at"]), "read": "yes" if r["read_at"] else "no"}
        if r["reply_to"]:
            facts["reply_to"] = r["reply_to"]
        if files:
            facts["files"] = ", ".join(files)
        items.append({"id": str(r["id"]), "title": f"{'' if r['read_at'] else '* '}{who}: {r['body'][:60]}",
                      "facts": facts})
    return {"items": items}


def _when(ts) -> str:
    import time
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(ts)) + " UTC" if ts else ""


def inbox_read(mid: int) -> bool:
    c = db.conn()
    if not c.execute("SELECT 1 FROM message WHERE id=?", (mid,)).fetchone():
        return False
    c.execute("UPDATE message SET read_at=? WHERE id=? AND read_at IS NULL", (db.now(), mid))
    c.commit()
    return True


def inbox_delete(mid: int) -> bool:
    c = db.conn()
    if not c.execute("SELECT 1 FROM message WHERE id=?", (mid,)).fetchone():
        return False
    for r in c.execute("SELECT path FROM message_file WHERE message_id=?", (mid,)):
        try:
            os.remove(r["path"])
        except OSError:
            pass
    c.execute("DELETE FROM message_file WHERE message_id=?", (mid,))
    c.execute("DELETE FROM message WHERE id=?", (mid,))
    c.commit()
    return True


# ------------------------------------------------------------------- log

def log_lines(n: int) -> dict:
    """The newest `n` lines of the app log, oldest first, one readable line each."""
    import json
    import time
    try:
        with open(obs.LOG_FILE, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 400_000))
            raw = f.read().decode("utf-8", "replace").splitlines()[-n:]
    except OSError:
        return {"lines": []}
    out = []
    for line in raw:
        try:
            r = json.loads(line)
            ts = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(int(r["Timestamp"]) // 10**9))
            attrs = " ".join(f"{k}={v}" for k, v in (r.get("Attributes") or {}).items())
            out.append(f"{ts}  {r.get('SeverityText', '')}  {r.get('Body', '')}  {attrs}".strip()[:600])
        except (ValueError, KeyError, TypeError):
            out.append(line[:600])
    return {"lines": out}
