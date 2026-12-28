# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""The bot (§5): natural Russian → proposed edits.

Two design rules, both from the trial:

* **Read tools run; write tools are only ever proposed.** `find_people` is
  executed live so the model can resolve names, but anything that mutates the
  tree comes back as a proposal and is applied by a second, explicit call
  (B-4). The model never holds a write handle.
* **Ambiguity is surfaced, not resolved.** This family has 20+ Annas and as
  many Alexanders. The prompt tells the model to ask; `find_people` returns
  parents alongside each candidate so a human can actually tell them apart.

**Every model call goes through HMC's gateway** (`hmai.py`, contract 2.19 and 2.20, hmkit
spec.md §10): the app names a purpose (`text.ask`, `vision.extract`) and a job and sends a
prompt; HMC picks the model, holds the provider's key, climbs the ladder when an answer is
unusable and meters the call. The app holds no key and no provider HTTP code. The gateway has no
tool calling, so the tools are described in the system text and the model answers one JSON object
`{"reply", "calls"}`, which `_parse` checks; an answer that does not pass is asked again one rung up.

**Photographs are an input.** The source material for this tree is photographed
paper: hand-drawn charts, spreadsheet printouts, the backs of photographs. A
person retyping a page into a chat box is doing OCR by hand, so the message may
carry images. The same two rules still hold — the model reads the
picture and *proposes*; nothing is written until a human presses Apply.

Images are **resized in the browser**, not here: the runtime has no image
library (fastapi, uvicorn, python-multipart, and that is the whole list), and a
straight-off-the-phone 12-megapixel JPEG is both too large for the providers
and no more legible than 1568px. The limits below are the second line of
defence — the browser is not to be trusted about what it sent.
"""
import base64, hashlib, json

from . import hmai

from . import tools as T

SYSTEM = """You maintain a family tree. The user writes in Russian or English,
stating facts about relatives. Turn each statement into concrete edits.

Rules you must follow:
- ALWAYS call find_people to resolve every person mentioned, before proposing
  anything. Never assume an id.
- This family reuses given names heavily (many Anna, Alexander, Sergey). If
  find_people returns more than one plausible match, DO NOT GUESS. Ask the user
  which one, listing candidates with their dates and parents.
- If a person genuinely does not exist yet, propose creating them.
- Dates: pass through what the user said. Do not invent day or month precision
  that was not given. "в 1975" is a year, not 1 January 1975.
- Russian kinship: "родился/родилась у X и Y" = a child of the union of X and Y.
  "поженились" = a marriage between two people. "умер/умерла" = a death date.
- Infer sex from the grammatical gender of the name and verb when obvious
  (родился=male, родилась=female), otherwise use "U".
- Be brief. Reply in the user's language.

If the user attaches a photograph:
- It is usually a hand-drawn family chart, a printed table or a document. Read
  the names and dates off it and turn them into edits, exactly as if the user
  had typed them.
- Say what you actually read before proposing. The user cannot see what you saw.
- If a name or a digit is unreadable, SAY SO and ask. Do not fill the gap with a
  plausible name — a wrong ancestor is worse than a missing one.
- Two-digit years are ambiguous (86 = 1986, 06 = 2006). Work it out from the
  generation if you can, and ask if you cannot.
- Charts vary. Do not assume a layout convention; ask what the lines mean if the
  structure is not obvious.
