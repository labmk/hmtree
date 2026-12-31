# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""hmtree — FastAPI app: tree API, metrics, webhooks, chat. Managed only: HMC signs people in
(hm-access/1), holds the settings and draws the administration (the menu)."""
import html
import ipaddress
import json, os, re, time, asyncio, hashlib, hmac, urllib.parse
from fastapi import FastAPI, Request, Response, HTTPException, Depends, UploadFile, File, Form, Query
from fastapi.responses import (JSONResponse, PlainTextResponse, FileResponse,
                               Response)
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.gzip import GZipMiddleware

from . import db, tools, llm, access, i18n, portability, gedcom7, gdpr, review, obs, backup, records, places, readfile
from . import mount, sso, hmstate, runtime, settings, menu, clientip, purposes, routing, views, reads, sync, widgets
from . import stage

# WHAT THIS DEPLOYMENT IS CALLED. One capitalised word, short enough to survive
# iOS truncating the home-screen label at ~12 characters. It is configuration
# because it is one of the five decisions a stranger makes before the first
# start (`hmkit blocks/deployment.md`), and because the same image deployed
# twice in one house needs two names on the home screen — but it is read HERE,
# at import, not per request: iOS reads the title and the manifest at
# add-to-home-screen and never looks again, so a name that can change under a
# running app is a name that is already wrong on somebody's phone.
APP_NAME = (os.environ.get("HMTREE_APP_NAME") or "HMTree").strip()
# What a person sees for this install (contract 2.23 §9): the page title and the web manifest.
DISPLAY = os.environ.get("HMTREE_DISPLAY_NAME", "").strip() or APP_NAME
FRONTEND = os.environ.get("HMTREE_FRONTEND", "/app/frontend")
WEBHOOK_URL = os.environ.get("HMTREE_WEBHOOK_URL", "")
WEBHOOK_SECRET = os.environ.get("HMTREE_WEBHOOK_SECRET", "")
MEDIA_DIR = os.environ.get("HMTREE_MEDIA_DIR", "/data/media")
INBOX_DIR = os.environ.get("HMTREE_INBOX_DIR", "/data/inbox")
# Basemap style. Empty disables the map view entirely — no third-party request
# is ever made without the operator choosing one. See docs/operations.md.
MAP_STYLE = os.environ.get("HMTREE_MAP_STYLE", "https://tiles.openfreemap.org/styles/liberty")
# /metrics tells anyone who asks how many people are in the family and how many
# people may use the app. That is fine for a Prometheus on
# the LAN and not fine on the open internet, and this app is published through
# a tunnel. Private and loopback callers are allowed; anyone else needs the
# token, and if no token is set they get nothing.
METRICS_TOKEN = os.environ.get("HMTREE_METRICS_TOKEN", "")
# Kinds we accept, and what counts as each. Anything unrecognised is refused
# rather than stored with a guessed kind — a mislabelled blob is worse than a
# rejected upload because the UI will try to render it.
KINDS = {
    "photo": ("image/",),
    "audio": ("audio/",),
    "video": ("video/",),
}


def kind_for(mime: str):
    for k, prefixes in KINDS.items():
        if any(mime.startswith(p) for p in prefixes):
            return k
    return None

app = FastAPI(title="hmtree", docs_url=None, redoc_url=None)

# The bundle is ~1.8 MB uncompressed, most of it elkjs. Over mobile data that
# is the difference between a two-second load and a twenty-second one, and the
# /api/graph payload for 639 people compresses just as well.
app.add_middleware(GZipMiddleware, minimum_size=1024)

# ---- metrics counters (M-2..M-5) -------------------------------------------
_M = {"req": 0, "req_err": 0, "chat": 0, "webhook_ok": 0, "webhook_fail": 0}
_LAT = []


# Basemap tiles are fetched by the browser from whatever style URL the
# operator configured, so the CSP has to name that host or the map goes blank.
_MAP_HOST = ""
if MAP_STYLE.startswith(("http://", "https://")):
    _MAP_HOST = "/".join(MAP_STYLE.split("/")[:3])

SECURITY_HEADERS = {
    # No inline scripts are emitted by the build, so script-src can stay tight.
    # style-src needs unsafe-inline because React sets style attributes and
    # MapLibre injects a stylesheet; that is a far smaller hole than scripts.
    "Content-Security-Policy": (
        "default-src 'self'; "
        "base-uri 'self'; "
        "object-src 'none'; "
        "frame-ancestors 'none'; "
        "form-action 'self'; "
        "script-src 'self'; "
        "worker-src 'self' blob:; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:" + (f" {_MAP_HOST}" if _MAP_HOST else "") + "; "
        "font-src 'self' data:; "
        "connect-src 'self'" + (f" {_MAP_HOST}" if _MAP_HOST else "") + "; "
        "frame-src 'self' blob:"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    # Nothing here needs a camera, a microphone or a location fix.
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), interest-cohort=()",
}


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    resp = await call_next(request)
    for k, v in SECURITY_HEADERS.items():
        resp.headers.setdefault(k, v)
    # AN API ANSWER IS NOBODY'S TO KEEP. With no Cache-Control at all the
    # browser's own HTTP cache stored every family read on disk and, with the
    # network gone, answered from it: hmtree#139's offline check drew the tree
    # from there instead of from the carried copy, after sign-out too. A route
    # that decides otherwise says so itself (media, i18n), so setdefault.
    if "/api/" in request.url.path:
        resp.headers.setdefault("Cache-Control", "no-store")
    # HSTS only when the request actually arrived over TLS — sending it on a
    # plain-HTTP LAN deployment would lock people out of their own instance.
    if request.headers.get("x-forwarded-proto") == "https" or request.url.scheme == "https":
        resp.headers.setdefault("Strict-Transport-Security",
                                "max-age=31536000; includeSubDomains")
    return resp


@app.middleware("http")
async def _metrics(request: Request, call_next):
    t0 = time.time()
    _M["req"] += 1
    try:
        resp = await call_next(request)
    except Exception as e:
        _M["req_err"] += 1
        obs.log("ERROR", "request failed", **_req_attrs(request, 500, time.time() - t0),
                error=str(e))
        raise
    if resp.status_code >= 500:
        _M["req_err"] += 1
    dt = time.time() - t0
    _LAT.append(dt)
    del _LAT[:-2000]
    # Health checks and metric scrapes run every few seconds forever; logging
    # them buries everything else and rotates the interesting records away.
    if request.url.path not in ("/healthz", "/metrics"):
        obs.log("ERROR" if resp.status_code >= 500 else
                "WARN" if resp.status_code >= 400 else "INFO",
                "request", **_req_attrs(request, resp.status_code, dt))
    return resp


def _req_attrs(request: Request, status: int, dt: float):
    """Semantic-convention attribute names, so a collector understands them
    without a mapping file."""
    return {
        "http.request.method": request.method,
        "url.path": request.url.path,
        "http.response.status_code": status,
        "http.server.request.duration": round(dt, 4),
        "client.address": clientip.client_ip(request),
        "enduser.id": resolve_user(request) or "",
    }


# ------------------------------------------------------- HMC sign-in (SSO)
#
# hm-access/1 (hmkit contract/spec.md §3, hmtree#163). hmtree keeps no account, session or
# credential: HMC signs people in, and the token says who (`sub`, the handle) and what they are
# here (`apps.hmtree`: `user` or `admin`, `hmstate.level`). Per-tree roles stay in `tree_access`.
# The token is `Authorization: Bearer` when present, else HMC's `hm_access` cookie (the header
# wins if both are present, §3).

HMC_ACCESS_COOKIE = "hm_access"


def _bearer_token(request: Request) -> str | None:
    h = request.headers.get("authorization", "")
    return h[7:].strip() if h[:7].lower() == "bearer " else None


def _claims(request: Request) -> dict | None:
    """The verified claims of the request's token, or None: no token, a bad one, an expired one."""
    token = _bearer_token(request) or request.cookies.get(HMC_ACCESS_COOKIE)
    if not token:
        return None
    verdict, claims = sso.verify(token, sso.HMC_JWKS, sso.HMC_AUD, int(time.time()))
    return claims if verdict == "valid" else None


def resolve_user(request: Request) -> str | None:
    """The handle of the person on this request, or None. Pure: it records nothing (the request
    log calls it for every request, including ones that are refused)."""
    claims = _claims(request)
    if claims is None or claims["sub"] == sso.GOVERNOR_SUB:
        return None
    return claims["sub"] if hmstate.level(claims, mount.NAME) else None


def _authenticate(request: Request):
    """The person. 401 no token or an invalid one, 403 a valid token with no hmtree entry in
    `apps` (HMC has not given this person hmtree) and 403 for HMC's own token: the governor is
    nobody here, it acts on `api/menu*` and admin.backup only (`_governor`)."""
    claims = _claims(request)
    if claims is None:
        raise HTTPException(401, "not signed in")
    if claims["sub"] == sso.GOVERNOR_SUB:
        raise HTTPException(403, "forbidden")
    level = hmstate.level(claims, mount.NAME)
    if level is None:
        raise HTTPException(403, "hmtree is not enabled for this account")
    access.enter(claims["sub"], level)
    return claims["sub"]


async def current_user(request: Request):
    """The dependency every working route takes. `async` on purpose: `access.enter` sets a
    context variable, and a sync dependency runs in a worker thread on a COPY of the context, so
    the level the token carried would be gone by the time the route read it. An async one sets it
    in the request's own task, which the route (async, or a sync one handed a copy) then sees."""
    return _authenticate(request)


def need_person(user, pid, write=False):
    ok = access.can_write_person(user, pid) if write else access.can_read_person(user, pid)
    if not ok:
        # 404, not 403: telling someone a record exists but is off-limits is
        # itself a disclosure, and this is exactly the enumeration vector the
        # shared bank has to avoid.
        raise HTTPException(404, "no such person")


# ---------------------------------------------------------------- auth

def _wait_message(secs, scope):
    """A refusal that will not say when it ends is indistinguishable, to the
    person typing, from a broken app — so the number is in the sentence and not
    only in the header. Seconds under a minute: rounding 5s up to "1 minute"
    turns a pause into what looks like a lockout, which is the thing this
    release exists to remove."""
    when = f"{secs} second(s)" if secs < 60 else f"{secs // 60 + 1} minute(s)"
    if scope == "address":
        return f"Too many failed attempts from this address. Try again in {when}."
    return f"Too many attempts for that sign-in. Try again in {when}."


# ------------------------------------------------------------------- me

@app.get("/api/me")
async def me(request: Request, user=Depends(current_user)):
    """"Ask the server": the SPA gates its router on this, never on a flag it set itself. The
    person is HMC's, so the name and email are HMC's (`app/state` people) and only the
    preferences are this app's (`person_pref`). No token is a 401 the SPA sends to HMC's sign-in."""
    return _profile(user)


def _profile(user):
    p = runtime.people().get(user, {})
    level = access._level(user)
    return {"username": user, "display_name": p.get("display") or user, "email": p.get("email"),
            "level": level, "role": "admin" if level == access.ROLE_ADMIN else "editor",
            "settings": access.prefs(user)}


@app.patch("/api/me")
async def patch_me(request: Request, user=Depends(current_user)):
    """Preferences only (language, bloodline). The name, the email and the sign-in are HMC's."""
    b = await request.json()
    if not isinstance(b, dict):
        raise HTTPException(400, "expected an object")
    if "settings" in b:
        if not isinstance(b["settings"], dict):
            raise HTTPException(400, "settings: expected an object")
        access.save_prefs(user, {**access.prefs(user), **b["settings"]})
    return {"ok": True, **_profile(user)}


@app.get("/api/trees")
async def get_trees(user=Depends(current_user)):
    return _read(access.trees_for(user), "tree")


@app.post("/api/trees")
async def post_tree(request: Request, user=Depends(current_user)):
    b = await request.json()
    name = (b.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "a name is required")
    tid = access.create_tree(user, name)
    return {"id": tid}


@app.patch("/api/trees/{tid}")
async def patch_tree(tid: int, request: Request, user=Depends(current_user)):
    if not access.owns_tree(user, tid):
        raise HTTPException(403, "only the owner can change a tree")
    access.update_tree(user, tid, await request.json())
    return {"ok": True}


def _attachment(filename: str) -> str:
    """A `Content-Disposition` value that survives a tree name in Cyrillic.

    Header values go out as latin-1, and the sanitiser here used to be
    `ch.isalnum() or ch in "-_"` — which is True for `П`, because `isalnum()`
    is a Unicode question. So the sanitiser left the Cyrillic exactly where it
    was, the header could not be encoded, and **every export of a tree whose
    name is not ASCII answered 500**: .ged, .json, .ged7, .gdz and .zip alike.
    Every tree in this household is named in Russian or Armenian, so that was
    all of them.

    RFC 6266 has the answer: a plain ASCII `filename` for anything that cannot
    read more, plus a percent-encoded `filename*` that carries the real name.
    Browsers prefer the second and the family gets `Проба.ged` back.
    """
    stem, _, ext = filename.rpartition(".")
    stem = (stem or filename)[:60]
    ascii_stem = "".join(
        ch if ch.isascii() and (ch.isalnum() or ch in "-_") else "_"
        for ch in stem).strip("_") or "tree"
    full = f"{stem}.{ext}" if ext else stem
    quoted = urllib.parse.quote(full, safe="")
    return (f'attachment; filename="{ascii_stem}.{ext}"' if ext
            else f'attachment; filename="{ascii_stem}"') + f"; filename*=UTF-8''{quoted}"


