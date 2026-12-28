"""The household theme from HMC (hmtree#98); Tron went in 4.01.0.

`theme` is an instance setting with the ref `hm/theme`: HMC sets it for the household and the app
pulls it (runtime.py). The server puts it on <html> before the first paint; `auto` puts nothing
and each device keeps light or dark.
"""
from backend import access, runtime, settings


def test_theme_is_declared_with_the_household_ref():
    s = next(x for x in settings.INSTANCE_SETTINGS if x["key"] == "theme")
    assert s["ref"] == "hm/theme" and s["choices"] == ["auto", "light", "dark"]


def test_the_page_carries_it_before_the_first_paint(anon):
    runtime.STATE.settings["theme"] = "dark"
    assert '<html data-theme="dark" lang="en"' in anon.get("/").text
    runtime.STATE.settings["theme"] = "tron"            # gone in 4.01.0: the device decides
    assert 'data-theme' not in anon.get("/").text[:300]
    runtime.STATE.settings["theme"] = "auto"
    assert 'data-theme' not in anon.get("/").text[:300]


def test_a_theme_hmc_does_not_know_is_auto():
    runtime.STATE.settings["theme"] = "pink"
    assert access.theme() == "auto"
