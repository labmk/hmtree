# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""Logs and metrics: files by default, OpenTelemetry when asked.

NO NEW DEPENDENCIES. The app ships with three (fastapi, uvicorn,
python-multipart) and that is a feature — it is what keeps the image small and
the supply chain short. The official OTel SDK would pull in a dozen packages
to do what amounts to POSTing JSON at a collector, so this speaks OTLP/HTTP
with `json` and `urllib` from the standard library. OTLP over HTTP has a
documented protobuf-to-JSON mapping; that mapping is what is written here.

**Logs.** One JSON object per line, in the OpenTelemetry log data model:
Timestamp (nanoseconds), SeverityText/SeverityNumber, Body, Attributes,
Resource. A collector ingests them as-is; `jq` reads them without one. Files
rotate by size and count so a long-running instance cannot fill the disk.

**Metrics.** The names the operator asked for are dotted —
`hm.tree.person.count` — which is OTel's convention. Prometheus cannot
express a dot: its exposition format allows `[a-zA-Z0-9_:]` only. So each
metric is declared once and rendered twice, dotted for OTLP and with dots
turned to underscores for /metrics. That is exactly what the OTel Prometheus
exporter does, and doing it here keeps one list of metrics rather than two
that drift.

**Export is opt-in and non-blocking.** A collector that is down, slow or
misconfigured must never make the app slow: pushes run on a background task
with a short timeout, and a failure is counted and logged, never raised.
"""
import glob
import json
import os
import threading
import time
import urllib.error
import urllib.request

from . import mount

SERVICE = mount.NAME


def _version():
    """The VERSION file at the repository root is the source of truth, and the
    deployed image tag is that number with the dots taken out — 1.2.0 ships as
    `hmtree:v120`. One number, so the tag on the running container, the string
    in every OTLP resource attribute and the line in a diagnostics export
    cannot disagree about which build this is.

    The env var still wins, for a scratch instance that wants to say so."""
    env = os.environ.get("HMTREE_VERSION")
    if env:
        return env
    for path in ("/app/VERSION",
                 os.path.join(os.path.dirname(__file__), "..", "VERSION")):
        try:
            with open(path) as fh:
                v = fh.read().strip()
                if v:
                    return v
        except OSError:
            pass
    return "0.0.0"


VERSION = _version()

LOG_DIR = os.environ.get("HMTREE_LOG_DIR", "/data/logs")
LOG_FILE = os.path.join(LOG_DIR, "hmtree.jsonl")
LOG_MAX_BYTES = int(os.environ.get("HMTREE_LOG_MAX_BYTES", 10 * 1024 * 1024))
LOG_KEEP = int(os.environ.get("HMTREE_LOG_KEEP", 5))
LOG_LEVEL = os.environ.get("HMTREE_LOG_LEVEL", "INFO").upper()
LOG_STDOUT = os.environ.get("HMTREE_LOG_STDOUT", "1") != "0"

# Empty = do not export. Base endpoint, e.g. http://collector:4318 — the
# signal paths (/v1/logs, /v1/metrics) are appended, which is what the OTLP
# HTTP spec says a base endpoint means.
OTLP = os.environ.get("HMTREE_OTLP_ENDPOINT", "").rstrip("/")
OTLP_HEADERS = os.environ.get("HMTREE_OTLP_HEADERS", "")   # "k=v,k2=v2"
OTLP_TIMEOUT = float(os.environ.get("HMTREE_OTLP_TIMEOUT", "5"))
OTLP_LOGS = os.environ.get("HMTREE_OTLP_LOGS", "1") != "0"
OTLP_METRICS = os.environ.get("HMTREE_OTLP_METRICS", "1") != "0"

SEVERITY = {"DEBUG": 5, "INFO": 9, "WARN": 13, "WARNING": 13,
            "ERROR": 17, "FATAL": 21}
_MIN = SEVERITY.get(LOG_LEVEL, 9)

_lock = threading.Lock()
_export_fail = 0
_export_ok = 0


def _headers():
    h = {"Content-Type": "application/json"}
    for part in OTLP_HEADERS.split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            h[k.strip()] = v.strip()
    return h


def _resource():
    """OTel resource attributes: who is emitting this."""
    return {"attributes": [
        {"key": "service.name", "value": {"stringValue": SERVICE}},
        {"key": "service.version", "value": {"stringValue": VERSION}},
        {"key": "deployment.environment",
         "value": {"stringValue": os.environ.get("HMTREE_ENV", "prod")}},
    ]}


def _attr(k, v):
    if isinstance(v, bool):
        return {"key": k, "value": {"boolValue": v}}
    if isinstance(v, int):
        return {"key": k, "value": {"intValue": str(v)}}
    if isinstance(v, float):
        return {"key": k, "value": {"doubleValue": v}}
    return {"key": k, "value": {"stringValue": str(v)}}


def _rotate():
    """Size-based rotation. Called with the lock held."""
    try:
        if os.path.getsize(LOG_FILE) < LOG_MAX_BYTES:
            return
    except OSError:
        return
    for i in range(LOG_KEEP - 1, 0, -1):
        a, b = f"{LOG_FILE}.{i}", f"{LOG_FILE}.{i + 1}"
        if os.path.exists(a):
            os.replace(a, b)
    os.replace(LOG_FILE, f"{LOG_FILE}.1")
    for old in glob.glob(f"{LOG_FILE}.*"):
        try:
            if int(old.rsplit(".", 1)[1]) > LOG_KEEP:
                os.remove(old)
        except (ValueError, OSError):
            pass


def log(severity, body, **attrs):
    """Emit one structured record. Never raises: logging must not be able to
    take down the thing it is observing."""
    sev = SEVERITY.get(severity.upper(), 9)
    if sev < _MIN:
        return
    now_ns = time.time_ns()
    rec = {
        "Timestamp": now_ns,
        "ObservedTimestamp": now_ns,
        "SeverityText": severity.upper(),
        "SeverityNumber": sev,
        "Body": body,
        "Resource": {"service.name": SERVICE, "service.version": VERSION},
        "Attributes": attrs,
    }
    line = json.dumps(rec, ensure_ascii=False, default=str)
    try:
        with _lock:
            os.makedirs(LOG_DIR, exist_ok=True)
            _rotate()
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line + "\n")
    except Exception:
        pass
    if LOG_STDOUT:
        try:
            print(line, flush=True)
        except Exception:
            pass
    if OTLP and OTLP_LOGS:
        _push_async(f"{OTLP}/v1/logs", {"resourceLogs": [{
            "resource": _resource(),
            "scopeLogs": [{"scope": {"name": SERVICE}, "logRecords": [{
                "timeUnixNano": str(now_ns),
                "observedTimeUnixNano": str(now_ns),
                "severityNumber": sev,
                "severityText": severity.upper(),
                "body": {"stringValue": str(body)},
                "attributes": [_attr(k, v) for k, v in attrs.items()],
            }]}],
        }]})


# ------------------------------------------------------------------ metrics

# name -> (kind, help). Dotted names are the OTel form; /metrics renders the
# same list with dots replaced by underscores, because Prometheus forbids them.
METRICS = [
    ("hm.tree.user.count", "gauge", "People who may use hmtree (HMC's list)"),
    ("hm.tree.tree.count", "gauge", "Trees"),
    ("hm.tree.person.count", "gauge", "People across all trees"),
]


def prom_name(dotted):
    return dotted.replace(".", "_")


def collect(db):
    """Current value of each named metric."""
    from . import runtime
    c = db.conn()
    one = lambda sql, *a: c.execute(sql, a).fetchone()[0]
    return {
        "hm.tree.user.count": len(runtime.people()),
        "hm.tree.tree.count": one("SELECT COUNT(*) FROM tree"),
        "hm.tree.person.count": one("SELECT COUNT(*) FROM person"),
    }


def prometheus_lines(values):
    out = []
    for dotted, kind, help_ in METRICS:
        name = prom_name(dotted)
        out.append(f"# HELP {name} {help_}")
        out.append(f"# TYPE {name} {kind}")
        out.append(f"{name} {values.get(dotted, 0)}")
    return out


def push_metrics(values):
    if not (OTLP and OTLP_METRICS):
        return
    now_ns = time.time_ns()
    metrics = []
    for dotted, kind, help_ in METRICS:
        point = {"asInt": str(int(values.get(dotted, 0))),
                 "timeUnixNano": str(now_ns), "startTimeUnixNano": str(now_ns)}
        if kind == "counter":
            body = {"sum": {"dataPoints": [point],
                            "aggregationTemporality": 2,   # CUMULATIVE
                            "isMonotonic": True}}
        else:
            body = {"gauge": {"dataPoints": [point]}}
        metrics.append({"name": dotted, "description": help_, "unit": "1", **body})
    _push_async(f"{OTLP}/v1/metrics", {"resourceMetrics": [{
        "resource": _resource(),
        "scopeMetrics": [{"scope": {"name": SERVICE}, "metrics": metrics}],
    }]})


# ------------------------------------------------------------------- export

def _push_async(url, payload):
    threading.Thread(target=_push, args=(url, payload), daemon=True).start()


def _push(url, payload):
    """Fire-and-forget. A collector that is down must cost us nothing but a
    counter, so every failure is swallowed here and surfaced as a metric."""
    global _export_fail, _export_ok
    try:
        req = urllib.request.Request(
            url, data=json.dumps(payload).encode("utf-8"),
            headers=_headers(), method="POST")
        with urllib.request.urlopen(req, timeout=OTLP_TIMEOUT) as r:
            if 200 <= r.status < 300:
                _export_ok += 1
            else:
                _export_fail += 1
    except Exception:
        _export_fail += 1


def export_stats():
    return {"ok": _export_ok, "failed": _export_fail,
            "endpoint": OTLP or None,
            "logs": bool(OTLP and OTLP_LOGS),
            "metrics": bool(OTLP and OTLP_METRICS)}


def log_files():
    """The rotated set, newest first — for the admin page."""
    out = []
    for p in sorted(glob.glob(f"{LOG_FILE}*")):
        try:
            out.append({"name": os.path.basename(p), "size": os.path.getsize(p),
                        "modified": int(os.path.getmtime(p))})
        except OSError:
            pass
    return sorted(out, key=lambda x: x["name"])