@app.get("/api/trees/{tid}/export.ged")
async def export_ged(tid: int, user=Depends(current_user)):
    if not access.can_read_tree(user, tid):
        raise HTTPException(404, "no such tree")
    t = db.conn().execute("SELECT name FROM tree WHERE id=?", (tid,)).fetchone()
    name = (t["name"] if t else "tree")
    body = portability.to_gedcom(tid, name)
    db.record_change(user, "tree.export", tid, {"format": "gedcom"})
    return Response(body, media_type="text/vnd.familysearch.gedcom",
                    headers={"Content-Disposition": _attachment(f"{name}.ged")})


@app.get("/api/trees/{tid}/export.json")
async def export_json(tid: int, user=Depends(current_user)):
    if not access.can_read_tree(user, tid):
        raise HTTPException(404, "no such tree")
    doc = portability.to_json(tid)
    db.record_change(user, "tree.export", tid, {"format": "json"})
    return Response(json.dumps(doc, ensure_ascii=False, indent=2),
                    media_type="application/json",
                    headers={"Content-Disposition":
                             _attachment(f"{doc['tree']['name']}.hmtree.json")})


@app.get("/api/trees/{tid}/export.ged7")
async def export_ged7(tid: int, user=Depends(current_user)):
    if not access.can_read_tree(user, tid):
        raise HTTPException(404, "no such tree")
    t = db.conn().execute("SELECT name FROM tree WHERE id=?", (tid,)).fetchone()
    name = t["name"] if t else "tree"
    body = gedcom7.to_text(tid, name)
    db.record_change(user, "tree.export", tid, {"format": "gedcom7"})
    return Response(body, media_type="text/vnd.familysearch.gedcom",
                    headers={"Content-Disposition": _attachment(f"{name}-v7.ged")})


@app.get("/api/trees/{tid}/export.gdz")
async def export_gedzip(tid: int, user=Depends(current_user)):
    """GEDCOM 7 plus the media files, in one archive — the only export here
    that takes the photos with it."""
    if not access.can_read_tree(user, tid):
        raise HTTPException(404, "no such tree")
    t = db.conn().execute("SELECT name FROM tree WHERE id=?", (tid,)).fetchone()
    name = t["name"] if t else "tree"
    blob, n = gedcom7.to_gedzip(tid, name)
    db.record_change(user, "tree.export", tid, {"format": "gedzip", "media": n})
    return Response(blob, media_type="application/zip",
                    headers={"Content-Disposition": _attachment(f"{name}.gdz"),
                             "X-Media-Files": str(n)})


@app.get("/api/trees/{tid}/export.zip")
async def export_backup_zip(tid: int, user=Depends(current_user)):
    """The backup: everything hmtree knows about this tree, media included."""
    if not access.can_read_tree(user, tid):
        raise HTTPException(404, "no such tree")
    t = db.conn().execute("SELECT name FROM tree WHERE id=?", (tid,)).fetchone()
    name = t["name"] if t else "tree"
    blob, n = portability.to_backup_zip(tid, MEDIA_DIR)
    db.record_change(user, "tree.export", tid, {"format": "backup", "media": n})
    return Response(blob, media_type="application/zip",
                    headers={"Content-Disposition": _attachment(f"{name}.hmtree.zip"),
                             "X-Media-Files": str(n)})


@app.post("/api/trees/ai-import/read")
async def ai_import_read(file: UploadFile = File(...), user=Depends(current_user)):
    """Read a file the parsers do not understand, and hand back TEXT (#39).

    THIS ROUTE TALKS TO NO MODEL AND WRITES NOTHING. It exists so the person
    can see what was extracted before anything is proposed from it: a column
    read into the wrong place is obvious in a table and invisible in a list of
    forty proposed edits. The client shows this, then sends it to the chat.

    Refusals come back as 400 WITH THE SENTENCE, because every one of them has
    something the person can do instead - save the .xls as .xlsx, photograph
    the PDF, use the GEDCOM importer.
    """
    # Its own bucket. Reading a file is cheap, but it is a file upload from a
    # browser and the limit is what stops the disk being a scratch pad.
    if not access.rate_ok(user, "tree.airead", 60, 3600):
        raise HTTPException(429, "too many files — try again later")
    blob = await file.read()
    try:
        return readfile.read(file.filename or "", blob)
    except readfile.Refused as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        # A parser that raises something unexpected must say WHICH FILE, or
        # the person is left with "500" about one of several things they tried.
        # NAMED, because a person trying three files needs to know which one.
        # No logger in this module by design - the message goes to the caller,
        # which is where somebody is actually looking.
        raise HTTPException(400, f"{(file.filename or 'that file')[:60]} "
                                 "could not be read")


@app.post("/api/trees/import")
async def import_tree(file: UploadFile = File(...), name: str = Form(""),
                      user=Depends(current_user)):
    """Import into a NEW tree, always.

    Merging into an existing tree would need duplicate detection and a
    conflict UI; a fresh tree is always safe, and the shared record bank
    already provides the way to join it up afterwards.
    """
    # Its own bucket: importing and creating are different acts, and sharing
    # one counter means a few imports lock you out of making a tree by hand.
    if not access.rate_ok(user, "tree.import", 20, 86400):
        raise HTTPException(429, "too many imports today")
    blob = await file.read()
    if len(blob) > 32 * 1024 * 1024:
        raise HTTPException(400, "file too large (32 MB)")
    label0 = (name or "").strip() or (file.filename or "imported").rsplit(".", 1)[0]
    if blob[:2] == b"PK":
        # A GEDZIP is a zip. Decoding it as text would fail with a confusing
        # "not UTF-8" message about a file that is not text at all.
        import zipfile as _zip, io as _io
        try:
            names = _zip.ZipFile(_io.BytesIO(blob)).namelist()
        except Exception:
            raise HTTPException(400, "that file is not a readable archive")
        native = any(n.lower() == "tree.json" for n in names)
        fmt = "backup" if native else "gedzip"
        try:
            r = (portability.from_backup_zip if native else portability.from_gedzip)(
                blob, user, label0, MEDIA_DIR)
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(400, f"could not import that archive: {e}")
        if not r["people"]:
            raise HTTPException(400, "no people found in that archive")
        db.record_change(user, "tree.import", r["tree_id"], {"format": fmt, **r})
        return {"ok": True, "format": fmt, **r}
    try:
        text = blob.decode("utf-8-sig")
    except UnicodeDecodeError:
        # Plenty of real GEDCOM in the wild is ANSEL or cp1251. We cannot fix
        # that here, but we can say so instead of throwing a 500.
        raise HTTPException(400, "the file is not UTF-8 — re-export it as UTF-8")

    label = (name or "").strip() or (file.filename or "imported").rsplit(".", 1)[0]
    head = text.lstrip()[:400]
    try:
        if head.startswith("{"):
            r = portability.from_json(json.loads(text), user, label)
            fmt = "json"
        elif re.search(r"^0\s+HEAD", text, re.M):
            r = portability.from_gedcom(text, user, label)
            fmt = "gedcom"
        else:
            raise HTTPException(400, "unrecognised file — expected GEDCOM (.ged) "
                                     "or an hmtree JSON export")
    except HTTPException:
        raise
    except Exception as e:
        # A file that parses but then turns out to be malformed is the user's
        # problem to fix, not a server fault — 400 with the reason, not a 500
        # with a stack trace they cannot act on. The import has already rolled
        # itself back by this point.
        raise HTTPException(400, f"could not import that file: {e}")
    if not r["people"]:
        # An empty import leaves a stray tree behind, which reads as a bug.
        db.conn().execute("DELETE FROM tree WHERE id=?", (r["tree_id"],))
        db.conn().commit()
        raise HTTPException(400, "no people found in that file")
    db.record_change(user, "tree.import", r["tree_id"], {"format": fmt, **r})
    return {"ok": True, "format": fmt, **r}


@app.post("/api/trees/{tid}/invite")
async def post_invite(tid: int, request: Request, user=Depends(current_user)):
    if not access.owns_tree(user, tid):
        raise HTTPException(403, "only the owner can invite")
    b = await request.json() if await request.body() else {}
    tok = access.make_invite(tid, user, b.get("role", "editor"))
    return {"token": tok, "path": f"/invite/{tok}"}


@app.post("/api/invite/{token}")
async def use_invite(token: str, user=Depends(current_user)):
    tid, err = access.accept_invite(token, user)
    if err:
        raise HTTPException(400, err)
    return {"ok": True, "tree_id": tid}


def _read(obj, what):
    """A module read's answer: the bytes `sync.json_bytes` makes, which the
    carried copy hashed (reads.py), or 404."""
    if obj is None:
        raise HTTPException(404, f"no such {what}")
    return Response(sync.json_bytes(obj), media_type="application/json")


@app.get("/api/graph")
async def get_graph(tree: int = 0, user=Depends(current_user)):
    return _read(reads.graph(user, tree), "tree")


@app.get("/api/person/{pid}")
async def get_person(pid: int, user=Depends(current_user)):
    need_person(user, pid)
    return _read(reads.person(user, pid), "person")


def home_tree(user, body):
    """The tree a newly created person should join, or None.

    A tree_id the caller may not write is dropped rather than refused, because
    the relationship code will supply a tree the caller CAN write a moment
    later. What is never done again is dropping it silently and stopping there
    — see tools.inherit_trees.
    """
    tid = body.get("tree_id")
    return tid if tid and access.can_write_tree(user, tid) else None


@app.post("/api/person")
async def post_person(request: Request, user=Depends(current_user)):
    b = await request.json()
    return tools.add_person(user, b.get("given", ""), b.get("surname", ""),
                            b.get("sex", "U"), b.get("birth"), b.get("death"), b.get("note"),
                            tree_id=home_tree(user, b))


@app.patch("/api/person/{pid}")
async def patch_person(pid: int, request: Request, user=Depends(current_user)):
    need_person(user, pid, write=True)
    b = await request.json()
    return tools.update_person(user, pid, b.get("given"), b.get("surname"), b.get("sex"),
                               b.get("birth"), b.get("death"), b.get("note"))


@app.get("/api/map/config")
async def map_config(user=Depends(current_user)):
    # `geocoder` is gone with the third-party lookup it gated; `places` says
    # whether the bundled list shipped, which is what the place field needs to
    # know before it offers completion.
    return {"style": MAP_STYLE, "places": places.available()}


@app.get("/api/map")
async def get_map(tree: int = 0, user=Depends(current_user)):
    return _read(reads.map_points(user, tree), "tree")


@app.get("/api/timeline")
async def get_timeline(tree: int = 0, user=Depends(current_user)):
    return _read(reads.timeline(user, tree), "tree")


# /api/events, db.events() and backend/estimate.py were REMOVED 2026-08-22 with
# the Events view they existed for. Nothing else called any of them: the route
# was the only caller of db.events(), which was the only caller of the date
# estimator. Keeping a subsystem alive for a screen judged to have no value is
# how an app accumulates code nobody owns; git history is the way back if the
# view is ever wanted again.

@app.get("/api/places")
async def places_suggest(q: str = "", lang: str = "", limit: int = 8,
                         user=Depends(current_user)):
    """Autocomplete over the BUNDLED country and city list.

    Authenticated like every other route — not because the list is secret, it
    is public data, but because "the app authenticates every route itself" is
    the rule that survives WAN reaching this app through a tunnel that never
    traverses Traefik. An unauthenticated search endpoint is also a free
    typing oracle for anyone who finds the address.

    No rate limit and no debounce budget to respect: this reads a local file,
    which is the entire difference from the third-party geocoder it replaced.
    """
    if not lang:
        lang = access.prefs(user).get("language") or "en"
    return {"results": places.suggest(q, lang, limit)}


@app.put("/api/person/{pid}/place")
async def put_place(pid: int, request: Request, user=Depends(current_user)):
    """Set where somebody is from.

    THE CLIENT SENDS A KEY, NOT A LABEL AND COORDINATES. `place_key` is looked
    up in the bundled list here and the coordinates come from that row, so a
    stored place always exists in the list and always agrees with its own pin.
    The browser cannot file `Yerevan` at the coordinates of Reykjavik, by
    accident or otherwise, and the name is never stored — it is resolved per
    reader, so the same person is `Ереван` in Russian and `Երևան` in Armenian.

    `address` remains as the free-text fallback for a place the list does not
    have — a village, a house that no longer stands. It gets no coordinates,
    which is honest: it puts no pin on the map rather than a wrong one.
    """
    need_person(user, pid, write=True)
    b = await request.json()
    r = tools.set_place(user, pid, b.get("place_key"), b.get("address"))
    if r.get("error"):
        raise HTTPException(400, r["error"])
    return r


