"""Render HMTree's canvas with a fictional four-generation English family."""
import os
import sys
from contextlib import contextmanager
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests import hmc


@contextmanager
def scenario(scratch):
    hmc.install_env()
    os.environ.update(HMTREE_DB=str(scratch / "tree.sqlite"), HMTREE_MEDIA_DIR=str(scratch / "media"),
                      HMTREE_INBOX_DIR=str(scratch / "inbox"), HMTREE_I18N_DIR=str(scratch / "i18n"),
                      HMTREE_FRONTEND=str(ROOT / "web/dist"), HMTREE_MAP_STYLE="", HMTREE_WEBHOOK_URL="")
    for folder in ("media", "inbox", "i18n"):
        (scratch / folder).mkdir()
    from backend import import_gedcom, runtime
    runtime.use({}, [])
    from backend.main import app
    import_gedcom.run(str(Path(__file__).with_suffix(".ged")), tree_key="vale", tree_name="Vale family")

    def check(page):
        page.get_by_text("Not on this device", exact=True).click()
        page.get_by_role("button", name="Fit to screen").click()
        page.wait_for_timeout(450)  # the fit control animates the canvas for 400 ms
        page.mouse.move(680, 400)
        page.mouse.down()
        page.mouse.move(890, 400, steps=8)
        page.mouse.up()
        cards = page.locator(".pcard")
        assert cards.count() == 9
        canvas = page.locator(".canvas").bounding_box()
        for card in cards.all():
            box = card.bounding_box()
            assert box and canvas["x"] <= box["x"] <= box["x"] + box["width"] <= canvas["x"] + canvas["width"]
            assert canvas["y"] <= box["y"] <= box["y"] + box["height"] <= canvas["y"] + canvas["height"]

    with TestClient(app, base_url="http://readme.test", cookies={"hm_access": hmc.token()}) as client:
        yield client, "/", (1000, 850), check
