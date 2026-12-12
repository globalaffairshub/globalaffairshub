"""USAJOBS, the official US federal jobs API: public affairs, legislative affairs and policy roles across
federal departments (including Executive Office of the President postings when they are listed there).

Free key from https://developer.usajobs.gov : set USAJOBS_API_KEY and USAJOBS_EMAIL (the email you
registered with; the API requires it as the User-Agent).
"""
from __future__ import annotations

import os

from ..common import Http, Orgs, SourceSkipped, is_public_affairs, make_job, parse_deadline

API = "https://data.usajobs.gov/api/search"


def to_job(item: dict, orgs: Orgs):
    d = item.get("MatchedObjectDescriptor", item)
    locs = d.get("PositionLocation") or [{}]
    loc = locs[0] or {}
    grade = ""
    jg = d.get("JobGrade") or []
    if jg:
        ua = ((d.get("UserArea") or {}).get("Details") or {})
        lo, hi = ua.get("LowGrade", ""), ua.get("HighGrade", "")
        grade = f"{jg[0].get('Code', '')}-{lo}" + (f"/{hi}" if hi and hi != lo else "") if lo else jg[0].get("Code", "")
    sched = (d.get("PositionSchedule") or [{}])[0].get("Name", "")
    org = d.get("OrganizationName") or d.get("DepartmentName") or "US Federal Government"
    dept = d.get("DepartmentName") or ""
    return make_job(orgs, title=d.get("PositionTitle", ""), org_text=f"{org}" if not dept or dept == org else f"{org}",
                    url=d.get("PositionURI", ""), source="usajobs", sector_fallback="Governments and parliaments",
                    contract=sched, grade=grade, deadline=parse_deadline(d.get("ApplicationCloseDate"), -5),
                    city=(loc.get("CityName") or "").split(",")[0], country="United States",
                    extra={"department": dept} if dept and dept != org else {})


def collect(http: Http, orgs: Orgs, keywords: list[str]) -> list:
    key, email = os.environ.get("USAJOBS_API_KEY", ""), os.environ.get("USAJOBS_EMAIL", "")
    if not (key and email):
        raise SourceSkipped("USAJOBS_API_KEY / USAJOBS_EMAIL are not set")
    headers = {"Host": "data.usajobs.gov", "User-Agent": email, "Authorization-Key": key}
    out = []
    for kw in keywords:
        r = http.get(API, params={"Keyword": kw, "ResultsPerPage": 500, "WhoMayApply": "public"},
                     headers=headers, check_robots=False, tag=f"usajobs_{kw}")
        items = ((r.json().get("SearchResult") or {}).get("SearchResultItems")) or []
        out += [to_job(it, orgs) for it in items
                if is_public_affairs((it.get("MatchedObjectDescriptor") or {}).get("PositionTitle", ""))]
    return out