"""

READ_TOOLS = {"find_people"}

# What the providers will actually decode. Anything else is refused with a
# readable message rather than forwarded to be rejected as an opaque 400.
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
MAX_IMAGES = 4
MAX_IMAGE_BYTES = 2 * 1024 * 1024        # per image, decoded


def clean_images(raw):
    """Validate what the browser sent. Returns (images, error).

    The browser downscales before upload, so anything arriving over the limit
    either skipped that path or is not a browser at all.
    """
    out = []
    for i, im in enumerate(raw or []):
        if len(out) >= MAX_IMAGES:
            return None, f"at most {MAX_IMAGES} photographs per message"
        mime = str(im.get("mime", "")).split(";")[0].strip().lower()
        if mime not in IMAGE_TYPES:
            return None, f"unsupported image type: {mime or 'unknown'}"
        data = str(im.get("data", ""))
        try:
            # validate=True: a base64 decoder that silently skips junk would
            # forward the junk to the provider and fail there instead.
            blob = base64.b64decode(data, validate=True)
        except Exception:
            return None, f"image {i + 1} is not valid base64"
        if not blob:
            return None, f"image {i + 1} is empty"
        if len(blob) > MAX_IMAGE_BYTES:
            return None, f"image {i + 1} is too large (max 2 MB after resizing)"
        out.append({"mime": mime, "data": data})
    return out, None

TOOL_DEFS = [
    {"name": "find_people",
     "description": "Search people by name. Returns candidates with dates and parents so "
                    "ambiguous names can be distinguished. Always use before proposing edits.",
     "params": {"query": ("string", "Name or part of a name")},
     "required": ["query"]},
    {"name": "add_person",
     "description": "Create a new person.",
     "params": {"given": ("string", "Given name"), "surname": ("string", "Surname, may be empty"),
                "sex": ("string", "M, F or U"), "birth": ("string", "Birth date as stated"),
                "death": ("string", "Death date as stated")},
     "required": ["given"]},
    {"name": "update_person",
     "description": "Change an existing person's name, sex, birth or death.",
     "params": {"pid": ("integer", "Person id"), "given": ("string", ""), "surname": ("string", ""),
                "sex": ("string", "M, F or U"), "birth": ("string", ""), "death": ("string", "")},
     "required": ["pid"]},
    {"name": "add_union",
     "description": "Record a marriage or partnership between two people.",
     "params": {"a_id": ("integer", "First person id"), "b_id": ("integer", "Second person id"),
                "date": ("string", "Date as stated")},
     "required": ["a_id", "b_id"]},
    {"name": "create_child",
     "description": "Create a new person and attach them as a child of one or two parents.",
     "params": {"given": ("string", "Given name"), "surname": ("string", ""),
                "sex": ("string", "M, F or U"), "birth": ("string", "Birth date as stated"),
                "parent_id": ("integer", "One parent's id"),
                "other_parent_id": ("integer", "The other parent's id, if known")},
     "required": ["given", "parent_id"]},
]

WRITE_FNS = {
    "add_person": T.add_person, "update_person": T.update_person,
    "add_union": T.add_union, "create_child": T.create_child,
}


def _describe(call):
    """Human-readable summary of a proposed change, for the confirm step."""
    n, a = call["name"], call["args"]
    who = lambda i: T.display_name(i) if i else "?"
    if n == "add_person":
        return f"Создать: {a.get('given','')} {a.get('surname','')}".strip() + \
               (f", род. {a['birth']}" if a.get("birth") else "")
    if n == "update_person":
        bits = [f"{k}={v}" for k, v in a.items() if k != "pid" and v]
        return f"Изменить {who(a.get('pid'))}: " + ", ".join(bits)
    if n == "add_union":
        return f"Брак: {who(a.get('a_id'))} + {who(a.get('b_id'))}" + \
               (f" ({a['date']})" if a.get("date") else "")
    if n == "create_child":
        p = who(a.get("parent_id"))
        o = f" и {who(a['other_parent_id'])}" if a.get("other_parent_id") else ""
        return f"Добавить ребёнка {a.get('given','')} к {p}{o}" + \
               (f", род. {a['birth']}" if a.get("birth") else "")
    return f"{n}({a})"


# -------------------------------------------------- vision.extract (purposes.py)

# DATA, NOT PROSE (contract 1.7): asked to describe a chart, a vision model
# kept the names and lost the lines. A fixed shape makes it say who is linked
# to whom or visibly fail to.
EXTRACT = """You read a photographed family chart, table or document for
someone who will build a family tree from it. Reply with one JSON object:
{"people": [{"id": "p1", "name": "...", "born": "...", "died": "...",
"place": "...", "note": "..."}],
 "links": [{"from": "p1", "to": "p2", "kind": "parent"}],
 "unreadable": ["..."]}
