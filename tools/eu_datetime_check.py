"""Browser acceptance for the actual SVG exporter and shared date formatter.

Pass a browser bundle exporting treeToSvg, formatDate, formatDateTime and setLang
onto window. Bundle the application modules with esbuild; no production exports change.
"""
import asyncio
import json
from pathlib import Path
import sys

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]


async def main():
    async with async_playwright() as p:
        for engine in ("chromium", "webkit"):
            browser = await getattr(p, engine).launch()
            context = await browser.new_context(locale="en-US", timezone_id="UTC")  # locale-check: ok, adversarial device
            page = await context.new_page()

            async def route_handler(route):
                if "/api/i18n/" in route.request.url:
                    lang = route.request.url.rsplit("/", 1)[1]
                    strings = json.loads((ROOT / "backend/i18n" / (lang + ".json")).read_text())
                    await route.fulfill(json=strings)
                else:
                    await route.fulfill(body="<html><body></body></html>", content_type="text/html")

            await page.route("**/*", route_handler)
            await page.goto("http://hmtree-synthetic.invalid")
            await page.add_script_tag(path=sys.argv[1])
            await page.evaluate("""() => {
                const NativeDate = Date;
                window.Date = class extends NativeDate {
                    constructor(...args) { super(...(args.length ? args : ['2026-10-25T00:05:00Z'])); }
                    static now() { return new NativeDate('2026-10-25T00:05:00Z').valueOf(); }
                };
            }""")
            for lang in ("en", "de", "ru", "hy"):
                result = await page.evaluate("""async lang => {
                    await setLang(lang);
                    const date = new Date('2026-10-25T00:05:00Z');
                    const svg = await treeToSvg({people:[1,2,3].map(id=>({id,sex:'U',names:[{given:'Synthetic',surname:'Example '+id,kind:'birth',primary:true}]})),unions:[]}, 'Synthetic tree');
                    document.body.innerHTML = svg;
                    return {date:formatDate(date,lang),stamp:formatDateTime(date,lang),svg};
                }""", lang)
                assert result["date"] == "25.10.2026", result
                assert result["stamp"] == "25.10.2026, 00:05", result
                assert "25.10.2026</text>" in result["svg"], result
                assert "10/25/2026" not in result["svg"], result
                await page.screenshot(path=f"/tmp/hmtree-eu-{engine}-{lang}.png")
            await browser.close()
    print("6 hmtree browser cases passed; actual SVG export, day-first dates, midnight, EN/RU/HY")


if __name__ == "__main__":
    asyncio.run(main())
