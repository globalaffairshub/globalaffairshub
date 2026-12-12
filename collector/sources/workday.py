"""Company careers sites on Workday (many large corporations use it).

The careers page address looks like https://<tenant>.wd3.myworkdayjobs.com/<site>. List each company in
config.yaml under `workday` with that host and site; the reader asks the site's own search for public
affairs keywords and keeps titles that pass is_public_affairs().
"""
from __future__ import annotations

from ..common import Http, Orgs, is_public_affairs, make_job


def to_job(p: dict, orgs: Orgs, org: str, host: str, site: str):
    path = p.get("externalPath", "")
    loc = p.get("locationsText", "")
    city = loc.split(",")[0].strip() if loc and "location" not in loc.lower() else ""
    return make_job(orgs, title=p.get("title", ""), org_text=org, url=f"https://{host}/{site}{path}",
                    source="workday", sector_fallback="Companies and trade associations", city=city)


def collect(http: Http, orgs: Orgs, companies: list[dict], keywords: list[str], errors: list[str]) -> list:
    out = []
    for c in companies or []:
        host, site, org = c["host"], c["site"], c["org"]
        tenant = host.split(".")[0]
        seen = set()
        for kw in keywords:
            try:
                r = http.post(f"https://{host}/wday/cxs/{tenant}/{site}/jobs", check_robots=False,
                              json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": kw},
                              tag=f"wd_{tenant}_{kw}")
            except Exception as e:
                errors.append(f"{org}: {e}")
                break
            for p in r.json().get("jobPostings", []):
                if p.get("externalPath") in seen or not is_public_affairs(p.get("title", "")):
                    continue
                seen.add(p.get("externalPath"))
                out.append(to_job(p, orgs, org, host, site))
    return out