"kind" is "parent" (from is a parent of to) or "spouse". Copy every name,
date and place exactly as written, in the page's language; leave a field out
when the page has nothing for it. Follow the lines on the page for links.
Put anything you cannot read in "unreadable" rather than guessing. Do not add
people, dates or relations that are not on the page."""

_KIND = {"parent": "родитель", "spouse": "супруг(а)"}


def render_extract(raw):
    """The extracted JSON as lines the person can check and the chat model
    reads. Anything that is not the agreed shape is shown as it came: a
    model that ignored the format still shows what it read."""
    try:
        d = json.loads(raw)
        people = d.get("people") or []
        assert isinstance(people, list) and people
    except Exception:
        return raw.strip()
    name = {}
    lines = ["Люди:"]
    for p in people:
        if not isinstance(p, dict):
            continue
        pid, n = str(p.get("id", "")), str(p.get("name") or "[?]")
        name[pid] = n
        facts = [f"{lab} {p[k]}" for k, lab in (("born", "род."), ("died", "ум."),
                                               ("place", "место:"), ("note", "")) if p.get(k)]
        lines.append(f"- {n}" + (", " + ", ".join(f.strip() for f in facts) if facts else ""))
    links = [l for l in (d.get("links") or []) if isinstance(l, dict)]
    if links:
        lines.append("Связи:")
        for l in links:
            a, b = name.get(str(l.get("from")), "[?]"), name.get(str(l.get("to")), "[?]")
            lines.append(f"- {a} → {b}: {_KIND.get(l.get('kind'), l.get('kind') or '?')}")
    if d.get("unreadable"):
        lines.append("Не прочитано: " + "; ".join(map(str, d["unreadable"])))
    return "\n".join(lines)


# ------------------------------------------------------------- the gateway

_GATE: list = []   # the gateway client, made on first use from HMTREE_HMC_URL and HMTREE_HMC_APP_KEY


def gateway():
    """HMC's gateway client. The two variables are the ones `runtime.start` already needs, so a
    running app has them; a process without them gets `Unavailable`, not a crash."""
    if not _GATE:
        try:
            _GATE.append(hmai.from_env("HMTREE"))
        except KeyError:
            raise hmai.Unavailable("HMC is not set up for this app") from None
    return _GATE[0]


# Tool calling is the provider's dialect and the gateway speaks none, so the tools are text: the
# model names the calls it wants in one JSON object, and `_parse` holds it to the definitions.
PROTOCOL = """
You have no function calling. Answer with ONE JSON object and nothing else:
{"reply": "what the user reads", "calls": [{"name": "find_people", "args": {"query": "Anna"}}]}
"calls" is empty when you only answer or ask. Call only the tools below, with only their
parameters. Search results arrive in the next message; proposals are applied only after the
user confirms.

Tools:
"""


def _tools_text():
    out = []
    for t in TOOL_DEFS:
        params = ", ".join(f"{k}: {v[0]}" + ("" if k in t["required"] else "?") for k, v in t["params"].items())
        out.append(f"- {t['name']}({params}) - {t['description']}")
    return "\n".join(out)


def _parse(output):
    """(reply, calls) from the model's answer, or ValueError naming what is wrong in a few words.
    Arguments the tool does not declare are dropped: the writers take keyword arguments."""
    try:
        d = json.loads(output)
    except ValueError:
        raise ValueError("not JSON") from None
    if not isinstance(d, dict):
        raise ValueError("not a JSON object")
    reply, raw = d.get("reply") or "", d.get("calls") or []
    if not isinstance(reply, str) or not isinstance(raw, list):
        raise ValueError("reply is not text or calls is not a list")
    defs, calls = {t["name"]: t for t in TOOL_DEFS}, []
    for c in raw:
        t = defs.get(c.get("name")) if isinstance(c, dict) else None
        args = c.get("args") if t else None
        if t is None or not isinstance(args, dict):
            raise ValueError("a call names no tool or has no args")
        missing = [k for k in t["required"] if args.get(k) in (None, "")]
        if missing:
            raise ValueError(f"{t['name']} lacks {missing[0]}")
        calls.append({"name": t["name"], "args": {k: v for k, v in args.items() if k in t["params"]}})
    if not reply.strip() and not calls:
        raise ValueError("empty answer")
    return reply, calls


def _check_chat(r):
    """The ladder's check (hmai.climb): "" accepts, else what is wrong."""
    try:
        _parse(r["output"])
    except ValueError as e:
        return str(e)
    return ""


def _check_extract(r):
    try:
        d = json.loads(r["output"])
        people = d.get("people")
    except (ValueError, AttributeError):
        return "not a JSON object"
    return "" if isinstance(people, list) and people else "no people read"


def _job(kind, *parts):
    """A stable id of the work item: the same prompt or the same photographs are the same job, so
    a person asking again reuses it (hmkit spec.md §10, at most 128 characters)."""
    h = hashlib.sha256()
    for p in parts:
        h.update(p if isinstance(p, bytes) else str(p).encode())
        h.update(b"\0")
    return f"{kind}:{h.hexdigest()[:32]}"


def _why(e):
    """NAME THE CAUSE, NOT THE EXCEPTION: what the person can do about it. HMC's own reason
    (the model and what it did) follows."""
    if isinstance(e, hmai.Refused):
        print(f"[llm] HMC refused the call: {e}", flush=True)
        return f"HMC не принял запрос: {e}"
    if isinstance(e, hmai.LadderEnd):
        return f"Ни одна модель в HMC не дала годного ответа: {e}"
    if isinstance(e, hmai.Unusable):
        return f"Модель ответила негодно: {e}"
    return f"Модель не ответила: {e}"


def extract(images):
    """The held `vision.extract` model's reading of the photographs (`images` as clean_images
    returns them), rendered as text. One purpose call, no tools: it reads, it does not propose.
    Raises the hmai errors; `ValueError` when no model gave a reading that passes."""
    blobs = [base64.b64decode(im["data"]) for im in images]
    inp = {"system": EXTRACT, "prompt": "Extract this page.", "images": blobs, "format": "json"}
    got = gateway().climb("vision.extract", inp, _job("photo", *blobs), _check_extract)
    if got["answer"] is None:
        raise ValueError(got["why"])
    return render_extract(got["answer"]["output"])


