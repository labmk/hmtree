#!/usr/bin/env python3
# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.
"""Write sbom.json from the files that decide what is installed.

WHY THIS IS GENERATED. The first sbom.json was written by hand on 2026-08-09
and was wrong five weeks later without anyone touching it: it said
@xyflow/react 12.3.6, vite 6.0.5 and maplibre-gl 5.6.0, while the lock
installed 12.11.2, 6.4.3 and 5.24.0. A hand-kept inventory records what
somebody believed on the day, and an SBOM is only worth publishing if it is
what the image actually carries. So the versions come from
`web/package-lock.json` (what `npm ci` installs) and `requirements.txt` (pinned
with ==), and CI runs `--check` so the file cannot drift again.

Direct dependencies only. The image SBOM from the release workflow covers the
transitive graph; this one is the source-level answer to "what did we choose".

    python3 tools/make_sbom.py           # rewrite sbom.json
    python3 tools/make_sbom.py --check   # exit 1 if sbom.json is stale
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# PyPI metadata is not on disk at build time, so the licences of the three
# Python requirements are named here. A requirement missing from this map is a
# refusal, not a guess: adding a dependency means looking its licence up once.
PY_LICENCES = {
    "fastapi": "MIT",
    "uvicorn": "BSD-3-Clause",
    "python-multipart": "Apache-2.0",
    "cryptography": "Apache-2.0 OR BSD-3-Clause",
}

# The two runtimes, read from the Containerfile's FROM lines.
RUNTIME_LICENCES = {"python": "Python-2.0", "node": "MIT"}


def _read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return f.read()


def components():
    out = []
    for line in _read("requirements.txt").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        m = re.fullmatch(r"([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?==([^\s;]+)", line)
        if not m:
            sys.exit(f"requirements.txt: not pinned with ==: {line!r}")
        name, ver = m.group(1).lower(), m.group(2)
        if name not in PY_LICENCES:
            sys.exit(f"no licence recorded for {name}; add it to PY_LICENCES")
        out.append(("pypi", name, ver, PY_LICENCES[name], "required"))

    pkg = json.loads(_read("web/package.json"))
    lock = json.loads(_read("web/package-lock.json"))["packages"]
    for section, scope in (("dependencies", "required"), ("devDependencies", "optional")):
        for name in sorted(pkg.get(section, {})):
            entry = lock.get("node_modules/" + name)
            if not entry:
                sys.exit(f"{name} is in package.json but not in the lock; run npm install")
            out.append(("npm", name, entry["version"], entry.get("license", "NOASSERTION"), scope))

    containerfile = _read("Containerfile")
    for name, scope in (("python", "required"), ("node", "optional")):
        m = re.search(rf"^FROM\s+\S*/{name}:([0-9.]+)", containerfile, re.M)
        if not m:
            sys.exit(f"Containerfile: no FROM line for {name}")
        out.append(("generic", name, m.group(1), RUNTIME_LICENCES[name], scope))
    return out


def sbom():
    comps = []
    for kind, name, ver, lic, scope in components():
        comps.append({
            "type": "library" if kind != "generic" else "platform",
            "name": name,
            "version": ver,
            "scope": scope,
            "purl": f"pkg:{kind}/{name}@{ver}",
            "licenses": [{"license": {"id": lic}}],
        })
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        # No timestamp and no app version. A field that changes on every run
        # makes --check useless, and every commit here moves VERSION, so a
        # version in this file would fail CI on every branch that forgot to
        # regenerate it. The image's own SBOM carries the version it was built as.
        "metadata": {
            "component": {
                "type": "application",
                "name": "hmtree",
                "licenses": [{"license": {"id": "MIT"}}],
            },
            "properties": [
                {"name": "generator", "value": "tools/make_sbom.py"},
                {"name": "scope", "value": "Direct dependencies. The release image carries its own full SBOM."},
                {"name": "copyleft", "value": "elkjs is EPL-2.0 (weak copyleft), used unmodified. See THIRD-PARTY.md."},
            ],
        },
        "components": comps,
    }


def main():
    text = json.dumps(sbom(), indent=2, ensure_ascii=False) + "\n"
    path = os.path.join(ROOT, "sbom.json")
    if "--check" in sys.argv[1:]:
        try:
            current = open(path, encoding="utf-8").read()
        except FileNotFoundError:
            current = ""
        if current != text:
            sys.exit("sbom.json is stale: run python3 tools/make_sbom.py and commit it")
        print("sbom.json matches the lock, requirements.txt and the Containerfile")
        return
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"wrote sbom.json, {len(text.splitlines())} lines")


if __name__ == "__main__":
    main()
