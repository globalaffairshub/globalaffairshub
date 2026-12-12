"""ReliefWeb Jobs API (UN OCHA): thousands of UN, NGO and humanitarian vacancies worldwide.

Needs an approved application name: request one at https://apidoc.reliefweb.int and put it in the
RELIEFWEB_APPNAME environment variable (a GitHub secret when run by the workflow). Without it the source
is skipped and the rest of the collector still runs.
"""
from __future__ import annotations

import os

from ..common import Http, Orgs, SourceSkipped, make_job, parse_deadline

API = "https://api.reliefweb.int/v2/jobs"
FIELDS = ["title", "url", "source.name", "source.shortname", "source.type.name", "country.name", "city.name",
          "date.closing", "type.name", "experience.name"]
TYPE_SECTOR = {
    "International Organization": "UN system",
    "Non-governmental Organization": "NGOs and advocacy",
    "Red Cross/Red Crescent Movement": "NGOs and advocacy",
    "Academic and Research Institution": "Think tanks",
    "Government": "Other international organisations",
    "Other": "Other international organisations",
}


def to_job(item: dict, orgs: Orgs):
    f = item.get("fields", item)
    srcs = f.get("source") or [{}]
    src = srcs[0] if isinstance(srcs, list) else srcs
    stype = (src.get("type") or {}).get("name", "")
    org_text = src.get("shortname") or src.get("name") or ""
    if not orgs.find(org_text) and src.get("name"):
        org_text = src["name"]
    countries = f.get("country") or [{}]
    cities = f.get("city") or [{}]
    types = f.get("type") or [{}]
    return make_job(
        orgs, title=f.get("title", ""), org_text=org_text, url=f.get("url", ""), source="reliefweb",
        sector_fallback=TYPE_SECTOR.get(stype, "NGOs and advocacy"),
        contract=(types[0] or {}).get("name", ""), grade=((f.get("experience") or [{}])[0] or {}).get("name", ""),
        deadline=parse_deadline((f.get("date") or {}).get("closing"), 0),
        city=(cities[0] or {}).get("name", ""), country=(countries[0] or {}).get("name", ""))


def collect(http: Http, orgs: Orgs, max_items: int = 3000) -> list:
    app = os.environ.get("RELIEFWEB_APPNAME", "").strip()
    if not app:
        raise SourceSkipped("RELIEFWEB_APPNAME is not set")
    out, offset, limit = [], 0, 1000
    while offset < max_items:
        body = {"offset": offset, "limit": limit, "preset": "latest", "fields": {"include": FIELDS}}
        r = http.post(f"{API}?appname={app}", json=body, check_robots=False, tag=f"reliefweb_{offset}")
        data = r.json().get("data", [])
        out += [to_job(it, orgs) for it in data]
        if len(data) < limit:
            break
        offset += limit
    return [j for j in out if j.title and j.url]