# THE EXTERNAL GEOCODER IS GONE (2026-08-24), with `/api/person/{pid}/geocode`
# and `/api/address/suggest`. Both existed to turn a typed street address into
# coordinates through a third-party service, and both were disabled in every
# deployment this app has ever had: `HMTREE_GEOCODER` is unset, so the lookup
# button never rendered and completion always answered `enabled: false`.
#
# The evidence that they should not come back is in the data they left behind.
# Before the change the live database held 207 people, of whom **2 had a place
# and 0 had coordinates** — the map had been empty for the entire life of the
# feature, because the only route to a pin was to find a latitude yourself and
# type it in. Coordinates are not something a family knows.
#
# Their replacement is `/api/places`, which reads a bundled file: no third
# party sees what anybody types, there is no rate limit to respect, nothing
# 429s mid-deploy, and it works with the network down. The privacy note that
# used to live on `/api/address/suggest` was careful and correct about the
# hazard of forwarding keystrokes about where a living relative lives; the
# answer turned out to be not to forward them at all. See backend/places.py.

@app.get("/api/social-fields")
async def social_fields(user=Depends(current_user)):
    return [{"key": k, "label": l, "prefix": p} for k, l, p in tools.SOCIAL]


@app.put("/api/person/{pid}/links")
async def put_links(pid: int, request: Request, user=Depends(current_user)):
    need_person(user, pid, write=True)
    b = await request.json()
    return tools.set_links(user, pid, b.get("links") or {})


@app.post("/api/person/{pid}/name")
async def post_name(pid: int, request: Request, user=Depends(current_user)):
    need_person(user, pid, write=True)
    b = await request.json()
    return tools.add_name(user, pid, b.get("given", ""), b.get("surname", ""), b.get("kind", "aka"))


@app.post("/api/person/{pid}/parents")
async def post_parents(pid: int, request: Request, user=Depends(current_user)):
    need_person(user, pid, write=True)
    b = await request.json()
    return tools.set_parents(user, pid, b.get("parent_id"), b.get("other_parent_id"))


@app.post("/api/person/{pid}/parent")
async def post_parent(pid: int, request: Request, user=Depends(current_user)):
    """Give `pid` a parent — an existing person, or a new one created here."""
    need_person(user, pid, write=True)
    b = await request.json()
    parent_id = b.get("parent_id")
    if not parent_id:
        if not (b.get("given") or "").strip():
            raise HTTPException(400, "a name or an existing person is required")
        created = tools.add_person(user, b["given"], b.get("surname", ""),
                                   b.get("sex", "U"), b.get("birth"),
                                   tree_id=home_tree(user, b))
        parent_id = created["id"]
        created_here = True
    else:
        need_person(user, parent_id, write=True)
        created_here = False
    r = tools.add_parent(user, pid, parent_id)
    if r.get("error"):
        # Roll back the person we just created. Without this a refused
        # relationship (two parents already, a loop) leaves an orphan record
        # behind that nothing references and nobody notices.
        if created_here:
            c = db.conn()
            c.execute("DELETE FROM person WHERE id=?", (parent_id,))
            c.commit()
        raise HTTPException(400, r["error"])
    return {"ok": True, "parent_id": parent_id, **r}


@app.post("/api/union")
async def post_union(request: Request, user=Depends(current_user)):
    b = await request.json()
    for k in ("a_id", "b_id"):
        if b.get(k):
            need_person(user, b[k], write=True)
    return tools.add_union(user, b["a_id"], b.get("b_id"), b.get("kind", "marriage"), b.get("date"))


@app.patch("/api/union/{uid}")
async def patch_union(uid: int, request: Request, user=Depends(current_user)):
    """Facts about the marriage itself. Only `divorced` and the date, because
    moving a partner is a structural repair and lives in the records browser
    behind an admin check.

    A divorce belongs to the couple, not to either of them — which is why it is
    edited here from either partner's card and stored once.
    """
    c = db.conn()
    u = c.execute("SELECT a_id,b_id FROM union_ WHERE id=?", (uid,)).fetchone()
    if not u:
        raise HTTPException(404, "no such family")
    # Write access to either partner is enough: it is one shared fact, and
    # requiring both would make it un-editable whenever one partner sits in a
    # tree this user only reads.
    if not any(p and access.can_write_person(user, p) for p in (u["a_id"], u["b_id"])):
        raise HTTPException(403, "you may not edit this family")
    b = await request.json()
    r = tools.update_union(user, uid, b)
    if r.get("error"):
        raise HTTPException(400, r["error"])
    return r


@app.post("/api/person/{pid}/detach")
async def detach_relative(pid: int, request: Request, user=Depends(current_user)):
    """Remove a RELATIONSHIP, and only the relationship.

    Both people stay in the tree. This is the honest counterpart to deleting a
    person: a wrongly attached child is the common mistake, and the fix is to
    unhook them, not to erase somebody who exists. Nothing here can remove a
    person record — that is DELETE /api/person/{id}, which is owner-only.

    `rel` says which way to look, because the same pair means different rows:
      parent  — `pid` stops being a child of that person's family
      child   — the named person stops being a child of `pid`'s family
      spouse  — the named person leaves the marriage, and the marriage stays
                so that any children keep the parent who remains.
    """
    need_person(user, pid, write=True)
    b = await request.json()
    rel, other = b.get("rel"), b.get("other")
    if rel not in ("parent", "child", "spouse") or not other:
        raise HTTPException(400, "rel must be parent, child or spouse, with an `other` id")
    other = int(other)
    need_person(user, other, write=True)
    r = tools.detach(user, pid, rel, other)
    if r.get("error"):
        raise HTTPException(404, r["error"])
    return r


@app.post("/api/child")
async def post_child(request: Request, user=Depends(current_user)):
    b = await request.json()
    for k in ("child_id", "parent_id", "other_parent_id"):
        if b.get(k):
            need_person(user, b[k], write=True)
    if b.get("given"):
        return tools.create_child(user, b["given"], b.get("surname", ""), b.get("sex", "U"),
                                  b.get("birth"), b.get("union_id"), b.get("parent_id"),
                                  b.get("other_parent_id"), tree_id=home_tree(user, b))
    return tools.add_child(user, b["child_id"], b.get("union_id"), b.get("parent_id"),
                           b.get("other_parent_id"))


@app.post("/api/person/{pid}/link")
async def link_person(pid: int, request: Request, user=Depends(current_user)):
    """Two options, exactly as agreed: `mode=link` shares ONE record (edits
    flow both ways, home tree keeps write) or `mode=copy` takes an independent
    copy with names and dates but NO media and no bond."""
    b = await request.json()
    mode = b.get("mode", "copy")
    tid = b.get("tree_id")
    kind = "person.link" if mode == "link" else "person.copy"
    lim, win = access.LIMITS[kind]
    if not access.rate_ok(user, kind, lim, win):
        raise HTTPException(429, f"too many {mode} operations — the limit is {lim} per hour")
    if mode == "link":
        ok, err = access.link_person(user, pid, tid)
        if err:
            raise HTTPException(403, err)
        return {"ok": True, "mode": "link", "id": pid}
    new_id, err = access.copy_person(user, pid, tid)
    if err:
        raise HTTPException(403, err)
    return {"ok": True, "mode": "copy", "id": new_id}


@app.post("/api/person/{pid}/unlink")
async def unlink_person(pid: int, request: Request, user=Depends(current_user)):
    b = await request.json()
    res, err = access.unlink_person(user, pid, b.get("tree_id"), bool(b.get("keep_copy")))
    if err:
        raise HTTPException(400, err)
    return {"ok": True, **res}


@app.delete("/api/person/{pid}")
async def delete_person(pid: int, user=Depends(current_user)):
    """Only the owner of the record's home tree. An editor may change a person;
    removing them from the bank is the owner's call."""
    if not access.can_delete_person(user, pid):
        raise HTTPException(403, "only the owner of the record's home tree may delete it")
    r = tools.delete_person(user, pid)
    if r is None:
        raise HTTPException(404, "no such person")
    return r


@app.get("/api/person/{pid}/divergence")
async def get_divergence(pid: int, user=Depends(current_user)):
    need_person(user, pid)
    return access.divergence(user, pid)


@app.post("/api/person/{pid}/adopt")
async def post_adopt(pid: int, request: Request, user=Depends(current_user)):
    need_person(user, pid, write=True)
    b = await request.json()
    res, err = access.adopt(user, pid, set(b.get("fields") or []))
    if err:
        raise HTTPException(400, err)
    return res


@app.get("/api/search")
async def search(q: str, limit: int = 500, user=Depends(current_user)):
    # limit is high on purpose: searching is now "show me everyone called X",
    # not "jump to the first X", so truncating would hide matches.
    return tools.find_people(q, limit, visible_to=access.readable_tree_ids(user),
                             unrestricted=access.is_admin(user))


# ------------------------------------------------------------------ link

@app.get("/ping")
async def ping(bytes: int = 0):
    """A deliberately tiny answer, for measuring the link from the page.

    Unauthenticated and content-free on purpose: it says nothing about anybody,
    and a probe that needed a session could not run on the sign-in screen,
    where a bad connection is just as worth knowing about.

    `bytes` returns that many zeros, capped hard. Enough to estimate throughput
    on a phone, small enough to be useless as an amplifier — the cap is the
    whole reason the parameter is safe to expose. Same shape as hmtrip's, so
    the two apps report the link the same way.
    """
    n = max(0, min(int(bytes or 0), 64 * 1024))
    return Response(b"0" * n, media_type="application/octet-stream",
                    headers={"Cache-Control": "no-store, no-cache, must-revalidate",
                             "Timing-Allow-Origin": "*"})


# ----------------------------------------------------------------- review

def review_scope(user, tree):
    """(tree ids, people this user can see, people they can edit)."""
    ids = access.readable_tree_ids(user)
    if tree:
        if tree not in ids:
            raise HTTPException(404, "no such tree")
        ids = [tree]
    # Note visible_person_ids() returns None for an admin, meaning
    # "unrestricted" — not an empty set, and not something to iterate.
    seen = access.visible_person_ids(user)
    if seen is None:
        q = ",".join("?" * len(ids)) if ids else "NULL"
        seen = {r["person_id"] for r in db.conn().execute(
            f"SELECT DISTINCT person_id FROM person_tree WHERE tree_id IN ({q})",
            tuple(ids))} if ids else set()
    return ids, seen, {p for p in seen if access.can_write_person(user, p)}


@app.get("/api/review")
async def get_review(tree: int = 0, user=Depends(current_user)):
    """Everything uncertain about records this user can edit."""
    ids, seen, writable = review_scope(user, tree)
    # The queue only offers what the user could change by hand anyway; the
    # score covers everything they can SEE. They answer different questions —
    # "what can I fix" against "how complete is this family" — and scoring only
    # the editable half would make the number move when a permission changed.
    return {**review.items(ids, writable), "completeness": review.completeness(ids, seen)}


@app.get("/api/completeness")
async def get_completeness(tree: int = 0, user=Depends(current_user)):
    """The fill rate on its own, for the badge — the queue is the expensive part."""
    ids, seen, _ = review_scope(user, tree)
    return review.completeness(ids, seen)


@app.post("/api/review/resolve")
async def post_review(request: Request, user=Depends(current_user)):
    b = await request.json()
    pid, kind = int(b.get("person_id") or 0), b.get("kind") or ""
    if kind not in review.KINDS:
        raise HTTPException(400, "unknown field")
    need_person(user, pid, write=True)

    action = b.get("action") or "set"
    if action == "dismiss":
        review.dismiss(user, pid, kind)
        return {"ok": True, "dismissed": True}

    value = (b.get("value") or "").strip()
    c = db.conn()
    if kind in ("sex_guessed", "sex_missing"):
        if value not in ("M", "F", "U"):
            raise HTTPException(400, "sex must be M, F or U")
        # Confirming is the whole point: the flag clears, so the value stops
        # being exported as a guess.
        c.execute("UPDATE person SET sex=?, sex_guessed=0, updated_at=? WHERE id=?",
                  (value, db.now(), pid))
    elif kind in ("birth_missing", "birth_partial", "death_missing"):
        field = "death" if kind == "death_missing" else "birth"
        txt, y, m, d = tools.parse_date(value)
        if not value or not (y or txt):
            raise HTTPException(400, "could not read that date")
        c.execute(f"UPDATE person SET {field}_text=?, {field}_y=?, {field}_m=?, "
                  f"{field}_d=?, updated_at=? WHERE id=?", (txt, y, m, d, db.now(), pid))
    elif kind == "surname_missing":
        if not value:
            raise HTTPException(400, "enter a surname")
        r = c.execute("SELECT id FROM name WHERE person_id=? ORDER BY is_primary DESC, id "
                      "LIMIT 1", (pid,)).fetchone()
        if r:
            c.execute("UPDATE name SET surname=? WHERE id=?", (value, r["id"]))
        else:
            c.execute("INSERT INTO name(person_id,given,surname,kind,is_primary) "
                      "VALUES(?,'',?,'birth',1)", (pid, value))
    c.commit()
    # A field that has just been filled in should not reappear because an old
    # dismissal is still sitting there.
    review.undismiss(pid, kind)
    db.record_change(user, "review.resolve", pid, {"field": kind, "value": value})
    return {"ok": True}


