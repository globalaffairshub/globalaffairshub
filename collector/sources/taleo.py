"""Oracle Taleo career sections (used by WHO and other UN agencies).

Taleo loads its job list with JavaScript, from a JSON endpoint:
  POST https://<host>/careersection/rest/jobboard/searchjobs?lang=en&portal=<portal id>
The portal id is read from the career section's search page.
"""
from __future__ import annotations

import json
import re

from ..common import Http, Orgs, make_job, parse_deadline

PAYLOAD = {
    "multilineEnabled": True,
    "sortingSelection": {"sortBySelectionParam": "3", "ascendingSortingOrder": "false"},
    "fieldData": {"fields": {"KEYWORD": "", "LOCATION": ""}, "valid": True},
    "filterSelectionParam": {"searchFilterSelections": [{"id": "POSTING_DATE", "selectedValues": []},
                                                        {"id": "LOCATION", "selectedValues": []},
                                                        {"id": "JOB_FIELD", "selectedValues": []}]},
    "advancedSearchFiltersSelectionParam": {"searchFilterSelections": []},
    "pageNo": 1,
}


def portal_id(html: str) -> str | None:
    m = re.search(r"portal[=:\"' ]+(\d{6,})", html)
    return m.group(1) if m else None


def _loc(v: str) -> str:
    try:
        x = json.loads(v)
        if isinstance(x, list) and x:
            return str(x[0])
    except (TypeError, ValueError):
        pass
    return str(v or "")


def parse(data: dict, orgs: Orgs, site: dict) -> list:
    out = []
    for r in data.get("requisitionList") or []:
        cols = [str(c) for c in (r.get("column") or [])]
        if not cols or not cols[0].strip():
            continue
        contest = r.get("contestNo") or r.get("jobId")
        url = f"https://{site['host']}/careersection/{site.get('section', 'ex')}/jobdetail.ftl?job={contest}&lang=en"
        loc = next((_loc(c) for c in cols[1:] if "[" in c or "," in c), "")
        city, country = (loc.split(",")[-2].strip() if loc.count(",") >= 1 else loc), (loc.split(",")[-1].strip() if "," in loc else "")
        deadline = None
        for c in reversed(cols):
            if re.search(r"\d{4}|\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b", c):
                deadline = parse_deadline(c, site.get("tz", 1))
                if deadline:
                    break
        out.append(make_job(orgs, title=cols[0].strip(), org_text=site["org"], url=url, source=site["name"],
                            city=city, country=country, deadline=deadline))
    return out


def collect(http: Http, orgs: Orgs, site: dict, max_pages: int = 20) -> list:
    page = http.get(f"https://{site['host']}/careersection/{site.get('section', 'ex')}/jobsearch.ftl?lang=en", tag=site["name"])
    pid = site.get("portal") or portal_id(page.text)
    if not pid:
        raise RuntimeError("Taleo portal id not found on the search page")
    out = []
    for n in range(1, max_pages + 1):
        body = dict(PAYLOAD, pageNo=n)
        r = http.post(f"https://{site['host']}/careersection/rest/jobboard/searchjobs?lang=en&portal={pid}",
                      json=body, headers={"Content-Type": "application/json", "tz": "GMT+01:00"}, tag=f"{site['name']}_p{n}")
        data = r.json()
        found = parse(data, orgs, site)
        if not found:
            break
        out += found
        paging = data.get("pagingData") or {}
        if paging.get("totalCount") and n * int(paging.get("pageSize") or 25) >= int(paging["totalCount"]):
            break
    return out
