"""Measure the actual SVG exporter in Chromium and WebKit; synthetic data only.

Requires web npm dependencies and Playwright browsers. An optional prebuilt
bundle can be supplied when the browsers run outside the build environment.
"""
import asyncio
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]


async def check(bundle):
    cases = 0
    async with async_playwright() as pw:
        for engine in ("chromium", "webkit"):
            browser = await getattr(pw, engine).launch()
            page = await browser.new_page()

            async def route(r):
                lang = r.request.url.rsplit("/", 1)[-1]
                path = ROOT / "backend/i18n" / (lang + ".json")
                if path.is_file():
                    await r.fulfill(json=json.loads(path.read_text()))
                else:
                    await r.fulfill(body="<html><body></body></html>", content_type="text/html")

            await page.route("**/*", route)
            await page.goto("http://synthetic.invalid")
            await page.add_script_tag(path=str(bundle))
            for lang in ("en", "de", "ru", "hy"):
                results = await page.evaluate("""async ({lang,peopleLabel}) => {
                  await setLang(lang);
                  const person = (id,photo) => ({id,sex:'U',photo,
                    names:[{given:'Test',surname:'Example',kind:'birth',primary:true}]});
                  const fixtures = [
                    {people:[],unions:[]},
                    {people:[person(1)],unions:[]},
                    {people:[person(1,1)],unions:[]},
                    {people:[person(1),person(2)],unions:[]},
                    {people:[person(1),person(2,1),person(3)],unions:[
                      {id:1,a_id:1,b_id:2,kind:'married',children:[3]}]}
                  ];
                  const out=[];
                  for (const graph of fixtures) {
                    const title='Synthetic tree with a complete, deliberately long footer — '+lang;
                    const layout=await computeLayout(graph);
                    document.body.innerHTML=await treeToSvg(graph,title);
                    await document.fonts.ready;
                    const svg=document.querySelector('svg');
                    const view=svg.viewBox.baseVal;
                    const footer=svg.lastElementChild;
                    const box=footer.getBBox();
                    const cards=[...svg.querySelectorAll('rect[rx="8"]')];
                    const problems=[];
                    if(box.x<0 || box.y<0 || box.x+box.width>view.width || box.y+box.height>view.height)
                      problems.push('clipped footer');
                    if(!footer.textContent.includes(' '+peopleLabel+' · ') || !footer.textContent.startsWith(title+' — ') || !/\\d{2}\\.\\d{2}\\.\\d{4}$/.test(footer.textContent))
                      problems.push('incomplete footer text');
                    graph.people.forEach((p,i)=>{
                      const card=cards[i],pos=layout.people[p.id];
                      if(+card.getAttribute('width')!==pos.w || +card.getAttribute('height')!==pos.h)
                        problems.push('card dimensions '+p.id);
                      const m=card.getCTM(),b=card.getBBox();
                      const x=b.x+m.e,y=b.y+m.f;
                      if(x<0 || y<0 || x+b.width>view.width || y+b.height>view.height)
                        problems.push('clipped card '+p.id);
                    });
                    const bonds=[...svg.querySelectorAll('line[stroke="#78909c"]')];
                    layout.bonds.forEach((b,i)=>{
                      const a=layout.people[b.a],c=layout.people[b.b],line=bonds[i];
                      if(+line.getAttribute('x1')!==a.x+a.w || +line.getAttribute('y1')!==a.y+a.h/2 ||
                         +line.getAttribute('x2')!==c.x || +line.getAttribute('y2')!==c.y+c.h/2)
                        problems.push('bond endpoint');
                    });
                    const paths=[...svg.querySelectorAll('path')];
                    let index=0;
                    for(const u of graph.unions) for(const id of u.children) {
                      const c=layout.people[id];
                      if(!paths[index++].getAttribute('d').endsWith(`L${c.x+c.w/2},${c.y}`))
                        problems.push('child endpoint');
                    }
                    out.push({people:graph.people.length,problems});
                  }
                  return out;
                }""", {"lang": lang, "peopleLabel": json.loads((ROOT / "backend/i18n" / (lang + ".json")).read_text())["strings"]["people"]})
                for result in results:
                    assert not result["problems"], (engine, lang, result)
                    cases += 1
                await page.screenshot(path=f"/tmp/hmtree-export-bounds-{engine}-{lang}.png", full_page=True)
            await browser.close()
    print(f"{cases} actual SVG bounds cases passed: both engines, EN/RU/HY, empty/narrow/photo/mixed families")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        bundle = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tmp) / "export.js"
        if len(sys.argv) == 1:
            subprocess.run([str(ROOT / "web/node_modules/.bin/esbuild"), "--bundle", "--format=iife",
                            "--outfile=" + str(bundle)], cwd=ROOT / "web", input=
                           "import {treeToSvg} from './src/exportPicture'; import {computeLayout} from './src/layout'; "
                           "import {setLang} from './src/i18n'; Object.assign(window,{treeToSvg,computeLayout,setLang});",
                           text=True, check=True)
        asyncio.run(check(bundle))