# ------------------------------------------------------------------ gdpr

@app.post("/api/me/export.zip")
async def me_export(user=Depends(current_user)):
    """Article 15/20: everything we hold about this account, re-importable.

    A POST, not a GET, so a link on another page cannot trigger the download of everything the
    instance holds about somebody. The sign-in itself proved the person (HMC's, fresh every
    15 minutes): the passphrase the old route asked for is HMC's and is not asked here again
    (hmtree#162, hmtree#163)."""
    blob, n = gdpr.export_bundle(user, MEDIA_DIR)
    db.record_change(user, "gdpr.export", None, {"trees": n})
    return Response(blob, media_type="application/zip",
                    headers={"Content-Disposition":
                             f'attachment; filename="hmtree-my-data.zip"'})


@app.get("/api/me/erasure")
async def me_erasure_preview(user=Depends(current_user)):
    """What deleting this account would do — shown before it is possible to
    agree to it. Nobody should have to guess whether "delete my data" also
    takes the family's records with it."""
    return gdpr.erasure_preview(user)


@app.post("/api/me/delete")
async def me_delete(request: Request, user=Depends(current_user)):
    """Erase what hmtree holds about this person (gdpr.py). Their HMC account is HMC's and is not
    touched. The confirmation word is the one check left: the passphrase is HMC's, not asked
    here."""
    b = await request.json()
    if (b.get("confirm") or "").strip().lower() not in ("delete", "löschen", "удалить", "ջնջել"):
        raise HTTPException(400, "type the confirmation word")

    # Someone has to inherit trees other people are still using, and it cannot be the person
    # leaving: another administrator among HMC's people.
    successor = next((h for h, p in sorted(runtime.people().items())
                      if p["level"] == access.ROLE_ADMIN and h != user), None)
    if not successor:
        raise HTTPException(409, "this is the only administrator — "
                                 "make someone else an administrator in HMC first")
    plan = gdpr.erase(user, MEDIA_DIR, successor)
    return {"ok": True, "deleted": len(plan["trees_deleted"]),
            "transferred": len(plan["trees_transferred"])}


# ------------------------------------------------------------- contact

# What a family member may attach to a message. Deliberately a short list of
# things a person actually sends — a photo of a document, a spreadsheet, a
# note. Anything executable, archived or unrecognised is refused: this file
# lands in an administrator's inbox and gets opened by a human.
CONTACT_TYPES = {
    "text/plain", "text/csv", "text/markdown", "application/pdf",
    "application/msword", "application/vnd.ms-excel",
    "application/vnd.ms-powerpoint", "application/rtf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.oasis.opendocument.text",
    "application/vnd.oasis.opendocument.spreadsheet",
    "application/vnd.oasis.opendocument.presentation",
    "application/json",
}
CONTACT_MAX_FILE = 10 * 1024 * 1024      # per file
CONTACT_MAX_FILES = 5
CONTACT_MAX_BODY = 5000


def _accept_attachment(f: UploadFile, blob: bytes):
    if len(blob) > CONTACT_MAX_FILE:
        return "attachment too large (10 MB per file)"
    mime = (f.content_type or "").split(";")[0].strip().lower()
    if mime.startswith("image/") or mime in CONTACT_TYPES:
        return None
    return f"attachment type not accepted: {mime or 'unknown'}"


@app.post("/api/contact")
async def contact(request: Request, body: str = Form(""), reply_to: str = Form(""),
                  kind: str = Form("contact"), files: list[UploadFile] = File(default=[]),
                  user=Depends(current_user)):
    """Message the administrator. No address is exposed in either direction."""
    body = (body or "").strip()
    if not body and not files:
        raise HTTPException(400, "write something, or attach a file")
    if len(body) > CONTACT_MAX_BODY:
        raise HTTPException(400, "message too long")
    if len(files) > CONTACT_MAX_FILES:
        raise HTTPException(400, f"at most {CONTACT_MAX_FILES} attachments")
    # A contact form is a spam vector even behind a login, and the recipient is
    # a person rather than a queue.
    if not access.rate_ok(user, "contact.send", 10, 3600):
        raise HTTPException(429, "too many messages — try again later")

    kind = kind if kind in ("contact", "translation") else "contact"
    c = db.conn()
    cur = c.execute(
        "INSERT INTO message(from_user,reply_to,body,kind,created_at) VALUES(?,?,?,?,?)",
        (user, (reply_to or "").strip()[:200], body, kind, db.now()))
    mid = cur.lastrowid

    os.makedirs(INBOX_DIR, exist_ok=True)
    for f in files:
        blob = await f.read()
        err = _accept_attachment(f, blob)
        if err:
            c.execute("DELETE FROM message WHERE id=?", (mid,))
            c.commit()
            raise HTTPException(400, err)
        safe = "".join(ch for ch in (f.filename or "file")
                       if ch.isalnum() or ch in "._- ")[:120] or "file"
        path = os.path.join(INBOX_DIR, f"{mid}-{len(safe)}-{safe}")
        with open(path, "wb") as out:
            out.write(blob)
        c.execute("INSERT INTO message_file(message_id,filename,mime,size,path) "
                  "VALUES(?,?,?,?,?)", (mid, safe, f.content_type, len(blob), path))
    c.commit()
    db.record_change(user, "contact.send", mid, {"kind": kind, "files": len(files)})
    return {"ok": True, "id": mid}


# ------------------------------------------------------------- media

async def file_media(user, pid, file, caption=None):
    """File an upload as a person's media: one function for the web's
    `POST /api/person/{pid}/media` and the contract's `ingest` with `into`
    (api/hm/ingest), so a photo from either lands the same way. The caller has
    checked the person is the user's to write. Returns the stored row's
    answer, or raises 415 for a type the app does not keep."""
    mime = (file.content_type or "application/octet-stream").lower()
    kind = kind_for(mime)
    if not kind:
        raise HTTPException(415, f"unsupported type {mime}")
    os.makedirs(MEDIA_DIR, exist_ok=True)
    c = db.conn()
    cur = c.execute(
        "INSERT INTO media(person_id,kind,mime,filename,size,created_at,created_by) "
        "VALUES(?,?,?,?,0,?,?)", (pid, kind, mime, file.filename, db.now(), user))
    mid = cur.lastrowid
    c.commit()
    # Stream to disk in chunks: a video must not be held in memory in full.
    total = 0
    path = os.path.join(MEDIA_DIR, str(mid))
    with open(path, "wb") as fh:
        while True:
            chunk = await file.read(1 << 20)
            if not chunk:
                break
            total += len(chunk)
            fh.write(chunk)
    c.execute("UPDATE media SET size=? WHERE id=?", (total, mid))
    c.commit()
    db.record_change(user, "media.add", pid,
                     {"media_id": mid, "kind": kind, "filename": file.filename, "size": total})
    return {"id": mid, "kind": kind, "mime": mime, "size": total, "filename": file.filename}


@app.post("/api/person/{pid}/media")
async def upload_media(pid: int, request: Request, file: UploadFile = File(...),
                       caption: str = Form(None), user=Depends(current_user)):
    need_person(user, pid, write=True)
    if not db.conn().execute("SELECT 1 FROM person WHERE id=?", (pid,)).fetchone():
        raise HTTPException(404, "no such person")
    return await file_media(user, pid, file, caption)


@app.get("/api/media/{mid}")
async def get_media(mid: int, request: Request):
    # Checked by hand: <img>/<video> tags cannot send an Authorization header, but they do send
    # HMC's `hm_access` cookie, which `current_user` reads too.
    u = _authenticate(request)
    r = db.conn().execute("SELECT * FROM media WHERE id=?", (mid,)).fetchone()
    if not r:
        raise HTTPException(404, "no such media")
    if not access.can_read_person(u, r["person_id"]):
        raise HTTPException(404, "no such media")
    path = os.path.join(MEDIA_DIR, str(mid))
    if not os.path.isfile(path):
        raise HTTPException(404, "file missing")
    return FileResponse(path, media_type=r["mime"], filename=r["filename"] or str(mid),
                        content_disposition_type="inline",
                        headers={"Cache-Control": "private, max-age=86400",
                                 "Accept-Ranges": "bytes"})


@app.delete("/api/media/{mid}")
async def delete_media(mid: int, user=Depends(current_user)):
    c = db.conn()
    r = c.execute("SELECT * FROM media WHERE id=?", (mid,)).fetchone()
    if not r:
        raise HTTPException(404, "no such media")
    need_person(user, r["person_id"], write=True)
    c.execute("DELETE FROM media WHERE id=?", (mid,))
    c.commit()
    try:
        os.remove(os.path.join(MEDIA_DIR, str(mid)))
    except FileNotFoundError:
        pass
    db.record_change(user, "media.delete", r["person_id"], {"media_id": mid, "kind": r["kind"]})
    return {"ok": True}


@app.get("/api/changes")
async def changes(limit: int = 50, user=Depends(current_user)):
    return [dict(r) for r in db.conn().execute(
        "SELECT id,at,actor,kind,subject,detail FROM change ORDER BY id DESC LIMIT ?", (limit,))]


# ---------------------------------------------------------------- chat

@app.post("/api/chat")
async def chat(request: Request, user=Depends(current_user)):
    b = await request.json()
    images, err = llm.clean_images(b.get("images"))
    if err:
        raise HTTPException(400, err)
    if not (b.get("message") or "").strip() and not images:
        raise HTTPException(400, "empty message")
    # Only the picture path is metered. A text turn is cheap and the household
    # should be able to talk to the bot all evening; four photographs a turn
    # against a metered provider is a different proposition, and an attachment
    # loop that runs away does so at the operator's expense.
    if images and not access.rate_ok(user, "chat.images", 40, 3600):
        raise HTTPException(429, "too many photographs — try again later")
    _M["chat"] += 1
    return await llm.handle(user, b.get("message", ""), b.get("history") or [], images)


@app.post("/api/chat/apply")
async def chat_apply(request: Request, user=Depends(current_user)):
    """B-4: nothing is written until the proposed change comes back confirmed."""
    b = await request.json()
    return llm.apply(user, b.get("actions") or [], tree_id=home_tree(user, b))


# -------------------------------------------------------- client errors

# Per-address budget, in memory. A crash report is the one thing a user cannot
# retry usefully, so the limit is generous; it exists to stop the endpoint
# being a way to write unbounded rubbish into the operator's log file.
_CLIENT_ERRS: dict[str, list[float]] = {}
CLIENT_ERR_LIMIT, CLIENT_ERR_WINDOW = 30, 3600


@app.post("/api/client-error")
async def client_error(request: Request):
    """A crash in the browser, recorded where the operator can see it.

    Deliberately open to unauthenticated callers: the interesting crashes
    include the ones where HMC's sign-in has just bounced the page and the ones
    where the token has just expired. The trade is that anything here is attacker-controlled text, so
    every field is truncated and stripped of newlines before it reaches a log
    line — a log entry that can forge another log entry is worse than no log
    entry.
    """
    ip = clientip.client_ip(request)
    now = time.time()
    seen = [t for t in _CLIENT_ERRS.get(ip, []) if now - t < CLIENT_ERR_WINDOW]
    if len(seen) >= CLIENT_ERR_LIMIT:
        # 429, not a 200 with {"ok": false}. The caller ignores the response
        # either way, but a refusal that reports success is a refusal nobody
        # can see — including in a test that is trying to prove the limit works.
        raise HTTPException(429, "too many crash reports")
    seen.append(now)
    _CLIENT_ERRS[ip] = seen

    try:
        b = await request.json()
    except Exception:
        raise HTTPException(400, "expected JSON")

    def clean(v, n):
        return " ".join(str(v or "").split())[:n]

    # The breadcrumbs from crashwatch. Whitelisted rather than passed through,
    # because everything in the body is attacker-controlled and a log line that
    # takes arbitrary keys is a log line that can be made to say anything.
    extra = {}
    for k in ("view", "query", "cards_on_canvas", "zoom", "people",
              "heap_mb", "lived_seconds", "idle_seconds"):
        v = b.get(k)
        if v is None:
            continue
        extra[k] = round(float(v), 3) if isinstance(v, (int, float)) else clean(v, 120)

    obs.log("ERROR", "client crash", component="frontend",
            error=clean(b.get("message"), 500),
            stack=clean(b.get("stack"), 2000),
            where=clean(b.get("where"), 200),
            url=clean(b.get("url"), 200),
            user_agent=clean(b.get("ua"), 200),
            client_address=ip, **extra)
    return {"ok": True}


