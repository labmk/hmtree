# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""Interface translations, loaded from files rather than compiled in.

Two directories are scanned:

* ``backend/i18n/``   — the languages shipped with the project.
* ``HMTREE_I18N_DIR`` — a mounted config directory (default ``/config/i18n``).

Anyone with access to that directory can add ``de.json`` and the language shows
up in Settings on the next request; no rebuild, no code change. A file in the
config directory overrides a bundled one of the same code, so a deployment can
correct a translation without forking the project.

Missing keys fall back to English, so a half-finished translation degrades to
mixed language rather than to blank labels.
"""
import json, os, glob, threading

BUNDLED = os.path.join(os.path.dirname(__file__), "i18n")
CONFIG_DIR = os.environ.get("HMTREE_I18N_DIR", "/config/i18n")
FALLBACK = "en"

_lock = threading.Lock()
_cache = {"mtime": None, "langs": None}


def _files():
    out = {}
    for d in (BUNDLED, CONFIG_DIR):
        if not os.path.isdir(d):
            continue
        for p in sorted(glob.glob(os.path.join(d, "*.json"))):
            code = os.path.splitext(os.path.basename(p))[0]
            if code.startswith("_"):          # _template.json and friends
                continue
            out[code] = p                     # config wins: scanned second
    return out


def _stamp(files):
    try:
        return tuple(sorted((c, os.path.getmtime(p)) for c, p in files.items()))
    except OSError:
        return None


def _load():
    files = _files()
    stamp = _stamp(files)
    with _lock:
        if _cache["langs"] is not None and _cache["mtime"] == stamp:
            return _cache["langs"]
        langs = {}
        for code, path in files.items():
            try:
                with open(path, encoding="utf-8") as fh:
                    d = json.load(fh)
                meta = d.get("_meta") or {}
                langs[code] = {
                    "code": code,
                    "label": meta.get("label") or code,
                    "strings": {k: v for k, v in (d.get("strings") or {}).items() if v},
                    "source": "config" if path.startswith(CONFIG_DIR) else "bundled",
                }
            except Exception as e:
                # A broken file must not take the UI down with it.
                langs[code] = {"code": code, "label": f"{code} (broken: {e})",
                               "strings": {}, "source": "error"}
        _cache["langs"], _cache["mtime"] = langs, stamp
        return langs


def available():
    return [{"code": v["code"], "label": v["label"], "source": v["source"],
             "coverage": len(v["strings"])}
            for v in sorted(_load().values(), key=lambda x: x["code"])]


def strings(code):
    langs = _load()
    base = dict((langs.get(FALLBACK) or {}).get("strings") or {})
    if code != FALLBACK and code in langs:
        base.update(langs[code]["strings"])
    return base


# The conventions a translator cannot infer from the key list. This rides
# inside the downloaded file because that is the only thing they receive —
# there is no translator's handbook, and a note in the repository reaches
# nobody who is not already reading the repository.
TEMPLATE_HELP = (
    "Copy this file to <code>.json (e.g. de.json) and set _meta.code and "
    "_meta.label. Translate every value in \"strings\"; _source_en is the "
    "English original, for reference — leave it alone. Any key you leave empty "
    "falls back to English, so a partial translation is fine. "
    "Keys ending in Title are button or heading labels and take title case; "
    "the same noun without the suffix appears inside a sentence and stays "
    "lowercase. {n}, {name} and similar braces are placeholders filled in at "
    "runtime — keep them exactly as they are. "
    "Send the finished file to the administrator from Help → Contact."
)


def template():
    """The file a translator starts from: every key, with the English text
    alongside so they are not translating identifiers."""
    en = (_load().get(FALLBACK) or {}).get("strings") or {}
    return {"_meta": {"code": "xx", "label": "Language name, in that language",
                      "_help": TEMPLATE_HELP},
            "strings": {k: "" for k in sorted(en)},
            "_source_en": {k: en[k] for k in sorted(en)}}


MAX_FILE_BYTES = 2 * 1024 * 1024


def install(blob):
    """Install a language file into the config directory; answers {code, label, keys}.

    Raises ValueError with the reason in words (the caller's 400), OSError when the directory
    cannot be written. A language is GLOBAL: it changes the interface for everyone, which is why
    it is the administrator's menu node and not a per-person preference."""
    if len(blob) > MAX_FILE_BYTES:
        raise ValueError("that is not a translation file (too large)")
    try:
        doc = json.loads(blob.decode("utf-8"))
    except Exception as e:
        raise ValueError(f"not valid JSON: {e}")
    if not isinstance(doc, dict) or not isinstance(doc.get("strings"), dict):
        raise ValueError('missing a "strings" object — start from the template')
    meta = doc.get("_meta") or {}
    code = str(meta.get("code") or "").strip().lower()
    if not (2 <= len(code) <= 5) or not code.replace("-", "").isalnum() or code == "xx":
        raise ValueError('set "_meta.code" to the language code, e.g. "de"')
    label = str(meta.get("label") or "").strip()
    if not label or label.startswith("Language name"):
        raise ValueError('set "_meta.label" to the language name, in that language')
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(os.path.join(CONFIG_DIR, f"{code}.json"), "w", encoding="utf-8") as f:
        json.dump({"_meta": {"code": code, "label": label},
                   "strings": doc["strings"]}, f, ensure_ascii=False, indent=2)
    return {"code": code, "label": label, "keys": len(doc["strings"])}
