"""Run HMC's mount-check bundle rules (vendor/hmkit/tools/mount-check js_check) on a built SPA.

HMC's install gate crawls the served bundle with mount-check and holds the app pending on a FAIL.
CI's live contract gate runs in an image without node, so nothing built the bundle there and
3.00.0 merged green with an unprefixed sessionStorage key. This reads the files vite wrote under
assets/, which is what the gate's crawl reaches from index.html. public/sw.js is left out as the
gate leaves it out (registered as BASE + '/sw.js', a join the crawl cannot follow): its scan hits
are comments and a cache filter through ours(k), which the pattern cannot see.
Usage: python3 tools/bundle_check.py web/dist [--base /hmtree]"""
import importlib.machinery, importlib.util, sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "vendor" / "hmkit" / "tools"
sys.path.insert(0, str(TOOLS))
loader = importlib.machinery.SourceFileLoader("mount_check", str(TOOLS / "mount-check"))
mc = importlib.util.module_from_spec(importlib.util.spec_from_loader("mount_check", loader))
loader.exec_module(mc)


def main(argv):
    dist = Path(argv[0])
    base = argv[argv.index("--base") + 1] if "--base" in argv else "/hmtree"
    files = sorted((dist / "assets").rglob("*.js"))
    if not files:
        print(f"no .js under {dist}: build first")
        return 2
    rep = mc.hc.Report("bundle-check")
    for f in files:
        mc.js_check(rep, str(f.relative_to(dist)), f.read_text(errors="replace"), "hmtree", base, True)
    bad = [r for r in rep.rows if r[0] == "FAIL"]
    for st, what, why in bad:
        print(f"{st} {what} | {why}")
    print(f"{len(files)} file(s), {len(bad)} FAIL")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