# ------------------------------------------------------------- metrics

def _metrics_allowed(request: Request) -> bool:
    try:
        ip = ipaddress.ip_address(clientip.client_ip(request))
        # `is_global` is the right question: "can the internet route to this?"
        # `is_private` looked equivalent and is not — it is also true for the
        # documentation ranges (203.0.113.0/24 and friends), so a gate built on
        # it would admit anything from a reserved block.
        if not ip.is_global:
            return True
    except ValueError:
        pass
    if METRICS_TOKEN:
        auth_hdr = request.headers.get("authorization", "")
        tok = auth_hdr[7:] if auth_hdr.lower().startswith("bearer ") else ""
        # Constant time: this is a secret comparison on a public endpoint.
        return bool(tok) and hmac.compare_digest(tok, METRICS_TOKEN)
    return False


@app.get("/metrics")
async def metrics(request: Request):
    if not _metrics_allowed(request):
        # 404 rather than 401: an authentication prompt confirms there is a
        # metrics endpoint here worth coming back for.
        raise HTTPException(404, "not found")
    s = tools.stats()
    lat = sorted(_LAT)
    p95 = lat[int(len(lat) * 0.95)] if lat else 0.0
    L = []
    def m(name, typ, help_, value, labels=""):
        L.append(f"# HELP {name} {help_}")
        L.append(f"# TYPE {name} {typ}")
        L.append(f"{name}{labels} {value}")

    # The operator-specified set. Declared once in obs.METRICS and rendered
    # here with dots turned into underscores, because Prometheus forbids a dot
    # in a metric name; the dotted originals go out over OTLP unchanged.
    named = obs.collect(db)
    L.extend(obs.prometheus_lines(named))
    obs.push_metrics(named)

    m("hmtree_people_total", "gauge", "People in the tree", s["people"])
    m("hmtree_unions_total", "gauge", "Unions (marriages/partnerships)", s["unions"])
    m("hmtree_children_links_total", "gauge", "Parent-child links", s["children"])
    m("hmtree_deceased_total", "gauge", "People with a recorded death", s["deceased"])
    m("hmtree_with_birth_total", "gauge", "People with a parsed birth year", s["with_birth"])
    m("hmtree_sex_guessed_total", "gauge", "People whose sex was inferred, not recorded",
      s["guessed_sex"])
    L.append("# HELP hmtree_people_by_sex People by sex")
    L.append("# TYPE hmtree_people_by_sex gauge")
    for k, v in (("M", s["male"]), ("F", s["female"]), ("U", s["unknown_sex"])):
        L.append(f'hmtree_people_by_sex{{sex="{k}"}} {v}')
    L.append("# HELP hmtree_births_by_decade Births per decade")
    L.append("# TYPE hmtree_births_by_decade gauge")
    for dec, n in tools.births_per_decade().items():
        L.append(f'hmtree_births_by_decade{{decade="{dec}"}} {n}')

    m("hmtree_requests_total", "counter", "HTTP requests", _M["req"])
    m("hmtree_request_errors_total", "counter", "HTTP 5xx responses", _M["req_err"])
    m("hmtree_request_latency_p95_seconds", "gauge", "p95 latency over the last 2000 requests",
      round(p95, 4))
    mc = db.conn().execute(
        "SELECT kind, COUNT(*) n, COALESCE(SUM(size),0) b FROM media GROUP BY kind").fetchall()
    L.append("# HELP hmtree_media_files Media attached to people")
    L.append("# TYPE hmtree_media_files gauge")
    L.append("# HELP hmtree_media_bytes Bytes of media stored")
    L.append("# TYPE hmtree_media_bytes gauge")
    for r in mc:
        L.append(f'hmtree_media_files{{kind="{r["kind"]}"}} {r["n"]}')
        L.append(f'hmtree_media_bytes{{kind="{r["kind"]}"}} {r["b"]}')
    m("hmtree_chat_messages_total", "counter", "Chat messages handled", _M["chat"])
    m("hmtree_webhook_delivered_total", "counter", "Webhooks delivered", _M["webhook_ok"])
    m("hmtree_webhook_failed_total", "counter", "Webhook delivery failures", _M["webhook_fail"])
    return PlainTextResponse("\n".join(L) + "\n")


# ---------------------------------------------------------------- i18n
# Unauthenticated on purpose: the page that explains a refusal has to be translated too, and
# these are UI labels, not data.

@app.get("/api/i18n")
async def list_langs():
    return i18n.available()


@app.get("/api/i18n/template.json")
async def i18n_template():
    return i18n.template()


@app.get("/api/i18n/{code}")
async def get_lang(code: str):
    if not code.replace("-", "").isalnum():
        raise HTTPException(400, "bad language code")
    return {"code": code, "strings": i18n.strings(code)}


@app.get("/healthz")
async def healthz(response: Response):
    """`{"ok": true}`, nothing else (hmkit contract/spec.md §1 "health
    answers 200 unauthenticated"). It used to also answer with the number of people in the family —
    fine on the LAN, not on HMC's shared, unauthenticated origin. The count
    stays on `/metrics`, which is gated by `METRICS_TOKEN` off the LAN.

    503 when the database cannot be opened: a liveness probe that reports
    "ok" while the one thing this app does is unreachable is worse than no
    probe at all.
    """
    try:
        db.conn().execute("SELECT 1")
    except Exception:
        response.status_code = 503
        return {"ok": False}
    return {"ok": True}


@app.get("/api/version")
async def version():
    """What build this is. Unauthenticated on purpose: it is already in every
    OTLP resource attribute and every asset URL, it says nothing about the
    family, and the diagnostics export needs it BEFORE anything else is known
    to work — a version you can only read while signed in is one you cannot
    quote when the thing that is broken is signing in."""
    return {"version": obs.VERSION}


# ------------------------------------------------------------ the contract
#
# hmkit contract/spec.md §1: the document, unauthenticated. Managed only (hmtree#163): the
# settings are declared in it and HMC stores them (settings.py), the token's `apps` claim says who
# may use hmtree, and the administration is the menu (menu.py).

@app.get("/.well-known/hm-app.json", include_in_schema=False)
async def hm_app_contract():
    """Served at `<base>/.well-known/hm-app.json`, unauthenticated (contract
    §1): HMC (and `contract-check`) must read this before anyone can sign
    in. Every URL in it is relative to `base_path`, per §1 — the same image
    answers at `/` standalone and at `/hmtree/` mounted, so an absolute path
    would be wrong in one of the two by construction."""
    n = _icon_map()
    icon = n.get("icon-192")
    return JSONResponse({
        # 1.8: HMC's search box and cross-app links (spec §11, routing.py).
        # 1.10: `observability` (§12), what HMC charts on its dashboard.
        # 1.13: `views` (§13), how a native client draws people (views.py).
        # 1.15: the web's layouts only, and the `tree` filter (hmtree#125).
        # 1.29: `sync` (§16), the carried copy (sync.py, hmtree#139).
        # 1.30: the `item` input, so the actions that name another item can be
        # queued offline: attach, detach, place, links, a union's edit; and
        # `ingest.into` for a person's photos (routing.py, hmtree#139).
        # 1.33: `sync.stage`, the `file` input of `add_media`, and `of` on the
        # tree filter, so a photo and a tree made offline replay once (stage.py).
        # `settings` (settings.py): HMC stores every instance value and the app pulls them
        # (runtime.py). `menu` (menu.py, HMC#557): the Administration page is HMC's to draw.
        # 2.2: `place` on a top-level menu node (menu.py), so HMC files Status and
        # Observability under the app's own menu instead of guessing from the id.
        # 2.23: every name is the install's (mount.NAME), so a second install can run beside it.
        "contract": "2.36",
        "app": mount.NAME,
        "name": APP_NAME,
        "version": obs.VERSION,
        "base_path": mount.BASE or "/",
        **({"icon": f"static/{icon}"} if icon else {}),
        "health": "healthz",
        "managed_by": "hmc",
        "anonymous": False,
        "sso": {"accepts": "hm-access/1"},
        "settings": settings.INSTANCE_SETTINGS,
        # No `admin.users` or `admin.access`: HMC's token carries the level (`apps`).
        "admin": {"backup": "api/admin/hmc/backup"},
        "menu": "api/menu",
        # Container paths (contract §8), the one place an absolute path is
        # right. Snapshots lie inside data: HMC mounts the inner one over its
        # parent, so nothing is backed up twice.
        "storage": {"data": "/data", "config": "/config",
                    "snapshots": backup.BACKUP_DIR},
        # Contract 1.6 §10: the jobs a model does here, one `purpose`
        # setting each in `settings` (purposes.py). `gateway` (2.19): each call goes to HMC's
        # POST /_hmc/ai/run, so the app holds no provider key.
        "ai": {"purposes": list(purposes.PURPOSES), "gateway": True},
        **routing.declaration(),
        # Contract 1.10 §12: the families worth a panel on HMC's dashboard
        # (HMC#62 part 5). The exposition carries more; this is the pick.
        "observability": {"metrics": "metrics", "series": OBS_SERIES},
        "views": "api/hm/views",
        # 2.22: birthdays and anniversaries for HMC's widget feed (widgets.py).
        "widgets": "api/hm/widgets",
        **sync.declaration(),
    })


OBS_SERIES = [{"name": n, "meaning": m} for n, m in (
    ("hmtree_people_total", "People"),
    ("hmtree_unions_total", "Unions"),
    ("hmtree_request_latency_p95_seconds", "Response time, p95"),
    ("hmtree_people_by_sex", "People by sex"),
    ("hmtree_births_by_decade", "Births by decade"),
    ("hmtree_media_bytes", "Media stored"),
    ("hmtree_requests_total", "Requests"),
    ("hmtree_request_errors_total", "Server errors"),
    ("hmtree_chat_messages_total", "Chat messages"),
)]


# --- routing, contract 1.8 (hmkit contract/spec.md §11, routing.py) -------
# HMC is the only caller, as the person. People only: search and resolve.

@app.get("/api/hm/search")
async def hm_search(q: str = "", limit: int = 20, user=Depends(current_user)):
    q = q.strip()
    if not q:
        raise HTTPException(400, "q is required")
    return {"rows": routing.search(user, q, max(1, min(limit, 50))), "partial": False}


# --- ingest, contract 1.9 / `into` 1.26 (hmkit contract/spec.md §11) --------
# A photo, recording or video for a person. HMC delivers it as the person with
# `into` = the uri of the person it belongs in; it is filed exactly as the web's
# upload (`file_media`), so a file from either lands the same way. A loose file
# is refused: a family tree has no inbox to put it in.

_SIGS = (  # (offset, bytes, mime): the bytes decide when the part says octet-stream
    (0, b"\xff\xd8\xff", "image/jpeg"), (0, b"\x89PNG\r\n\x1a\n", "image/png"),
    (0, b"GIF8", "image/gif"), (0, b"ID3", "audio/mpeg"), (0, b"OggS", "audio/ogg"),
    (0, b"fLaC", "audio/flac"), (0, b"\x1aE\xdf\xa3", "video/webm"),
)


def _sniff(head: bytes):
    for off, sig, mime in _SIGS:
        if head[off:off + len(sig)] == sig:
            return mime
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio/wav"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"heic", b"heix", b"mif1", b"heim", b"heis"):
            return "image/heic"
        if brand == b"qt  ":
            return "video/quicktime"
        if brand in (b"M4A ", b"M4B "):
            return "audio/mp4"
        return "video/mp4"
    return None


class _Part:
    """An upload part as `file_media` reads one: filename, type, async read."""
    def __init__(self, f, filename, content_type):
        self.f, self.filename, self.content_type = f, filename, content_type

    async def read(self, n):
        return await self.f.read(n)


