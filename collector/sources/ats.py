"""Public job-board APIs used by many employers: SmartRecruiters, Greenhouse, Lever and Workable.

Each employer is listed in config.yaml with its system and its board id, e.g.
    - {org: OECD, type: smartrecruiters, id: OECD}
These APIs return clean JSON, so they are the most reliable sources: add employers here whenever
their careers page runs on one of these systems (the board id is in the careers page's address).
"""
from __future__ import annotations

import pycountry

from ..common import Http, Orgs, make_job, parse_deadline


def _country(code_or_name: str) -> str:
    if not code_or_name:
        return ""
    try:
        c = pycountry.countries.lookup(code_or_name)
        return getattr(c, "common_name", None) or c.name
    except LookupError:
        return code_or_name


def smartrecruiters(http: Http, orgs: Orgs, org: str, board: str) -> list:
    out, offset = [], 0
    while True:
        r = http.get(f"https://api.smartrecruiters.com/v1/companies/{board}/postings?limit=100&offset={offset}",
                     check_robots=False, tag=f"sr_{board}_{offset}")
        d = r.json()
        for p in d.get("content", []):
            loc = p.get("location") or {}
            out.append(make_job(orgs, title=p.get("name", ""), org_text=org, source="smartrecruiters",
                                url=f"https://jobs.smartrecruiters.com/{board}/{p.get('id')}",
                                contract=(p.get("typeOfEmployment") or {}).get("label", ""),
                                city=loc.get("city", ""), country=_country(loc.get("country", ""))))
        offset += 100
        if offset >= d.get("totalFound", 0):
            return out


def greenhouse(http: Http, orgs: Orgs, org: str, board: str) -> list:
    r = http.get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs", check_robots=False, tag=f"gh_{board}")
    out = []
    for p in r.json().get("jobs", []):
        loc = (p.get("location") or {}).get("name", "")
        city, _, country = loc.partition(",")
        out.append(make_job(orgs, title=p.get("title", ""), org_text=org, url=p.get("absolute_url", ""),
                            source="greenhouse", city=city.strip(), country=_country(country.strip())))
    return out


def lever(http: Http, orgs: Orgs, org: str, board: str) -> list:
    r = http.get(f"https://api.lever.co/v0/postings/{board}?mode=json", check_robots=False, tag=f"lever_{board}")
    out = []
    for p in r.json():
        cat = p.get("categories") or {}
        city, _, country = (cat.get("location") or "").partition(",")
        out.append(make_job(orgs, title=p.get("text", ""), org_text=org, url=p.get("hostedUrl", ""), source="lever",
                            contract=cat.get("commitment", ""), city=city.strip(), country=_country(country.strip())))
    return out


def workable(http: Http, orgs: Orgs, org: str, board: str) -> list:
    r = http.get(f"https://apply.workable.com/api/v1/widget/accounts/{board}", check_robots=False, tag=f"wk_{board}")
    out = []
    for p in r.json().get("jobs", []):
        out.append(make_job(orgs, title=p.get("title", ""), org_text=org, url=p.get("url", ""), source="workable",
                            contract=p.get("employment_type", ""), city=p.get("city", ""),
                            country=_country(p.get("country", "")),
                            deadline=parse_deadline(p.get("deadline"), 0)))
    return out


KINDS = {"smartrecruiters": smartrecruiters, "greenhouse": greenhouse, "lever": lever, "workable": workable}


def collect(http: Http, orgs: Orgs, employers: list[dict], errors: list[str]) -> list:
    out = []
    for e in employers or []:
        fn = KINDS.get(str(e.get("type", "")).lower())
        if not fn:
            errors.append(f"unknown ATS type for {e}")
            continue
        try:
            out += fn(http, orgs, str(e["org"]), str(e["id"]))
        except Exception as ex:  # one broken board must not stop the others
            errors.append(f"{e.get('org')}: {ex}")
    return out
