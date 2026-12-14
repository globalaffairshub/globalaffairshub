"""Build plain HTML pages that search engines can read, plus sitemap.xml.

The main site is one interactive page, which Google sees as a single page. This script writes a
real page for every city guide (site/guide/<city>/), every country with jobs (site/country/<country>/)
and a jobs page per hub city (site/jobs/<city>/), each with its own title, description and links,
and lists them all in site/sitemap.xml. It runs after the daily collection.

    python -m collector.build_pages
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from .listings import publication_rows

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
BASE = "https://www.globalaffairshub.com"


def slug(s: str) -> str:
    return re.sub(r"\W+", "-", s.lower()).strip("-")


def esc(s) -> str:
    return html.escape(str(s or ""), quote=True)


def js_value(src: str, name: str):
    m = re.search(r"(?:const|var|let) " + name + r"=(\{.*?\}|\[.*?\]);\n", src, re.S)
    if not m:
        raise ValueError(name)
    return json.loads(m.group(1))


def load():
    src = (SITE / "index.html").read_text(encoding="utf-8")
    guides = js_value(src, "GUIDES")
    cities_block = re.search(r"const CITIES=\[(.*?)\n\];", src, re.S).group(1)
    cities = json.loads("[" + cities_block + "]")
    jobs = json.loads((SITE / "jobs.json").read_text(encoding="utf-8"))["jobs"]
    try:
        cidx = json.loads((SITE / "cost_index.json").read_text(encoding="utf-8"))["countries"]
    except (OSError, ValueError, KeyError):
        cidx = {}
    iso = js_value(src, "ISO")
    return guides, cities, jobs, cidx, iso


CSS = """
:root{color-scheme:light dark;--bg:light-dark(#fff,#0b1417);--ink:light-dark(#0f1e22,#e8f0f0);--mut:light-dark(#52646a,#9db0b4);
--line:light-dark(#dde7e7,#22383e);--soft:light-dark(#f1f5f5,#0e1b1f);--pet:#0d3b45;--acc:#e2462a;--link:light-dark(#0a6b7a,#71d0dc)}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 Inter,system-ui,sans-serif}
a{color:var(--link)}header{background:var(--pet);color:#fff}header .w{display:flex;align-items:center;gap:10px;justify-content:space-between}
.w{max-width:1100px;margin:0 auto;padding:16px max(4vw,16px)}.logo{color:#fff;text-decoration:none;font:700 19px system-ui;display:flex;gap:8px;align-items:center}
.logo span{color:#ffb4a3}.btn{display:inline-flex;align-items:center;min-height:44px;padding:0 18px;border-radius:999px;background:var(--acc);color:#fff;text-decoration:none;font-weight:600}
.hero{background:var(--pet);color:#fff;padding:8px 0 36px}.hero h1{font:800 clamp(28px,4vw,44px)/1.15 system-ui;margin:8px 0 10px}
.hero p{color:#c9dfe2;max-width:70ch;margin:0}.figs{display:flex;flex-wrap:wrap;gap:8px 30px;margin-top:18px;color:#c9dfe2;font-size:14px}
.figs b{display:block;color:#fff;font:800 26px system-ui}main .w{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:28px}
@media(max-width:860px){main .w{grid-template-columns:minmax(0,1fr)}}section{border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin-bottom:16px}
h2{font:700 21px system-ui;margin:0 0 10px}ul.jobs{list-style:none;margin:0;padding:0}ul.jobs li{padding:10px 0;border-top:1px solid var(--line)}
ul.jobs li:first-child{border-top:0}ul.jobs a{font-weight:600;text-decoration:none;color:var(--ink)}ul.jobs a:hover{text-decoration:underline}
.m{font-size:13px;color:var(--mut)}.chips{display:flex;flex-wrap:wrap;gap:6px}.chips a{border:1px solid var(--line);border-radius:999px;padding:4px 12px;text-decoration:none;font-size:14px}
footer{background:var(--soft);border-top:1px solid var(--line);margin-top:24px;font-size:14px;color:var(--mut)}
"""

LOGO = ('<svg width="34" height="34" viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="30" fill="#145463"/><g stroke="#fff" stroke-width="2.8" stroke-linecap="round"><path d="M32 6v8M32 50v8M6 32h8M50 32h8"/></g><g font-family="Arial,Helvetica,sans-serif" font-weight="800" font-size="11.5" fill="#fff" text-anchor="middle"><text x="17.5" y="22">G</text><text x="46.5" y="22">A</text><text x="46.5" y="51">H</text></g><circle cx="17.5" cy="47" r="3" fill="#ff7a5c"/><circle cx="32" cy="32" r="11" fill="#ff7a5c"/><clipPath id="lgp"><circle cx="32" cy="32" r="11"/></clipPath><g clip-path="url(#lgp)" fill="none" stroke="#fff" stroke-width="1.5" transform="rotate(-23 32 32)"><ellipse cx="32" cy="32" rx="5" ry="11"/><ellipse cx="32" cy="32" rx="9.5" ry="11"/><path d="M20 32h24M20 26h24M20 38h24"/></g></svg>')


def page(path: str, title: str, desc: str, hero: str, main: str, side: str, links: str) -> str:
    url = f"{BASE}/{path}"
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} · Global Affairs Hub</title><meta name="description" content="{esc(desc)}"><link rel="canonical" href="{url}">
<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}"><meta property="og:url" content="{url}">
<meta property="og:image" content="{BASE}/logo-512.png"><link rel="icon" type="image/svg+xml" href="/favicon.svg"><style>{CSS}</style></head><body>
<header><div class="w"><a class="logo" href="/">{LOGO}Global Affairs <span>Hub</span></a><a class="btn" href="/">Find jobs</a></div></header>
<div class="hero"><div class="w">{hero}</div></div>
<main><div class="w"><div>{main}</div><div>{side}</div></div></main>
<footer><div class="w"><p><b>Join the hub.</b> Find what's next. Get informed. Connect.</p><div class="chips">{links}</div>
<p>© {datetime.now().year} Global Affairs Hub. All rights reserved. · <a href="/privacy.html">Privacy policy</a> · <a href="/terms.html">Terms of use</a></p></div></footer>
</body></html>"""


def job_list(jobs: list, limit: int = 60) -> str:
    if not jobs:
        return "<p>No vacancies are listed right now. New jobs are added every day.</p>"
    items = []
    for j in jobs[:limit]:
        dl = (j.get("deadline") or "")[:10]
        meta = " · ".join(x for x in [j.get("org_name") or j.get("org"), j.get("city"), f"Listed deadline: {dl}" if dl else "Deadline not listed – check the notice"] if x)
        items.append(f'<li><a href="{esc(j["url"])}" rel="nofollow noopener" target="_blank">{esc(j["title"])}</a>'
                     f'<div class="m">{esc(meta)}</div></li>')
    more = f'<p class="m">Showing {limit} of {len(jobs)}. <a href="/">See all jobs and filters</a>.</p>' if len(jobs) > limit else ""
    return f'<ul class="jobs">{"".join(items)}</ul>{more}'


def main() -> int:
    try:
        guides, cities, jobs, cidx, iso = load()
    except Exception as e:  # never break the daily run because of page building
        print(f"pages not built: {e}", file=sys.stderr)
        return 0
    jobs, _ = publication_rows(jobs, datetime.now(timezone.utc))
    jobs = sorted(jobs, key=lambda j: j.get("deadline") or "9999")
    city_row = {c[0]: c for c in cities}
    by_country: dict[str, list] = {}
    for j in jobs:
        if j.get("country"):
            by_country.setdefault(j["country"], []).append(j)
    guide_links = "".join(f'<a href="/guide/{slug(c)}/">{esc(c)}</a>' for c in sorted(guides))
    urls = []
    for d in ("guide", "country", "jobs"):
        shutil.rmtree(SITE / d, ignore_errors=True)

    # city guides
    for city, g in guides.items():
        country = g.get("country", "")
        c = city_row.get(city)
        cj = [j for j in jobs if j.get("city") == city] or by_country.get(country, [])
        figs = ""
        if c:
            figs += f'<div><b>€{int(c[2]):,}</b>rent a month (1-bed, centre)</div><div><b>{esc(c[4])}%</b>top income tax</div>'
        figs += f'<div><b>{len(cj)}</b>listed jobs</div>'
        hero = (f'<h1>Working in public affairs in {esc(city)}</h1><p>{esc(g.get("intro"))}</p><div class="figs">{figs}</div>')
        mainp = (f'<section><h2>Who\'s there</h2>{"".join(f"<p>{esc(t)}</p>" for t in g.get("scene", []))}</section>'
                 f'<section><h2>Working there</h2>{"".join(f"<p><b>{esc(w[0])}.</b> {esc(w[1])}</p>" for w in g.get("work", []))}</section>'
                 f'<section><h2>Tax and pay</h2><p>{esc(g.get("tax"))}</p></section>'
                 f'<section><h2>Languages</h2><p>{esc(g.get("lang"))}</p></section>'
                 f'<section><h2>Sources</h2><ul>{"".join(f"<li><a href=\"{esc(s[1])}\" rel=\"noopener\">{esc(s[0])}</a></li>" for s in g.get("src", []))}</ul>'
                 f'<p class="m">Last checked {esc(g.get("checked"))}. Rules and rates change; confirm with the official source.</p></section>')
        side = (f'<section><h2>Public affairs jobs in {esc(city)}</h2>{job_list(cj, 25)}</section>'
                f'<section><h2>Compare costs</h2><p>Compare rent and tax in {esc(city)} with other cities in the '
                f'<a href="/#cost-of-living">cost of living tool</a>.</p><a class="btn" href="/#guide-{slug(city)}">Open in Global Affairs Hub</a></section>')
        path = f"guide/{slug(city)}/"
        desc = f"Public affairs, policy and EU jobs in {city}: who's there, work permits, tax, languages, rent and open vacancies."
        out = SITE / path / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(page(path, f"Public affairs jobs and living in {city}", desc, hero, mainp, side, guide_links), encoding="utf-8")
        urls.append(path)

    # country pages
    for country, cj in sorted(by_country.items()):
        if country in ("Remote", "Several locations") or len(country) > 40:
            continue
        code = iso.get(country)
        level = cidx.get(code, {}).get("level") if code else None
        hubs = [c for c, g in guides.items() if g.get("country") == country]
        figs = f'<div><b>{len(cj)}</b>listed jobs</div>' + (f'<div><b>{level}</b>price level (US = 100)</div>' if level else "")
        hero = (f'<h1>Public affairs and policy jobs in {esc(country)}</h1><p>Listed vacancies in public affairs, policy, '
                f'communications, diplomacy and international organisations in {esc(country)}, collected daily from official sources.</p>'
                f'<div class="figs">{figs}</div>')
        mainp = f'<section><h2>Listed vacancies in {esc(country)}</h2>{job_list(cj, 80)}</section>'
        side = ""
        if hubs:
            side += f'<section><h2>City guides</h2><div class="chips">{"".join(f"<a href=\"/guide/{slug(h)}/\">{esc(h)}</a>" for h in hubs)}</div></section>'
        side += (f'<section><h2>Living and working there</h2><p>See rent, tax and everyday prices on the '
                 f'<a href="/#cost-of-living">cost of living page</a>, and the latest news from {esc(country)} on the '
                 f'<a href="/#news-{(code or "").lower()}">news page</a>.</p><a class="btn" href="/#country-{slug(country)}">Open in Global Affairs Hub</a></section>')
        path = f"country/{slug(country)}/"
        desc = f"{len(cj)} public affairs, policy and international listings in {country}, updated daily."
        out = SITE / path / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(page(path, f"Public affairs jobs in {country}", desc, hero, mainp, side, guide_links), encoding="utf-8")
        urls.append(path)

    # jobs per hub city
    for city in guides:
        cj = [j for j in jobs if j.get("city") == city]
        if not cj:
            continue
        hero = (f'<h1>Public affairs jobs in {esc(city)}</h1><p>{len(cj)} listed vacancies in public affairs, policy and '
                f'international affairs in {esc(city)}, updated every day.</p>')
        mainp = f'<section><h2>Listed vacancies</h2>{job_list(cj, 100)}</section>'
        side = f'<section><h2>Moving to {esc(city)}?</h2><p>Read the <a href="/guide/{slug(city)}/">{esc(city)} guide</a>: permits, tax, languages and rent.</p></section>'
        path = f"jobs/{slug(city)}/"
        out = SITE / path / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(page(path, f"Public affairs jobs in {city}", f"{len(cj)} public affairs and policy jobs in {city}, updated daily.",
                            hero, mainp, side, guide_links), encoding="utf-8")
        urls.append(path)

    today = datetime.now(timezone.utc).date().isoformat()
    entries = [("", "daily"), ("privacy.html", "yearly"), ("terms.html", "yearly")] + [(u, "daily") for u in urls]
    xml = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u, freq in entries:
        xml.append(f"<url><loc>{BASE}/{u}</loc><lastmod>{today}</lastmod><changefreq>{freq}</changefreq></url>")
    xml.append("</urlset>")
    (SITE / "sitemap.xml").write_text("\n".join(xml) + "\n", encoding="utf-8")
    print(f"built {len(urls)} pages", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