@app.post("/api/hm/ingest")
async def hm_ingest(request: Request, user=Depends(current_user)):
    if not (request.headers.get("content-type") or "").lower().startswith("multipart/form-data"):
        return _hm_error(415, "expected multipart/form-data")
    form = await request.form()
    up = form.get("file")
    if up is None or not hasattr(up, "read"):
        return _hm_error(400, "file: the bytes are required")
    if form.get("hint"):
        return _hm_error(400, "hint: none is declared")
    into = form.get("into")
    parsed = routing.parse(into) if isinstance(into, str) else None
    if parsed is None or parsed[0] != "person":
        return _hm_error(400, f"into: hm://{mount.NAME}/person/<id>, the person this belongs in")
    pid = parsed[1]
    # Not the person's to see: the same 404 as one that does not exist, and
    # nothing stored, so a file is never filed where the person did not name.
    if pid < 0 or not routing.visible(user, "person", pid):
        return _hm_error(404, "no such person")
    if not access.can_write_person(user, pid):
        return _hm_error(403, "this person's record belongs to another tree")
    head = await up.read(32)
    await up.seek(0)
    mime = (up.content_type or "application/octet-stream").lower()
    if mime == "application/octet-stream":
        mime = _sniff(head) or mime
    if not kind_for(mime):
        return _hm_error(415, f"unsupported type {mime}")
    h, total = hashlib.sha256(), 0
    while True:
        chunk = await up.read(1 << 20)
        if not chunk:
            break
        h.update(chunk)
        total += len(chunk)
    await up.seek(0)
    want = form.get("sha256")
    if want and want != h.hexdigest():
        return _hm_error(400, "sha256 does not match the bytes")
    me = {"app": mount.NAME, "uri": f"hm://{mount.NAME}/person/{pid}", "label": routing._label(pid)}
    # HMC retries after a timeout and a retry must never make a second copy:
    # the same bytes already filed under this person are the answer.
    for r in db.conn().execute("SELECT id FROM media WHERE person_id=? AND size=?", (pid, total)):
        f = os.path.join(MEDIA_DIR, str(r["id"]))
        if os.path.isfile(f) and sync._file_sha(f) == h.hexdigest():
            return JSONResponse({"from": me, "duplicate": True}, status_code=200)
    await file_media(user, pid, _Part(up, form.get("filename") or up.filename, mime))
    return JSONResponse({"from": me, "duplicate": False}, status_code=201)


# --- the carried copy, contract 1.29 (hmkit contract/spec.md §16, sync.py) --
#
# `_synced` wraps every §13 action: `Idempotency-Key` answers a repeat from
# `sync_ops` without running it, `If-Match` refuses an edit made from an older
# copy (412 with the current item, 410 with the tombstone), and the answer
# carries the `ETag` the item took and, for a create, its `Location`. Only
# around the route: the views functions are the web's own, unchanged.

def _hm_error(status, msg):
    return JSONResponse({"error": msg}, status_code=status)


def _synced(kind, param=None):
    """`param`: the path parameter naming the `kind` item the action edits or
    deletes; None for a create, whose item is the answer's `id`."""
    import functools

    def wrap(fn):
        @functools.wraps(fn)
        async def run(**kw):
            request, user = kw["request"], kw["user"]
            raw = await request.body()
            # The CSRF guard of spec §7: from step 4c the web's outbox sends
            # these with the session cookie, and a cross-site form cannot set
            # this type unpreflighted.
            if raw and not (request.headers.get("content-type") or "").lower() \
                    .startswith("application/json"):
                return _hm_error(415, "expected application/json")
            op = request.headers.get("idempotency-key")
            if op is not None and not (0 < len(op) <= 200 and op.isprintable()):
                return _hm_error(400, "malformed Idempotency-Key")
            want = None
            match = request.headers.get("if-match")
            if match is not None and param:
                m = match.strip()
                if not (len(m) > 2 and m[0] == m[-1] == '"' and m[1:-1].isdigit()):
                    return _hm_error(400, 'If-Match: a quoted revision, "<rev>"')
                want = int(m[1:-1])
            asked = hashlib.sha256(b"\n".join(
                (request.method.encode(), request.url.path.encode(),
                 request.url.query.encode(), raw))).hexdigest()
            ident = kw.get(param) if param else None
            uri = f"hm://{mount.NAME}/{kind}/{ident}" if param and str(ident).isdigit() else None

            def keep(resp):
                if op is not None and resp.status_code < 500:
                    hs = {k: v for k, v in resp.headers.items()
                          if k.lower() in ("content-type", "etag", "location")}
                    sync.op_put(user, op, asked, resp.status_code, hs, resp.body)
                return resp

            if op is not None:
                done = sync.op_get(user, op)
                if done is not None:
                    if done["request_sha"] != asked:
                        return _hm_error(409, "this Idempotency-Key was used for another request")
                    return Response(done["body"], status_code=done["status"],
                                    headers=json.loads(done["headers"]))
            if want is not None and uri is not None:
                rev, seen = sync.observe(user, uri)
                if seen is None:
                    gone = sync.tombstone(user, uri)
                    # Access first: an item the person may not see stays 404.
                    if gone is not None and gone.get("reason") != "revoked":
                        return keep(JSONResponse({"error": "this item was deleted", "tombstone": gone},
                                                 status_code=410))
                elif rev != want:
                    return keep(JSONResponse({"error": "this item changed since the draft was made",
                                              "rev": rev, "current": seen[0]}, status_code=412))
            resp = await fn(**kw)
            target = uri
            if param is None and resp.status_code < 300:
                try:
                    made = json.loads(resp.body).get("id")
                except (ValueError, AttributeError):
                    made = None
                target = f"hm://{mount.NAME}/{kind}/{made}" if made is not None else None
            if resp.status_code < 300 and target is not None:
                rev, _ = sync.observe(user, target)
                if rev is not None:
                    resp.headers["ETag"] = f'"{rev}"'
                if param is None:
                    resp.headers["Location"] = target
            return keep(resp)
        return run
    return wrap


# --- staged files, contract 1.33 (spec §16 "Staged files", stage.py) -------
# As the person. Every signed-in person may stage: anyone may create a tree,
# and an offline draft can stage a photo for a person whose tree is still
# queued. Write access is checked where it lands, at `add_media`.

@app.put("/api/hm/stage/{uid}")
async def hm_stage_put(uid: str, request: Request, user=Depends(current_user)):
    import tempfile
    from starlette.requests import ClientDisconnect
    if not (request.headers.get("content-type") or "").lower().startswith("multipart/form-data"):
        return _hm_error(415, "expected multipart/form-data")
    size = request.headers.get("content-length")
    if size and size.isdigit() and int(size) > stage.MAX_BYTES + 65536:
        return _hm_error(413, "over the upload limit")
    try:
        form = await request.form()
    except ClientDisconnect:
        return _hm_error(400, "upload interrupted")
    f = form.get("file")
    if not hasattr(f, "read"):
        return _hm_error(400, "no file")
    os.makedirs(stage.folder(), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=stage.folder(), prefix="in-")
    try:
        total, head = 0, b""
        with os.fdopen(fd, "wb") as out:
            while chunk := await f.read(1 << 20):
                head = head or chunk[:32]
                total += len(chunk)
                if total > stage.MAX_BYTES:
                    return _hm_error(413, "over the upload limit")
                out.write(chunk)
        name = os.path.basename(str(form.get("filename") or f.filename or uid)) or uid
        mime = (f.content_type or "").split(";", 1)[0].strip().lower()
        if mime in ("", "application/octet-stream"):
            mime = _sniff(head) or "application/octet-stream"
        sha = form.get("sha256")
        st, body = stage.put(user, uid, tmp, sha if isinstance(sha, str) else None, mime, name)
        return JSONResponse(body, status_code=st)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


@app.get("/api/hm/stage/{uid}")
async def hm_stage_get(uid: str, user=Depends(current_user)):
    st, body = stage.get(user, uid)
    return JSONResponse(body, status_code=st)


@app.delete("/api/hm/stage/{uid}")
async def hm_stage_delete(uid: str, user=Depends(current_user)):
    st, body = stage.delete(user, uid)
    return Response(status_code=204) if body is None else JSONResponse(body, status_code=st)


# A plain function: the first page renders every item the person may see, so
# it runs in the thread pool rather than on the event loop.
@app.get("/api/hm/sync")
def hm_sync(since: str | None = None, after: str | None = None, limit: str | None = None,
            user=Depends(current_user)):
    st, out = sync.walk(user, since, after, limit)
    return JSONResponse(out, status_code=st)


# --- views, contract 1.13 (hmkit contract/spec.md §13, views.py) ---------
# A native client's lists, detail and edit form, as the person.

@app.get("/api/hm/views")
async def hm_views(user=Depends(current_user)):
    return views.document()


@app.get("/api/hm/widgets")
async def hm_widgets(request: Request, user=Depends(current_user)):
    return widgets.cards(user, _asked_language(request))


@app.get("/api/hm/trees")
async def hm_trees(user=Depends(current_user)):
    # The `tree` filter's choices (contract 1.15 `list.filters`, hmtree#125).
    return {"items": views.trees(user)}


@app.post("/api/hm/trees")
@_synced("tree")
async def hm_tree_new(request: Request, user=Depends(current_user)):
    # The tree filter's `create` (contract 1.16, hmobile#80): Create a tree.
    try:
        body = await request.json()
    except ValueError:
        body = None
    st, out = views.create_tree(user, body)
    return JSONResponse(out, status_code=st)


@app.get("/api/hm/people")
async def hm_people(after: str | None = None, limit: int = 50, q: str = "",
                    tree: str | None = None, user=Depends(current_user)):
    st, body = views.page(user, after, limit, q.strip(), tree)
    return JSONResponse(body, status_code=st)


# `pid` is a string: §13 ids are words, and a non-number must be 404 like any
# id the reader cannot see, never FastAPI's 422.
@app.get("/api/hm/people/{pid}")
async def hm_person(pid: str, user=Depends(current_user)):
    it = views.item(user, int(pid)) if pid.isdigit() else None
    if it is None:
        raise HTTPException(404, "no such person")
    return it


@app.patch("/api/hm/people/{pid}")
@_synced("person", "pid")
async def hm_person_edit(pid: str, request: Request, user=Depends(current_user)):
    if not pid.isdigit():
        raise HTTPException(404, "no such person")
    try:
        b = await request.json()
    except ValueError:
        raise HTTPException(400, "a JSON object")
    st, body = views.edit(user, int(pid), b)
    return JSONResponse(body, status_code=st)


@app.delete("/api/hm/people/{pid}")
@_synced("person", "pid")
async def hm_person_delete(pid: str, request: Request, user=Depends(current_user)):
    if not pid.isdigit():
        raise HTTPException(404, "no such person")
    st, body = views.delete(user, int(pid))
    return Response(status_code=204) if st == 204 else JSONResponse(body, status_code=st)


async def _form(request):
    try:
        return await request.json()
    except ValueError:
        raise HTTPException(400, "a JSON object")


# 1.30 (hmtree#139): the actions that name another item or a place. They sit
# before the generic `/{rel}` below: a fixed word must win over its catch-all.
# Each answers the person, whose rev the `If-Match` carries.

@app.post("/api/hm/people/{pid}/attach/{rel}")
@_synced("person", "pid")
async def hm_person_attach(pid: str, rel: str, request: Request, user=Depends(current_user)):
    if not pid.isdigit() or rel not in ("child", "parent", "spouse"):
        raise HTTPException(404, "no such action")
    st, body = views.attach(user, int(pid), rel, await _form(request))
    return JSONResponse(body, status_code=st)


@app.post("/api/hm/people/{pid}/detach")
@_synced("person", "pid")
async def hm_person_detach(pid: str, request: Request, user=Depends(current_user)):
    if not pid.isdigit():
        raise HTTPException(404, "no such person")
    st, body = views.detach(user, int(pid), await _form(request))
    return JSONResponse(body, status_code=st)


@app.put("/api/hm/people/{pid}/place")
@_synced("person", "pid")
async def hm_person_place(pid: str, request: Request, user=Depends(current_user)):
    if not pid.isdigit():
        raise HTTPException(404, "no such person")
    st, body = views.set_place(user, int(pid), await _form(request))
    return JSONResponse(body, status_code=st)


@app.post("/api/hm/people/{pid}/media")
@_synced("person", "pid")
async def hm_person_media(pid: str, request: Request, user=Depends(current_user)):
    # 1.33 (hmtree#139): staged files become the person's media (views.add_media).
    if not pid.isdigit():
        raise HTTPException(404, "no such person")
    st, body = views.add_media(user, int(pid), await _form(request))
    return JSONResponse(body, status_code=st)


@app.put("/api/hm/people/{pid}/links")
@_synced("person", "pid")
async def hm_person_links(pid: str, request: Request, user=Depends(current_user)):
    if not pid.isdigit():
        raise HTTPException(404, "no such person")
    st, body = views.set_links(user, int(pid), await _form(request))
    return JSONResponse(body, status_code=st)


# The `union` and `place` entities (1.30). `uid` and the place id are strings
# for the same reason as `pid`: a non-number is a 404, never FastAPI's 422.
@app.get("/api/hm/unions")
async def hm_unions(after: str | None = None, limit: int = 50, tree: str | None = None,
                    user=Depends(current_user)):
    st, body = views.union_page(user, after, limit, tree)
    return JSONResponse(body, status_code=st)


@app.get("/api/hm/unions/{uid}")
async def hm_union(uid: str, user=Depends(current_user)):
    it = views.union_item(user, int(uid)) if uid.isdigit() else None
    if it is None:
        raise HTTPException(404, "no such family")
    return it


@app.patch("/api/hm/unions/{uid}")
@_synced("union", "uid")
async def hm_union_edit(uid: str, request: Request, user=Depends(current_user)):
    if not uid.isdigit():
        raise HTTPException(404, "no such family")
    st, body = views.union_edit(user, int(uid), await _form(request))
    return JSONResponse(body, status_code=st)