# ---------------------------------------------------------------- entry

async def handle(actor, message, history, images=None):
    """`images` must already have been through clean_images() — the endpoint
    does that, so a malformed attachment is a 400 whether or not HMC has a model."""
    from . import purposes
    if purposes.held("text.ask")["backend"] == "none":
        return {"reply": "Чат выключен в HMC (раздел «Модели»).",
                "actions": [], "configured": False}

    # A HELD vision.extract READS THE PHOTOGRAPH FIRST (purposes.py): the
    # chat model then works on text, and the person sees what was read.
    import asyncio
    transcript = None
    if images:
        off = {"reply": "Чтение фотографий выключено в HMC. Перепишите схему текстом.",
               "actions": [], "configured": True}
        if purposes.held("vision.extract")["backend"] == "none":
            return off
        try:
            transcript = await asyncio.to_thread(extract, images)
        except hmai.NoModel:
            return off
        except (hmai.Error, ValueError) as e:
            return {"reply": _why(e), "actions": [], "configured": True}
        message = ((message.strip() + "\n\n") if message.strip() else "") + \
            "Текст, прочитанный с фотографии:\n" + transcript
    result = await _converse(message, history)
    if transcript is not None:
        result["transcript"] = transcript
        result["reply"] = f"Прочитано с фотографии:\n{transcript}\n\n{result['reply']}"
    return result


async def _converse(message, history):
    # History carries text only, the last twelve turns. A photograph is read once, before this
    # (handle), and reaches the chat model as text.
    turns = [(m.get("role", "user"), m.get("content", "")) for m in history if m.get("content")][-12:]
    turns.append(("user", message))
    system = SYSTEM + PROTOCOL + _tools_text()

    import asyncio
    text = ""
    try:
        # Up to three passes so the model can search, look at candidates, then
        # propose. Read tools resolve inline; writes never execute here.
        for _ in range(3):
            prompt = "\n\n".join(f"{role}: {content}" for role, content in turns)
            got = await asyncio.to_thread(
                gateway().climb, "text.ask",
                {"system": system, "prompt": prompt, "format": "json"},
                _job("chat", system, prompt), _check_chat)
            if got["answer"] is None:
                return {"reply": f"Модель не дала годного ответа: {got['why']}", "actions": [], "configured": True}
            text, calls = _parse(got["answer"]["output"])
            reads = [c for c in calls if c["name"] in READ_TOOLS]
            writes = [c for c in calls if c["name"] in WRITE_FNS]
            if writes:
                return {"reply": text or "Предлагаю следующие изменения:",
                        "actions": [{"name": c["name"], "args": c["args"],
                                     "summary": _describe(c)} for c in writes],
                        "configured": True}
            if not reads:
                return {"reply": text or "…", "actions": [], "configured": True}
            results = {c["args"].get("query", ""): T.find_people(c["args"].get("query", ""))
                       for c in reads}
            turns.append(("assistant", f"[searched: {json.dumps(list(results), ensure_ascii=False)}]"))
            turns.append(("user", "Search results:\n" + json.dumps(results, ensure_ascii=False)))
        return {"reply": text or "Не удалось разобрать запрос.", "actions": [], "configured": True}
    except hmai.NoModel:
        return {"reply": "Чат выключен в HMC (раздел «Модели»).", "actions": [], "configured": False}
    except hmai.Error as e:
        return {"reply": _why(e), "actions": [], "configured": True}


# Tools that create a person and therefore need somewhere to put them. The
# model is never asked for a tree — it has no way to know which one is on
# screen, and a hallucinated tree id would file a relative under the wrong
# family — so the caller's current tree is injected here instead. Without it a
# person the bot creates outside any relationship belongs to no tree, and no
# view can draw them.
CREATES_PERSON = ("add_person", "create_child")


def apply(actor, actions, tree_id=None):
    """B-4: run the confirmed proposals, in order, stopping at the first error."""
    done = []
    for a in actions:
        fn = WRITE_FNS.get(a.get("name"))
        if not fn:
            return {"ok": False, "done": done, "error": f"unknown action {a.get('name')}"}
        args = dict(a.get("args") or {})
        if tree_id and a["name"] in CREATES_PERSON:
            args.setdefault("tree_id", tree_id)
        try:
            done.append({"action": a["name"], "result": fn(actor, **args)})
        except Exception as e:
            return {"ok": False, "done": done, "error": f"{a['name']}: {e}"}
    return {"ok": True, "done": done}