@app.get("/api/hm/places")
async def hm_places(after: str | None = None, limit: int = 50, q: str = "",
                    user=Depends(current_user)):
    st, body = views.place_page(user, after, limit, q.strip())
    return JSONResponse(body, status_code=st)


@app.get("/api/hm/places/{place_id}")
async def hm_place(place_id: str, user=Depends(current_user)):
    it = views.place_item(user, place_id)
    if it is None:
        raise HTTPException(404, "no such place")
    return it


@app.post("/api/hm/people/{pid}/{rel}")
@_synced("person")
async def hm_person_relative(pid: str, rel: str, request: Request, user=Depends(current_user)):
    if not pid.isdigit() or rel not in ("child", "parent", "spouse"):
        raise HTTPException(404, "no such action")
    st, body = views.add_relative(user, int(pid), rel, await _form(request))
    return JSONResponse(body, status_code=st)


@app.post("/api/hm/people")
@_synced("person")
async def hm_person_new(request: Request, tree: str | None = None, user=Depends(current_user)):
    st, body = views.create(user, await _form(request), tree)
    return JSONResponse(body, status_code=st)


# The `tree` entity (hmtree#137): Settings > Trees. `tid` is a string for the
# same reason as `pid` above.
@app.get("/api/hm/manage/trees")
async def hm_manage_trees(user=Depends(current_user)):
    return views.tree_list(user)


@app.post("/api/hm/manage/trees")
@_synced("tree")
async def hm_manage_tree_new(request: Request, user=Depends(current_user)):
    st, body = views.tree_new(user, await _form(request))
    return JSONResponse(body, status_code=st)


@app.get("/api/hm/manage/trees/{tid}")
async def hm_manage_tree(tid: str, user=Depends(current_user)):
    it = views.tree_item(user, int(tid)) if tid.isdigit() else None
    if it is None:
        raise HTTPException(404, "no such tree")
    return it


@app.patch("/api/hm/manage/trees/{tid}")
@_synced("tree", "tid")
async def hm_manage_tree_edit(tid: str, request: Request, user=Depends(current_user)):
    if not tid.isdigit():
        raise HTTPException(404, "no such tree")
    st, body = views.tree_change(user, int(tid), await _form(request))
    return JSONResponse(body, status_code=st)


@app.post("/api/hm/manage/trees/{tid}/{verb}")
@_synced("tree", "tid")
async def hm_manage_tree_archive(tid: str, verb: str, request: Request, user=Depends(current_user)):
    # Formless (§13): the body is `{}` and nothing in it is read.
    if not tid.isdigit() or verb not in ("archive", "unarchive"):
        raise HTTPException(404, "no such action")
    st, body = views.tree_change(user, int(tid), {"archived": verb == "archive"}, {"archived"})
    return JSONResponse(body, status_code=st)


@app.get("/api/hm/resolve")
async def hm_resolve(uri: str = "", user=Depends(current_user)):
    parsed = routing.parse(uri)
    if parsed is None:
        raise HTTPException(400, f"not an hm://{mount.NAME}/ uri")
    if not routing.visible(user, *parsed):
        raise HTTPException(404, f"no such {parsed[0]}")
    return routing.resolved(user, *parsed)


@app.delete("/api/hm/resolve")
async def hm_unresolve(uri: str = "", user=Depends(current_user)):
    parsed = routing.parse(uri)
    if parsed is None:
        raise HTTPException(400, f"not an hm://{mount.NAME}/ uri")
    if not routing.visible(user, *parsed):
        raise HTTPException(404, f"no such {parsed[0]}")
    raise HTTPException(403, f"a {parsed[0]} is removed in hmtree, not through routing")


# --- the governor: admin.backup and the app's menu ---------------------------------
#
# HMC's own token (`sub: "hmc"`, contract §8) and nothing else. HMC has already decided that the
# person may act and names them in `X-HM-Actor`, which goes into the log and into `change.actor`
# and is never authority (spec §4 Menu, *The app's side*). Reason: under
# managed only an app has no admin of its own to ask, and an admin page inside the app was a
# second door into the household's controls. A person's token, an admin's included, is 403 here.

def _governor(request: Request):
    """None for HMC's own token, else the refusal (`{"error"}`, spec §5)."""
    claims = _claims(request)
    if claims is None:
        return JSONResponse({"error": "sign in required"}, status_code=401)
    if claims.get("sub") != sso.GOVERNOR_SUB:
        return JSONResponse({"error": "forbidden"}, status_code=403)
    return None


def _actor(request: Request) -> str:
    """Who HMC says is acting; a log line and `change.actor`, never a permission."""
    return (request.headers.get("x-hm-actor") or sso.GOVERNOR_SUB).strip()[:64] or sso.GOVERNOR_SUB


def _json_body(request: Request):
    """False unless `Content-Type: application/json` — the CSRF guard for the contract's write
    routes (hmkit contract/spec.md §7): a cross-site form cannot set that header. FastAPI's own
    body binding parses JSON regardless of the header, which is exactly what would make that
    guard decorative, so the header is checked by hand before `request.json()` is awaited."""
    return request.headers.get("content-type", "").split(";")[0].strip() == "application/json"


# --- admin.backup (contract 1.3, hmkit contract/spec.md §8) -----------------
#
# HMC calls POST and then runs zerobyte over <root>/data/hmtree, in that
# order. There is no restore, download or schedule here: HMC restores an
# instance by putting the directories back before its first start, and owns
# the history. Bodies of errors here are §5's `{"error": ...}`.

def _contract_error(status: int, text: str):
    return JSONResponse({"error": text}, status_code=status)


def _snapshot_entry(b: dict) -> dict:
    return {"id": b["name"], "created": b["created"], "bytes": b["size"],
            "trigger": b["trigger"]}


@app.get("/api/admin/hmc/backup")
async def hmc_backup_list(request: Request):
    err = _governor(request)
    if err:
        return err
    got = await asyncio.to_thread(backup.listing)
    return {"keep": backup.keep(), "snapshots": [_snapshot_entry(b) for b in got]}


@app.post("/api/admin/hmc/backup")
async def hmc_backup_take(request: Request):
    """201 only once the zip is complete on disk (written aside, fsynced,
    renamed): HMC starts zerobyte on this response."""
    err = _governor(request)
    if err:
        return err
    if not _json_body(request):
        return _contract_error(415, "expected application/json")
    try:
        r = await asyncio.to_thread(backup.snapshot, "hmc", sso.GOVERNOR_SUB, obs.VERSION)
    except backup.Busy as e:
        return _contract_error(409, str(e))
    obs.log("INFO", "backup written", component="backup", actor=_actor(request),
            trigger="hmc", name=r["name"], size=r["size"], seconds=r["seconds"])
    return JSONResponse(_snapshot_entry(r), status_code=201)


@app.get("/api/admin/hmc/backup/{snap_id}")
async def hmc_backup_get(snap_id: str, request: Request):
    err = _governor(request)
    if err:
        return err
    p = backup.path_of(snap_id)
    if not p:
        return _contract_error(404, "no such snapshot")
    return FileResponse(p, media_type="application/octet-stream", filename=snap_id)


# --- the app's menu, contract 2.0 §4 Menu (menu.py, hmtree#163) -------------------
#
# The Administration page is gone: HMC draws these nodes in Settings › Apps › hmtree. Every route
# takes the governor's token only (`_governor`); the person HMC names in `X-HM-Actor` is logged
# and written to `change.actor`. Errors are §5's `{"error": ...}`.

MENU_LIMIT = 500


def _menu_log(request: Request, what: str, **detail):
    obs.log("INFO", f"menu {what}", component="menu", actor=_actor(request), **detail)


@app.get("/api/menu")
async def menu_nodes(request: Request):
    return _governor(request) or menu.menu()


@app.get("/api/menu/status")
async def menu_status(request: Request):
    return _governor(request) or menu.status(obs.VERSION)


@app.get("/api/menu/people")
async def menu_people(request: Request, q: str = "", limit: int = Query(200, ge=1, le=MENU_LIMIT)):
    return _governor(request) or menu.people_list(q.strip(), limit)


@app.post("/api/menu/people/{pid}/merge")
async def menu_people_merge(pid: int, request: Request):
    err = _governor(request)
    if err:
        return err
    body = await _menu_body(request, confirm="merge")
    if isinstance(body, JSONResponse):
        return body
    if not isinstance(body.get("target"), int) or isinstance(body.get("target"), bool):
        return _contract_error(400, "target: the number of the record to keep")
    if not db.conn().execute("SELECT 1 FROM person WHERE id=?", (pid,)).fetchone():
        return _contract_error(404, "no such record")
    try:
        done = records.merge(_actor(request), pid, body["target"])
    except ValueError as e:
        return _contract_error(400, str(e))
    return {"ok": True, "message": f"merged into #{done['target']}"}


@app.delete("/api/menu/people/{pid}")
async def menu_people_delete(pid: int, request: Request):
    err = _governor(request)
    if err:
        return err
    body = await _menu_body(request, confirm="delete")
    if isinstance(body, JSONResponse):
        return body
    if not db.conn().execute("SELECT 1 FROM person WHERE id=?", (pid,)).fetchone():
        return _contract_error(404, "no such record")
    records.delete_person(_actor(request), pid, MEDIA_DIR)
    return {"ok": True, "message": f"#{pid} deleted"}


@app.get("/api/menu/families")
async def menu_families(request: Request, q: str = "", limit: int = Query(200, ge=1, le=MENU_LIMIT)):
    return _governor(request) or menu.families_list(q.strip(), limit)


@app.post("/api/menu/families/{uid}/detach")
async def menu_family_detach(uid: int, request: Request):
    err = _governor(request)
    if err:
        return err
    body = await _menu_body(request)
    if isinstance(body, JSONResponse):
        return body
    pid = body.get("person_id")
    if not isinstance(pid, int) or isinstance(pid, bool):
        return _contract_error(400, "person_id: the number of the child's record")
    if not db.conn().execute("SELECT 1 FROM union_ WHERE id=?", (uid,)).fetchone():
        return _contract_error(404, "no such family")
    records.detach_child(_actor(request), uid, pid)
    return {"ok": True, "message": f"#{pid} detached from family #{uid}"}


@app.delete("/api/menu/families/{uid}")
async def menu_family_delete(uid: int, request: Request):
    err = _governor(request)
    if err:
        return err
    body = await _menu_body(request, confirm="delete")
    if isinstance(body, JSONResponse):
        return body
    if not db.conn().execute("SELECT 1 FROM union_ WHERE id=?", (uid,)).fetchone():
        return _contract_error(404, "no such family")
    records.delete_union(_actor(request), uid)
    return {"ok": True, "message": f"family #{uid} deleted"}


@app.get("/api/menu/access")
async def menu_access(request: Request):
    return _governor(request) or menu.access_values()


@app.put("/api/menu/access")
async def menu_access_set(request: Request):
    """The whole form at once: per tree it carries, its editors (menu.py set_access)."""
    err = _governor(request)
    if err:
        return err
    body = await _menu_body(request)
    if isinstance(body, JSONResponse):
        return body
    done = menu.set_access(body, _actor(request))
    if isinstance(done, str):
        return _contract_error(400, done)
    _menu_log(request, "access", granted=done[0], revoked=done[1])
    return {"ok": True, "message": f"{done[0]} granted, {done[1]} revoked"}


@app.get("/api/menu/inbox")
async def menu_inbox(request: Request, limit: int = Query(200, ge=1, le=MENU_LIMIT)):
    return _governor(request) or menu.inbox_list(limit)


@app.post("/api/menu/inbox/{mid}/read")
async def menu_inbox_read(mid: int, request: Request):
    err = _governor(request)
    if err:
        return err
    if not menu.inbox_read(mid):
        return _contract_error(404, "no such message")
    return {"ok": True}


@app.delete("/api/menu/inbox/{mid}")
async def menu_inbox_delete(mid: int, request: Request):
    err = _governor(request)
    if err:
        return err
    body = await _menu_body(request, confirm="delete")
    if isinstance(body, JSONResponse):
        return body
    if not menu.inbox_delete(mid):
        return _contract_error(404, "no such message")
    _menu_log(request, "inbox delete", message=mid)
    return {"ok": True}


@app.post("/api/menu/translations")
async def menu_translations(request: Request):
    """A form with a `file` input arrives as multipart (spec §4 Menu): the file in the part
    `file`, everything else in the JSON part `body`. Read by hand so the governor check comes
    before anything is parsed."""
    err = _governor(request)
    if err:
        return err
    try:
        form = await request.form()
    except Exception:
        return _contract_error(400, "expected multipart/form-data")
    up = form.get("file")
    if up is None or not hasattr(up, "read"):
        return _contract_error(400, "file: a language file")
    blob = await up.read(i18n.MAX_FILE_BYTES + 1)
    try:
        got = i18n.install(blob)
    except ValueError as e:
        return _contract_error(400, str(e))
    except OSError as e:
        # The config directory is a mount. If it is read-only or absent this is a deployment
        # problem, and saying so beats a bare 500.
        return _contract_error(500, f"cannot write to the config directory ({e.strerror or 'error'})")
    db.record_change(_actor(request), "i18n.upload", 0, {"code": got["code"], "keys": got["keys"]})
    return {"ok": True, "message": f"{got['label']} ({got['code']}): {got['keys']} strings"}


@app.get("/api/menu/log")
async def menu_log(request: Request, lines: int = Query(50, ge=1, le=MENU_LIMIT)):
    return _governor(request) or menu.log_lines(lines)


async def _menu_body(request: Request, confirm: str | None = None):
    """The JSON object a menu write carries, or the 400. A node with a `confirm` word is checked
    by HMC and again here, so neither door depends on the other (spec §4 Menu): a body without
    the word writes nothing."""
    if not _json_body(request):
        return _contract_error(415, "expected application/json")
    try:
        body = await request.json()
    except ValueError:
        return _contract_error(400, "expected a JSON object")
    if not isinstance(body, dict):
        return _contract_error(400, "expected a JSON object")
    if confirm and body.get("confirm") != confirm:
        return _contract_error(400, f"type {confirm} to confirm")
    return body


# ------------------------------------------------------------- webhooks

async def webhook_worker():
    """I-1: deliver change rows, signed, with retry. Undelivered rows stay in
    the table, so a restart resumes rather than dropping events."""
    import urllib.request
    while True:
        try:
            if WEBHOOK_URL:
                rows = db.conn().execute(
                    "SELECT * FROM change WHERE delivered=0 ORDER BY id LIMIT 20").fetchall()
                for r in rows:
                    payload = json.dumps({
                        "id": r["id"], "at": r["at"], "actor": r["actor"], "kind": r["kind"],
                        "subject": r["subject"],
                        "detail": json.loads(r["detail"]) if r["detail"] else None,
                    }, ensure_ascii=False).encode()
                    headers = {"Content-Type": "application/json"}
                    if WEBHOOK_SECRET:
                        headers["X-Hmtree-Signature"] = "sha256=" + hmac.new(
                            WEBHOOK_SECRET.encode(), payload, hashlib.sha256).hexdigest()
                    try:
                        req = urllib.request.Request(WEBHOOK_URL, data=payload,
                                                     headers=headers, method="POST")
                        await asyncio.to_thread(urllib.request.urlopen, req, timeout=10)
                        db.conn().execute("UPDATE change SET delivered=1 WHERE id=?", (r["id"],))
                        db.conn().commit()
                        _M["webhook_ok"] += 1
                    except Exception:
                        _M["webhook_fail"] += 1
                        break          # keep order; retry on the next tick
        except Exception:
            pass
        await asyncio.sleep(5)


runtime.start()


@app.on_event("startup")
async def startup():
    db.init()
    asyncio.create_task(webhook_worker())
    obs.log("INFO", "hmtree started", component="startup",
            version=obs.VERSION, otlp=obs.OTLP or None)


# --------------------------------------------------------------- static

def _substitute(body: str) -> str:
    """Per-request placeholders for a served text file (hmkit contract/
    spec.md §1 & §2).

    `__VERSION__` already existed, for `sw.js`'s cache name. The base
    placeholder is `/__HMTREE_BASE__` WITH its leading slash (as hmbi and
    hmedia): `mount.BASE` is "" standalone, so `/__HMTREE_BASE__/static/x`
    collapses to `/static/x`. Without the slash in the placeholder it would
    become `//static/x`, which a browser reads as a protocol-relative URL to
    a host named "static". "Standalone behaviour must not change" is this
    line, not a second code path. The built JS never carries the
    placeholder (Vite `base: './'`, the SPA reads BASE from index.html's
    `hm-base` meta); only index.html and sw.js do, and both come through
    here.
    """
    return body.replace("__VERSION__", obs.VERSION).replace("/__HMTREE_BASE__", mount.BASE)


# The web app manifest is the one piece of UI text the browser reads for
# itself, before any of our JavaScript runs — so the runtime i18n machinery
# cannot reach it and a static file would pin the installed app's name to one
# language forever. Negotiate it from Accept-Language instead, off the same
# JSON files every other string comes from.
#
# Must be declared BEFORE the /static mount: routes and mounts are matched in
# registration order, so a mount registered first would shadow this.
#
# The name it carries is DISPLAY, read once at the top of this file.


def _icon_map() -> dict:
    """The raw filenames `tools/make_icon.py` wrote — unprefixed, because
    `_icons()` (the manifest) and the contract document need them prefixed
    two different ways: `mount.url()` for the manifest, base-RELATIVE (no
    leading `/`) for the contract (hmkit contract/spec.md §1)."""
    try:
        with open(f"{FRONTEND}/icons.json", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"icon-192": "icon-192.png", "icon-512": "icon-512.png",
                "svg": "icon.svg"}


def _icons():
    """Icon URLs for the manifest, read from the map tools/make_icon.py writes.

    The filenames carry a content hash so a changed icon is a changed URL —
    iOS caches a home-screen icon by URL and does not let go. Falling back to
    the unhashed names keeps an older checkout working rather than shipping a
    manifest with no icons at all.
    """
    n = _icon_map()
    # BASE-PREFIXED (hmkit contract/spec.md §1 & §2
    # "S4b hmtree" decision 2): the manifest is generated by the server, not
    # baked into the Vite bundle, so it can and must carry `mount.BASE`
    # itself rather than wait for the frontend task.
    return [
        {"src": mount.url(f"/static/{n['icon-192']}"), "sizes": "192x192",
         "type": "image/png", "purpose": "any maskable"},
        {"src": mount.url(f"/static/{n['icon-512']}"), "sizes": "512x512",
         "type": "image/png", "purpose": "any maskable"},
        {"src": mount.url(f"/static/{n.get('svg', 'icon.svg')}"), "sizes": "any",
         "type": "image/svg+xml"},
    ]


def _asked_language(request: Request) -> str:
    """The first language of `Accept-Language` this install has; English otherwise."""
    codes = {l["code"] for l in i18n.available()}
    for part in request.headers.get("accept-language", "").split(","):
        two = part.split(";")[0].strip()[:2].lower()
        if two in codes:
            return two
    return "en"


@app.get("/static/manifest.webmanifest")
async def manifest(request: Request):
    lang = _asked_language(request)
    s = i18n.strings(lang)
    return JSONResponse({
        # THE PRODUCT NAME IS NOT TRANSLATED (kit design/webapp.md §1). It used
        # to be `appName`/`appShort` in the catalogues, so the home-screen label
        # differed per phone — Family tree, Семейное древо, Ընտանեկան ծառ — for
        # one app the household calls by one word out loud. A brand that changes
        # per Accept-Language is not a brand, and a label that differs per device
        # is a support question. Everything AROUND it still translates; the
        # negotiated `lang` below is what makes that visible.
        "name": DISPLAY,
        "short_name": DISPLAY,
        "lang": lang,
        "start_url": mount.url("/"),
        "display": "standalone",
        "background_color": "#f4f6f8",
        "theme_color": "#37474f",
        "orientation": "any",
        "icons": _icons(),
    }, media_type="application/manifest+json",
       headers={"Vary": "Accept-Language", "Cache-Control": "no-cache"})


# Vite emits hashed bundles into dist/assets and copies public/ to dist root,
# so both paths have to be served. /static stays mounted because the icons are
# referenced from there.
class Immutable(StaticFiles):
    """Content-hashed assets, told to the browser as such.

    Everything under /assets carries a hash of its own contents in the
    filename, so the URL changes whenever the bytes do and a cached copy can
    never be wrong. Until now they went out with an ETag and NO Cache-Control,
    which is the weakest possible statement: the browser is left to guess a
    freshness lifetime, and a guess means a conditional request on every load
    of a 1.8 MB bundle just to be told 304.

    It also mattered offline, which is how it was found. With no explicit
    directive the entries are heuristic and evictable, so the offline shell was
    resting on whatever the HTTP cache happened to have kept. The service
    worker keeps its own copy now, and this is what makes that copy legitimate
    rather than a workaround.
    """

    def file_response(self, *a, **kw):
        r = super().file_response(*a, **kw)
        r.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return r


app.mount("/assets", Immutable(directory=f"{FRONTEND}/assets"), name="assets")
class StaticIcons(StaticFiles):
    """Hashed names are immutable; unhashed ones must never be cached.

    iOS caches a home-screen icon BY URL and never lets go, so the hash in
    `icon-192.<hash>.png` is the only thing that can move — those bytes can be
    frozen forever. The unhashed paths still exist for installs made before the
    hashes did, and they are exactly the ones that must stay fetchable, so they
    get no-cache. Serving both the same way would either defeat the hash or
    freeze the fallback.
    """

    _HASHED = re.compile(r"\.[0-9a-f]{8}\.(png|svg|ico|webp)$")

    def file_response(self, *a, **kw):
        r = super().file_response(*a, **kw)
        path = str(getattr(r, "path", "") or "")
        r.headers["Cache-Control"] = ("public, max-age=31536000, immutable"
                                      if self._HASHED.search(path)
                                      else "no-cache")
        return r


app.mount("/static", StaticIcons(directory=FRONTEND), name="static")


@app.get("/{full_path:path}")
async def spa(full_path: str):
    """SPA fallback. Anything that is not an API route or a real file returns
    index.html so deep links (T-5, /#p123 and future /person/123) work on a
    hard refresh instead of 404-ing."""
    if full_path.startswith(("api/", "metrics", "healthz")):
        raise HTTPException(404, "not found")
    candidate = os.path.normpath(os.path.join(FRONTEND, full_path))
    if full_path and candidate.startswith(FRONTEND) and os.path.isfile(candidate):
        # The service worker is the one file that must never be served from a
        # cache. It outlives the page that installed it and updates only when
        # the browser re-fetches THIS url, so a stale copy is a bug that lives
        # on the family's phones rather than on the server, where nothing we
        # deploy can reach it. Browsers already bypass the HTTP cache for the
        # worker script by default; this makes that a property of the server
        # rather than of a default that could change.
        if full_path == "sw.js":
            # AND IT IS ALSO WHERE THE CACHE NAME BECOMES THE VERSION
            # (hmkit design/webapp.md §5). The file on disk carries a
            # `__VERSION__` placeholder and the one number in the image is
            # substituted here, so the shell cannot be renamed by hand and
            # cannot be forgotten: a release always moves VERSION. The
            # alternative — a constant in the file, kept in step by a test —
            # is what hmeme shipped two invisible releases behind.
            # `_substitute` also fills the base placeholder (decision 2):
            # the worker's scope, precache URLs and path tests all hang
            # off it, so one build serves `/` and `/hmtree/`.
            with open(candidate, encoding="utf-8") as f:
                body = _substitute(f.read())
            return Response(body, media_type="text/javascript",
                            headers={"Cache-Control": "no-cache, must-revalidate"})
        return FileResponse(candidate)
    # index.html must NEVER be cached. Every asset it points at is
    # content-hashed and therefore immutable, but the document naming those
    # hashes is not — and with only an ETag and no Cache-Control a browser is
    # free to reuse it heuristically. That is how a deploy "does not take":
    # new files on disk, old filenames in a cached page. It is also how a
    # replaced app icon keeps appearing, because Safari re-reads the stale
    # <link rel="apple-touch-icon"> and finds the icon it already has.
    #
    # Read and substituted, not FileResponse, for the same reason as sw.js:
    # the `<base href>` and `hm-base` meta carry the base placeholder
    # (decision 2), which is how the `base: './'` build finds its assets
    # from a deep link like `BASE/person/1`.
    with open(f"{FRONTEND}/index.html", encoding="utf-8") as f:
        body = _substitute(f.read()).replace("<title>HMTree</title>", f"<title>{html.escape(DISPLAY)}</title>", 1)
    # The palette on <html> before the first paint, the sign-in screen
    # included (hmtree#98); `auto` sets none and the device decides.
    if access.theme() != "auto":
        body = body.replace("<html ", f'<html data-theme="{access.theme()}" ', 1)
    return Response(body, media_type="text/html",
                    headers={"Cache-Control": "no-cache, must-revalidate"})


# THE MOUNT (hmkit contract/spec.md §2, docs/architecture.md, "Mounting").
# MUST be the last thing done to `app`: it wraps the whole ASGI
# application built above, stripping `HMTREE_BASE_PATH` before every route
# sees a request. A no-op with the default `HMTREE_BASE_PATH=/`, so a
# standalone instance is unaffected byte-for-byte — `MountMiddleware.
# __getattr__` forwards anything else (`dependency_overrides`, ...) straight
# to the FastAPI object it wraps, which is what lets `tests/conftest.py`
# keep doing `from backend.main import app` and driving it with
# `TestClient(app)` even though that name is no longer a bare `FastAPI`
# instance.
app = mount.MountMiddleware(app)
